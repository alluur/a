#!/usr/bin/env python3
# =============================================================================
#  x2a - turns the x86-64 build of the A compiler into a NATIVE AArch64 Linux executable.
#
#    python3 tools/ac-arm64/x2a.py build/ac build/ac.o build/ac-arm64
#
#  The A compiler (ac) is written in x86-64 assembly: it needs no libc, no linker and makes only six
#  system calls. This tool translates its machine code, instruction by instruction, ahead of time into
#  AArch64 machine code. The result is a normal static ARM64 executable (Linux, Android/Termux): it
#  needs no emulator, no interpreter and no libraries, and it behaves exactly like the x86-64 build
#  (the test-suite compiles every example with both and compares the output files byte for byte).
#
#  How it works (see tools/ac-arm64/README.md):
#   * x86 registers rax..r15 live in AArch64 x0..x15 (same order). rsp is x4: the real sp is never used.
#   * call pushes the (translated) return address on that stack, ret pops it: stack frames look exactly
#     like on x86, so code that reads arguments or saved registers from [rsp+N] keeps working.
#   * x86 flags live in NZCV. After every flag-setting instruction whose flags may still be read, NZCV
#     holds the flags of an x86 "cmp" with the same result ("sub-style": C is the inverse of the x86 CF),
#     so a conditional jump maps to one AArch64 condition. A liveness analysis over the whole program
#     says which flags are needed; instructions whose flags nobody reads use cheaper forms.
#   * Absolute addresses come from the relocations of build/ac.o, so only real pointers are rewritten.
#   * The six system calls are renumbered to the AArch64 ones (open becomes openat, ...).
#   * The one place that uses the x87 FPU (the slow path of float literals, 80 bit extended precision) is
#     emulated bit-exactly in software, so the same literal gives the same double.
#
#  Needs (build time only): python3, python3-capstone, python3-pyelftools, llvm-mc (clang).
# =============================================================================
import collections
import os
import struct
import subprocess
import sys
import tempfile

from capstone import Cs, CS_ARCH_X86, CS_MODE_64
from capstone.x86 import (X86_OP_IMM, X86_OP_MEM, X86_OP_REG, X86_REG_RIP, X86_REG_INVALID)
from elftools.elf.elffile import ELFFile

# ----------------------------------------------------------------------------------------------------
#  layout of the NEW executable (all 16 KiB aligned, so it also loads on 16 KiB page kernels)
# ----------------------------------------------------------------------------------------------------
PAGE = 0x4000
IMAGE_BASE = 0x400000
CODE_BASE = 0x404000            # translated code: IMAGE_BASE + one page of headers
CODE_LIMIT = 0x600000           # code must end before this address
RO_BASE = 0x600000              # .rodata + .iatfix of the original, copied unchanged

# flag bits for the liveness analysis
FZ, FN, FC, FV = 1, 2, 4, 8
FALL = 15

REG_NAMES = {}
for i, n in enumerate(['rax', 'rcx', 'rdx', 'rbx', 'rsp', 'rbp', 'rsi', 'rdi']):
    REG_NAMES[n] = (i, 64, 0)
for i, n in enumerate(['eax', 'ecx', 'edx', 'ebx', 'esp', 'ebp', 'esi', 'edi']):
    REG_NAMES[n] = (i, 32, 0)
for i, n in enumerate(['ax', 'cx', 'dx', 'bx', 'sp', 'bp', 'si', 'di']):
    REG_NAMES[n] = (i, 16, 0)
for i, n in enumerate(['al', 'cl', 'dl', 'bl', 'spl', 'bpl', 'sil', 'dil']):
    REG_NAMES[n] = (i, 8, 0)
for i, n in enumerate(['ah', 'ch', 'dh', 'bh']):
    REG_NAMES[n] = (i, 8, 8)
for k in range(8, 16):
    REG_NAMES['r%d' % k] = (k, 64, 0)
    REG_NAMES['r%dd' % k] = (k, 32, 0)
    REG_NAMES['r%dw' % k] = (k, 16, 0)
    REG_NAMES['r%db' % k] = (k, 8, 0)

CC = {  # x86 condition -> (AArch64 condition, flags read)
    'e': ('eq', FZ), 'z': ('eq', FZ), 'ne': ('ne', FZ), 'nz': ('ne', FZ),
    'b': ('lo', FC), 'c': ('lo', FC), 'nae': ('lo', FC),
    'ae': ('hs', FC), 'nb': ('hs', FC), 'nc': ('hs', FC),
    'be': ('ls', FC | FZ), 'na': ('ls', FC | FZ),
    'a': ('hi', FC | FZ), 'nbe': ('hi', FC | FZ),
    'l': ('lt', FN | FV), 'nge': ('lt', FN | FV),
    'ge': ('ge', FN | FV), 'nl': ('ge', FN | FV),
    'le': ('le', FZ | FN | FV), 'ng': ('le', FZ | FN | FV),
    'g': ('gt', FZ | FN | FV), 'nle': ('gt', FZ | FN | FV),
    's': ('mi', FN), 'ns': ('pl', FN),
}


class Unsupported(Exception):
    pass


def u64(v):
    return v & 0xFFFFFFFFFFFFFFFF


def mask(w):
    return (1 << w) - 1


# ----------------------------------------------------------------------------------------------------
#  input: the linked x86-64 binary and the object file it was linked from
# ----------------------------------------------------------------------------------------------------
class Input:
    def __init__(self, exe_path, obj_path):
        self.exe = ELFFile(open(exe_path, 'rb'))
        self.obj = ELFFile(open(obj_path, 'rb'))
        self.entry = self.exe['e_entry']
        self.sec = {}
        for name in ('.text', '.rodata', '.iatfix', '.data', '.bss'):
            s = self.exe.get_section_by_name(name)
            self.sec[name] = (s['sh_addr'], s['sh_size'], s)
        self.text_base, self.text_size, ts = self.sec['.text']
        self.text = ts.data()
        # contiguous read-only blob: .rodata followed by .iatfix
        ro_a, ro_s, ro = self.sec['.rodata']
        ia_a, ia_s, ia = self.sec['.iatfix']
        assert ro_a + ro_s == ia_a, 'unexpected layout: .iatfix does not follow .rodata'
        self.ro_base = ro_a
        self.ro_data = bytearray(ro.data() + ia.data())
        rw_a, rw_s, rw = self.sec['.data']
        bs_a, bs_s, _ = self.sec['.bss']
        self.rw_base = rw_a
        self.rw_data = bytearray(rw.data())
        self.rw_memsz = bs_a + bs_s - rw_a
        # object file sections -> linked addresses (the linker kept the one object file's sections whole)
        self.objbase = {'.text': self.text_base, '.rodata': ro_a, '.iatfix': ia_a, '.data': rw_a, '.bss': bs_a}
        for n, (a, s, _) in self.sec.items():
            o = self.obj.get_section_by_name(n)['sh_size']
            assert 0 <= s - o < 16, 'object and executable disagree on %s' % n
        self.relocs = {'.text': {}, '.rodata': {}, '.iatfix': {}, '.data': {}}
        symtab = self.obj.get_section(self.obj.get_section_by_name('.symtab').header['sh_link'] and 0) if False else None
        symtab = self.obj.get_section_by_name('.symtab')
        for name in self.relocs:
            rs = self.obj.get_section_by_name('.rela' + name)
            if rs is None:
                continue
            for r in rs.iter_relocations():
                sym = symtab.get_symbol(r['r_info_sym'])
                shndx = sym['st_shndx']
                tname = self.obj.get_section(shndx).name
                if sym['st_info']['type'] != 'STT_SECTION':
                    raise Unsupported('relocation against a symbol that is not a section symbol')
                self.relocs[name][r['r_offset']] = (r['r_info_type'], tname, r['r_addend'])

    def in_text(self, a):
        return self.text_base <= a < self.text_base + self.text_size


