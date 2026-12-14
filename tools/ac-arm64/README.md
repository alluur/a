# ac-arm64: the A compiler as a native ARM64 program

`ac` is written in x86-64 assembly (NASM). `x2a.py` translates its machine code, ahead of time, into an
AArch64 Linux executable. The result is an ordinary static ARM64 ELF: it needs no emulator, no libc and no
other file, and runs on Linux ARM64 and on Android/Termux.

```sh
make                      # build/ac and build/ac.o   (x86-64)
make build/ac-arm64       # python3 tools/ac-arm64/x2a.py build/ac build/ac.o build/ac-arm64
make test-arm64           # equality tests, see below
make deb-termux           # Termux package, no dependencies
```

Build requirements (only to make the translation, not to run it): `python3` with `capstone` and
`pyelftools` (`pip install capstone pyelftools`), and LLVM's `llvm-mc`, `llvm-objcopy`, `llvm-nm`,
`llvm-readobj` (package `llvm` or `clang`).

## Why this works

* ac is small and libc free: 21,208 x86-64 instructions (about 60 different mnemonics) and exactly six
  system calls (`read write open close fchmod exit_group`).
* The linker output and the object file together say precisely which words are addresses (the object file's
  relocations), so no guessing is needed to move code and data.

## The translation

| x86-64 | AArch64 |
|---|---|
| `rax rcx rdx rbx rsp rbp rsi rdi r8..r15` | `x0 x1 x2 x3 x4 x5 x6 x7 x8..x15` (rsp is `x4`; the real `sp` is never used) |
| scratch | `x16 x17` values, `x19` addresses, `x20..x23` temporaries, `x24..x27` software x87 stack |
| `call f` / `ret` | push the translated return address on the x86 stack / pop it and branch: frames look exactly like on x86 |
| flags | `NZCV`. After a flag-setting instruction whose flags can still be read, NZCV equals the flags of an x86 `cmp` with that result ("sub style": the AArch64 carry is the inverse of the x86 CF), so every condition is one AArch64 condition code. A whole-program liveness analysis decides which flags are read; instructions nobody reads use cheaper forms. |
| absolute addresses | rewritten from the relocation table; data keeps its layout (shifted), code is placed in a new segment |
| code pointers in data (jump tables) | patched to the translated addresses |
| `syscall` | the six calls are renumbered (`open` becomes `openat(AT_FDCWD, ...)`) |
| `rep movs/stos`, `repe cmpsb` | explicit loops |
| SSE `cvtsi2sd mulsd divsd movq` | `scvtf fmul fdiv fmov` |
| x87 (`fild fld fmulp fdivp fstp`, 80 bit) | bit exact software emulation (round to nearest even), used by the slow path of float literals |

The ELF is written by the tool itself with 16 KiB aligned segments, so it also loads on kernels with 16 KiB pages.

## Tests

`make test-arm64` runs three checks (on an x86-64 machine with `qemu-aarch64`; on a real ARM64 machine pass
`--qemu ''`):

* `test_x87.py` compares the software x87 routines with the real x87 FPU for tens of thousands of random
  operands (multiply, divide, int load, rounding to double including denormals and overflow).
* `fuzzfloat.py` compiles thousands of random decimal literals with both compilers and compares the files.
* `difftest.py` compiles every program of `examples/`, `tests/` and `docs/book/samples/` for several targets
  with both compilers and compares the produced file, the messages and the exit code byte for byte
  (including the programs that are supposed to fail to compile).

`x2a.py --map FILE` writes a table `translated address -> x86 address` that turns a crash address in the
translated program back into the original instruction.
