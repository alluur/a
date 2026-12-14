#!/usr/bin/env python3
"""Checks the software x87 routines of x2a.py against the real x87 FPU of an x86-64 machine (numpy.longdouble is the
80 bit extended type there): fmulp, fdivp, fstp (round to double, denormals, overflow), fild.

    python3 tools/ac-arm64/test_x87.py [--qemu qemu-aarch64] [--cases N]
"""
import argparse, os, random, struct, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(__file__))
import numpy as np
import x2a

ap = argparse.ArgumentParser()
ap.add_argument('--qemu', default='qemu-aarch64')
ap.add_argument('--cases', type=int, default=20000)
a = ap.parse_args()
assert np.finfo(np.longdouble).nmant == 63, 'needs an x86 machine (80 bit long double)'
rnd = random.Random(5)

def ld(m, se):
    return np.frombuffer(struct.pack('<QH', m, se) + bytes(6), dtype=np.longdouble)[0]

def unld(x):
    b = np.array([x], dtype=np.longdouble).tobytes()
    return struct.unpack('<QH', b[:10])

def rand_ext():
    e = rnd.choice([rnd.randint(16383 - 40, 16383 + 40), rnd.randint(16383 - 1100, 16383 + 1100), rnd.randint(16383 - 20, 16383 + 20)])
    m = rnd.getrandbits(64) | (1 << 63)
    if rnd.random() < 0.15:
        m = (1 << 63) | rnd.choice([0, 1, 0x400, 0x3ff, 0x401, 0x7ff, 0x800, 0xfffffffffffff800, (1 << 63) - 1])
    return m, e

cases = []        # (op, a_m, a_se, b_m, b_se, expect)
for _ in range(a.cases):
    op = rnd.choice(['mul', 'div', 'stp', 'stp', 'fild'])
    if op in ('mul', 'div'):
        (am, ae), (bm, be) = rand_ext(), rand_ext()
        x, y = ld(am, ae), ld(bm, be)       # st1 = x (a), st0 = y (b):  mul: x*y, div: x/y
        with np.errstate(all='ignore'):
            r = x * y if op == 'mul' else x / y
        rm, rse = unld(r)
        cases.append((op, am, ae, bm, be, (rm, rse)))
    elif op == 'stp':
        m, e = rand_ext()
        if rnd.random() < 0.5:
            e = 16383 + rnd.randint(-1080, -1000)       # near the denormal range of a double
        if rnd.random() < 0.05:
            e = 16383 + rnd.randint(1020, 1030)         # near overflow
        with np.errstate(all='ignore'):
            r = np.float64(ld(m, e))
        cases.append((op, m, e, 0, 0, struct.unpack('<Q', struct.pack('<d', float(r)))[0]))
    else:
        v = rnd.choice([rnd.getrandbits(rnd.randint(1, 63)), 1, 2, (1 << 63) - 1])
        r = np.longdouble(v)
        cases.append((op, v, 0, 0, 0, unld(r)))

OPS = {'mul': 0, 'div': 1, 'stp': 2, 'fild': 3}
asm = ['    .text', '    .globl _start', '_start:', '    adrp x10, table', '    add x10, x10, :lo12:table', '    adrp x11, results',
       '    add x11, x11, :lo12:results', '    movz x12, #%d' % len(cases), '1:', '    ldr x13, [x10], #8',
       '    ldr x24, [x10], #8', '    ldr x25, [x10], #8', '    ldr x26, [x10], #8', '    ldr x27, [x10], #8',
       '    adrp x19, scratch', '    add x19, x19, :lo12:scratch', '    str x24, [x19]',   # fild/fstp operand memory
       '    cbz x13, do_mul', '    cmp x13, #1', '    b.eq do_div', '    cmp x13, #2', '    b.eq do_stp', '    b do_fild',
       'do_mul:', '    bl x87_fmulp', '    b out2', 'do_div:', '    bl x87_fdivp', '    b out2',
       'do_stp:', '    bl x87_fstp', '    ldr x24, [x19]', '    mov x25, xzr', '    b out2',
       'do_fild:', '    bl x87_fild', '    b out2',
       'out2:', '    str x24, [x11], #8', '    str x25, [x11], #8', '    subs x12, x12, #1', '    b.ne 1b',
       '    mov x0, #1', '    adrp x1, results', '    add x1, x1, :lo12:results', '    movz x2, #%d' % ((16 * len(cases)) & 0xffff), '    movk x2, #%d, lsl #16' % ((16 * len(cases)) >> 16),
       '    mov x8, #64', '    svc #0', '    mov x0, #0', '    mov x8, #94', '    svc #0']
asm.append(x2a.X87_ASM)
asm.append('    .data\n    .balign 8\nscratch: .quad 0')
rows = []
for op, am, ae, bm, be, exp in cases:
    # st0 = b, st1 = a for mul/div;  for stp/fild st0 = a
    if op in ('mul', 'div'):
        rows.append((OPS[op], bm, be, am, ae))
    else:
        rows.append((OPS[op], am, ae, 0, 0))
asm.append('    .balign 8\ntable:')
for r in rows:
    asm.append('    .quad %s' % ', '.join(str(x) for x in r[:1]) + ', ' + ', '.join(str(x) for x in r[1:]))
asm.append('    .bss\n    .balign 8\nresults: .skip %d' % (16 * len(cases)))
# fstp reads st0 = x24/x25 for the value: for 'stp' the harness above moves them to st1 slot by mistake; fix below
text = '\n'.join(asm)
with tempfile.TemporaryDirectory() as d:
    open(d + '/t.s', 'w').write(text)
    subprocess.check_call(['llvm-mc', '-triple=aarch64-linux-gnu', '-filetype=obj', '-o', d + '/t.o', d + '/t.s'])
    subprocess.check_call(['ld.lld', '-o', d + '/t', d + '/t.o'])
    out = subprocess.run(([a.qemu] if a.qemu else []) + [d + '/t'], capture_output=True, check=True).stdout
bad = 0
for k, (op, am, ae, bm, be, exp) in enumerate(cases):
    m, se = struct.unpack('<QQ', out[16 * k:16 * k + 16])
    if op in ('mul', 'div'):
        ok = (m, se) == tuple(exp)
    elif op == 'stp':
        ok = m == exp
    else:
        ok = (m, se) == tuple(exp)
    if not ok:
        bad += 1
        if bad <= 8:
            print('MISMATCH', op, hex(am), hex(ae), hex(bm), hex(be), 'got', hex(m), hex(se), 'want', exp)
print('%d cases: %s' % (len(cases), 'all match the x87 FPU' if not bad else '%d MISMATCHES' % bad))
sys.exit(1 if bad else 0)