class Layout:
    def __init__(self, inp):
        self.inp = inp
        ro_len = len(inp.ro_data)
        self.ro_base = RO_BASE
        self.ro_delta = RO_BASE - inp.ro_base
        rw = RO_BASE + ro_len
        self.rw_base = (rw + PAGE - 1) // PAGE * PAGE
        self.rw_delta = self.rw_base - inp.rw_base
        self.ro_end_old = inp.ro_base + ro_len
        self.rw_end_old = inp.rw_base + inp.rw_memsz

    def data_addr(self, old):
        """new address of a data address of the x86 executable"""
        i = self.inp
        if i.ro_base <= old <= self.ro_end_old:
            return old + self.ro_delta
        if i.rw_base <= old <= self.rw_end_old:
            return old + self.rw_delta
        raise Unsupported('address %#x is not in the data of the program' % old)


# ----------------------------------------------------------------------------------------------------
#  disassembly + liveness of the flags
# ----------------------------------------------------------------------------------------------------
class Prog:
    def __init__(self, inp):
        md = Cs(CS_ARCH_X86, CS_MODE_64)
        md.detail = True
        self.insns = []
        code, base = inp.text, inp.text_base
        off = 0
        while off < len(code):
            n0 = off
            for i in md.disasm(code[off:], base + off):
                self.insns.append(i)
                off = i.address - base + i.size
            if off == n0:
                raise Unsupported('cannot decode the instruction at %#x' % (base + off))
        self.index = {i.address: k for k, i in enumerate(self.insns)}
        self.md = md
        self.inp = inp

    def branch_target(self, i):
        op = i.operands[0]
        return op.imm if op.type == X86_OP_IMM else None


def cond_of(mn, prefix):
    return mn[len(prefix):]


def flag_use_def(i):
    """(flags read, flags fully defined) of an instruction, for the liveness analysis"""
    mn = i.mnemonic
    if mn.startswith('j') and mn != 'jmp':
        return CC[mn[1:]][1], 0
    if mn.startswith('set'):
        return CC[mn[3:]][1], 0
    if mn.startswith('cmov'):
        return CC[mn[4:]][1], 0
    if mn in ('call', 'jmp'):
        return 0, 0       # targets of indirect calls / jumps (dispatch tables) do not read the flags set before them
    if mn in ('cmp', 'sub', 'add', 'and', 'or', 'xor', 'test', 'neg'):
        return 0, FALL
    if mn in ('inc', 'dec'):
        return 0, FZ | FN | FV
    if mn in ('shl', 'shr', 'sar', 'sal'):
        return 0, FALL
    if mn in ('bt', 'bts', 'btr'):
        return 0, FC
    if mn in ('imul', 'mul'):
        return 0, FC | FV
    if mn == 'repe cmpsb':
        return 0, FALL
    return 0, 0


def liveness(prog):
    """Backward data flow over the whole program (calls follow the callee, ret reads whatever any caller reads after a
    call returns). Returns (flags live after each instruction, flags callers read after a call)."""
    n = len(prog.insns)
    use, dfn, succ = [0] * n, [0] * n, [None] * n
    ret_ix, cont_ix = [], []
    for k, i in enumerate(prog.insns):
        use[k], dfn[k] = flag_use_def(i)
        mn = i.mnemonic
        s = []
        if mn == 'ret':
            ret_ix.append(k)
        elif mn == 'jmp':
            t = prog.branch_target(i)
            if t is not None:
                s.append(prog.index[t])
        else:
            if k + 1 < n:
                s.append(k + 1)
            if mn.startswith('j') or mn == 'call':
                t = prog.branch_target(i)
                if t is not None:
                    s.append(prog.index[t])
            if mn == 'call' and k + 1 < n:
                cont_ix.append(k + 1)
        succ[k] = s
    live_in = [0] * n
    live_out = [0] * n
    ret_demand = 0
    changed = True
    while changed:
        changed = False
        for k in range(n - 1, -1, -1):
            lo = 0
            for s in succ[k]:
                lo |= live_in[s]
            u = use[k]
            if prog.insns[k].mnemonic == 'ret':
                u |= ret_demand
            li = u | (lo & ~dfn[k])
            if lo != live_out[k] or li != live_in[k]:
                live_out[k], live_in[k] = lo, li
                changed = True
        rd = 0
        for c in cont_ix:
            rd |= live_in[c]
        if rd != ret_demand:
            ret_demand = rd
            changed = True
    return live_out, ret_demand


# ----------------------------------------------------------------------------------------------------
#  the translator
# ----------------------------------------------------------------------------------------------------
SCR_A, SCR_B = 16, 17        # value scratch registers
ADDR = 19                    # effective-address scratch
T0, T1, T2, T3 = 20, 21, 22, 23


def xn(n, w=64):
    return ('x%d' if w == 64 else 'w%d') % n


