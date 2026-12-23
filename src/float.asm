; =============================================================================
;  float.asm - the type double (and float, which is the same type)
;
;  A double is an IEEE 754 binary64 held in a normal 64-bit slot (like the "double as int" bit patterns of the cmath module,
;  so both can be mixed with __bits / __dbl). On x86-64 targets the arithmetic is inline SSE2 code and on AArch64 targets inline
;  scalar floating-point code (see "hardware floating point" below); everywhere else, and with --soft-float, it is done by calls
;  into the soft-float functions of cmath
;  (dadd dsub dmul ddiv dcmp itod dtoi dneg), which lib/dfloat.a loads when a program mentions double or a floating literal.
;  Values are converted between int and double wherever a type is known (assignment, initialisation, arguments, return, casts).
; =============================================================================
section .text

section .rodata
fn_dadd:  db "dadd", 0
fn_dsub:  db "dsub", 0
fn_dmul:  db "dmul", 0
fn_ddiv:  db "ddiv", 0
fn_dcmp:  db "dcmp", 0
fn_itod:  db "itod", 0
fn_utod:  db "__u2f", 0                ; uint64 to double (lib/std.a): a value of 2^63 or more is not negative
fn_dtoi:  db "dtoi", 0
fn_dneg:  db "dneg", 0
fn_sqrt:  db "sqrt", 0
CSTR msg_dblop, "operator not available for double (use + - * / and comparisons)"
CSTR msg_dblmix, "a double can only be combined with an int or a double"
section .text

; call_rt1: rdi = name of a runtime function with one argument. A = argument -> A = result
call_rt1:
    call hw_unary                      ; x86-64, AArch64: neg / int->double / double->int inline (returns with CF set when it did)
    jc .hw
    push rdi
    CG push_a
    pop rdi
    call emit_call_named
    mov edi, 1
    CG drop
.hw:
    ret


; ---- x86-64: SSE2 instead of the soft-float calls -----------------------------------------------------------------------
;  + - * / compare, negation and int <-> double are single instructions. SSE2 arithmetic is IEEE 754 binary64 with round to
;  nearest even, so every result is bit for bit the one of the soft-float functions, except the bits of a NaN (the hardware's
;  default NaN has the sign bit set, the soft one is 0x7FF8000000000000). The conversion double -> int saturates like dtoi:
;  the instruction's "integer indefinite" answer is sent to the soft dtoi, which knows the right value for NaN and overflow.
;
; ---- AArch64: scalar floating point instead of the soft-float calls ------------------------------------------------------
;  The same operations on d0 / d1 (the values travel in x0 and on the 16-byte stack slots, as everywhere in this backend).
;  FADD ... FDIV and FSQRT are IEEE 754 binary64, round to nearest even. FCVTZS saturates and turns NaN into 0, which is exactly
;  what the soft dtoi does, so no fallback is needed. The default NaN is 0x7FF8000000000000, like the soft one.
;  Other targets, and `--soft-float`, use the calls to cmath.
; hw_active: CF = 1 when the current target gets inline hardware code
hw_active:
    cmp dword [opt_soft_float], 0
    jne .no
    cmp dword [arch], ARCH_X64
    je .yes
    cmp dword [arch], ARCH_A64
    jne .no
.yes:
    stc
    ret
.no:
    clc
    ret

; hw_unary: rdi = soft function name. Handles dneg, itod, dtoi inline: A -> A. CF = 1 when done (nothing else changed), CF = 0 when
; the call has to be emitted (rdi is kept)
hw_unary:
    call hw_active
    jnc .no
    cmp rdi, fn_dneg
    je .neg
    cmp rdi, fn_itod
    je .itod
    cmp rdi, fn_dtoi
    je .dtoi
.no:
    clc
    ret
.neg:
    cmp dword [arch], ARCH_A64
    je .a64_neg
    EM 0x48, 0x0F, 0xBA, 0xF8, 0x3F     ; btc rax, 63
    stc
    ret
.a64_neg:
    A64 0xD2410000                      ; eor x0, x0, #0x8000000000000000
    stc
    ret
.a64_itod:
    A64 0x9E620000                      ; scvtf d0, x0
    A64 0x9E660000                      ; fmov x0, d0
    stc
    ret
.a64_dtoi:
    A64 0x9E670000                      ; fmov d0, x0
    A64 0x9E780000                      ; fcvtzs x0, d0
    stc
    ret
.itod:
    cmp dword [arch], ARCH_A64
    je .a64_itod
    EM 0xF2, 0x48, 0x0F, 0x2A, 0xC0     ; cvtsi2sd xmm0, rax
    EM 0x66, 0x48, 0x0F, 0x7E, 0xC0     ; movq rax, xmm0
    stc
    ret
.dtoi:
    cmp dword [arch], ARCH_A64
    je .a64_dtoi
    push rax
    push rdx
    push rdi
    EM 0x66, 0x48, 0x0F, 0x6E, 0xC0     ; movq xmm0, rax
    EM 0xF2, 0x48, 0x0F, 0x2C, 0xC0     ; cvttsd2si rax, xmm0
    EM 0x48, 0x89, 0xC1                 ; mov rcx, rax
    EM 0x48, 0xF7, 0xD9                 ; neg rcx          (overflow flag only for 0x8000000000000000)
    mov rdx, [code_pos]
    push rdx
    EM 0x71, 0x00                       ; jno .done
    EM 0x66, 0x48, 0x0F, 0x7E, 0xC0     ; movq rax, xmm0   (the argument again)
    CG push_a
    mov rdi, fn_dtoi
    call emit_call_named
    mov edi, 1
    CG drop
    pop rdx
    mov rax, [code_pos]
    sub rax, rdx
    sub rax, 2
    mov [code_buf + rdx + 1], al
    pop rdi
    pop rdx
    pop rax
    stc
    ret

; hw_sqrt: A = the bits of a double -> A = the bits of its square root (correctly rounded either way)
hw_sqrt:
    call hw_active
    jnc .soft
    cmp dword [arch], ARCH_A64
    je .a64
    EM 0x66, 0x48, 0x0F, 0x6E, 0xC0     ; movq xmm0, rax
    EM 0xF2, 0x0F, 0x51, 0xC0           ; sqrtsd xmm0, xmm0
    EM 0x66, 0x48, 0x0F, 0x7E, 0xC0     ; movq rax, xmm0
    ret
.a64:
    A64 0x9E670000                      ; fmov d0, x0
    A64 0x1E61C000                      ; fsqrt d0, d0
    A64 0x9E660000                      ; fmov x0, d0
    ret
.soft:
    mov rdi, fn_sqrt
    jmp call_rt1

; hw_binop: ebx = operator, the stack holds left, right (right on top): A = result (a double, or a bool for a comparison).
; The caller drops the two slots.
hw_binop:
    cmp dword [arch], ARCH_A64
    je hw_binop_a64
    EM 0xF3, 0x0F, 0x7E, 0x44, 0x24, 0x08   ; movq xmm0, [rsp + 8]   (left)
    EM 0xF3, 0x0F, 0x7E, 0x0C, 0x24         ; movq xmm1, [rsp]       (right)
    cmp ebx, '+'
    jne .n1
    EM 0xF2, 0x0F, 0x58, 0xC1               ; addsd xmm0, xmm1
    jmp .res
.n1:
    cmp ebx, '-'
    jne .n2
    EM 0xF2, 0x0F, 0x5C, 0xC1               ; subsd
    jmp .res
.n2:
    cmp ebx, '*'
    jne .n3
    EM 0xF2, 0x0F, 0x59, 0xC1               ; mulsd
    jmp .res
.n3:
    cmp ebx, '/'
    jne .cmp
    EM 0xF2, 0x0F, 0x5E, 0xC1               ; divsd
.res:
    EM 0x66, 0x48, 0x0F, 0x7E, 0xC0         ; movq rax, xmm0
    ret
.cmp:
    ; < and <= compare (right, left) so that "above" is false for an unordered pair (a NaN sets CF = ZF = PF = 1)
    cmp ebx, '<'
    je .rl
    cmp ebx, T_LE
    je .rl
    EM 0x66, 0x0F, 0x2E, 0xC1               ; ucomisd xmm0, xmm1   (left, right)
    jmp .flags
.rl:
    EM 0x66, 0x0F, 0x2E, 0xC8               ; ucomisd xmm1, xmm0   (right, left)
.flags:
    cmp ebx, T_EQ
    je .eq
    cmp ebx, T_NE
    je .ne
    cmp ebx, '<'
    je .above
    cmp ebx, '>'
    je .above
    EM 0x0F, 0x93, 0xC0                     ; setae al   (<= and >=)
    jmp .zx
.above:
    EM 0x0F, 0x97, 0xC0                     ; seta al    (< and >)
    jmp .zx
.eq:
    EM 0x0F, 0x94, 0xC0                     ; sete al
    EM 0x0F, 0x9B, 0xC1                     ; setnp cl
    EM 0x20, 0xC8                           ; and al, cl
    jmp .zx
.ne:
    EM 0x0F, 0x95, 0xC0                     ; setne al
    EM 0x0F, 0x9A, 0xC1                     ; setp cl
    EM 0x08, 0xC8                           ; or al, cl
.zx:
    EM 0x0F, 0xB6, 0xC0                     ; movzx eax, al
    ret