class Translator:
    def __init__(self, prog, lay, live_out):
        self.p = prog
        self.lay = lay
        self.inp = prog.inp
        self.live_out = live_out
        self.out = []
        self.lines_for = {}
        self.n_lab = 0
        self.fixups = []             # (rodata offset of the 8 byte slot, text address of the label)

    # ---- small emit helpers --------------------------------------------------------------------
    def e(self, s):
        self.out.append('    ' + s)

    def label(self):
        self.n_lab += 1
        return '.Lt%d' % self.n_lab

    def mov_imm(self, r, v, w=64):
        v &= mask(w)
        r = xn(r, w)
        if w == 32:
            if v == 0:
                self.e('mov %s, wzr' % r)
                return
        elif v == 0:
            self.e('mov %s, xzr' % r)
            return
        if v == mask(w):
            self.e('movn %s, #0' % r)
            return
        parts = [(v >> s) & 0xFFFF for s in range(0, w, 16)]
        nz = [k for k, x in enumerate(parts) if x]
        # try movn when most halfwords are 0xFFFF
        full = mask(16)
        ones = [k for k, x in enumerate(parts) if x != full]
        if len(ones) < len(nz) and len(ones) > 0 and ones != []:
            first = ones[0]
            self.e('movn %s, #%d, lsl #%d' % (r, (~parts[first]) & 0xFFFF, first * 16))
            for k in ones[1:]:
                self.e('movk %s, #%d, lsl #%d' % (r, parts[k], k * 16))
            return
        first = nz[0]
        self.e('movz %s, #%d, lsl #%d' % (r, parts[first], first * 16))
        for k in nz[1:]:
            self.e('movk %s, #%d, lsl #%d' % (r, parts[k], k * 16))

    def lab_of(self, addr):
        return '.L%x' % addr

    # ---- operand decoding ------------------------------------------------------------------------
    def reg(self, op):
        return REG_NAMES[self.p.md.reg_name(op.reg)]

    def reloc_for(self, i, kind):
        off = (i.disp_offset if kind == 'disp' else i.imm_offset)
        if off == 0:
            return None
        return self.inp.relocs['.text'].get(i.address - self.inp.text_base + off)

    def remap_reloc(self, value, rel):
        _, tname, _ = rel
        if tname == '.text':
            raise Unsupported('a code address stored in an instruction field')
        return self.lay.data_addr(value)

    def mem_parts(self, i, op):
        """(base reg or None, index reg or None, scale, disp, absolute data address or None, code label or None)"""
        m = op.mem
        if m.segment != 0:
            raise Unsupported('segment override')
        if m.base == X86_REG_RIP:
            target = i.address + i.size + m.disp
            if self.inp.in_text(target):
                return None, None, 1, 0, None, self.lab_of(target)
            return None, None, 1, 0, self.lay.data_addr(target), None
        base = idx = None
        if m.base != X86_REG_INVALID:
            r = self.reg_by_id(m.base)
            if r[1] != 64:
                raise Unsupported('32 bit base register')
            base = r[0]
        if m.index != X86_REG_INVALID:
            r = self.reg_by_id(m.index)
            if r[1] != 64:
                raise Unsupported('32 bit index register')
            idx = r[0]
        rel = self.reloc_for(i, 'disp')
        if rel is not None:                 # [base + index*scale + symbol]: the displacement is an absolute address
            return base, idx, m.scale, 0, self.remap_reloc(u64(m.disp), rel), None
        if base is None:
            if idx is None:
                raise Unsupported('absolute memory address without relocation')
            return None, idx, m.scale, m.disp, None, None
        return base, idx, m.scale, m.disp, None, None

    def reg_by_id(self, rid):
        return REG_NAMES[self.p.md.reg_name(rid)]

    SH = {1: 0, 2: 1, 4: 2, 8: 3}

    def ea(self, i, op, t):
        """leave the effective address of a memory operand in register x<t>"""
        base, idx, scale, disp, absaddr, lab = self.mem_parts(i, op)
        if lab is not None:
            self.e('adr x%d, %s' % (t, lab))
            return
        if absaddr is not None:
            u = ADDR if t in (base, idx) else t       # the destination may also be the base or index register
            self.mov_imm(u, absaddr)
            if base is not None:
                self.e('add x%d, x%d, x%d' % (u, u, base))
            if idx is not None:
                self.e('add x%d, x%d, x%d, lsl #%d' % (u, u, idx, self.SH[scale]))
            if u != t:
                self.e('mov x%d, x%d' % (t, u))
            return
        if idx is not None:
            self.e('add x%d, %s, x%d, lsl #%d' % (t, 'xzr' if base is None else 'x%d' % base, idx, self.SH[scale]))
            cur = t
        else:
            cur = base
        if disp == 0:
            if cur != t:
                self.e('mov x%d, x%d' % (t, cur))
        elif 0 < disp < 4096:
            self.e('add x%d, x%d, #%d' % (t, cur, disp))
        elif -4096 < disp < 0:
            self.e('sub x%d, x%d, #%d' % (t, cur, -disp))
        else:
            self.mov_imm(T3, u64(disp))
            self.e('add x%d, x%d, x%d' % (t, cur, T3))

    def mem_ref(self, i, op, size):
        """emit address set-up code and return an AArch64 memory operand such as '[x7, #8]' for an access of `size` bytes"""
        base, idx, scale, disp, absaddr, lab = self.mem_parts(i, op)
        if base is not None and idx is None and absaddr is None:
            if disp == 0:
                return '[x%d]' % base
            if 0 <= disp < 4096 * size and disp % size == 0:
                return '[x%d, #%d]' % (base, disp)
            if -256 <= disp < 256:
                return '[x%d, #%d]' % (base, disp)
        self.ea(i, op, ADDR)
        return '[x%d]' % ADDR

    # ---- loads / stores ---------------------------------------------------------------------------
    def load(self, i, op, w, dst, signed_to=None):
        """load a w bit value of a memory operand into register dst (zero extended; signed_to = 32/64 sign extends)"""
        ref = self.mem_ref(i, op, w // 8)
        if signed_to:
            ins = {8: 'ldrsb', 16: 'ldrsh', 32: 'ldrsw'}[w]
            self.e('%s %s, %s' % (ins, xn(dst, signed_to), ref))
        else:
            ins = {8: 'ldrb', 16: 'ldrh', 32: 'ldr', 64: 'ldr'}[w]
            self.e('%s %s, %s' % (ins, xn(dst, 64 if w == 64 else 32), ref))

    def store(self, i, op, w, src):
        ref = self.mem_ref(i, op, w // 8)
        ins = {8: 'strb', 16: 'strh', 32: 'str', 64: 'str'}[w]
        self.e('%s %s, %s' % (ins, xn(src, 64 if w == 64 else 32), ref))

    def val(self, i, op, w, scratch):
        """returns the name of a register that holds the value of the operand (zero extended to w bits)"""
        if op.type == X86_OP_REG:
            n, rw, hi = self.reg(op)
            if w == 64:
                if rw != 64:
                    raise Unsupported('narrow register used as 64 bit value')
                return xn(n)
            if w == 32:
                return xn(n, 32)
            self.e('ubfx %s, %s, #%d, #%d' % (xn(scratch, 32), xn(n, 32), hi, w))
            return xn(scratch, 32)
        if op.type == X86_OP_IMM:
            rel = self.reloc_for(i, 'imm')
            v = op.imm
            if rel is not None:
                v = self.remap_reloc(u64(v), rel)
            self.mov_imm(scratch, u64(v) & mask(w), w if w == 64 else 32)
            return xn(scratch, 64 if w == 64 else 32)
        if op.type == X86_OP_MEM:
            self.load(i, op, w, scratch)
            return xn(scratch, 64 if w == 64 else 32)
        raise Unsupported('operand type')

    def put(self, i, op, w, src):
        """write register src (holding at least w valid low bits) to the operand"""
        if op.type == X86_OP_REG:
            n, rw, hi = self.reg(op)
            if rw == 64:
                if w != 64:
                    raise Unsupported('partial write of 64 bit register')
                if src != xn(n):
                    self.e('mov %s, %s' % (xn(n), src))
            elif rw == 32:
                if src != xn(n, 32):
                    self.e('mov %s, %s' % (xn(n, 32), src))
            else:
                self.e('bfi %s, %s, #%d, #%d' % (xn(n), 'x' + src[1:], hi, rw))
            return
        if op.type == X86_OP_MEM:
            sn = int(src[1:])
            self.store(i, op, w, sn)
            return
        raise Unsupported('destination operand')

    def dest_reg(self, op, w):
        """register name to compute a result in place if the operand is a full 32/64 bit register"""
        if op.type == X86_OP_REG:
            n, rw, hi = self.reg(op)
            if rw == w and w >= 32 and hi == 0:
                return xn(n, w)
        return None

    # ---- flag helpers -----------------------------------------------------------------------------
    def fix_carry(self):
        """after an 'adds' / logic flag set: turn the AArch64 carry into 'sub style' (x86 CF inverted)"""
        self.e('mrs x%d, nzcv' % T3)
        self.e('eor x%d, x%d, #0x20000000' % (T3, T3))
        self.e('msr nzcv, x%d' % T3)

    # ---- instruction handlers ---------------------------------------------------------------------
    def tr(self, i, lo):
        self.lo = lo
        mn = i.mnemonic
        ops = i.operands
        h = getattr(self, 'i_' + mn.replace(' ', '_'), None)
        if h is not None:
            return h(i, ops)
        if mn.startswith('j'):
            return self.i_jcc(i, ops)
        if mn.startswith('set'):
            return self.i_setcc(i, ops)
        if mn.startswith('cmov'):
            return self.i_cmovcc(i, ops)
        raise Unsupported('instruction %s %s' % (mn, i.op_str))

    # -- moves
    def i_mov(self, i, ops):
        d, s = ops
        w = d.size * 8
        if d.type == X86_OP_REG and s.type == X86_OP_IMM:
            n, rw, hi = self.reg(d)
            rel = self.reloc_for(i, 'imm')
            v = s.imm
            if rel is not None:
                v = self.remap_reloc(u64(v), rel)
            if rw >= 32:
                self.mov_imm(n, u64(v) & mask(rw), rw)
                return
        if d.type == X86_OP_REG and s.type == X86_OP_REG:
            n1, w1, h1 = self.reg(d)
            n2, w2, h2 = self.reg(s)
            if w1 == 64:
                self.e('mov x%d, x%d' % (n1, n2))
                return
            if w1 == 32:
                self.e('mov w%d, w%d' % (n1, n2))
                return
        if d.type == X86_OP_REG and s.type == X86_OP_MEM:
            n, rw, hi = self.reg(d)
            if rw >= 32:
                self.load(i, s, rw, n)
                return
        if d.type == X86_OP_MEM and s.type == X86_OP_REG:
            n, rw, hi = self.reg(s)
            if rw >= 32 and hi == 0:
                self.store(i, d, rw, n)
                return
        # general
        v = self.val(i, s, w, SCR_A)
        self.put(i, d, w, v)

    def i_movabs(self, i, ops):
        self.i_mov(i, ops)

    def i_movzx(self, i, ops):
        d, s_ = ops
        sw = s_.size * 8
        n, rw, hi = self.reg(d)
        if s_.type == X86_OP_MEM:
            self.load(i, s_, sw, n)
        else:
            sn, _, shi = self.reg(s_)
            self.e('ubfx w%d, w%d, #%d, #%d' % (n, sn, shi, sw))

    def i_movsx(self, i, ops):
        d, s = ops
        dw, sw = d.size * 8, s.size * 8
        n, rw, hi = self.reg(d)
        if s.type == X86_OP_MEM:
            self.load(i, s, sw, n, signed_to=dw)
        else:
            sn, sww, shi = self.reg(s)
            ins = {8: 'sxtb', 16: 'sxth', 32: 'sxtw'}[sw]
            if shi:
                self.e('ubfx %s, %s, #8, #8' % (xn(SCR_A, 32), xn(sn, 32)))
                self.e('sxtb %s, %s' % (xn(n, dw), xn(SCR_A, 32)))
            else:
                self.e('%s %s, %s' % (ins, xn(n, dw), xn(sn, 32)))

    def i_movsxd(self, i, ops):
        d, s = ops
        n, rw, hi = self.reg(d)
        if s.type == X86_OP_MEM:
            self.load(i, s, 32, n, signed_to=64)
        else:
            sn, _, _ = self.reg(s)
            self.e('sxtw x%d, w%d' % (n, sn))

    def i_lea(self, i, ops):
        d, m = ops
        n, rw, hi = self.reg(d)
        if rw == 64:
            self.ea(i, m, n)
        else:
            self.ea(i, m, ADDR)
            self.e('mov w%d, w%d' % (n, ADDR))

    def i_xchg(self, i, ops):
        a, b = ops
        if a.type == X86_OP_REG and b.type == X86_OP_REG:
            n1, w1, _ = self.reg(a)
            n2, w2, _ = self.reg(b)
            if w1 < 32 or w2 < 32:
                raise Unsupported('narrow xchg')
            self.e('mov %s, %s' % (xn(SCR_A, w1), xn(n1, w1)))
            self.e('mov %s, %s' % (xn(n1, w1), xn(n2, w1)))
            self.e('mov %s, %s' % (xn(n2, w1), xn(SCR_A, w1)))
            return
        reg, mem = (a, b) if a.type == X86_OP_REG else (b, a)
        if mem.type != X86_OP_MEM or reg.type != X86_OP_REG:
            raise Unsupported('xchg form')
        n, rw, _ = self.reg(reg)
        w = rw
        if w < 32:
            raise Unsupported('narrow xchg with memory')
        self.load(i, mem, w, SCR_A)
        self.store(i, mem, w, n)
        self.e('mov %s, %s' % (xn(n, w), xn(SCR_A, w)))

    def i_push(self, i, ops):
        s = ops[0]
        if s.type == X86_OP_REG:
            n, rw, _ = self.reg(s)
            if rw != 64:
                raise Unsupported('narrow push')
            self.e('str x%d, [x4, #-8]!' % n)
        else:
            v = self.val(i, s, 64, SCR_A)
            self.e('str %s, [x4, #-8]!' % v)

    def i_pop(self, i, ops):
        d = ops[0]
        if d.type == X86_OP_REG:
            n, rw, _ = self.reg(d)
            if rw != 64:
                raise Unsupported('narrow pop')
            self.e('ldr x%d, [x4], #8' % n)
        else:
            self.e('ldr x%d, [x4], #8' % SCR_A)
            self.store(i, d, 64, SCR_A)

    # -- arithmetic and logic
    def alu(self, mn, i, ops):
        d, s = ops
        w = d.size * 8
        needs = self.lo & FALL
        if w >= 32:
            self.alu_wide(mn, i, d, s, w, needs)
        else:
            self.alu_narrow(mn, i, d, s, w, needs)

    def alu_wide(self, mn, i, d, s, w, needs):
        wr = 64 if w == 64 else 32
        inplace = self.dest_reg(d, w)
        store_back = (mn not in ('cmp', 'test')) and d.type != X86_OP_REG
        # the xor reg,reg zero idiom
        if mn == 'xor' and d.type == X86_OP_REG and s.type == X86_OP_REG and self.reg(d)[0] == self.reg(s)[0] and self.reg(d)[1] == self.reg(s)[1]:
            n = self.reg(d)[0]
            self.e('mov %s, %s' % (xn(n, wr), 'xzr' if wr == 64 else 'wzr'))
            if needs:
                self.e('cmp %s, #0' % ('xzr' if wr == 64 else 'wzr'))
            return
        a = inplace or self.val(i, d, w, SCR_A)
        # immediate forms
        imm = None
        if s.type == X86_OP_IMM and self.reloc_for(i, 'imm') is None:
            v = u64(s.imm) & mask(w)
            if mn in ('add', 'sub', 'cmp') and 0 <= v < 4096:
                imm = v
        b = ('#%d' % imm) if imm is not None else self.val(i, s, w, SCR_B)
        if mn == 'test':
            if a == b:
                self.e('cmp %s, #0' % a)
            elif needs & (FC | FV):
                self.e('and %s, %s, %s' % (xn(SCR_A, wr), a, b))
                self.e('cmp %s, #0' % xn(SCR_A, wr))
            else:
                self.e('tst %s, %s' % (a, b))
            return
        if mn == 'cmp':
            self.e('cmp %s, %s' % (a, b))
            return
        res = inplace or xn(SCR_A, wr)
        if mn in ('add', 'sub'):
            ins = mn
            if needs:
                ins = mn + 's'
            self.e('%s %s, %s, %s' % (ins, res, a, b))
            if needs & FC and mn == 'add':
                self.fix_carry()
        else:
            ins = {'and': 'and', 'or': 'orr', 'xor': 'eor'}[mn]
            self.e('%s %s, %s, %s' % (ins, res, a, b))
            if needs:
                self.e('cmp %s, #0' % res)
        if store_back or (d.type == X86_OP_REG and inplace is None):
            self.put(i, d, w, res)

    def alu_narrow(self, mn, i, d, s, w, needs):
        sh = 32 - w
        a = self.val(i, d, w, SCR_A)
        b = self.val(i, s, w, SCR_B)
        A, B, R = xn(SCR_A, 32), xn(SCR_B, 32), xn(T0, 32)
        if mn in ('cmp', 'sub', 'add'):
            if not needs and mn == 'cmp':
                return
            if needs:
                self.e('lsl %s, %s, #%d' % (xn(T1, 32), a, sh))
                self.e('lsl %s, %s, #%d' % (xn(T2, 32), b, sh))
                ins = {'cmp': 'cmp', 'sub': 'subs', 'add': 'adds'}[mn]
                if mn == 'cmp':
                    self.e('cmp %s, %s' % (xn(T1, 32), xn(T2, 32)))
                else:
                    self.e('%s %s, %s, %s' % (ins, R, xn(T1, 32), xn(T2, 32)))
                    if needs & FC and mn == 'add':
                        self.fix_carry()
                    self.e('lsr %s, %s, #%d' % (R, R, sh))
                    self.put(i, d, w, R)
                return
            self.e('%s %s, %s, %s' % (mn, R, a, b))
            self.put(i, d, w, R)
            return
        if mn == 'test':
            self.e('and %s, %s, %s' % (R, a, b))
            if needs:
                self.e('lsl %s, %s, #%d' % (R, R, sh))
                self.e('cmp %s, #0' % R)
            return
        ins = {'and': 'and', 'or': 'orr', 'xor': 'eor'}[mn]
        self.e('%s %s, %s, %s' % (ins, R, a, b))
        self.put(i, d, w, R)
        if needs:
            self.e('lsl %s, %s, #%d' % (R, R, sh))
            self.e('cmp %s, #0' % R)

    def i_add(self, i, ops): self.alu('add', i, ops)
    def i_sub(self, i, ops): self.alu('sub', i, ops)
    def i_and(self, i, ops): self.alu('and', i, ops)
    def i_or(self, i, ops): self.alu('or', i, ops)
    def i_xor(self, i, ops): self.alu('xor', i, ops)
    def i_cmp(self, i, ops): self.alu('cmp', i, ops)
    def i_test(self, i, ops): self.alu('test', i, ops)

    def incdec(self, mn, i, ops):
        d = ops[0]
        w = d.size * 8
        needs = self.lo & FALL
        if w < 32 and needs:
            raise Unsupported('narrow inc/dec with live flags')
        wr = 64 if w == 64 else 32
        inplace = self.dest_reg(d, w)
        a = inplace or self.val(i, d, w, SCR_A)
        res = inplace or xn(SCR_A, wr)
        base = 'add' if mn == 'inc' else 'sub'
        if not needs:
            self.e('%s %s, %s, #1' % (base, res, a))
        elif needs & FC:                      # inc/dec leave CF alone: keep the carry of the flags before
            self.e('mrs x%d, nzcv' % T2)
            self.e('%ss %s, %s, #1' % (base, res, a))
            self.e('mrs x%d, nzcv' % T3)
            self.e('and x%d, x%d, #0xffffffffdfffffff' % (T3, T3))
            self.e('and x%d, x%d, #0x20000000' % (T2, T2))
            self.e('orr x%d, x%d, x%d' % (T3, T3, T2))
            self.e('msr nzcv, x%d' % T3)
        else:
            self.e('%ss %s, %s, #1' % (base, res, a))
        if inplace is None:
            self.put(i, d, w, res)

    def i_inc(self, i, ops): self.incdec('inc', i, ops)
    def i_dec(self, i, ops): self.incdec('dec', i, ops)

    def i_neg(self, i, ops):
        d = ops[0]
        w = d.size * 8
        if w < 32:
            raise Unsupported('narrow neg')
        wr = 64 if w == 64 else 32
        inplace = self.dest_reg(d, w)
        a = inplace or self.val(i, d, w, SCR_A)
        res = inplace or xn(SCR_A, wr)
        z = 'xzr' if wr == 64 else 'wzr'
        self.e('%s %s, %s, %s' % ('subs' if self.lo & FALL else 'sub', res, z, a))
        if inplace is None:
            self.put(i, d, w, res)

    def i_not(self, i, ops):
        d = ops[0]
        w = d.size * 8
        if w < 32:
            raise Unsupported('narrow not')
        wr = 64 if w == 64 else 32
        inplace = self.dest_reg(d, w)
        a = inplace or self.val(i, d, w, SCR_A)
        res = inplace or xn(SCR_A, wr)
        self.e('mvn %s, %s' % (res, a))
        if inplace is None:
            self.put(i, d, w, res)

    def shift(self, mn, i, ops):
        d, s = ops[0], ops[1]
        w = d.size * 8
        needs = self.lo & FALL
        if w < 32:
            raise Unsupported('narrow shift')
        if needs & (FC | FV):
            raise Unsupported('shift with live carry/overflow flag')
        wr = 64 if w == 64 else 32
        inplace = self.dest_reg(d, w)
        a = inplace or self.val(i, d, w, SCR_A)
        res = inplace or xn(SCR_A, wr)
        ins = {'shl': 'lsl', 'sal': 'lsl', 'shr': 'lsr', 'sar': 'asr'}[mn]
        if s.type == X86_OP_IMM:
            c = s.imm & (63 if w == 64 else 31)
            if c == 0:
                return
            self.e('%s %s, %s, #%d' % (ins, res, a, c))
        else:
            n, rw, _ = self.reg(s)
            if needs:
                raise Unsupported('variable shift with live flags')
            self.e('%s %s, %s, %s' % (ins, res, a, xn(n, wr)))
        if needs:
            self.e('cmp %s, #0' % res)
        if inplace is None:
            self.put(i, d, w, res)

    def i_shl(self, i, ops): self.shift('shl', i, ops)
    def i_shr(self, i, ops): self.shift('shr', i, ops)
    def i_sar(self, i, ops): self.shift('sar', i, ops)
    def i_sal(self, i, ops): self.shift('shl', i, ops)

    def i_imul(self, i, ops):
        if self.lo & (FC | FV):
            raise Unsupported('imul with live flags')
        if len(ops) == 2:
            d, s = ops
            w = d.size * 8
            n, rw, _ = self.reg(d)
            b = self.val(i, s, w, SCR_B)
            self.e('mul %s, %s, %s' % (xn(n, w), xn(n, w), b))
        elif len(ops) == 3:
            d, s, im = ops
            w = d.size * 8
            n, rw, _ = self.reg(d)
            a = self.val(i, s, w, SCR_A)
            self.mov_imm(SCR_B, u64(im.imm) & mask(w), w)
            self.e('mul %s, %s, %s' % (xn(n, w), a, xn(SCR_B, w)))
        else:
            raise Unsupported('one operand imul')

    def i_cqo(self, i, ops):
        self.e('asr x2, x0, #63')

    def check_prev(self, i, what):
        k = self.p.index[i.address]
        prev = self.p.insns[k - 1]
        return prev.mnemonic == what[0] and prev.op_str == what[1]

    def i_div(self, i, ops):
        if not self.check_prev(i, ('xor', 'edx, edx')):
            # the divisor operand may be set between; look a few instructions back
            k = self.p.index[i.address]
            ok = any(self.p.insns[j].mnemonic == 'xor' and self.p.insns[j].op_str == 'edx, edx' for j in range(max(0, k - 4), k))
            if not ok:
                raise Unsupported('div without a preceding xor edx, edx')
        s = ops[0]
        if s.size != 8:
            raise Unsupported('narrow div')
        b = self.val(i, s, 64, SCR_B)
        self.e('udiv x%d, x0, %s' % (SCR_A, b))
        self.e('msub x2, x%d, %s, x0' % (SCR_A, b))
        self.e('mov x0, x%d' % SCR_A)

    def i_idiv(self, i, ops):
        if not self.check_prev(i, ('cqo', '')):
            k = self.p.index[i.address]
            ok = any(self.p.insns[j].mnemonic == 'cqo' for j in range(max(0, k - 4), k))
            if not ok:
                raise Unsupported('idiv without a preceding cqo')
        s = ops[0]
        if s.size != 8:
            raise Unsupported('narrow idiv')
        b = self.val(i, s, 64, SCR_B)
        self.e('sdiv x%d, x0, %s' % (SCR_A, b))
        self.e('msub x2, x%d, %s, x0' % (SCR_A, b))
        self.e('mov x0, x%d' % SCR_A)

    # -- bit tests (only the form "bt/bts/btr reg64, imm" occurs)
    def bit_op(self, mn, i, ops):
        d, s_ = ops
        if d.type != X86_OP_REG or s_.type != X86_OP_IMM or d.size != 8:
            raise Unsupported('bit test form')
        n, _, _ = self.reg(d)
        bit = s_.imm & 63
        if self.lo & FC:                         # CF = the old bit; the other flags stay as they are
            others = self.lo & (FZ | FN | FV)
            if others:
                self.e('mrs x%d, nzcv' % T2)
            self.e('ubfx x%d, x%d, #%d, #1' % (SCR_A, n, bit))
            if others:
                self.e('eor x%d, x%d, #1' % (SCR_A, SCR_A))          # C is the inverse of CF
                self.e('bfi x%d, x%d, #29, #1' % (T2, SCR_A))
                self.e('msr nzcv, x%d' % T2)
            else:
                self.e('cmp xzr, x%d' % SCR_A)                       # C = NOT bit
        if mn == 'bts':
            self.e('orr x%d, x%d, #%d' % (n, n, 1 << bit))
        elif mn == 'btr':
            self.e('and x%d, x%d, #%d' % (n, n, u64(~(1 << bit))))

    def i_bt(self, i, ops): self.bit_op('bt', i, ops)
    def i_bts(self, i, ops): self.bit_op('bts', i, ops)
    def i_btr(self, i, ops): self.bit_op('btr', i, ops)

    # -- condition consumers
    def i_setcc(self, i, ops):
        c = CC[i.mnemonic[3:]][0]
        d = ops[0]
        self.e('cset %s, %s' % (xn(SCR_A, 32), c))
        self.put(i, d, 8, xn(SCR_A, 32))

    def i_cmovcc(self, i, ops):
        c = CC[i.mnemonic[4:]][0]
        d, s = ops
        w = d.size * 8
        n, rw, _ = self.reg(d)
        v = self.val(i, s, w, SCR_A)
        self.e('csel %s, %s, %s, %s' % (xn(n, w), v, xn(n, w), c))

    # -- control flow
    def target_label(self, i):
        t = self.p.branch_target(i)
        if t is not None and t not in self.p.index:
            raise Unsupported('branch target %#x is not an instruction' % t)
        return t

    def i_jmp(self, i, ops):
        t = self.target_label(i)
        if t is not None:
            self.e('b %s' % self.lab_of(t))
            return
        op = ops[0]
        if op.type == X86_OP_REG:
            n, rw, _ = self.reg(op)
            self.e('br x%d' % n)
        else:
            self.load(i, op, 64, SCR_A)
            self.e('br x%d' % SCR_A)

    def i_jcc(self, i, ops):
        c = CC[i.mnemonic[1:]][0]
        self.e('b.%s %s' % (c, self.lab_of(self.target_label(i))))

    def i_call(self, i, ops):
        t = self.target_label(i)
        ret = self.label()
        self.e('adr x%d, %s' % (SCR_A, ret))
        self.e('str x%d, [x4, #-8]!' % SCR_A)
        if t is not None:
            self.e('b %s' % self.lab_of(t))
        else:
            op = ops[0]
            if op.type == X86_OP_REG:
                n, rw, _ = self.reg(op)
                self.e('br x%d' % n)
            else:
                self.load(i, op, 64, SCR_B)
                self.e('br x%d' % SCR_B)
        self.out.append(ret + ':')

    def i_ret(self, i, ops):
        if ops:
            raise Unsupported('ret imm')
        self.e('ldr x%d, [x4], #8' % SCR_A)
        self.e('br x%d' % SCR_A)

    # -- string instructions (the direction flag is always clear in this program)
    def i_rep_movsb(self, i, ops): self.rep_move(1)
    def i_rep_movsd(self, i, ops): self.rep_move(4)
    def i_rep_movsq(self, i, ops): self.rep_move(8)

    def rep_move(self, sz):
        a, b = self.label(), self.label()
        ld = {1: 'ldrb w%d, [x6], #1', 4: 'ldr w%d, [x6], #4', 8: 'ldr x%d, [x6], #8'}[sz] % SCR_A
        st = {1: 'strb w%d, [x7], #1', 4: 'str w%d, [x7], #4', 8: 'str x%d, [x7], #8'}[sz] % SCR_A
        self.e('cbz x1, %s' % b)
        self.out.append(a + ':')
        self.e(ld)
        self.e(st)
        self.e('sub x1, x1, #1')
        self.e('cbnz x1, %s' % a)
        self.out.append(b + ':')

    def i_rep_stosq(self, i, ops): self.rep_store(8)
    def i_rep_stosd(self, i, ops): self.rep_store(4)

    def rep_store(self, sz):
        a, b = self.label(), self.label()
        st = {4: 'str w0, [x7], #4', 8: 'str x0, [x7], #8'}[sz]
        self.e('cbz x1, %s' % b)
        self.out.append(a + ':')
        self.e(st)
        self.e('sub x1, x1, #1')
        self.e('cbnz x1, %s' % a)
        self.out.append(b + ':')

    def i_repe_cmpsb(self, i, ops):
        a, b = self.label(), self.label()
        self.e('cbz x1, %s' % b)
        self.out.append(a + ':')
        self.e('ldrb w%d, [x6], #1' % SCR_A)
        self.e('ldrb w%d, [x7], #1' % SCR_B)
        self.e('sub x1, x1, #1')
        self.e('cmp w%d, w%d' % (SCR_A, SCR_B))
        self.e('b.ne %s' % b)
        self.e('cbnz x1, %s' % a)
        self.out.append(b + ':')

    # -- system calls
    SYS = {
        0: (63, ['rdi', 'rsi', 'rdx']),            # read
        1: (64, ['rdi', 'rsi', 'rdx']),            # write
        2: (56, [-100, 'rdi', 'rsi', 'rdx']),      # open -> openat(AT_FDCWD, ...)
        3: (57, ['rdi']),                          # close
        0x5b: (52, ['rdi', 'rsi']),                # fchmod
        231: (94, ['rdi']),                        # exit_group
    }

    def i_syscall(self, i, ops):
        k = self.p.index[i.address]
        nr = None
        for j in range(k - 1, max(k - 14, -1), -1):
            p = self.p.insns[j]
            if p.mnemonic == 'mov' and p.operands[0].type == X86_OP_REG and self.reg(p.operands[0])[0] == 0 \
                    and p.operands[1].type == X86_OP_IMM:
                nr = p.operands[1].imm
                break
            if p.mnemonic in ('call', 'ret', 'jmp') or p.mnemonic.startswith('j'):
                break
        if nr not in self.SYS:
            raise Unsupported('system call number %r at %#x' % (nr, i.address))
        a64, args = self.SYS[nr]
        src = {'rdi': 7, 'rsi': 6, 'rdx': 2}
        stage = [19, 20, 21, 22]
        for k2, a in enumerate(args):
            if isinstance(a, int):
                self.mov_imm(stage[k2], u64(a))
            else:
                self.e('mov x%d, x%d' % (stage[k2], src[a]))
        # rdx (x2), rbx (x3) and r8 (x8) survive an x86 syscall: keep them
        self.e('mov x24, x2')
        self.e('mov x25, x3')
        self.e('mov x26, x8')
        for k2 in range(len(args)):
            self.e('mov x%d, x%d' % (k2, stage[k2]))
        self.mov_imm(8, a64)
        self.e('svc #0')
        self.e('mov x2, x24')
        self.e('mov x3, x25')
        self.e('mov x8, x26')

    # -- SSE (scalar double) and the x87 slow path of float literals
    def xmm(self, op):
        name = self.p.md.reg_name(op.reg)
        assert name.startswith('xmm')
        return int(name[3:])

    def i_cvtsi2sd(self, i, ops):
        d, s = ops
        v = self.val(i, s, s.size * 8, SCR_A)
        self.e('scvtf d%d, %s' % (self.xmm(d), v))

    def sd_op(self, ins, i, ops):
        d, s = ops
        if s.type == X86_OP_MEM:
            self.load(i, s, 64, SCR_A)
            self.e('fmov d%d, x%d' % (SCR_A, SCR_A))
            r = 'd%d' % SCR_A
        else:
            r = 'd%d' % self.xmm(s)
        self.e('%s d%d, d%d, %s' % (ins, self.xmm(d), self.xmm(d), r))

    def i_mulsd(self, i, ops): self.sd_op('fmul', i, ops)
    def i_divsd(self, i, ops): self.sd_op('fdiv', i, ops)

    def i_movq(self, i, ops):
        d, s = ops
        if d.type == X86_OP_REG and self.p.md.reg_name(d.reg).startswith('xmm'):
            n, _, _ = self.reg(s)
            self.e('fmov d%d, x%d' % (self.xmm(d), n))
        else:
            n, _, _ = self.reg(d)
            self.e('fmov x%d, d%d' % (n, self.xmm(s)))

    # x87: only fild / fld tword / fmulp / fdivp / fstp qword occur. A two level stack of (mantissa, sign+exponent)
    # lives in x24/x25 (st0) and x26/x27 (st1); the helpers below emulate the 80 bit extended precision exactly.
    def x87(self, helper, i=None, op=None):
        keep = bool(self.lo & FALL)          # the helpers use the flags: keep them if somebody still reads them
        if keep:
            self.e('mrs x29, nzcv')
        if op is not None:
            self.ea(i, op, ADDR)
        self.e('bl %s' % helper)
        if keep:
            self.e('msr nzcv, x29')

    def i_fild(self, i, ops): self.x87('x87_fild', i, ops[0])
    def i_fld(self, i, ops): self.x87('x87_fld', i, ops[0])
    def i_fstp(self, i, ops): self.x87('x87_fstp', i, ops[0])
    def i_fmulp(self, i, ops): self.x87('x87_fmulp')
    def i_fdivp(self, i, ops): self.x87('x87_fdivp')

    def i_nop(self, i, ops):
        pass


# ----------------------------------------------------------------------------------------------------
#  software x87 (round to nearest even, 64 bit mantissa, positive finite numbers and zero)
#    st0 = x24 (mantissa, bit 63 set) / x25 (sign << 15 | biased exponent),  st1 = x26 / x27
#    memory operand address in x19. Scratch: x16 x17 x20-x23 x28.
# ----------------------------------------------------------------------------------------------------
X87_ASM = """
x87_fild:                      // push the signed 64 bit integer at [x19]
    mov x26, x24
    mov x27, x25
    ldr x16, [x19]
    mov x17, xzr
    cbz x16, 2f
    tbz x16, #63, 1f
    neg x16, x16
    mov x17, #0x8000
1:  clz x20, x16
    lsl x24, x16, x20
    mov x21, #16446
    sub x21, x21, x20
    orr x25, x21, x17
    ret
2:  mov x24, xzr
    mov x25, xzr
    ret

x87_fld:                       // push the 80 bit value at [x19]
    mov x26, x24
    mov x27, x25
    ldr x24, [x19]
    ldrh w25, [x19, #8]
    ret

x87_fmulp:                     // st0 = st1 * st0, pop
    eor x20, x27, x25
    and x20, x20, #0x8000
    cbz x24, 8f
    cbz x26, 8f
    and x21, x27, #0x7fff
    and x22, x25, #0x7fff
    add x21, x21, x22
    mov x22, #16383
    sub x21, x21, x22
    mul x16, x24, x26
    umulh x17, x24, x26
    tbnz x17, #63, 1f
    extr x17, x17, x16, #63
    lsl x16, x16, #1
    b 2f
1:  add x21, x21, #1
2:  mov x24, x17
    tbz x16, #63, 4f
    lsl x22, x16, #1
    cbnz x22, 3f
    tbz x17, #0, 4f
3:  adds x24, x24, #1
    b.cc 4f
    movz x24, #0x8000, lsl #48
    add x21, x21, #1
4:  orr x25, x21, x20
    ret
8:  mov x24, xzr
    mov x25, x20
    ret

x87_fdivp:                     // st0 = st1 / st0, pop
    eor x20, x27, x25
    and x20, x20, #0x8000
    cbz x26, 8f
    and x21, x27, #0x7fff
    and x22, x25, #0x7fff
    sub x21, x21, x22
    mov x22, #16383
    add x21, x21, x22
    mov x16, x26
    mov x17, xzr
    cmp x26, x24
    b.lo 1f
    sub x16, x16, x24
    mov x17, #1
    mov x23, #63
    b 2f
1:  sub x21, x21, #1
    mov x23, #64
2:  lsr x22, x16, #63
    lsl x16, x16, #1
    lsl x17, x17, #1
    cbnz x22, 4f
    cmp x16, x24
    b.lo 5f
4:  sub x16, x16, x24
    orr x17, x17, #1
5:  sub x23, x23, #1
    cbnz x23, 2b
    lsr x22, x16, #63
    lsl x16, x16, #1
    mov x23, xzr
    cbnz x22, 6f
    cmp x16, x24
    b.lo 7f
6:  sub x16, x16, x24
    mov x23, #1
7:  cbz x23, 9f
    cbnz x16, 3f
    tbz x17, #0, 9f
3:  adds x17, x17, #1
    b.cc 9f
    movz x17, #0x8000, lsl #48
    add x21, x21, #1
9:  mov x24, x17
    orr x25, x21, x20
    ret
8:  mov x24, xzr
    mov x25, x20
    ret

x87_fstp:                      // store st0 as a double at [x19], pop
    lsr x21, x25, #15
    and x21, x21, #1
    cbz x24, 20f
    and x20, x25, #0x7fff
    mov x22, #16383
    sub x20, x20, x22
    add x20, x20, #1023
    cmp x20, #1
    b.lt 10f
    lsr x16, x24, #11
    and x17, x24, #0x7ff
    cmp x17, #0x400
    b.lo 3f
    b.hi 2f
    tbz x16, #0, 3f
2:  add x16, x16, #1
3:  lsr x17, x16, #53
    cbz x17, 4f
    lsr x16, x16, #1
    add x20, x20, #1
4:  cmp x20, #2047
    b.ge 30f
    and x16, x16, #0xfffffffffffff
    orr x16, x16, x20, lsl #52
    orr x16, x16, x21, lsl #63
    b 99f
10: mov x17, #12
    sub x17, x17, x20
    cmp x17, #64
    b.gt 20f
    b.eq 11f
    lsr x16, x24, x17
    mov x22, #1
    lsl x22, x22, x17
    sub x22, x22, #1
    and x22, x24, x22
    sub x23, x17, #1
    mov x28, #1
    lsl x28, x28, x23
    cmp x22, x28
    b.lo 15f
    b.hi 14f
    tbz x16, #0, 15f
14: add x16, x16, #1
15: orr x16, x16, x21, lsl #63
    b 99f
11: mov x16, xzr
    movz x28, #0x8000, lsl #48
    cmp x24, x28
    b.ls 15b
    mov x16, #1
    b 15b
20: lsl x16, x21, #63
    b 99f
30: movz x16, #0x7ff0, lsl #48
    orr x16, x16, x21, lsl #63
99: str x16, [x19]
    mov x24, x26
    mov x25, x27
    ret
"""


# ----------------------------------------------------------------------------------------------------
#  driver: assemble, patch the data, write the ELF
# ----------------------------------------------------------------------------------------------------
def build(exe_path, obj_path, out_path, verbose=True, map_path=None):
    inp = Input(exe_path, obj_path)
    lay = Layout(inp)
    prog = Prog(inp)
    live_out, ret_demand = liveness(prog)
    if verbose:
        print('x2a: flags read by callers after a call returns: %s' % (''.join(c for c, b in zip('ZNCV', (FZ, FN, FC, FV)) if ret_demand & b) or 'none'))
    tr = Translator(prog, lay, live_out)

    asm = ['    .text', '    .globl _start', '_start:', '    mov x4, sp', '    b i%x' % inp.entry]
    problems = []
    for k, i in enumerate(prog.insns):
        tr.out = []
        try:
            tr.tr(i, live_out[k])
        except Unsupported as ex:
            problems.append('%#x  %s %s : %s' % (i.address, i.mnemonic, i.op_str, ex))
            continue
        asm.append('i%x:' % i.address)
        asm.extend(l.replace('.L%x' % 0, '') for l in tr.out)
    if problems:
        sys.stderr.write('x2a: %d instruction(s) cannot be translated:\n  ' % len(problems) + '\n  '.join(problems[:60]) + '\n')
        raise SystemExit(1)
    text = '\n'.join(asm) + '\n' + X87_ASM
    # branch targets are written as .L<hex>: make them the instruction labels
    text = re_labels(text)

    with tempfile.TemporaryDirectory() as td:
        sfile = os.path.join(td, 'ac.s')
        ofile = os.path.join(td, 'ac.o')
        bfile = os.path.join(td, 'ac.bin')
        open(sfile, 'w').write(text)
        subprocess.check_call(['llvm-mc', '-triple=aarch64-linux-gnu', '-mattr=+v8a', '-filetype=obj', '-o', ofile, sfile])
        rel = subprocess.run(['llvm-readobj', '-r', ofile], capture_output=True, text=True).stdout
        if 'R_AARCH64' in rel:
            raise SystemExit('x2a: the assembler left relocations in the code:\n' + rel[:2000])
        subprocess.check_call(['llvm-objcopy', '-O', 'binary', '--only-section=.text', ofile, bfile])
        code = open(bfile, 'rb').read()
        nm = subprocess.run(['llvm-nm', '--defined-only', ofile], capture_output=True, text=True).stdout
    labels = {}
    for line in nm.splitlines():
        p = line.split()
        if len(p) == 3 and p[2].startswith('i') and p[1] in 'tT':
            labels[int(p[2][1:], 16)] = int(p[0], 16)
    if len(code) > 0x100000:
        raise SystemExit('x2a: code is %d bytes: conditional branches would be out of range' % len(code))
    if CODE_BASE + len(code) > CODE_LIMIT:
        raise SystemExit('x2a: code does not fit before the data')

    # patch the code pointers (and every other pointer) that sit in the data
    for secname, data, base_old in (('.rodata', inp.ro_data, inp.ro_base), ('.iatfix', inp.ro_data, inp.ro_base),
                                    ('.data', inp.rw_data, inp.rw_base)):
        for off, (typ, tname, addend) in inp.relocs[secname].items():
            if typ != 1:
                raise SystemExit('x2a: unexpected relocation type %d in %s' % (typ, secname))
            old_field = inp.objbase[secname] + off
            if tname == '.text':
                tgt = inp.text_base + addend
                if tgt not in labels:
                    raise SystemExit('x2a: data points into the middle of an instruction: %#x' % tgt)
                newv = CODE_BASE + labels[tgt]
            else:
                newv = lay.data_addr(inp.objbase[tname] + addend)
            pos = old_field - base_old
            data[pos:pos + 8] = struct.pack('<Q', newv)
    if map_path:
        with open(map_path, 'w') as mf:
            for a, o in sorted(labels.items()):
                mf.write('%x %x\n' % (CODE_BASE + o, a))
    entry = CODE_BASE
    write_elf(out_path, code, inp, lay, entry)
    if verbose:
        print('x2a: %d x86-64 instructions -> %d bytes of AArch64 code; %s' % (len(prog.insns), len(code), out_path))


def re_labels(text):
    import re
    return re.sub(r'\.L([0-9a-f]+)\b', lambda m: 'i' + m.group(1) if len(m.group(1)) >= 6 else m.group(0), text)


def write_elf(path, code, inp, lay, entry):
    def align(v, a=PAGE):
        return (v + a - 1) // a * a
    ro = bytes(inp.ro_data)
    rw = bytes(inp.rw_data)
    off_code = CODE_BASE - IMAGE_BASE                      # file offset == address - IMAGE_BASE for the first segment
    off_ro = align(off_code + len(code))
    off_rw = align(off_ro + len(ro))
    phs = []
    # (type, flags, offset, vaddr, filesz, memsz, align)
    phs.append((1, 5, 0, IMAGE_BASE, off_code + len(code), off_code + len(code), PAGE))
    phs.append((1, 4, off_ro, lay.ro_base, len(ro), len(ro), PAGE))
    phs.append((1, 6, off_rw, lay.rw_base, len(rw), inp.rw_memsz, PAGE))
    phs.append((0x6474e551, 6, 0, 0, 0, 0, 16))         # PT_GNU_STACK: no executable stack
    ehdr = b'\x7fELF' + bytes([2, 1, 1, 0]) + bytes(8)
    ehdr += struct.pack('<HHIQQQIHHHHHH', 2, 183, 1, entry, 64, 0, 0, 64, 56, len(phs), 0, 0, 0)
    ph = b''.join(struct.pack('<IIQQQQQQ', t, f, o, v, v, fs, ms, a) for (t, f, o, v, fs, ms, a) in phs)
    head = (ehdr + ph).ljust(off_code, b'\0')
    img = head + code
    img = img.ljust(off_ro, b'\0') + ro
    img = img.ljust(off_rw, b'\0') + rw
    with open(path, 'wb') as f:
        f.write(img)
    os.chmod(path, 0o755)


def main():
    a = sys.argv[1:]
    mp = None
    if '--map' in a:
        k = a.index('--map')
        mp = a[k + 1]
        del a[k:k + 2]
    if len(a) != 3:
        sys.exit('usage: x2a.py [--map FILE] build/ac build/ac.o OUTPUT   (FILE: new address -> x86 address of every instruction)')
    build(a[0], a[1], a[2], map_path=mp)


if __name__ == '__main__':
    main()