; hw_binop_a64: as hw_binop. After FCMP d0 (left), d1 (right) an unordered pair sets C and V only, so the conditions
; EQ, MI (<), LS (<=), GT and GE are false for a NaN and NE is true.
hw_binop_a64:
    A64 0xFD400BE0                          ; ldr d0, [sp, #16]   (left)
    A64 0xFD4003E1                          ; ldr d1, [sp]        (right)
    cmp ebx, '+'
    jne .n1
    A64 0x1E612800                          ; fadd d0, d0, d1
    jmp .res
.n1:
    cmp ebx, '-'
    jne .n2
    A64 0x1E613800                          ; fsub
    jmp .res
.n2:
    cmp ebx, '*'
    jne .n3
    A64 0x1E610800                          ; fmul
    jmp .res
.n3:
    cmp ebx, '/'
    jne .cmp
    A64 0x1E611800                          ; fdiv
.res:
    A64 0x9E660000                          ; fmov x0, d0
    ret
.cmp:
    A64 0x1E612000                          ; fcmp d0, d1
    cmp ebx, T_EQ
    jne .c1
    A64 0x9A9F17E0                          ; cset x0, eq
    ret
.c1:
    cmp ebx, T_NE
    jne .c2
    A64 0x9A9F07E0                          ; cset x0, ne
    ret
.c2:
    cmp ebx, '<'
    jne .c3
    A64 0x9A9F57E0                          ; cset x0, mi
    ret
.c3:
    cmp ebx, '>'
    jne .c4
    A64 0x9A9FD7E0                          ; cset x0, gt
    ret
.c4:
    cmp ebx, T_LE
    jne .c5
    A64 0x9A9F87E0                          ; cset x0, ls
    ret
.c5:
    A64 0x9A9FB7E0                          ; cset x0, ge
    ret

; is_intlike: rdi = type -> eax = 1 for plain int, char, bool (also enums)
is_intlike:
    xor eax, eax
    cmp rdi, TY_INT
    je .y
    cmp rdi, TY_CHAR
    je .y
    cmp rdi, TY_U64
    je .y
    cmp rdi, TY_I8
    jb .nb
    cmp rdi, TY_U32
    jbe .y
.nb:
    cmp rdi, TY_BOOL
    jne .n
.y: mov eax, 1
.n: ret

; coerce_to: rdi = wanted type. The value in A has the type e_type; int <-> double conversions are emitted
; (a double converted to int is truncated, to bool it is "not zero"). Other combinations are left alone.
coerce_to:
    push rbx
    mov rbx, rdi
    mov rax, [e_type]
    cmp rax, rbx
    je .out
    cmp rbx, TY_DOUBLE
    je .to_double
    cmp rax, TY_DOUBLE
    jne .out
    cmp rbx, TY_BOOL
    je .to_bool
    cmp rbx, TY_INT
    je .to_int
    cmp rbx, TY_CHAR
    je .to_int
    cmp rbx, TY_U64
    je .to_int
    cmp rbx, TY_I8
    jb .out
    cmp rbx, TY_U32
    ja .out
.to_int:
    mov rdi, fn_dtoi
    call call_rt1
    mov [e_type], rbx
    jmp .out
.to_bool:
    call double_to_bool
    jmp .out
.to_double:
    mov rdi, rax
    call is_intlike
    test eax, eax
    jz .out
    mov rdi, fn_itod
    cmp qword [e_type], TY_U64
    jne .cv1
    mov rdi, fn_utod
.cv1:
    call call_rt1
    mov qword [e_type], TY_DOUBLE
.out:
    pop rbx
    ret

; double_to_bool: A = a double -> A = (A != 0.0), e_type = bool
double_to_bool:
    call hw_active
    jnc .soft
    cmp dword [arch], ARCH_A64
    je .a64
    EM 0x66, 0x48, 0x0F, 0x6E, 0xC0     ; movq xmm0, rax
    EM 0x66, 0x0F, 0x57, 0xC9           ; xorpd xmm1, xmm1
    EM 0x66, 0x0F, 0x2E, 0xC1           ; ucomisd xmm0, xmm1
    EM 0x0F, 0x95, 0xC0                 ; setne al
    EM 0x0F, 0x9A, 0xC1                 ; setp cl      (NaN is true, like dcmp's "unordered")
    EM 0x08, 0xC8                       ; or al, cl
    EM 0x0F, 0xB6, 0xC0                 ; movzx eax, al
    mov qword [e_type], TY_BOOL
    ret
.a64:
    A64 0x9E670000                      ; fmov d0, x0
    A64 0x1E602008                      ; fcmp d0, #0.0
    A64 0x9A9F07E0                      ; cset x0, ne   (NaN is true, like dcmp's "unordered")
    mov qword [e_type], TY_BOOL
    ret
.soft:
    CG push_a
    xor edi, edi
    CG imm_a
    CG push_a
    mov rdi, fn_dcmp
    call emit_call_named
    mov edi, 2
    CG drop
    CG tobool
    mov qword [e_type], TY_BOOL
    ret

; truth_value: turns a double condition into a bool; other types stay as they are
truth_value:
    cmp qword [e_type], TY_DOUBLE
    jne .r
    jmp double_to_bool
.r: ret

; float_binop: edi = operator token, rsi = left type, rdx = right type. The left value is on the stack (pushed), the right value is in A,
; and one of the operands is a double. Emits the call and sets e_type / e_lval.
float_binop:
    push rbx
    push r12
    push r13
    mov ebx, edi
    mov r12, rsi
    mov r13, rdx
    mov qword [e_lval], 0
    ; the operator
    mov rcx, fn_dadd
    cmp ebx, '+'
    je .opok
    mov rcx, fn_dsub
    cmp ebx, '-'
    je .opok
    mov rcx, fn_dmul
    cmp ebx, '*'
    je .opok
    mov rcx, fn_ddiv
    cmp ebx, '/'
    je .opok
    mov rcx, fn_dcmp
    cmp ebx, T_EQ
    je .opok
    cmp ebx, T_NE
    je .opok
    cmp ebx, '<'
    je .opok
    cmp ebx, '>'
    je .opok
    cmp ebx, T_LE
    je .opok
    cmp ebx, T_GE
    je .opok
    mov edi, msg_dblop
    jmp fatal_error
.opok:
    push rcx
    ; the operands must be double or an int-like type
    cmp r12, TY_DOUBLE
    je .l_ok
    mov rdi, r12
    call is_intlike
    test eax, eax
    jnz .l_ok
    mov edi, msg_dblmix
    jmp fatal_error
.l_ok:
    cmp r13, TY_DOUBLE
    je .r_dbl
    mov rdi, r13
    call is_intlike
    test eax, eax
    jnz .r_int
    mov edi, msg_dblmix
    jmp fatal_error
.r_int:
    ; right is an int, left a double: convert the right one
    mov rdi, fn_itod
    cmp r13, TY_U64
    jne .ri1
    mov rdi, fn_utod
.ri1:
    call call_rt1
    CG push_a
    jmp .call
.r_dbl:
    CG push_a                           ; stack: left, right
    cmp r12, TY_DOUBLE
    je .call
    ; left is an int: convert it in place (copy, convert, drop the old slot, push in order again)
    mov edi, 1
    CG load_stack_a
    mov rdi, fn_itod
    cmp r12, TY_U64
    jne .li1
    mov rdi, fn_utod
.li1:
    call call_rt1
    CG pop_b
    mov edi, 1
    CG drop
    CG push_a
    CG push_b
.call:
    pop rdi
    call hw_active
    jc .hw
    call emit_call_named
    jmp .called
.hw:
    call hw_binop
    mov edi, 2
    CG drop
    mov qword [e_type], TY_DOUBLE
    cmp ebx, '+'
    je .done
    cmp ebx, '-'
    je .done
    cmp ebx, '*'
    je .done
    cmp ebx, '/'
    je .done
    mov qword [e_type], TY_BOOL
    jmp .done
.called:
    mov edi, 2
    CG drop
    mov qword [e_type], TY_DOUBLE
    cmp ebx, '+'
    je .done
    cmp ebx, '-'
    je .done
    cmp ebx, '*'
    je .done
    cmp ebx, '/'
    je .done
    mov qword [e_type], TY_BOOL
    ; dcmp: -1 less, 0 equal, 1 greater, 2 unordered
    cmp ebx, T_EQ
    jne .c1
    CG lnot
    jmp .done
.c1:
    cmp ebx, T_NE
    jne .c2
    CG tobool
    jmp .done
.c2:
    cmp ebx, '<'
    jne .c3
    mov rdi, -1
    CG imm_b
    CG cmp_eq
    jmp .done
.c3:
    cmp ebx, '>'
    jne .c4
    mov edi, 1
    CG imm_b
    CG cmp_eq
    jmp .done
.c4:
    cmp ebx, T_LE
    jne .c5
    mov edi, 1
    CG add_imm_a                        ; -1 / 0 / 1 / 2  ->  0 / 1 / 2 / 3: less or equal = 0 or 1
    mov edi, 1
    CG imm_b
    CG cmp_le
    jmp .done
.c5:                                    ; >=: greater or equal = 1 or 0
    mov rdi, -2
    CG imm_b
    CG and
    CG lnot
.done:
    pop r13
    pop r12
    pop rbx
    ret
