# The A language — reference

This document describes version 0.1.0. A is a small language in the C tradition: it compiles to
native code, has no garbage collector and no hidden runtime, and it keeps the syntax you already
know. Where A differs from C the text says so.

Contents
1. [Programs and comments](#1-programs-and-comments)
2. [Types](#2-types)
3. [Literals](#3-literals)
4. [Variables and constants](#4-variables-and-constants)
5. [Operators](#5-operators)
6. [Statements](#6-statements)
7. [Functions](#7-functions)
8. [Structs and classes](#8-structs-and-classes)
9. [Enums](#9-enums)
10. [Modules and imports](#10-modules-and-imports) (including `a_module` / `a_import`)
11. [Memory](#11-memory)
12. [Standard library](#12-standard-library)
13. [Built-in runtime functions](#13-built-in-runtime-functions)
14. [Compile errors](#14-compile-errors)
15. [Differences from C](#15-differences-from-c)

---

## 1. Programs and comments

A program is a set of source files (`.a`). Execution starts in `main`:

```c
int main() { return 0; }                       // exit code 0
int main(int argc, char** argv) { ... }        // with command line arguments
```

The value returned from `main` is the process exit code. `main` may be declared with no
parameters, only `argc`, or `argc` and `argv`.

Comments are `// to the end of the line` and `/* block comments */` (they do not nest).
Whitespace is insignificant; statements end with `;`.

Top level declarations may appear in **any order**: a function can be called before the line where
it is defined. (Types, constants and enums, however, must be declared before they are used.)

## 2. Types

| Type | Size | Notes |
|---|---|---|
| `int` (alias `long`) | 8 bytes | signed 64-bit integer |
| `char` (alias `byte`) | 1 byte | unsigned 8-bit, used for text and raw bytes |
| `bool` | 1 byte | `true` / `false`; any value stored in a `bool` becomes 0 or 1 |
| `void` | – | no value; also `void*` as a generic pointer |
| `T*` | 8 bytes | pointer to `T`, e.g. `int*`, `char**`, `Node*` |
| `T name[N]` | `N * sizeof(T)` | fixed array, `N` is a constant expression |
| `struct S` / `class C` | sum of the fields | see [section 8](#8-structs-and-classes) |
| `enum E` | 8 bytes | behaves like `int`; `enum E : uint8 { ... }` picks the storage type |
| `int8` `int16` `int32` `int64` | 1, 2, 4, 8 bytes | signed integers of exactly that width |
| `uint8` `uint16` `uint32` `uint64` | 1, 2, 4, 8 bytes | unsigned integers (`uint8` is `char`, `int64` is `int`) |
| `size_t` `uintptr_t` | 8 bytes | `uint64` |
| `ssize_t` `intptr_t` `ptrdiff_t` | 8 bytes | `int64` |

`sizeof(Type)` gives the size in bytes: `sizeof(int)` is 8, `sizeof(char)` is 1,
`sizeof(int*)` is 8, `sizeof(Point)` is the size of the struct.

Arrays decay to a pointer to their first element when used as a value (`int* p = arr;`).
Pointers may be compared with `==` / `!=`, added to or subtracted from integers (scaled by the
element size), and subtracted from each other.

Casts use C syntax: `(char)x` truncates to 8 bits, `(bool)x` turns any non-zero value into 1,
`(int)p` and `(char*)p` reinterpret without changing the value.

### Fixed width integers

`int8` ... `uint64` have exactly the size in their name, in variables, struct fields (naturally aligned: a `uint16` starts at an even
offset, a `uint32` at a multiple of 4), arrays, pointers (`uint16*` steps by 2), parameters and results.

```c
struct Header { uint8 kind; uint16 length; uint32 id; int8 delta; int16 offset; int32 code; uint64 stamp; }   // 24 bytes
uint8 b = 300;           // 44: every store keeps only the bits that fit
int8 a = 200;            // -56: reading sign extends (unsigned types zero extend)
uint32 w = 0; w = w - 1; // 4294967295: arithmetic on two int32 / uint32 values wraps at 32 bits
uint64 big = 0xFFFFFFFFFFFFFFFF;
big / 2;  big % 10;  big >> 60;  big > 1;     // division, remainder, shifts and comparisons are unsigned
(uint16) -1;             // 65535: a cast truncates and extends
```

* Values live in the 64-bit registers sign or zero extended; narrow values are cut when they are **stored** (assignment,
  initialiser, argument of a narrow parameter, `return`), when they are **cast**, and when **two 32-bit values of the same type
  are combined** (`uint32 + uint32` is a `uint32`). `int8`, `int16` and `uint16` are promoted to `int` in arithmetic, like in C:
  `uint16 a = 65535; a + 1` is 65536 and becomes 0 only when stored into a `uint16`.
* A `uint64` operand makes `/ % >> < > <= >=` unsigned and the result a `uint64`. Mixing it with a signed value converts to unsigned,
  as in C. Everything else is compared as the 64-bit signed numbers it is, so `uint32 4000000000 > int32 -1` is true.
* `printf("%d", x)` prints a `uint64` above 2^63 as a negative number; use `%u`.
* Integer literals may have C suffixes (`10u`, `10L`, `10UL`, `10ull`); they are accepted and ignored, every literal is a 64-bit int.
* `short`, `long`, `signed` and `unsigned` are still plain 64-bit `int` (existing programs depend on it); use the names above when the
  width matters. `climits` has `INT8_MIN` ... `UINT64_MAX`; `bits` and `bytebuf` work with the fixed widths (rotations, byte swaps, reading
  and writing 16/32/64-bit fields in either byte order).

## 3. Literals

| Kind | Examples |
|---|---|
| Integers | `42`, `1_000_000`, `0xFF`, `0b1010` (underscores are ignored) |
| Characters | `'a'`, `'\n'`, `'\0'`, `'\x41'` — type `char`, value usable as an integer |
| Strings | `"hello\n"` — type `char*`, NUL terminated, stored in writable data |
| Booleans | `true`, `false` |
| Null pointer | `null` |

Escape sequences: `\n` `\t` `\r` `\0` `\e` (escape, 27) `\\` `\"` `\'` and `\xHH`.

## 4. Variables and constants

```c
int a;                    // zero-initialised
int b = 5, c = b * 2;     // several declarators; initialisers may be any expression
char name[32];            // array, zeroed
Point p;                  // struct, zeroed
Point q = p;              // copies the whole struct
const MAX = 100;          // compile-time constant (type inferred: int)
const TITLE = "A";        // constants may also be strings
const int MASK = 0xF0;    // optionally with a type
const uint8 SMALL = 300;  // a typed constant is cut to its type: 44
```

* **`var`** declares a local variable whose type is the type of its initializer (see [`var`](#var-the-type-comes-from-the-initializer) below).
* **Every variable is zero-initialised** — locals, arrays, structs and heap memory.
* **Scope:** a variable lives until the end of the block it is declared in; an inner declaration
  may shadow an outer one. A `for` loop variable lives in the loop.
* **Globals** are declared outside functions. An initialiser must be a *constant expression*
  (numbers, constants, enum values, `sizeof`, string literals and operators on them);
  uninitialised globals live in a zero-filled `bss` area and cost no file size.
* **Constants** are evaluated by the compiler and cannot be assigned to or have their address
  taken. Constant expressions support all arithmetic, bitwise, comparison and logical operators, `sizeof`, enum members and `Enum.count`.
* **`static_assert(condition);`** and **`static_assert(condition, "message");`** check a constant expression while compiling: a
  false condition stops the compilation with `static assertion failed: message` at that line. They are allowed at top level, in class bodies and
  in function bodies and generate no code:

      static_assert(sizeof(Header) == 8, "the header is sent over the wire");
      static_assert(Color.count == 3);
      static_assert(__ARCH >= 0 && __ARCH <= 3);

  (`static_assert` is a word only where a statement or declaration starts; the message has to be a text in quotes.)

### `var`: the type comes from the initializer

```c
var n = 5;                    // int
var pi = 3.14;                // double
var name = "bob";             // char*
var p = &n;                   // int*
var f = twice;                // func
var pt = makePoint(1, 2);     // a copy of the struct that the function returns
var a = 1, s = "two";         // several declarators, each with its own type
for (var i = 0; i < 10; i++) { }
foreach (var x in values) { }                  // the same as foreach (x in values): the type of the elements
```

`var` always needs an initializer and is for **local variables** only (not parameters, fields or globals). The initializer is
evaluated *before* the name exists, so `var x = x + 1;` uses an outer `x`. An array becomes a pointer to its first element.
The compiler says what it cannot know instead of guessing:

| Source | Error |
|---|---|
| `var x;` | `var needs an initializer` |
| `var x = f();` with a `void` function | `cannot infer the type of the variable: the initializer has no value (it is void)` |
| `var p = null;` | `cannot infer the type of the variable from null: write the type` |
| `var a = {1, 2};` | `cannot infer the type of the variable from a {...} list` |

`var` is not a keyword: it is the declaration word only where a new name (or a `(`) follows and nothing called `var` is in scope,
so `var var = 7;` and old programs with a variable named `var` still work.

## 5. Operators

From highest to lowest precedence:

| Level | Operators | Notes |
|---|---|---|
| 1 | `a[i]`  `a.b`  `a->b`  `f(x)`  `x++`  `x--`  `x is C`  `x as C` | `.` and `->` are interchangeable on pointers; `is` / `as` check the class of an object, see [section 8](#is-and-as) |
| 2 | `-x`  `+x`  `!x`  `~x`  `*p`  `&x`  `++x`  `--x`  `(type)x` | right to left |
| 3 | `*`  `/`  `%` | signed; truncating division like C |
| 4 | `+`  `-` | pointer ± integer scales by the element size |
| 5 | `<<`  `>>` | `>>` is an arithmetic shift |
| 6 | `<`  `<=`  `>`  `>=`  `<=>` | result is 0 or 1; `a <=> b` is -1, 0 or 1 (unsigned for a `uint64`) |
| 7 | `==`  `!=` | |
| 8 | `&` | bitwise and |
| 9 | `^` | bitwise xor |
| 10 | `\|` | bitwise or |
| 11 | `&&` | short-circuit |
| 12 | `\|\|` | short-circuit |
| 12a | `^^`  `xor` | logical exclusive or: both sides run, the result is 0 or 1 (between `&&` and `\|\|`) |
| 13 | `c ? a : b`  `a ?? b` | right to left; `a ?? b` is `a` unless it is 0 / `null`, then `b` (which is only evaluated in that case) |
| 14 | `=  +=  -=  *=  /=  %=  &=  \|=  ^=  <<=  >>=` | right to left |
| 14a | `\|\|=  &&=  ??=` | right to left; the right side runs only when the target is changed, see [below](#logical-assignment) |

The words `and`, `or`, `not` and `xor` mean `&&`, `||`, `!` and `^^`, so `if (a > 1 and not done or retry)` works.

### Logical assignment

`a ||= b`, `a &&= b` and `a ??= b` change the target only when it says so, and evaluate `b` only then:

| | assigns `b` when the target is | otherwise |
|---|---|---|
| `a \|\|= b` and `a ??= b` | 0, `null` or `false` | `a` stays as it is, `b` is not evaluated |
| `a &&= b` | not 0 | `a` stays as it is (it is 0), `b` is not evaluated |

```c
name ??= "unknown";              // a default for a null pointer
count ||= load();                // load() runs only when count is 0
ready &&= check();               // check() runs only when ready is true
arr[next()] ||= 5;               // next() runs exactly once: the address of the target is computed once
```

The value of the expression is the target after the statement. The target must be an integer, `bool`, enum or pointer variable (a
local, global, field, array element or `*p`); doubles, structs and arrays are compile errors. `||=` and `??=` do the same for numbers
and pointers (they differ only in how they read); `x ||= y` is not `x = x || y`: it does not store the 0 / 1 that `||` produces but
leaves a true target alone and stores `y` itself otherwise. The other ten compound assignments (`+= -= *= /= %= &= |= ^= <<= >>=`) work
on every integer type (the result is cut to the width of the target, `uint64` divides, takes the remainder and shifts unsigned), on
doubles (`+= -= *= /=`), on pointers (`+=` and `-=` step by the size of the element), on `bool` and enum variables and, through the
operator methods, on classes (`a += b` is `a = a.operator+(b)`); the target address is computed once (`a[i++] += 2`).

`!`, `&&`, `||` and the comparison operators always produce 0 or 1. Any integer or pointer can be
used as a condition: zero / `null` is false, everything else is true.

Integer division by zero crashes on x86-64 (the CPU raises a fault) and yields 0 on ARM64. Do not
rely on either.

## 6. Statements

```c
if (x > 0) { ... } else if (x == 0) { ... } else { ... }
while (cond) { ... }
do { ... } while (cond);
for (int i = 0; i < n; i++) { ... }       // each of the three parts may be empty
for (;;) { if (done) break; }             // infinite loop
foreach (int x in values) { ... }         // over arrays, text, ranges, classes: see below
break;                                    // leave the innermost loop or switch
continue;                                 // next iteration of the innermost loop
outer: for (...) { for (...) { if (done) break outer; if (skip) continue outer; } }     // labeled loops
return expr;   return;
```

The body of `if`, `else`, `while`, `for`, `foreach` may be a single statement or a `{ block }`.

A label in front of a loop (`while`, `do`, `for`, `foreach`) or a `switch` names it: `break name;` leaves that statement and
`continue name;` goes to the next round of that loop (a switch cannot be continued). The name is looked up from the innermost
statement outwards; no enclosing statement with that label is an error. A label is also a `goto` target, so the name can be used once per
function.

### foreach

```c
foreach (int x in values) { ... }              // each element
foreach (int i, int x in values) { ... }       // the index too
foreach (x in values) { ... }                  // the type of the variable is the type of the elements
foreach (int x in rev values) { ... }          // last element first
```

What can be iterated, and what the variable gets:

| `values` is | the elements are |
|---|---|
| an **array** whose length the compiler knows: a local, global or `static` array, an array field (`s.items`, `p->items`, `this.items`, a bare field name in a method), a compound literal `(int[]){1, 2, 3}` | the array elements, in order. A `char buf[32]` has 32 elements; the array is **not** copied, so changes made by the body to elements that come later are seen |
| **text** (`char*`, also a string literal) | the bytes up to the NUL (not including it). A null pointer is an empty text. `rev` measures the text first |
| a **range** `a..b`, `a..=b` | the integers `a`, `a+1`, ... up to `b-1` (`..`, half open) or `b` (`..=`, closed). Empty when `b <= a` (`b < a` for `..=`). `rev a..b` counts down from `b-1` to `a`, `rev a..=b` from `b` to `a`. The bounds are evaluated once, in that order. `..=` has no limit: it works up to the largest `int` (and `rev a..=b` down to the smallest) without wrapping around |
| **`pointer, count`**: `foreach (int x in p, n)` | `n` elements starting at `p` (a `void*` is an error; `n <= 0` runs nothing). This is how an array parameter or `argv` is iterated: `foreach (char* a in argv, argc)` |
| an object (or a pointer to one) of a **class with the iteration protocol** | `get(0)` ... `get(n-1)`, see below |

* **The expression is evaluated once**, before the loop (a function call runs once). The length, the pointer or the object is kept in hidden
  local variables.
* **The variable is a copy** of the element (a struct is copied; changing it does not change the array), and it is a new variable in each
  round that the body may change without affecting the loop. To change the elements declare the variable as a **pointer to the element
  type**: `foreach (Point* p in points) p->x++;` gives the address of each element (arrays, text, `pointer, count`; not for ranges and
  classes). `foreach (char* p in text)` points into the text.
* Scalars convert as in an assignment (`foreach (int c in "abc")`, `foreach (int v in doubles)` truncates, `foreach (uint8 b in 250..260)`
  wraps); pointers convert to pointers; a struct needs the same struct. Anything else is the error `the type of the foreach variable does not fit
  the type of the elements`.
* The index variable (`foreach (int i, T x in ...)`) is an integer; with `rev` it counts down with the elements (it is the real index).
  A range has only one variable.
* `break`, `continue` (also labeled), `return` and `goto` work as in the other loops; `defer` stays tied to the function. Loops nest.
* A **null** `char*` or a null pointer to a collection runs zero rounds instead of crashing.
* `rev` is a word only in this place: `foreach (x in rev a)` reverses `a`; if the program has a variable (or field) called `rev`, the word is
  that variable. `in` is only a word in the foreach header, so it stays usable as a name.
* A `foreach` over an array whose length is not known (an `extern int t[];`, an array of more than 16 million elements, a parameter) is
  an error that tells to use the `pointer, count` form.

**The iteration protocol for classes.** A class (struct) can be the subject of a `foreach` when it has
* a method without parameters that tells the number of elements, called `count()`, `size()`, `len()` or `length()` (looked up in that
  order), and
* a method `get(int i)` or an `operator[](int i)` that returns element `i`.

The object is evaluated once and the count is read once, before the first round, so a body that adds elements does not make the loop longer
(the standard collections `IntList` and `StrList` of `collections` return 0 / null for a bad index). Both methods may be inherited
and virtual. `foreach (int x in list)` works with `collections.IntList` and `StrList` (`size()` and `get()`) without any change to them.
The element type is the result type of `get`; a struct result is copied. (The maps and sets of `collections` keep their elements in slots
and have no `get(i)`: they are not iterable with `foreach`; walk their slots with `capacity()`, `usedAt()`, `keyAt()` and `valueAt()`.) The methods have to be visible from where the loop is
(`private` ones are an error).

```c
foreach (int i, Item* it in s.items) { it->id = i + 1; }        // array of structs inside a struct, with pointers
foreach (char* name in rev names) { println(name); }
foreach (int line in 1..=last) { ... }
foreach (int v in list) { total += v; }                         // collections.IntList
foreach (char c in "hello") { printChar(c - 32); }
```

### switch

```c
switch (value) {
    case 1:  println("one"); break;
    case 2:                                // falls through, like C
    case 3:  println("two or three"); break;
    case 4, 5, 6: println("four to six"); break;      // several labels for one case
    case 10..20: println("ten to twenty"); break;     // a range: both ends are included
    case 'a'..'z': ...
    case Color.Red: ...                    // case labels are constant expressions
    default: println("other");
}

switch (command) {                         // a switch on text (char*)
    case "get": ...; break;
    case "put", "post": ...; break;        // several texts for one case
    case NAME: ...; break;                 // a text constant is fine too
    default: println("unknown");
}
```

`break` leaves the switch; without it execution continues into the next case (fall-through), also from `default`, which may stand
anywhere. `continue` inside a `switch` applies to the enclosing loop.

* **Integer labels** are constant expressions of any size (the old limit of 32 bits is gone). `lo..hi` includes both ends (this differs from
  the half open `a..b` of `foreach`: a label is a set of values, so `case 0..9:` is the digits); a range with `lo > hi` is an error.
* **A switch on text** is chosen when the value has the type `char*`. The labels are compared like `streq` (byte by byte up to the NUL);
  **a null pointer matches no label** and goes to `default` (or leaves the switch), it never crashes. The value is evaluated once.
  The labels have to be text literals or text `const`s, escapes included: `case "a\tb":` is compared with the bytes `a`, TAB, `b`. The text
  switch is **fast for many labels**: up to 4 labels are compared one after the other; with more, the compiler hashes the labels (FNV-1a
  over the bytes, 32 bits; the same function `__swhash` of `lib/std.a` hashes the value at run time), sorts them and emits a binary search over the hash
  values, then compares the text with the labels that have that hash (labels with equal hashes are checked one by one, so collisions are
  harmless). A switch with 1000 text labels needs about 0.09 microseconds per decision instead of the 3 microseconds of a chain of 1000
  `streq` calls (measured on native x86-64 with a 1000-label switch like `tests/t304_switch_big.a`).
* **Integer switches** with fewer than 8 plain 32-bit labels keep the compare chain; bigger ones, ranges and big values use a binary search
  over the sorted ranges.
* **Duplicate labels are compile errors** (equal numbers, overlapping ranges, equal texts, also across `case a, b:`), reported at the label;
  so is a text label in a switch on numbers and the other way round. At most 4096 labels are open at one time (nested switches count together).

## 7. Functions

```c
int add(int a, int b) { return a + b; }
void greet(char* who) { print("hi "); println(who); }
int later() { return helper() + 1; }       // helper is defined further down - that is fine
int helper() { return 41; }
```

* Parameters and results are passed by value. Arguments are evaluated **left to right**.
* Allowed parameter and result types: integers, `char`, `bool`, `enum`, pointers, `func`, and **structs and classes by value**
  (see below).
* Recursion works; the stack is 8 MiB (see [Memory](#11-memory)).
* There is no overloading. A *prototype* (`int f(int a);`) is accepted but never necessary.
* A function that reaches its end without `return` returns 0. `return;` also returns 0.
* `private` functions (`private int helper() {...}`) are only visible inside the file that defines them.

### Default parameter values

A parameter can have a default value: a constant expression (a number, character, `true`, `false`, `null`, a `const` name,
an enum member, simple arithmetic on them) after `=`. Parameters with defaults must be the last ones. A call may leave out
trailing arguments that have defaults:

```c
int area(int w, int h = 1, int scale = 100) { return w * h * scale / 100; }

area(5);            // 5 * 1 * 100 / 100
area(5, 4);         // 20
area(5, 4, 200);    // 40
```

This works for functions, methods and constructors (`new Counter()` / `Counter c;` with `Counter(int start = 1)`).
Text defaults are fine too: `char* sep = ", "`. (A function cannot have default values and `...` together.)

### Structs by value

A struct or class can be a parameter and a result. The caller makes a copy for the callee (so changes to the parameter do
not reach the original) and results are returned through a hidden destination:

```c
struct Point { int x; int y; }

Point add(Point a, Point b) {
    Point r;
    r.x = a.x + b.x;
    r.y = a.y + b.y;
    return r;
}

int main() {
    Point p = add(add(make(1, 2), make(3, 4)), make(5, 6));      // nested calls are fine
    printlnInt(add(p, p).x);
    return 0;
}
```

A struct result lives in a temporary of the caller's frame: `add(a, b).x` works, `Point q = add(a, b);` and `q = add(a, b);`
copy it. Calling a struct-returning function through a `func` pointer is not supported.

### Variable argument lists

A parameter list can end in `...`. The extra arguments are read with the built-in `va_arg(i)` (the i-th extra argument, from 0)
and counted by `va_count()`; both are only available inside such a function:

```c
int sum(int scale, ...) {
    int total = 0;
    for (int i = 0; i < va_count(); i++) {
        total += va_arg(i) * scale;
    }
    return total;
}

// a printf-like function: put the extra arguments in an array and use vformat
void logf(char* tag, char* fmt, ...) {
    int args[8];
    int n = va_count();
    for (int i = 0; i < n; i++) args[i] = va_arg(i);
    char buf[256];
    vformat(buf, 256, fmt, args, n);
    print(tag); print(": "); println(buf);
}

sum(10, 1, 2, 3);          // 60
logf("info", "%d items", 3);
```

All extra arguments are 64-bit values (numbers, characters, pointers, doubles as bit patterns). There is no check that `i` is
below `va_count()`. A function with `...` cannot be a method or be called through a `func` pointer.

### Function pointers

`func` is the type of a function pointer. The name of a function (or `&name`) is a `func` value; calling a `func` variable,
field, array element or parameter calls the function:

```c
int twice(int x) { return x * 2; }
int square(int x) { return x * x; }

int apply(func f, int v) { return f(v); }

struct Command { char* name; func run; }

int main() {
    func f = twice;
    printlnInt(f(21));                      // 42
    printlnInt(apply(&square, 9));          // 81
    func table[2];
    table[0] = twice;
    table[1] = square;
    printlnInt(table[1](7));                // 49
    return f == twice ? 0 : 1;              // func values can be compared
}
```

A `func` carries no signature: the arguments are not checked against the function, and the call returns an `int` (the
function's result as a 64-bit value). Only ordinary functions have an address (not methods or built-in `__...` functions).
`qsort`, `bsearch`, `atexit` and `signal` of the C library take `func` arguments.

### Lambdas

A lambda is an anonymous function. It becomes a hidden function of the program and its value is a `func`, so it can be stored,
passed and called like the address of a named function:

```c
func twice = (int x) => x * 2;                       // an expression: its value is the result
func add = (a, b) => a + b;                          // parameters without a type are int
func inc = x => x + 1;                               // one parameter: no parentheses needed
func none = () => 77;
func sum = (int a, int b) => { int s = 0; for (int i = a; i <= b; i++) s += i; return s; };    // a block: use return
func half = (double x) -> double => x * 0.5;         // -> type: the type of the result (the default is int)

algo.sortBy(items, n, (int a, int b) => a - b);      // where a library function wants a func
printlnInt(((int a) => a + 100)(5));                 // called where it is written: 105
```

* **Result:** an expression body returns the value of the expression, a block body uses `return` (and returns 0 when it ends).
  Like every call through a `func`, a call of a lambda yields an `int`: a `double` result is its 64 bit pattern, read it with
  `__dbl(f(x))`; doubles that are passed to a lambda arrive correctly (`f(1.5)` passes the bits). A lambda cannot return a
  struct or tuple by value.
* **No captures.** A lambda does not see the local variables, parameters or `this` of the function it is written in: that would
  need an environment that outlives the call, and a `func` is only a code address. Using one is a compile error that tells you
  what to do: `a lambda cannot use a local variable of the enclosing function (pass it as a parameter, or use a global); this one is 'n'`.
  (`this`, the fields and the methods of the class around it are refused the same way.) Globals, static locals, constants, enums,
  functions and types are visible. Lambdas can be nested, each one sees only its own parameters and locals.
  Even `sizeof(n)` of a local of the enclosing function is refused (it names the variable; conservative, use `sizeof(int)`).
  *Stretch goal (capturing by value through a heap environment) was not done.*
* **Only inside functions.** A lambda needs the function it is compiled into: in a global initializer or as the default value of a parameter
  (`func f = x => x * 2;`, `int g(func h = (a, b) => a)`) it is a compile error (`a lambda can only be used inside a function`); assign it in `main` or use a named function.
* **How it works:** the code of the lambda is placed inline, jumped over by the enclosing function
  (`jmp over; prologue; body; epilogue; over:`) and its address is made by the back end primitive `lea_code_a` (position independent,
  no relocation): lambdas work in objects (`ac -c`), with the linker and on every target. Dead function elimination treats the body as
  part of the enclosing function. Its own labels, loops (`break` and `continue` cannot reach outside), `defer` and `static` locals work as in a function.
* **Syntax notes:** `(a, b) => ...` is a lambda only when the parenthesis is followed by `=>` (otherwise it is a tuple or the comma
  operator); the parameter list may hold types (`int* p`, `char* s`, `func f`, class names). `=>` is a token of its own.

### Tuples and multiple results

A tuple is a fixed list of values of different types. A function returns several values by returning a tuple:

```c
(int, int) divmod(int a, int b) { return (a / b, a % b); }
(char*, int) named() { return ("seven", 7); }

(int q, int r) = divmod(7, 2);          // declares q = 3 and r = 1
var (q2, r2) = divmod(100, 7);          // the same, the types come from the tuple
(char* s, int n) = named();
(int only, _) = divmod(17, 5);          // _ throws an element away
int a = 1, b = 2;
(a, b) = (b, a);                        // assigns to variables that exist; all values are computed first: a swap
(arr[0], arr[2]) = (arr[2], arr[0]);    // the targets can be any lvalues: elements, fields, *p ...
(int, double) t = divmod2(3);           // a tuple is a value: variables, fields, parameters, arrays, pointers
printlnInt(t.0);                        // .0 .1 ... are the elements (also t.0.1 for a tuple in a tuple)
t.1 = 2.5;
var u = (1, "two", 3.5);                // a tuple literal; its type is (int, char*, double)
```

* **Type:** `(T1, T2, ...)` with two to sixteen element types. The same list of types is always the same type. The compiler makes a hidden
  struct for it (every element at the alignment of its type, the size rounded to 8), so a tuple is passed, returned and copied by value
  like a struct: a function that returns a tuple gets the address of the result as a hidden last argument, an argument is copied by the
  caller. `sizeof((int, int))` is 16. A tuple with two elements of the same type is *not* an array.
* **A literal needs a context.** `(a, b)` is a tuple literal where a tuple is expected: `return` in a function that returns a tuple, the
  initializer of a tuple variable or of `var`, the right side of an assignment to a tuple or of a pattern, an argument for a tuple
  parameter. Everywhere else `(a, b)` is still the **comma operator** (`int c = (a = 5, a + 1);` is 6), so no old program changes. When the
  context knows the type the elements are converted one by one (`(int, double) t = (1, 2);` makes 2.0; `(uint8, int32) = (300, 5000 * 1000000)`
  truncates). The elements are evaluated left to right, once each. Other tuple values (a function result, a variable) are used as they are:
  `divmod(20, 6).0`.
* **In initializer lists and globals.** A tuple literal works as an element of an array or struct list (`(int, int) a[2] = {(1, 2), (3, 4)};`,
  `S s = {(1, 2), 3};` for a struct with a tuple field), the elements may be any expressions in a function. A global or `static` tuple is initialized with a literal of
  constants, `(int, int) g = (5, 6);`, or with a list `{5, 6}`; a literal needs all the elements (`(5)` is an error).
* **Patterns:** `(T a, T b) = value;`, `var (a, b) = value;` and `(x, y) = value;` need a tuple with the same number of elements; `_`
  skips one. The variables are created after the value is computed (the initializer cannot see them). The assignment form pushes the
  addresses of the targets first, copies the value into a temporary, then assigns from left to right: `(i, i) = (1, 2)` leaves 2,
  `(v[i], i) = (5, 2)` uses the old `i` for the first target. Patterns are statements (also the first and the third part of a `for` head: `for (var (a, b) = (0, 1); a < 100; (a, b) = (b, a + b))`), they cannot be nested
  (`((a, b), c) = ...` is an error, assign the inner tuple to a variable first) and each side has to match: the value of another tuple type is an error
  (`tuple types do not match`).
* **Errors:** `(int, void)` (`a tuple element cannot be void`), 17 elements, `t.2` on a pair (`this tuple has no element with that number`), a pattern with the
  wrong number of names, a value that is not a tuple on the right of a pattern, and every place where a tuple meets another type
  (`return`, initialization, assignment, argument).

### `typedef`, `static` and `union`

```c
typedef int Number;                    // another name for a type (at top level or inside a function)
typedef char* Text;
typedef Point* PointRef;

union Value {                          // all members share the same memory; the size is the largest member
    int i;
    char bytes[8];
    char* text;
}

static int helper() { return 1; }      // at top level: the same as private
int next() {
    static int calls;                  // inside a function: keeps its value between calls
    static int start = 100;            // optional constant initializer, set once
    calls++;
    return start + calls;
}
```

A `static` local is zero-initialized (or set from its constant initializer once, before the program starts), is visible only
in its block and may be an array (`static int table[16];`).

### `static if`, `::` and floating point

`static if (constant) { ... } else { ... }` is decided while compiling: the branch that is not chosen is parsed but never
compiled, so it may name things that do not exist on the current target. It works at file level (around declarations), inside
classes and inside function bodies. Use it with `__ARCH` (0 x64, 1 arm64, 2 riscv64, 3 loongarch64) and `__OS`
(0 Linux, 1 Windows, 2 Android) or with your own `const` values.

`::name` refers to the global `name` even when a module or local declaration shadows it (`::sqrt(x)` inside module `dmath`).

`double` (and `float`, which is an alias of `double`) is an IEEE 754 binary64 number. The compiler converts between `int` and
`double` automatically (an `int` operand of a mixed expression becomes a `double`; assigning a `double` to an `int` needs a cast
`(int) d`, which truncates toward zero). Supported: `+ - * /`, unary `-`, the six comparisons, `!` and truth tests
(`if (d)` is true when `d != 0`), `+= -= *= /=`, `?:`, struct fields, arrays, globals, parameters and return values.
Literals like `1.5`, `2e-3` and `1_000.25` are rounded exactly (to nearest, ties to even, like a C compiler).

A `uint64` (or `size_t`) of 2^63 or more converts to the correct positive double (`double d = 18446744073709551615;` is 1.8446744073709552e19). The other
direction saturates: a double of 2^63 or more converted to `uint64` gives 2^63 - 1 (a negative one converts like an `int`).

`__bits(d)` returns the 64 raw bits of a double as an `int`; `__dbl(i)` does the reverse.

Arithmetic is IEEE 754 binary64, rounded to nearest even, and gives bit for bit the same results on every target. On
x86-64 targets (Linux, Android x86-64, Windows) and AArch64 targets (Android ARM64, Linux ARM64) `+ - * /`, comparisons,
negation, `int` <-> `double` conversion and `dmath.sqrt` are instructions of the processor's floating-point unit (SSE2 and
scalar FP; about 25 times faster than software on a simple loop on x86-64); on RISC-V and LoongArch, and with
`ac --soft-float`, they are done by the software implementation (`dfloat`/`cmath`, loaded only when a program uses doubles).
The one visible difference is the bit pattern of a NaN produced by an operation on x86-64 (hardware: sign bit set; software
and AArch64: `0x7FF8000000000000`); NaN compares and tests the same either way. `sin`, `exp`, `pow` and the other `dmath` functions are
still the software versions, correctly rounded and slow (about 40 microseconds each). For speed there are
`dmath.fsin`, `fcos`, `fatan`, `fatan2`: the fdlibm algorithms written with `+ - * /` only, about 400 times faster on x86-64
(0.1 microsecond) and 19 times faster in software, with an error below 1 ulp (not correctly rounded: the last bit can differ
from `sin` etc.) and the same bits on every CPU. Beyond about 1.6e6 radians `fsin` and `fcos` call the exact function.
`tests/t473_fastmath.a` measures the error against the exact functions. Helpers: `printDouble`, `printlnDouble`, `doubleToText`, `doubleToFixed(d, n)`,
`doubleToSci(d, n)`, `parseDouble(text)`, `isNaN`, `isInf`, `isFinite`. The `dmath` module has `sqrt cbrt pow exp exp2 expm1 log
log2 log10 log1p hypot sin cos tan asin acos atan atan2 sinh cosh tanh asinh acosh atanh floor ceil round trunc fabs fmod fmin
fmax copysign nan` and the constants `PI E TAU SQRT2 LN2 LN10 INFINITY EPSILON`.

`++` and `--` work on doubles too (they add or subtract 1.0).

### Initializer lists

Arrays and structs (locals, globals and `static` locals) can be filled with a `{...}` list. Values that are left out are 0,
a trailing comma is allowed, lists nest, and a `char` array can be filled from a string:

    int primes[6] = {2, 3, 5, 7, 11};            // the last element is 0
    Point p = {3, 4};
    Line l = {{1, 2}, {3, 4}, "ab"};              // nested structs, a char array field
    char name[16] = "Aytict";
    char* words[3] = {"alpha", "beta", "gamma"};
    double w[2] = {1.5, 2};                       // ints are converted

Too many values (`int a[2] = {1, 2, 3};`) or a string longer than the array is a compile error. Global and `static` lists
must be made of constants; local lists may use any expression.

An element, field or variable of struct, class or tuple type is initialized with a `{...}` list or with a value of a struct type (a variable, a call; a pointer to a
struct is accepted too and the struct is copied from it), never with a number or any other pointer: `Point a[2] = {5, 6};`, `Point p = 5;` and `p = 5;` are
compile errors (they used to compile and crash: the number was taken for the address of a struct). A global of such a type needs a list, `Point g = 5;` is an error too.

### `defer`

`defer expression;` postpones an expression until the function returns, whether through `return` or by reaching the closing
brace. Deferred expressions run last-in first-out, after the return value has been computed, and can use every local that was
declared before the `defer`. It is meant for cleanup:

    int work(int fd) {
        defer close(fd);
        if (bad()) { return -1; }     // close(fd) still runs
        return process(fd);
    }

`defer` is only allowed directly in a function body (not inside `if`, loops or other blocks), at most 16 per function.

### `goto`, designated initializers and compound literals

These work as in C99.

`goto label;` jumps to `label:` anywhere in the same function, forwards or backwards. Labels are per function; a duplicate
label or a `goto` to a label that does not exist is a compile error (at most 64 labels per function).

    for (int i = 0; i < n; i++) {
        if (bad(i)) goto fail;
    }
    return 0;
fail:
    return -1;

Designated initializers pick the field or element by name or index; whatever follows continues from there, and everything
that is not named is 0:

    Point p = {.y = 5, .x = 3};
    int table[8] = {[1] = 10, [4] = 40, 50};      // table[5] is 50
    Box b = {.hi = {7, 8}, .tag = {1, 2, 3}};

Chained designators such as `.a.b = 1` are not supported; write `.a = {.b = 1}`.

A compound literal builds a nameless object inside a function. It lives until the function returns, and its address may
be taken:

    area((Point){6, 7});
    p = (Point){.x = 1, .y = 2};
    sum((int[]){1, 2, 3}, 3);                     // the size is counted from the list
    Point* q = &(Point){5, 6};

An unsized `(T[]){...}` list must be written without `[index] =` designators (the elements are counted).

### More C syntax

**Comma operator.** `a = 1, b = 2` evaluates both and has the value of the last one. It works anywhere a full expression is
allowed: statements, `for (i = 0, j = n; i < j; i++, j--)`, conditions and parentheses (not between function arguments).

**`sizeof` of values.** `sizeof(x)`, `sizeof x` and `sizeof(expr)` give the size of a variable, array or expression; the
expression is not evaluated and must not contain function calls. For an array name the result is the whole array, so
`sizeof(a) / sizeof(a[0])` is the element count. (An array that is a struct field cannot be measured this way; use `sizeof(Type)`.)

**C integer words.** `short`, `long`, `signed`, `unsigned` (also `long long`, `unsigned long int`, `long double`) are accepted
and mean the ordinary A types: all integers are the 64-bit signed `int`, `unsigned char` is `char`, `long double` is `double`.
Use `uint8` ... `uint64` (see section 2) when you need a width or unsigned arithmetic.

**Adjacent string literals** are joined: `"Hello, " "world"` (also across lines).

**`typedef enum` and `typedef struct`.**

    typedef enum { RED, GREEN = 5, BLUE } Color;
    typedef struct { int x; int y; } Point;
    typedef struct Node { int val; struct Node* next; } Node;

**`struct`, `class`, `union` and `enum` in types.** `struct Point p;`, `struct Node* next;` and `sizeof(struct Point)` are
accepted next to the plain `Point p;`.

**`extern`.** `extern int counter;` is accepted and ignored: a whole program is compiled together, so the definition just has to
appear somewhere.

**Function pointer declarators.** `int (*op)(int, int) = add;`, `typedef int (*BinOp)(int, int);`, struct fields and parameters
such as `int apply(int (*f)(int, int), int a, int b)` are accepted. They all become the type `func`; as before the signature
is not checked.

### The preprocessor

Every source file is run through a C-style preprocessor before it is compiled. (The modules that are built into the compiler
do not need it.) Directives start with `#` at the beginning of a line (spaces before it are fine); a line that ends with `\`
continues on the next line.

| Directive | Meaning |
|-----------|---------|
| `#define NAME body` | object-like macro: `NAME` is replaced by `body` |
| `#define NAME(a, b) body` | function-like macro. In the body `#a` makes a string of the argument, `a ## b` pastes two tokens, `...` / `__VA_ARGS__` take the remaining arguments |
| `#undef NAME` | removes a macro |
| `#include "file"` / `#include <file>` | inserts a file. `"file"` is looked for next to the including file first, then as given, then in the `lib` directories |
| `#pragma once` | the file is only included once |
| `#ifdef X` `#ifndef X` `#if expr` `#elif expr` `#else` `#endif` | conditional compilation. `expr` may use `defined(X)`, integers, character constants, `+ - * / % << >> & | ^ ~ ! && || == != < > <= >=`; names that are not macros count as 0 |
| `#error text` | stops with an error. `#warning` and `#line` are accepted and ignored |

Predefined macros: `__A__` (1), `__ARCH__` (0 x64, 1 arm64, 2 riscv64, 3 loongarch64), `__OS__` (0 Linux, 1 Windows, 2 Android),
`__FILE__` and `__LINE__`. On the command line `-DNAME` and `-DNAME=value` define a macro, and `-E` prints the preprocessed
source instead of compiling it.

    #define SQUARE(x) ((x) * (x))
    #define LOG(...) println(__VA_ARGS__)
    #if defined(DEBUG) && __OS__ == 0
        LOG("debug build on Linux");
    #endif

Comments are removed and a macro call may span several lines, but the output always has the same number of lines as the
input, so error messages show the right line. The lines of an `#include`d file are joined into the line of the directive.
Macros are global: a macro defined in one file is also visible in files that are imported later. A macro is not expanded inside
itself (`#define A A + 1` is fine). For constants the compile-time features of A itself (`const`, `static if`) are usually the better choice; use
macros for code that has to differ between builds.

### Separate compilation: objects and the linker

Besides compiling a whole program from one source file, `ac` can compile files separately and link them, like a C toolchain:

    ac -c util.a -o util.ao          # compile one unit to an object file
    ac -c main.a -o main.ao
    ac main.ao util.ao -o prog       # link the objects into a program

Declarations are shared the C way, with a header that both units `#include`: function prototypes (`int add(int a, int b);`),
`extern` variables (`extern int counter;`), and the definitions of structs, classes and constants.

    // util.h
    int add(int a, int b);
    extern int counter;
    struct Pair { int x; int y; }

    // util.a                         // main.a
    #include "util.h"                 #include "util.h"
    int counter = 100;                int main() { printlnInt(add(20, 22)); return counter; }
    int add(int a, int b) { return a + b; }

* A unit that is compiled with `-c` contains the code and data of its own file (and of the files it `#include`s or `import`s
  from disk). The built-in library (`println`, `collections`, `net`, ...) is not part of an object: the link step
  compiles the parts of it that the objects use, so there is only one copy of it and library state (the heap, `rand`) is shared.
* Every function and global variable that is not `private` / `static` is visible to the other objects. Two objects that both
  define the same name give a link error (`duplicate definition of 'f'`); the methods of a class that is defined in a header are
  the exception, they may be defined once in every object. A name that nobody defines gives `undefined reference to 'f'`.
* `static` (or `private`) functions and variables belong to their own object.
* The link step needs the same target for all objects (`-t`) and the same compiler version; an object records both. The order
  of the objects on the command line does not matter. `main` must be defined in exactly one object.
* Calls between objects go through a relocation (an indirect call), so the first call of a function from another object is
  a little slower than a call inside one unit.
* Because every unit is compiled without seeing the others, an `import` of a user file in two objects makes two copies of that
  file (and a duplicate definition). Put shared declarations in a header and the definitions in exactly one unit.
* Object files are made for one target: `-t windows -c x.a` produces a Windows object.

### Inline assembly

`asm` puts machine code of your choice into a function. The program lists the code for every CPU it should run on;
the compiler uses the section of the CPU it is compiling for (`x64`, `arm64`, `riscv64`, `loongarch64`) and skips the others.

```c
int add2(int a, int b) {
    return asm(a, b) {                       // a goes into the register A, b into B (a third operand into D)
        x64: 0x48, 0x01, 0xC8;               // add rax, rcx           (x64 values are bytes)
        arm64: 0x8B010000;                   // add x0, x0, x1         (the other CPUs: 32 bit instruction words)
        riscv64: 0x00B50533;                 // add a0, a0, a1
        loongarch64: 0x00109484;             // add.d a0, a0, a1
    };                                       // the value of the expression is the register A afterwards
}
asm() { x64: 0x90; arm64: 0xD503201F; riscv64: 0x00000013; loongarch64: 0x03400000; }     // as a statement the ';' is optional
```

| | x64 (Linux, Windows, Android) | arm64 | riscv64 | loongarch64 |
|---|---|---|---|---|
| A, B, D | rax, rcx, rdx | x0, x1, x2 | a0, a1, a2 | $a0, $a1, $a2 |
| free to clobber | rsi, rdi, r8-r11 | x3-x5, x9-x17 | t0-t6, a3-a7 | $t0-$t8, $a3-$a7 |
| keep intact | rsp, rbp, rbx, r12-r15 | sp, x29, x30 | sp, s0, ra | $sp, $fp, $ra |

* At most three operands. Section names: `x64` (`x86_64`, `amd64`), `arm64` (`aarch64`), `riscv64` (`rv64`), `loongarch64` (`la64`).
  An unknown name is an error, and so is a block without a section for the CPU being compiled.
* There is no assembler in the compiler: get the instruction words from an assembler (`llvm-mc -show-encoding`, `as`) or from
  a manual. `docs/gen_cpu.py` shows how the `cpu` module's blocks are generated from assembler text with `llvm-mc`.
* The code must not change the stack pointer permanently, must keep the registers listed under "keep intact" and may not jump
  out of the block (jumps inside it are fine, offsets are relative). The `cpu` and `thread` modules are written with `asm`.

## 8. Structs and classes

`struct` and `class` are the same construct with different defaults:

| | members are… |
|---|---|
| `struct` | public unless marked `private` |
| `class` | private unless marked `public` |

```c
class Account {
    private int balance;                   // modifier before a member ...
    public char* owner;

    public Account(char* owner, int opening) {   // constructor: same name as the class
        this.owner = owner;                // 'this' is a pointer to the object
        balance = opening;                 // members can also be used without 'this'
    }

    public void deposit(int amount) { balance += amount; }
    public int get() { return balance; }
    private void audit() { ... }           // only callable from Account's own methods
}

class Shape {
public:                                    // ... or C++ style access labels
    int id;
private:
    int secret;
}
```

* **Fields** are laid out in order with natural alignment (8 bytes for everything except `char`/`bool`
  fields). A struct field may itself be a struct or an array. A class may point to itself (`Node* next`).
* **Methods** are functions declared inside the class. Inside a method, the class's fields and
  methods are in scope without a prefix; **they shadow global functions of the same name**
  (so a method called `print` hides the global `print` inside the class — use another name).
* **Constructors:** a method named like the class, no return type. It runs when you write
  `Account a("Ann", 100);` (object on the stack) or `new Account("Ann", 100)` (on the heap).
  Without a constructor an object is simply zeroed.
* **Creating objects**

  ```c
  Account a("Ann", 100);                   // stack
  Account* p = new Account("Bob", 50);     // heap: new returns a pointer
  Point pt;  Point* hp = new Point;        // plain structs
  ```
* **Calling** a method uses `.` on an object and `.` or `->` on a pointer: `a.deposit(5)`, `p->deposit(5)`.
* **Access control** is checked at compile time. Using a private member from outside the class is an
  error: `error: member is private to its class 'balance'`.
* Structs can be copied with `=` and initialisers (`Point q = p;`), and compared field by field by hand.

### Operator overloading

A class (or struct) can define what the operators do for its values by declaring methods named `operator` followed by the operator:

```c
struct Vec {
    int x; int y;
    Vec operator+(Vec o) { return mk(x + o.x, y + o.y); }     // a + b
    Vec operator-() { return mk(-x, -y); }                    // -a  (no parameter)
    Vec operator*(int k) { return mk(x * k, y * k); }         // a * 3
    bool operator==(Vec o) { return x == o.x && y == o.y; }   // a == b  (and  a != b  when there is no operator!=)
    bool operator<(Vec o) { return x * x + y * y < o.x * o.x + o.y * o.y; }
    int operator[](int i) { return i == 0 ? x : y; }          // a[i]
}
Vec c = a + b + a;      Vec d = -a * 2;      if (a < b) { ... }      c += a;      // += calls operator+ and stores the result
```

The operators are `+ - * / % & | ^ << >> == != < > <= >= []` and unary `-`. The left operand must be a class *value*
(`a + b`, not pointers); the right operand is whatever the method takes. A class has one method per operator (no overloading by
parameter type), and `&&`, `||`, `!`, `++`, `--` and `=` cannot be overloaded. Results that are classes are returned by value.

### Inheritance and virtual methods

A class can extend one base class: `class Dog : Animal { ... }`. The base class must be defined first.

```c
class Animal {
    protected int legs;                       // visible in Animal and in classes derived from it
    public Animal(int l) { legs = l; }
    public virtual int speak() { return 1; }  // called through the object's real class
    public int describe() { return speak() * 1000 + legs; }
}
class Dog : Animal {
    public Dog() { super(4); }                // run the base class constructor
    public int speak() { return 2; }          // overrides Animal.speak (already virtual)
}
class Puppy : Dog {
    public int speak() { return super.speak() + 10; }   // call the base class version directly
}
Animal* a = new Puppy();
printlnInt(a->describe());                    // 12004: speak() resolves to Puppy.speak
```

* The derived object starts with the fields of the base class, so a `Dog*` can be used wherever an
  `Animal*` is expected (pointer types convert freely in A).
* `virtual` gives a method a slot in the class's vtable. A method with the same name as a virtual method of
  a base class overrides it, with or without the keyword. Without the word `override` (below) the signature is not compared.
* `protected` members can be used by the class itself and by derived classes. `private` members stay
  private to the class that declares them, even from derived classes.
* `super(args);` calls the base class constructor (put it first in your constructor). A class without a
  constructor of its own uses the base class constructor. `super.name(args)` calls a base class method
  without virtual dispatch.
* Objects of a class with virtual methods get their vtable pointer when they are created with `new`,
  declared as a local, or declared as a global. Copying an object copies the pointer as well (no
  slicing protection, no destructors, no multiple inheritance; abstract classes and `final` are below).
* A virtual method must have a body, otherwise the program fails to link with `undefined function` (unless it is `abstract`).
* A constructor of a derived class runs the base class constructor only when it says `super(...)`.

### Abstract classes, `override` and `final`

```c
abstract class Shape {                         // no object of an abstract class can be created
public:
    abstract int area();                       // no body: every concrete subclass has to provide it
    virtual int sides() = 0;                   // the C++ way to say the same
    int ratio() { return area() * 100 / sides(); }      // a method of the base class calls the abstract ones
}
class Rect : Shape {
public:
    int w; int h;
    override int area() { return w * h; }     // checked: the base class has a virtual method area() of this signature
    override final int sides() { return 4; }  // nobody may override this one again
}
final class Leaf : Rect { }                    // nothing can derive from a final class
Shape* s = new Rect();                         // pointers to the abstract class are fine; calls dispatch to Rect
```

* `abstract class X` and `abstract` / `= 0` methods: a class with an abstract method has to be declared `abstract` (the error says so).
  **No objects of an abstract class**: `new X`, a local, global, `static` local, field, by-value parameter or by-value function result of that type, is
  a compile error (pointers to it are the way to use it). A class that is **not** abstract has to implement every abstract method it
  inherits (an abstract class may implement some and leave others): the error names the method that is missing. An abstract
  method has no body (a body is an error) and a call through the base class pointer dispatches virtually; `super.name()` to an abstract method is an error. An abstract
  class whose methods are all abstract is what other languages call an interface (there is only single inheritance).
* `override` before a method says "this replaces a virtual method of a base class" and is checked: a virtual method of that name must
  exist in a base class (error otherwise), it must not be a non-virtual method, and the **result type and the parameter types must be
  the same** (`the result or parameter types differ from the method that is overridden`). `override` implies `virtual`. Overriding without the
  word works as before (the signature is not compared). The modifiers can be written in any order (`public virtual`, `override final`).
* `final` on a method (together with `override`, or on a method that overrides a virtual one) forbids any further override
  (`cannot override a final method`); `final` on a method that overrides nothing is an error. `final class X` cannot be a base class
  (`cannot derive from a final class`); a class cannot be both `abstract` and `final`.
* `abstract`, `override` and `final` are words only in front of a class or member declaration (a method can still be called `final`).

### Static members

```c
class Counter {
public:
    static int count;                          // one variable for the class, zero at the start
    static int step = 5;                       // with a constant initializer (also arrays, structs, text; several: static int a, b;)
    int id;
    Counter() { count++; id = count; }         // plain use inside the class and its subclasses
    static int next() { count += step; return count; }     // a static method has no 'this'
    static int square(int v) { return v * v; }
}
Counter.count = 10;  int a = Counter.next();  int b = Counter.square(7);
Counter.next();                                // a statement may start with a class name
```

* A static field is an ordinary global variable that belongs to the class: it lives in the data (or bss) section, is found as `Class.name`
  (also `module.Class.name`), inside the class's methods and the methods of derived classes by its plain name, and **it hides a global
  variable with the same name** in those places (like instance fields do). `sizeof(Counter.table)` and `foreach (int v in Counter.table)` work
  (the array length is known).
* A static method is a function in the class's scope: it can use the class's static members, private ones included, but **not `this`
  and not instance fields or methods** (the error says that a static method has no object). Call it as `Class.method(args)`, or
  by its plain name inside the class. A static method is not virtual and cannot be `abstract`, `override` or `final`, and a static
  method cannot have the name of a virtual method of a base class.
* A static field and an instance field of one class cannot have the same name (`redefinition of 'x'`, in either order; a static field
  cannot take the name of an inherited instance field either). A static field may have the name of a static field or a global of another class.
* A `typedef` of a class can stand in front of the dot like the class name (`typedef Counter Count;  Count.next();`, also `module.Alias.member`);
  a typedef of a pointer or of a non-class type has no members (the error says that a type name is no value).
* A class in a module is used as `module.Class.name` in every place where an expression can stand (as a statement, after `(`, in arguments
  and conditions: `cfg.Cfg.bump();  int y = (cfg.Cfg.counter + 1);`), and so is a module enum value `module.Enum.Value`.
* Static members follow the access labels (`private` / `protected` / `public`). They are used with the class name, not through an object
  (`obj.count` and `obj.square(2)` are errors with that advice). Structs can have them too.
* With separate compilation (`ac -c`) a static field is an exported global of the unit that defines the class: define a class with static
  fields in one unit only (headers with such classes would define the field in every unit and the link reports the duplicate).

### `is` and `as`

```c
Animal* a = pick();
if (a is Dog) { ... }                          // a bool: true when a points to a Dog or to a class derived from Dog
Dog* d = a as Dog;                             // a, or null when it is not a Dog (the type of the result is Dog*)
(a as Dog)->bark();   a as Dog->bark();        // no check for null: it is the caller's business
if (!(a is Cat) && b is Dog) { ... }           // is / as bind like ->: use parentheses with !
```

* The left side is a pointer to a class **with virtual methods** (the object finds its class through its vtable pointer, so a class
  without any virtual method has no run time class: the error says so). A null pointer is not a Dog (`is` gives false, `as` gives null).
  The right side is a class name (`Dog` or `Dog*`) with virtual methods, which has to be related to the class of the pointer (a derived class
  or a base class; two unrelated classes are an error). Objects created with `new`, as locals and as globals have the information. These do **not** (they are "not a Dog" for every class, and a virtual
  call on them does not work either): the elements of an array of objects (`Dog dogs[2];`, local or global; use an array of pointers made with `new`),
  and objects in raw memory (`alloc`, `memset` of a buffer, a cast of bytes).
* How it works: each vtable begins with two words: the address of a text that names the class (`Class`, or `module.Class` for a class in a module)
  and the address of the vtable of the base class (0 for a root). `__isa` of `lib/std.a` walks the chain of the object: the same vtable address
  is a match at once; a different address is a match when the class name text is the same, because **every unit compiled with `ac -c` that
  includes a class from a header has its own copy of that class's vtable** (an object made in one unit and tested in another still works:
  `tests/link/isas`). It costs a call and one step per level of inheritance (plus a short text comparison for each step that is not the same vtable).

## 9. Enums

```c
enum Color { Red, Green = 5, Blue }         // Red = 0, Green = 5, Blue = 6
Color c = Color.Blue;                       // qualified use
Color d = Red;                              // unqualified also works
```

Enum constants are `int` constants usable in `switch` labels, array sizes and other constant
expressions. A trailing comma is allowed.

Enums know their members: `Color.count` is the number of members, `Color.name(v)` the name of the member with value `v` (`"?"` if
there is none), `Color.parse("Green")` the value of a name (`Color.parse("Green", fallback)` returns `fallback` instead of -1 when
the name is unknown) and `Color.has(v)` tells whether `v` is a member.

An enum can be stored in fewer bytes with a base type (handy in structures that are sent over a wire or written to a file):

```c
enum Kind : uint8 { Text, Binary, Image }       // sizeof(Kind) is 1
struct Frame { Kind kind; uint16 length; }
```

## 10. Modules and imports

A file can declare the module it belongs to; other files import it by name.

```c
// file geometry.a
module geometry;

const SIDES = 4;
public int area(int w, int h) { return w * h; }
private int secret() { return 42; }          // invisible outside this file
public class Box { ... }
```

```c
// file main.a
import geometry;                             // finds geometry.a
import util.math;                            // finds util/math.a
import "extras/tools.a";                     // explicit file name

int main() {
    printlnInt(geometry.area(3, 4));         // qualified access
    geometry.Box* b = new geometry.Box();    // types can be qualified too
    return geometry.SIDES;
}
```

* `import name;` searches, in this order: the directory of the importing file, `lib/` in the current
  directory, `/usr/lib/a/`, `/usr/local/lib/a/`, and `lib/` next to the main source file.
  Dots in the name become directory separators.
* A file is compiled **once** even if several files import it.
* Names declared in a `module` are accessed as `module.name`; inside the module they can be used
  unqualified. A file without a `module` line puts its names into the global namespace.
* `private` makes a top-level declaration (function, global, constant, class, enum) visible only inside its own file;
  everything else is `public`. `public` may be written explicitly.
* Different modules can use the same names without conflict (`math.square` and an own `square`).

### Module files: `a_module` and `a_import`

The clearest way to write a reusable module is a **module file** with the extension `.am`. The module
name and its content are written in one block:

```c
// file shapes.am
a_module shapes
{
    const SIDES = 4;
    public int area(int w, int h) { return w * h; }
    private int secret() { return 42; }          // only visible inside shapes.am
    public class Box { public int w; public int h; public Box(int a, int b) { w = a; h = b; } }
}
```

Both `.a` and `.am` files can import a module file with `a_import`:

```c
a_import('shapes.am');                            // use it as shapes.area(...)
a_import('shapes.am', 'area, Box');               // also use area and Box without the prefix
a_import('shapes.am', '*');                       // ... or every public member
```

* The first argument is the file name. It is looked up like `import "file"`: next to the importing file,
  then `lib/`, `/usr/lib/a/` and `/usr/local/lib/a/`. Single quotes (`'...'`) and double quotes both work
  inside `a_import( ... )`.
* The optional second argument lists the members to bring into the importing file's own namespace, separated
  by commas or blanks. A name that is not a public member of the file is a compile error
  (`the module has no public member called 'secret'`), and so is a name that is already declared.
  The members can still be reached as `shapes.area`.
* A module file can itself contain `a_import` lines (before or inside the block). A file is compiled
  once, however many files import it. Several files can contribute to the same module name.
* `a_module` blocks cannot be nested. The older forms `module name;` and `import name;` keep working; the
  standard library still uses them.

## 11. Memory

* **Stack:** locals and parameters. 8 MiB (the usual default on Linux and Android, and set explicitly in Windows executables).
* **Globals:** `data` (initialised) and zero-filled `bss`.
* **Heap:** `new` and `alloc(n)` take memory from a 64 MiB region (and, when that is used up, from further blocks that the
  operating system provides), always zeroed. **`new` and `alloc` never free** — the memory lives until the program exits,
  which is perfect for compilers, tools and short-lived programs. The allocator is a plain bump pointer, so it is also very
  fast. Programs that run for a long time can use `malloc` / `calloc` / `realloc` / `free` from the `cstdlib` module (a
  real allocator that reuses freed blocks, see [CLIB.md](CLIB.md)).
* Pointers are plain addresses; there is no bounds checking.

## 12. Standard library

Everything in `lib/std.a` is compiled into your program automatically; no import is needed.

**Output**

| Function | Description |
|---|---|
| `print(char* s)` / `println(char* s)` | write a string (and a newline) to standard output |
| `printInt(int n)` / `printlnInt(int n)` | write a number |
| `printChar(char c)` | write one byte |
| `printBool(bool b)` | `true` / `false` |
| `printHex(int n)` | lowercase hexadecimal |
| `eprint(s)` / `eprintln(s)` | same for standard error |

**Input** (standard input is buffered)

| Function | Description |
|---|---|
| `int readChar()` | next byte, `-1` at the end of the input |
| `int readLine(char* buf, int max)` | a line without `\n` / `\r\n`; returns its length, `-1` at the end |
| `char* input(char* prompt)` | prints the prompt, returns the typed line as a heap string (`null` at the end) |
| `int askInt(char* prompt)` | asks until a whole number is typed |
| `bool confirm(char* prompt)` | yes / no question (`y` or `Y` = yes) |
| `char* readAll()` | the rest of standard input |
| `bool parseInt(char* s, int* out)` | strict number parsing (`false` if the text is not a number) |
| `int atoi(char* s)` | lenient number parsing |

**Formatted output**

`format(buf, max, fmt, ...)`, `printf(fmt, ...)` and `$"..."` take **any number of values** (they are the `...` of the function;
text and pointers are passed as they are, a `double` as its 64 bit pattern). `vformat(buf, max, fmt, values, count)` takes the
values as an array and returns the length the complete text has (like `snprintf`). The full description is in
[Text formatting](#text-formatting).

```c
printf("%-10s|%5d|%#08x|%8.3f|%e\n", "total", 1600, 255, 3.14159, 31415.9);   // total     | 1600|0x0000ff|   3.142|3.141590e+04
```

`printRepeat(ch, n)` writes a character `n` times.

**Terminal**

| Function | Description |
|---|---|
| `printColor(ANSI_RED, "text")` | coloured text, plain when output is not a terminal. Colours: `ANSI_RED`, `ANSI_GREEN`, `ANSI_YELLOW`, `ANSI_BLUE`, `ANSI_MAGENTA`, `ANSI_CYAN`, `ANSI_GRAY`, `ANSI_BOLD`, `ANSI_RESET` |
| `clearScreen()`, `cursorTo(row, col)` | ANSI screen control |
| `isTerminal(fd)` | `true` if 0 / 1 / 2 is a terminal rather than a file or pipe |
| `ansiInit()` | enables escape codes on the Windows console (called automatically by the above) |

**Command line arguments** (`int main(int argc, char** argv)`)

`hasArg(argc, argv, "-v")`, `argIndex(argc, argv, flag)` (index or -1), `argValue(argc, argv, "-o", fallback)`
(the argument after the flag).

**Time**

`millis()` milliseconds counter (use differences), `sleepMs(ms)`.

**Strings and characters**

`strlen`, `streq(a, b)`, `strcmp(a, b)`, `strcpy(dst, src)`, `strcat(dst, src)`, `strdup(s)`,
`memcpy(dst, src, n)`, `memset(dst, value, n)`, `indexOf(s, c)`, `startsWith(s, prefix)`,
`intToStr(n, buf)`, `isDigit(c)`, `isAlpha(c)`, `isUpper(c)`, `isLower(c)`, `isSpace(c)`,
`toUpper(c)`, `toLower(c)`, `endsWith(s, suffix)`, `find(s, sub)`, `contains(s, sub)`,
`substr(s, start, len)`, `trim(s)`, `strUpper(s)`, `strLower(s)`, `streqi(a, b)`, `hexToStr(n, buf)`.

**Math and random numbers**

`abs(x)`, `min(a, b)`, `max(a, b)`, `srand(seed)`, `rand()` (0 … 2³¹−1, xorshift).

**Files** (same on Linux, Android and Windows)

| Function | Description |
|---|---|
| `int fileOpen(char* path, int mode)` | `FILE_READ`, `FILE_WRITE` (create/truncate) or `FILE_APPEND`; negative on error |
| `int fileRead(int h, char* buf, int n)` | bytes read, 0 at end of file |
| `int fileWrite(int h, char* buf, int n)` | bytes written |
| `void fileClose(int h)` | |
| `char* readFile(char* path)` | whole file as a NUL-terminated string on the heap, `null` on error |
| `bool writeFile(char* path, char* text)` | create/overwrite a file |

**Networking** is a separate module: `import net;` (built into the compiler, no files to install). See
[section 12a](#12a-networking).

**Environment and file system**

`getEnv(argc, argv, "NAME")` (value as a heap string, `null` if unset), `fileExists(path)`, `fileDelete(path)`,
`makeDir(path)`.

**Process and memory**

`exit(code)`, `alloc(n)` (zeroed heap memory, never freed).

### Text formatting

`printf`, `format`, `vformat`, `fprintf`/`sprintf`/`snprintf`/`dprintf`/`asprintf` (module `cstdio`) and the interpolated strings below all
use one formatter, `vformat` in `lib/std.a`:

    %[flags][width][.precision][length]conversion

| Part | Meaning |
|---|---|
| flags | `-` left-justify, `0` pad with zeros, `+` always a sign, space a space for positive numbers, `#` alternate form (`0x`, `0b`, a leading `0` for octal, the decimal point and the trailing zeros of `%g`) |
| width | digits, or `*` (the next value; a negative one means `-` and its absolute value). At most 100000000: a larger number, in the text or from a `*`, is cut to that (also the smallest `int`), so a hostile width cannot keep the program busy |
| precision | `.digits` or `.*`: minimum digits of integers, digits after the point for `%f` `%e`, significant digits for `%g`, maximum length of `%s`. At most 100000000 like the width, a negative `*` value means "none", and for `e E f F g G` it is **cut to 1800 digits** (`%.2000f` prints 1800 digits: a double has at most 767 significant ones, the rest would only be zeros) |
| length | `h` and `hh` cut an integer to 16 / 8 bits; `l ll z j t q L` are accepted and mean the 64 bits that every value has anyway |
| `d i` | signed decimal (also `-9223372036854775808`) |
| `u x X o b` | unsigned decimal, hex, octal, binary: a negative `int` shows its 64 bits |
| `c s p` | a character, text (`(null)` for a null pointer, precision cuts it), a pointer as `0x...` (`(nil)` for null) |
| `e E f F g G` | a double, **correctly rounded**: the exact decimal value of the binary number is computed with big numbers and rounded half to even, so `%.30f` of 0.1 prints the true digits, denormals, `1e300` and `5e-324` work, `-0.0` prints `-0.000000`, and `inf` / `nan` print as `inf` / `nan` (`INF` / `NAN` for the capital letters; the `0` flag does not zero-fill them, like C) |
| `v` | a double as the **shortest text that reads back as the same number** (`0.1`, `1e+22`, `1.5e-07`, `5e-324`, `100`), fixed notation when the exponent is from -4 to 15 (like Python's `repr`), no forced `.0`; the sign, width and `-` `0` `+` space flags work, the precision is ignored. (A name of this language, not of C.) |
| `%%` | a percent sign |

A specification that is not complete or not known (`%y`, `%5.2` at the end of the text) is printed as it is. Missing values are 0
(`(null)` for `%s`), extra values are ignored. The values are copied into an array first: up to 32 on the stack; a call with more uses one buffer
that is kept and only grows (so a loop of such calls does not use more memory with every call; a call that finds the buffer busy, from a signal handler or
a thread, takes a block of its own from `alloc`, which is never freed).
`format` and `vformat` never write more than `max - 1` characters and always end the text with a zero. Padding (a huge width) beyond the end of the buffer is
only counted, not stored one character at a time, so a width of 100000000 into a small buffer is instant; `vformat` still returns the length the whole text would have.

The conversions follow C. Where Python's `%` operator differs (`%#x` of 0 is `0`, not `0x0`; `%#o` is `017`, not `0o17`; `%.0d` of 0 prints nothing;
the `0` flag does not zero-fill `inf`), C is followed. The tests compare with both: `t326_format_python` has 3400 cases whose expected output Python
and glibc produced (`tests/gen/gen_format_test.py` writes it and can also write a big random stress test, `--stress N SEED PREFIX`).

**A double in `printf` is its bit pattern.** The language passes a `double` through `...` as the 64 bits it is made of, and
`%f %e %g %v` read them back, so `printf("%.2f", x)` is right for a `double x`. An `int` is *not* converted: `printf("%f", 3)` prints the
number whose bits are 3 (a denormal, `0.000000`), as in C it would be undefined; write `(double) n`. And `%d` with a `double` prints its bits:
cast to int first. (Interpolated strings know the types and convert for you.) A function that takes a `double` parameter needs no care:
`f(x)` converts the argument to the declared type as always.

**Size.** The exact float formatter is part of `vformat`, so every program that uses `printf` or `format` has about 14 KB more machine code than before (a hello world with one
`printf`: 24.7 KB of code, 10.8 KB before; the executable is 28.8 KB instead of 12.4 KB because the file is rounded up to 4 KB pages). A program that only uses `print` / `println` is not affected. There is no switch to leave the float code out: a program
may pass the bits of a double (`cmath`) to `%f` without ever mentioning the type `double`, so the compiler cannot tell that it is not needed.

**Speed.** The exact algorithm is simple, not the fastest: about 1 microsecond for `%f` of an ordinary number, 4 for `%v`, 7 for `1e300` and 28 for
`5e-324` (a number with 1074 digits), measured on x86-64 (a plain `%d` takes 100 nanoseconds). The code is integer only (base 10^9 limbs), so it needs no
floating point support and gives the same text on every target.

### String interpolation: `$"..."`

```c
int x = 42;
double pi = 3.14159265;
char* name = "bob";
println($"x = {x}, pi = {pi:.3f}, name = {name:-8}|, hex = {x:#x}, braces {{ }}");
//      x = 42, pi = 3.142, name = bob     |, hex = 0x2a, braces { }
char* s = $"{name} has {x * 2} items";               // any expression; nested strings are fine: {f("a")} {c ? "y" : "n"}
```

`$"text {expression} text {expression:spec} text"` is a text whose `{...}` parts are replaced by values. `{{` and `}}` are
braces, `\n` `\t` `\"` and the other escapes work as in a string, and a `%` in the text is just a percent sign. It is **lowered to the
library formatter**: the compiler builds the format text (`"x = %d, pi = %.3f, ..."`), pushes the values and calls `__interp`
(in `lib/std.a`), which is `vformat` twice (measure, then fill), so `$"..."` and `format` print exactly the same characters.

* **spec** is the text of a conversion without the `%`: flags, width, precision, length and, optionally, the conversion letter
  (`{x:5}` is `%5d`, `{x:x}` is `%x`, `{pi:10.2f}` is `%10.2f`, `{name:-10}` is `%-10s`). `*` is not allowed. **The parts have to come in
  this order**, as in `printf`: flags (`- + space # 0`), then the width, then `.precision`, then the length (`h hh l ll z j t L q`: one letter, or `hh` / `ll`), then
  the letter. Anything else is a compile error (`{x:5 d}`, `{x:ll d}`, `{x:hhhh5}`, `{x:5.5.5}` and a stray space: `{ x : 5 }` has a space after the 5). Note that a space
  right after the colon is the space *flag*: `{x: 5}` is `% 5d`.
* **Without a letter the type chooses it:** `double` is `v`, `bool` prints `true` / `false`, `char` is `c`, `uint64` is `u`, other integers are `d`,
  `char*` is `s`, other pointers and `func` are `p`. An integer with `e E f F g G v` is converted to double first (`{n:.2f}` prints `3.00` for 3; this is done with integer arithmetic, so it works in
  a program that never mentions `double`, and a `uint64` of 2^63 or more stays positive: `{big:.0f}` of 2^64-1 prints `18446744073709551616`),
  a double needs one of those letters (`{d:d}` is an error), `s` and `p` need a pointer. A comparison is an `int`: `{x > 3}` prints `1`; write
  `{x > 3 ? "yes" : "no"}`. Structs, classes, tuples and `void` cannot be formatted: use their members.
* **Surprises that follow from the types of the language:** `uint8` is the same type as `char`, so `$"{d}"` for a `uint8` prints the *character* (65 prints `A`):
  write `{d:d}` for the number. A character literal is an `int`, so `$"{'a'}"` prints `97` (a `char` variable prints `a`; `{'a':c}` does too). `#define` macros are not
  expanded inside the braces (the text of a string is never preprocessed): use a `const` or a function (`$"{N + 1}"` with `#define N 5` is `undeclared identifier 'N'`).
* **Lifetime:** the result is a `char*` from `alloc`, the memory of `new`: it lives until the program ends and is never freed. That is
  fine for messages and titles; a loop that builds millions of texts should use `format` into a buffer. (The cost of one interpolation is the
  text plus its terminating zero: `alloc(len + 1)`.)
* A string can have at most 253 `{...}` parts (and a call at most 253 values) on ARM64, RISC-V and LoongArch (`too many arguments in a call`: the stack
  adjustment of the call is a 12 bit immediate there); on x86-64 and Windows there is no such limit.
* The expression is parsed by the normal expression parser with the lexer moved inside the literal, so it can contain calls, members,
  indexing, conditions and lambdas. It cannot span lines (the whole literal is one line) and an interpolated string is only allowed inside functions.
* Widths and precisions are capped like in `printf` (100000000, see Text formatting); a huge width makes a huge text (the result is `alloc(len + 1)`).
* Errors: `an empty {}`, `a single } ... write }}`, `the } of an interpolated string is missing`, `bad format in an interpolated string`,
  `cannot be put into an interpolated string`, `a double needs one of the letters e E f F g G v`.

## 12a. Networking

`import net;` gives TCP over IPv4 on Linux, Android and Windows with identical code. Handles are
`int`s; functions return a negative number on failure.

```c
import net;

int main() {
    int s = net.listen(9000, 8);              // server: all interfaces, backlog 8
    int c = net.accept(s);                    // blocks until a client connects
    char line[256];
    net.recvLine(c, line, 256);               // one line, without the newline
    net.sendText(c, "echo: ");
    net.sendText(c, line);
    net.close(c);

    int h = net.connect("127.0.0.1", 80);     // client
    char* page = net.httpGet("93.184.216.34", 80, "/");
    return 0;
}
```

| Function | Description |
|---|---|
| `net.connect(host, port)` | connect to a server, returns a handle |
| `net.listen(port, backlog)` / `net.listenOn(host, port, backlog)` | start a server (`listen` binds `0.0.0.0`) |
| `net.accept(server)` | wait for a client, returns its handle |
| `net.send(h, buf, n)` | sends all `n` bytes, returns `n` |
| `net.sendText(h, text)` | sends a string, returns `true` on success |
| `net.recv(h, buf, max)` | bytes received, `0` when the peer closed |
| `net.recvLine(h, buf, max)` | one line (`\n` or `\r\n` removed), `-1` when closed |
| `net.close(h)` | close a socket |
| `net.httpGet(host, port, path)` | tiny HTTP/1.0 client, returns the body (plain HTTP only) |
| `net.parseIp(text)` | `"1.2.3.4"` to a number, `-1` if invalid |
| `net.resolve(host)` | an address, `"localhost"` or a **host name** to an IPv4 address, `-1` if unknown. `connect` calls it, so `net.connect("example.org", 80)` works |
| `net.setTimeout(h, ms)` | time limit for receiving and sending on a socket (`0` = wait forever); a timed out `recv` returns a negative number |
| `net.localPort(h)` | the port a socket is bound to |
| `net.udpSocket()` / `net.udpBind(port)` | a UDP socket / one bound to a port (`0` = pick a free one) |
| `net.sendTo(h, ip, port, buf, n)` | send one datagram |
| `net.recvFrom(h, buf, max, &ip, &port)` | receive one datagram and learn who sent it (`ip`, `port` may be `null`) |
| `net.dnsBuildQuery(name, id, buf)` / `net.dnsParseReply(buf, n, id)` | the DNS packets themselves |
| `net.setDns("8.8.8.8", 53)` | use this DNS server instead of the system's |
| `net.poll(handles, events, revents, n, ms)` | wait for several sockets at once (`net.READABLE`, `net.WRITABLE`; results also `net.FAILED`, `net.HUNGUP`); returns how many are ready, `0` on time out. `net.waitReadable(h, ms)` / `net.waitWritable(h, ms)` for one socket |
| `net.connectTimeout(host, port, ms)` | connect with a time limit |
| `net.connectStart(host, port)`, `net.connectDone(h)` | a connect that does not wait (the host name look-up apart): a non-blocking socket, then 1 made, 0 on its way, -1 failed |
| `net.setNonBlocking(h, on)`, `net.sendSome(h, buf, n)`, `net.recvSome(h, buf, max)`, `net.acceptSome(server)` | non-blocking sockets for event loops: `sendSome` returns the bytes taken (`0`: buffer full, `-1`: failed), `recvSome` the bytes (`0`: closed, `-2`: nothing now, `-1`: failed), `acceptSome` the next pending connection or a negative number; none of them ever waits. `net.poll` takes up to 1024 sockets |
| `net.setIdleHook(fn)` | `fn()` runs about every 2 ms while a blocking call waits for data: one thread can play both ends of a connection (see [NET.md](NET.md)) |
| `net.shutdown(h, how)` | `0` stop reading, `1` stop writing (the peer sees the end of the data), `2` both |
| `net.peer(h, &ip, &port)` / `net.localIp(h)` / `net.localPort(h)` | the addresses of a connection |
| `net.setNoDelay` / `setKeepAlive` / `setBroadcast` / `setReuse(h, on)` | socket options; `net.joinMulticast(h, group)` joins a multicast group |
| `net.hostName()` | the name of this computer |

Host names are resolved like this: on **Windows** by the system (`gethostbyname`); on **Linux and Android** from
`/etc/hosts`, then by a DNS query over UDP to the servers in `/etc/resolv.conf` (then `8.8.8.8` and `1.1.1.1`).
Limits: IPv4 only, no IPv6; calls block (use `setTimeout`, there is no `select`). TLS is the `tls` module: after `tls.wrap(fd, host, true)`
the same `net.send` / `net.recv` / `net.close` calls on that handle are encrypted (see [TLS.md](TLS.md)).
On Linux and Android the module uses socket system calls; on Windows it calls Winsock
(`ws2_32.dll`, started automatically) through the built-in `__winapi`.

### `http` - HTTP client and server

`import http;` builds HTTP/1.1 on top of `net`. Addresses can be `http://` or `https://` (TLS 1.3 with certificate checks, see
[TLS.md](TLS.md); `http.setVerify(false)` to skip the check); `http.serveTls(port, cfg, handler, n)` and `http.serveStaticTls`
serve over https.

```c
import http;
import net;

void hello(http.Request* q, int client) {              // the handler of http.serve
    char name[64];
    if (http.queryValue(q, "name", name, 64)) {
        char text[128];
        format(text, 128, "hello %s", name);
        http.respond(client, 200, "text/plain", text);
    } else {
        http.respond(client, 404, "text/plain", "who?");
    }
}

int main() {
    // client
    http.Response* r = http.get("http://example.org/index.html");     // follows redirects
    if (r == null) { println(http.error()); return 1; }
    printlnInt(r->status);  println(r->body);  println(r->header("Content-Type"));
    http.post("http://localhost:8080/items", "{\"id\":1}", "application/json");

    // server: answers 100 requests on port 8080 (0 = forever)
    http.serve(8080, hello, 100);
    return 0;
}
```

| Function | Description |
|---|---|
| `http.get(url)`, `http.post(url, body, contentType)`, `http.request(method, url, extraHeaders, body, bodyLen)` | one request, returns an `http.Response*` (`status`, `headers`, `body`, `bodyLen`, `header(name)`) or `null`; `http.error()` tells why |
| `http.parseUrl(url, u)` | splits a URL into an `http.Url` (`scheme host port path`) |
| `http.sendRequest(h, ...)`, `http.readResponse(h)` | the two halves of a request on a connection you made yourself. Bodies with `Content-Length`, `chunked` and "until closed" are all understood |
| `http.readRequest(h, q)` | server side: reads a request into an `http.Request` (`method path query version headers body bodyLen header(name)`) |
| `http.queryValue(q, "name", buf, max)` | a URL decoded query parameter |
| `http.respond(h, status, contentType, body)`, `http.respondBytes(...)` | send a response |
| `http.serve(port, handler, count)` | accept loop that calls `handler(request, client)` |
| `http.statusText(code)`, `http.headerOf(raw, name, buf, max)` | helpers |

## 12b. Built-in modules

These modules are written in A and built into the compiler. `import name;` makes them available, they add
code only to programs that import them, and a file of the same name next to your source takes precedence.

| Module | Contents |
|---|---|
| `math` | `gcd lcm pow powMod isqrt isPrime nextPrime factorial fibonacci binomial clamp sign mod floorDiv popcount ilog2 digitSum sum minOf maxOf randRange shuffle` (integers only) |
| `bigint` | arbitrary precision integers: class `BigInt`; `fromInt parse add sub mul mulSmall divSmall pow factorial fibonacci cmp negate`; `toString() digits() toInt()` |
| `decimal` | exact fixed point decimals (money): `parse format mul div rescale percentOf formatMoney` |
| `random` | class `Random` with its own seed: `next range nextBool chance shuffle pick token`; `clockSeed()` |
| `sort` | `sortInts(a, n)`, `sortStrings(a, n)`, `reverseInts`, `isSorted`, `binarySearch(a, n, key)` |
| `collections` | `IntList`, `StrList`, `StrMap` (string to int), `IntMap` (int to int), `IntSet`, `StrSet`, `IntQueue`, `IntHeap` (min-heap), `PriorityQueue` |
| `strings` | class `StringBuilder`; `concat repeat reverse count lastIndexOf replace padLeft padRight isBlank capitalize upper lower split join` |
| `regex` | a backtracking engine with Perl / Python semantics: `compile(pattern, flags)` gives a `Regex` (`search searchAdv matchAt matchFull groupIndex`, up to 32 groups, named groups, back references, lazy quantifiers, `\b \A \Z`, classes, look-ahead, `(?i) (?s) (?m)`, UTF-8 aware, a step limit); the simple functions `matches(pattern, text)`, `search(pattern, text, &len)`, `test`, `replaceAll`, `replaceGroups` (`$1`), `quote` still exist. Details in [AIDE.md](AIDE.md#8-regex) |
| `utf8` | `length decode encode isValid byteOffset toCodepoints fromCodepoints reverse` |
| `json` | `parse(text)`, `stringify(v)`, `pretty(v)`, builders `newObject newArray newInt newString newBool newNull`; class `Json` with `get at size keyAt set push detach dispose asInt asString asBool intOr stringOr boolOr` (values live on the malloc heap: `dispose()` frees a tree, `free(text)` the result of `stringify`) |
| `csv` | `parseLine(line, sep, out, max)`, `quote(field, sep)`, `joinLine(fields, n, sep)` |
| `path` | `join basename dirname extension stem withExtension isAbsolute normalize` |
| `os` | `getCwd rename fileSize listDir(path, out, max)` (plus `fileExists fileDelete makeDir` in the standard library) |
| `datetime` | `now() nowMillis() toUnix() dayOfWeek() isLeapYear() daysInMonth() weekdayName() monthName()` and class `DateTime` (UTC) |
| `encoding` | `base64Encode/Decode`, `hexEncode/Decode`, `urlEncode/Decode` |
| `hash` | `crc32 crc32Update adler32 fnv1a djb2 md5 sha1 sha256 sha384 sha512` (`...Raw` give the bytes), `hmac`, `digest` |
| `zlib` | `gzip gunzip compress decompress deflate inflate` (DEFLATE with hash chains, zlib and gzip containers, checksums verified); `deflateSync` (a sync flushed stream with a window limit) and `inflateEx` (preset dictionary, output limit against bombs, streams that end after any block) for permessage-deflate; `gunzipEx` and `decompressEx` (the containers with an output limit: use them for data from strangers) |
| `bits` | `popcount clz ctz log2 isPow2 nextPow2 mask rotl32 rotr32 rotl64 rotr64 bswap16/32/64 rev8..rev64 get set clear flip field insert signExtend fitsSigned fitsUnsigned udiv umod ucmp` |
| `bytebuf` | `getU16le getU32be getU64le ... putU32be ...`, classes `Buf` (`u8 u16be u32le u64be varint svarint cstr text bytes align patch32be`) and `Reader` (range checked, `bad` flag), `humanSize parseSize hex fromHex hexdump` |
| `algo` | `sortBy sortDesc lowerBound upperBound unique rotate nextPermutation kthSmallest partition maxSubarray lis editDistance lcsLength kmpFind sieve knapsack`, classes `UnionFind` and `Graph` (`bfs dfs dijkstra topological components`) |
| `arith` | `addOverflows checkedAdd satAdd clampBits ceilDiv roundDiv isqrt iroot gcd lcm extGcd modInverse mulMod powMod isPrime factorize totient binomial`, and the fraction struct `Rational` (`rat(1, 3) + rat(1, 6)` with operators) |
| `ds` | data structures with `dispose()` that really frees: `Deque RingBuffer ByteRing BinaryHeap PriorityQueue` (handles, decrease-key, merge), `OrderedMap OrderedSet OrderedTextMap OrderedTextSet` (AVL tree: floor / ceil / rank / select / range queries), `HashMap HashSet TextHashMap TextHashSet`, `Trie` (prefix and wildcard search), `DisjointSet BitSet Fenwick RangeFenwick SegTree` (lazy range updates), `IntervalSet LruCache TextLruCache BloomFilter CountMinSketch`; see [ALGO.md](ALGO.md) |
| `strx` | string algorithms: `Kmp Horspool RabinKarp AhoCorasick indexOf`, `levenshtein levenshteinMax osa damerau hamming jaro jaroWinkler diceBigrams lcs lcsLength longestCommonSubstring`, `LineDiff` (Myers diff, unified output) `splitLines`, `SuffixArray` (SA-IS), `longestPalindrome`, `FuzzyMatcher fuzzyScore` (quick open), `globMatch soundex naturalCompare naturalSort`; UTF-8 variants; see [ALGO.md](ALGO.md) |
| `rng` | random number generators with explicit state and exact sequences: `SplitMix64 Xoshiro256 Pcg32 Pcg64 Mt19937 ChaCha20Rng` (CSPRNG, system seeded) `system() systemSeed()`; on every generator `below uniformInt nextDouble normal exponential gamma beta poisson binomial geometric shuffle sample weighted uuid4`; `AliasTable ReservoirSampler`; NumPy's algorithms (except `binomial` with `n * min(p, 1 - p)` above 30, which is exact but a different algorithm); see [ALGO.md](ALGO.md) |
| `stats` | statistics: `sum mean variance stddev median quantile` (the nine Hyndman-Fan definitions) `quantiles iqr mad mode skewness kurtosis covariance correlation spearman kendall ranks`; `Welford Ema RollingStats movingAverage`; `Histogram histogramAuto` (NumPy's bin rules); `linearFit polyFit olsFit` (QR based, standard errors, p values, R squared, residuals); `erf erfc gamma lgamma digamma incGammaP incGammaQ incBeta` and the normal, Student t, chi-square, F, gamma, beta, exponential, uniform, lognormal, binomial and Poisson distributions (`Pdf Cdf Sf Quantile`); `ttestOneSample ttestTwoSample ttestPaired chiSquareGof chiSquareIndependence mannWhitney anovaOneWay varianceTest jarqueBera`; `meanCI proportionCI varianceCI bootstrapCI`; `autocorrelation ljungBox`; `kmeans`, `Pca`; see [ALGO.md](ALGO.md#stats---statistics-distributions-and-tests) |
| `matrix` | dense and sparse linear algebra on `double`: class `Matrix` (arithmetic, in place variants, `det rank cond inverse solve`), `LU` (partial pivoting, `rcond`), `Cholesky`, `QR` (Householder) and `lstsq`, `SymEigen` (Jacobi), `SVD` (one sided Jacobi, `pinv`), `SparseVector CsrMatrix CooBuilder cg`, `CMatrix` (complex); singular matrices give `ERR_SINGULAR`, never nonsense; see [ALGO.md](ALGO.md#matrix---dense-and-sparse-linear-algebra) |
| `optim` | numerical methods: `bisection brent newton secant newtonSystem`, `goldenSection brentMin nelderMead bfgs gradientDescent`, `trapezoid simpson romberg gaussKronrod gaussLegendre`, `rk4 Rk45`, `interpLinear Spline Barycentric Chebyshev`, `polyEval polyRoots polyFit` and the polynomial arithmetic, `fft FftPlan rfft convolve` (any length: radix 2 and Bluestein), `linprog` (simplex), `fibonacciD bernoulliD binomialD legendreP chebyshevT hermiteH` ...; callbacks are `func` values with a context pointer; see [ALGO.md](ALGO.md#optim---numerical-methods) |
| `gchart` | GUI widgets `Chart` (bar, line, area, pie), `Gauge`, `Switch`, `Rating` |
| `tar` | `Writer` (`add addDir finish`) and `Reader` (`next`, `name size isDir data`): POSIX ustar archives in memory |
| `ini` | `parse(text)`, `load(path)`; `Ini` has `get getInt getBool set remove has toString` |
| `cli` | class `ArgParser`: `addFlag addOption parse flag option optionInt positional positionalCount printHelp` (short, long, `--x=value`, combined `-abc`) |
| `log` | leveled logging with timestamps and colours: `debug info warn error` (+ `f` variants), `setLevel setFd setTimestamps` |
| `testing` | `assertEq assertStrEq check summary` for unit tests |
| `asys` | system layer for tools that must run on Linux, AOS (and mostly Windows): memory that can be freed (`alloc realloc free memInUse`), whole-file reading of regular files only, atomic writing (`AtomicFile`, `writeFileAtomic`), `stat`, directory listing, time, random bytes, child processes with pipes (`Process`): see [AIDE.md](AIDE.md#2-asys---the-system-layer) |
| `gcode` | the GUI widgets of the AIDE code editor (editor, explorer, tabs, find bar, output / problems, terminal pane, colour picker, theme editor, settings, dock, command palette) on top of `gui` / `guix`: see [GUI.md](GUI.md#the-code-editor-widgets-gcode) and `examples/gui/codedemo.a` |
| `acode`, `asyntax`, `atheme`, `aproject`, `afind`, `aidecore` | the editor core of AIDE, the A IDE: text `Buffer` and `Editor` with undo and multiple cursors; incremental syntax highlighting, symbols and completion; themes and settings; project tree, find in files, build and run jobs with diagnostics; search and replace; `aidecore`: the `.aide` project file, build plans, snippets, templates, recovery copies and sessions. No user interface: see [AIDE.md](AIDE.md) |
| `clib` (and `cctype climits cerrno cassert cstring cstdlib cstdio ctime cunistd cmath cfloat ccomplex clocale cwchar`) | the C standard library, see [12c](#12c-the-c-library) and [CLIB.md](CLIB.md) |
| `term`, `tscreen`, `tui`, `tuix` | terminal user interfaces: keys, mouse and capabilities (`term`), cells, colours and the diff renderer (`tscreen`), widgets, menus, dialogs and the application loop (`tui`), tree, table, text pane, file / colour dialogs and the command palette (`tuix`); see [TUI.md](TUI.md) |
| `net` | TCP / UDP networking and DNS, see [12a](#12a-networking) |
| `http` | HTTP/1.1 client and server, see [12a](#12a-networking) |
| `netaddr`, `packet`, `netif`, `dns`, `conn`, `websocket`, `netutil`, `rawnet` | addresses, packets (ARP, IP, ICMP, UDP, TCP, pcap), interfaces / ARP table / routes / connections, DNS records, buffered connections and a poller, WebSocket, ping / Wake-on-LAN / NTP, raw frames: see [12e](#12e-the-networking-modules) |
| `cpu`, `thread` | atomics, barriers, timers, CPU identification, threads: see [12f](#12f-the-processor-cpu-and-thread) |
| `fixed`, `nn`, `codec` | fixed-point numbers, neural networks, text / binary / image converters, see [12d](#12d-fixed-point-numbers-neural-networks-and-converters) |

```c
import collections;
import sort;
import hash;

int main() {
    collections.IntList* list = new collections.IntList();
    list->push(30); list->push(10); list->push(20);
    sort.sortInts(list->items(), list->size());          // 10 20 30
    collections.StrMap ages;                              // objects can live on the stack too
    ages.put("ann", 31);
    println(hash.sha256("abc", 3));                       // ba7816bf...
    return ages.get("ann", 0);
}
```

Notes: collections never free memory (see section 11), `StrMap` copies its keys, out-of-range
`IntList.get` returns 0, and iteration over a map goes through its slots
(`for (int s = 0; s < m.capacity(); s++) if (m.keyAt(s) != null) ...`).

## 12d. Fixed-point numbers, neural networks and converters

A has no `float` type, so the AI modules run on **fixed-point numbers**: an `int` that holds the value times
2<sup>20</sup> (`fixed.ONE` is 1.0, resolution about 0.000001, products must stay below ±2048). They are
integer-only, so every platform and CPU computes exactly the same numbers.

```c
import fixed;
int a = fixed.fromText("2.5");   int b = fixed.fromInt(3);
fixed.putln(fixed.mul(a, b), 3);                              // 7.500
```

`fixed`: `ONE FB HALF LN2 PI E`; `fromInt toInt ratio fromParts fromText toText put putln`; `mul div abs min max clamp sign floor round
sqrt exp log pow sin cos sigmoid tanh relu`; random numbers `seed next rand randRange gauss`.

### `nn` - neural networks

`import nn;` - all vectors and matrices are plain `int` arrays of fixed-point numbers.

| Class | Kind |
|---|---|
| `nn.Perceptron(n)` | one neuron with a step output: `train fit predict` |
| `nn.Network(count, sizes, hiddenAct, outAct)` | multi-layer feed-forward network (MLP) with back-propagation and momentum. Activations `ACT_LINEAR ACT_SIGMOID ACT_TANH ACT_RELU ACT_LEAKY ACT_SOFTMAX`, loss `LOSS_MSE` / `LOSS_CE`. `forward predict train trainEpoch fit evaluate accuracy save load parameters` |
| `nn.Autoencoder(inputs, hidden, code)` | squeezes data into a short code: `fit train encode decode reconstruct` |
| `nn.Hopfield(n)` | associative memory for ±1 patterns: `store recall energy` |
| `nn.SOM(w, h, dim)` | self-organizing (Kohonen) map: `fit train bmu quantizationError` |
| `nn.Elman(in, hidden, out)` | simple recurrent network: `step run trainSequence resetState` (back-propagation through time) |
| `nn.LSTM(in, hidden, out)` | long short-term memory network with the same methods as `Elman` |
| `nn.ConvNet(w, h, filters, ksize, classes)` | convolution → relu → 2x2 max-pool → dense softmax: `forward predict train fit accuracy` |

Helpers: `nn.vec(n)`, `nn.argmax`, `nn.softmax`, `nn.mseLoss`, `nn.ceLoss`.

```c
import nn;
import fixed;

int main() {
    int ONE = fixed.ONE;
    int sizes[3]; sizes[0] = 2; sizes[1] = 4; sizes[2] = 1;
    nn.Network* net = new nn.Network(3, sizes, nn.ACT_TANH, nn.ACT_SIGMOID);
    int x[8] = ...;                                   // XOR: four samples of two numbers
    net->fit(x, targets, 4, 3000, fixed.fromText("0.5"), 0);
    int* y = net->forward(&x[2]);                     // y[0] is about 1.0
}
```

### `codec` - text, binary and image converters

`import codec;` converts between text, binary and pictures, and produces the vectors the networks want.

| Group | Functions |
|---|---|
| text ↔ binary | `textToBinary(text, sep)` `"Hi"` → `"01001000 01101001"`, `binaryToText`, `bytesToBinary`, `binaryToBytes`, `intToBinary`, `binaryToInt`, `bytesToBits`, `bitsToBytes` |
| image ↔ binary | `imageToBinary(img, threshold)` (rows of `0`/`1`, `1` = dark), `binaryToImage(text)`, `imageToBits`, `bitsToImage`, `imageToBytes`, `bytesToImage`, `packBits`, `unpackBits` |
| text ↔ image | `textToImage(text, scale)` draws text with a built-in 5x7 font; `imageToText(img, scale)` reads it back (scale `0` = detect; noisy pictures are fine); `imageToTextWith(img, scale, recogniser)` lets **your network** recognise each character |
| for networks | `textToVector`, `vectorToText`, `bitsToVector`, `vectorToBits`, `bitsToSigns`, `signsToBits` (Hopfield), `oneHot`, `fromOneHot`, `imageToVector`, `vectorToImage`, `glyphVector`, `glyphChar`, `fontSet(chars, x, t)` (training data for a character recogniser) |
| files | `writePgm readPgm writePbm readPbm writeBmp readBmp` (BMP reads 1, 8, 24 and 32 bit) |
| display | `toAscii(img, step)` |

A `codec.Image` has `w`, `h` and one byte per pixel in `px` (0 = black); methods `get set fill copy crop scaleUp resize invert threshold`.

```c
codec.Image* page = codec.textToImage("CAFE 2024", 3);        // text -> picture
println(codec.imageToText(page, 3));                          // picture -> text
// let a trained network read it: int recognise(int* glyph) { return alphabet[net->predict(glyph)]; }
println(codec.imageToTextWith(page, 3, recognise));
```

## 12g. Graphics, windows and a display server

`gfx` (software 2D graphics with antialiased fonts), `gui` (client library and widgets), `guix` (menus, combo boxes, tabs,
scroll views, tables, trees, dialogs, ...), `gimg` (PNG/BMP/PPM images), `wsrv` (display server), `wvnc` / `wfb` (VNC and Linux framebuffer backends), `adp` (the
protocol), `glock` (screen locker), `gterm` (terminal emulator) and `dm` + `syscrypt` (display manager and `$6$` password hashes) make a complete
graphical stack in A. See [GUI.md](GUI.md).

```c
import gui;
int clicked(int self) { println("clicked"); return 0; }
int main() {
    gui.Display* d = gui.connect(null);              // ADISPLAY=0 -> 127.0.0.1:7000
    gui.Window* w = d->createWindow("Hello", 280, 120, 0);
    gui.Box* col = gui.vbox(10, 14);
    gui.Button* b = new gui.Button("Click me");
    b->onClick = clicked;
    col->add(b);
    w->setRoot(col);
    d->run();
    return 0;
}
```

## 12f. The processor: `cpu` and `thread`

`import cpu;` is built on `asm` blocks and works the same on x86-64, ARM64, RISC-V 64 and LoongArch64:

| Function | Description |
|---|---|
| `cpu.cycles()` | a monotonic counter (cycles on x86-64, the fixed rate system timer elsewhere) |
| `cpu.pause()`, `cpu.fence()` | spin-loop hint, full memory barrier |
| `cpu.atomicAdd(&n, v)` `atomicSub` `atomicInc` `atomicDec` | atomic update, returns the **old** value |
| `cpu.atomicSwap(&n, v)`, `cpu.atomicCas(&n, expected, desired)` | exchange / compare-and-swap, return the old value |
| `cpu.atomicLoad(&n)`, `cpu.atomicStore(&n, v)` | with memory barriers |
| `cpu.lock(&flag)`, `unlock`, `tryLock` | a spin lock on an `int` (0 = free) |
| `cpu.archName()`, `cpu.arch()` | which CPU the program was built for |
| `cpu.cpuid(leaf, sub, reg)`, `cpu.vendor()`, `cpu.brand()` | x86-64 CPU identification (empty / 0 on other CPUs) |
| `cpu.hwcap()`, `cpu.hwcap2()` | the capability bits the Linux / Android kernel reports |

`import thread;` starts real operating system threads (the `clone` system call, started by an asm block) on Linux and Android:

```c
import thread;
import cpu;

int counter;
int worker(int n) {                              // int function(int)
    for (int i = 0; i < 1000; i++) cpu.atomicAdd(&counter, 1);
    return n * 10;
}

int main() {
    thread.Thread* a = thread.spawn(worker, 1);
    thread.Thread* b = thread.spawn(worker, 2);
    printlnInt(thread.join(a) + thread.join(b));   // 30
    printlnInt(counter);                           // 2000
    thread.parallelFor(1000, body, 4);             // body(i) for i = 0 .. 999 on 4 threads
}
```

`thread.spawn(fn, arg)`, `thread.join(t)`, `thread.finished(t)`, `thread.parallelFor(n, body, workers)` (0 = one per processor),
`thread.cpuCount()`, `thread.currentId()`, `thread.yield()`, `thread.supported()`.
**The runtime of A is not thread safe:** `alloc` / `new`, printing and the file functions must not be used from several threads at the
same time (guard them with `cpu.lock`); compute into arrays or counters and print from the main thread. On Windows `spawn` runs the
function at once in the calling thread (`supported()` is false), so programs give the same results there.

## 12e. The networking modules

The modules below are layered on `net` and work on Linux, Android and Windows (where a feature needs the
operating system it says so). The packet-level modules (`netaddr`, `packet`) are pure computation and work everywhere.

| Module | What it is |
|---|---|
| `netaddr` | addresses and numbers: `htons htonl ntohs ntohl`; IPv4 `ipFromBytes ipParse ipToText isPrivate isLoopback isMulticast isLinkLocal ipClass reverseName`; subnets `maskFromPrefix prefixFromMask network broadcast hostCount firstHost lastHost inSubnet parseCidr` (`"192.168.1.77/26"`); MAC `macParse macToText macIsBroadcast macIsMulticast macRandom`; IPv6 `ip6Parse ip6ToText` (with `::`), `ip6IsLoopback ip6FromV4 ip6ToV4`; `serviceName(443)` = `"https"`, `servicePort("ssh")`, `isHostname`, `checksum` (RFC 1071) |
| `packet` | build and read packets with correct checksums: `ethBuild/ethParse` (VLAN tags too), ARP `arpBuild arpParse arpRequestFrame arpReplyFrame`, IPv4 `ipBuild ipParse`, ICMP `icmpEcho icmpParse`, UDP `udpBuild udpParse udpChecksumOk`, TCP `tcpBuild tcpParse tcpChecksumOk` (flags `TCP_SYN TCP_ACK ...`, MSS option); `describe(frame, n)` prints one line like tcpdump, `hexdump`; `PcapWriter` / `PcapReader` for `.pcap` files that Wireshark opens |
| `netif` | what the system knows (ifconfig, `arp -a`, route, netstat): `interfaceCount/interfaceAt/findInterface/localAddress` (name, `ip`, `mask`, `mac`, `mtu`, up/loopback, byte counters), `arpCount/arpAt/arpLookup`, `routeCount/routeAt/defaultGateway`, `connectionCount/connectionAt/stateName` (open TCP and UDP sockets), `dnsServers`; the text parsers `parseNetDev parseArp parseRoutes parseSockets`. Linux and Android read `/proc` and ask the kernel; Windows uses `iphlpapi.dll` |
| `dns` | DNS with record types `A NS CNAME SOA PTR MX TXT AAAA SRV`: `query(name, type)` then `recordAt(i)`, `recordText`, `lookupA`, `reverse(ip)`, `setServer`; packet functions `buildQuery parseReply buildReply`, and `startQuery` / `finishQuery` for programs that run a DNS server themselves |
| `conn` | buffered connections: `conn.open(host, port, ms)` gives a `Connection` with `readLine readExact read readByte write writeLine flush close peer`; `Listener(port)` with `accept(ms)`; `Poller` (`add wait readyTag`) serves many clients in one thread (see `examples/chat_server.a`); a connection gives its buffers back on `close()` |
| `http` | HTTP client and server (section 12a) plus `basicAuth`, `postForm`, `download`, `mimeType`, `serveFile`, `serveStatic(port, dir, count)`, `setCompression(on)` (asks for gzip/deflate; compressed bodies are always unpacked) and `respondGzip` |
| `websocket` | RFC 6455 and RFC 7692 ([NET.md](NET.md)): `connect` / `connectWith(url, options)` for `ws://` and `wss://` (certificate checked), `accept` / `acceptTls` / `acceptWith` for servers (subprotocols, Origin policy, request headers), class `WebSocket`: `sendText sendBinary ping closeWith receiveMessage waitMessage`, fragments (`beginMessage sendFragment endMessage`, `setFragmentSize`, `setStreamHandler`), keepalive, permessage-deflate with the bomb limit, strict frame, UTF-8 and close code checks (1002 1007 1009 1011), non-blocking use (`fd pump takeMessage flush`) and a state machine without I/O (`feed outData outConsumed`); the frame functions `buildFrame parseHeader unmask acceptKey` |
| `wshub` | a poll based WebSocket server for many clients in one thread: `Hub` (`listen listenTls poll run shutdown`), callbacks `onOpen onMessage onClose onHttp onUpgrade`, `sendText sendBinary broadcast publish`, rooms (`join leave`), send queues with a byte limit and eviction of slow readers, idle / ping / handshake timeouts, `maxClients`, statistics, `/healthz`, static files and an `httpx.Router` on the HTTP side, event streams |
| `sse` | Server-Sent Events: `eventText comment begin send startResponse`, `Parser` (feed bytes, take events), `Client` (`sse.connect(url)`) with reconnect and `Last-Event-ID` |
| `httpx` | HTTP toolkit: `Client` (redirects with the 301 / 302 / 303 / 307 / 308 rules, `CookieJar`, keep-alive, retries with backoff, per-phase timeouts, `stream`, `downloadTo` with resume, `getRange`, `postMultipart`, chunked uploads, gzip), `RequestParser`, `Request`, `Response`, `Router` (parameters, wildcards, middleware), `serveFile` (ETag, If-None-Match, If-Modified-Since, Range), `Cors`, `checkBasic`, `bearerToken`, `Multipart`, `parseMultipart`, `Headers`, `parseUrl`, `resolveUrl`, HTTP dates; `newClient` / `newCookieJar` / `newMultipart` make objects that `dispose()` frees completely |
| `jsonrpc` | JSON-RPC 2.0: `Dispatcher` (methods, notifications, batches, error codes), `Client` over framed streams, HTTP and WebSocket (`dispose()` frees it), `Batch`, `serveStream`, `httpHandler`, `hubMessage` |
| `netio` | the byte queue and the client link under the messaging modules ([NET.md](NET.md)): `Queue` (`add addByte consume data pending max overflow`), `Link` (`open(host, port, ms, tls, verify) send recv waitReadable flush close dispose`, plain or TLS, non-blocking once open; `openStart` / `openStep` / `opening` open it without ever waiting; `startTls` turns an open plain link into a TLS client (STARTTLS), `adopt` takes an accepted socket, plain or as TLS client or server, `finish` waits for the handshake), `newLink()` |
| `netsrv` | a poll based TCP / TLS / UDP server core: `Server` (`listen listenTls listenOn addUdp poll run shutdown close kill killAll`, callbacks `onOpen onData onClose onTick onDatagram onResume onWatch`, backpressure with `pause`, `startTls(conn, cfg)` for STARTTLS and AUTH TLS, `watch(fd, events, tag)` / `unwatch` to put your own sockets into the poll set, `wake()` so that the next `poll()` does not wait: long jobs in slices), `Conn` (`out` queue, `user`, `closeReason`), limits `maxConns maxPerIp maxOut handshakeTimeoutMs idleTimeoutMs stallTimeoutMs`, statistics |
| `netline` | line plumbing for the mail and file transfer modules ([NET.md](NET.md)): `Conn` (a client connection with a read buffer: `readLine readBytes readSome writeLine write readReply startTls`, time outs, limits, a transcript), `Reply` (a reply of one or more lines: SMTP and FTP styles, enhanced status codes), `Lines` (the server side: cuts a byte stream at CRLF only, bounded, a too long line is dropped while it arrives) |
| `mail` | Internet messages and MIME ([NET.md](NET.md)): `Message` (build: `from to cc bcc subject text html attach attachInline attachMessage header build recipients`), `parse` into a `Part` tree (headers, decoded bodies, charset conversion to UTF-8, attachments, `firstText`, `findContentId`, defects, limits), `serialize`, `Headers`, `foldHeader`, RFC 2047 `encodeWords` / `decodeWords`, addresses (`parseAddressList`, `formatAddress`), RFC 2231 `parseParams`, `formatDate` / `parseDate`, `newMessageId`, `base64Encode` / `base64Decode`, `qpEncode` / `qpDecode`, `toUtf8` / `utf8ToLatin1`, `safeFilename` |
| `smtp` | an SMTP client ([NET.md](NET.md)): `connect("smtp://user:pw@host:587")` / `smtps://`, `Client` (`send(from, rcpts, n, data, len)` with a `Result` that has a code for every recipient, `sendMessage`, `noop quit`), EHLO, STARTTLS, AUTH CRAM-MD5 / PLAIN / LOGIN (never in the clear), SIZE, 8BITMIME, PIPELINING, dot-stuffing, per command time outs, `Options` |
| `smtpd` | an SMTP server, a mailbox sink for tests and AOS ([NET.md](NET.md)): `Server` (`listen listenTls poll run`) on `Core` (`addLocalDomain addUser`, hooks `rcptHook deliverHook authHook`, `maildir`, STARTTLS, AUTH, `requireTls`, size / recipient / line / rate / buffer limits; not an open relay by default); the core without sockets (`open feed closeSession`) |
| `ftp` | an FTP client ([NET.md](NET.md)): `connect("ftp://user:pw@host")` / `ftps://`, `Client` (`cwd pwd mkd rmd dele rename size mdtm list nlst listEntries retrieveAll download upload store append storeWith retrieveWith rest type`), EPSV / PASV / EPRT / PORT, AUTH TLS with PBSZ and PROT P, ASCII and binary, resume, `Entry` / `parseListing` (Unix, DOS and MLSD listings), `safeName`, time outs, limits |
| `ftpd` | an FTP server ([NET.md](NET.md)): `Server` (`addUser addAnonymous listen listenTls poll run`), a jail per user (`normalizePath`, `resolve`: symbolic links end a lookup), rights `P_READ P_LIST P_WRITE P_DELETE P_RENAME`, passive and active (no bounce), AUTH TLS and implicit TLS with the data connection order of vsftpd (150, then the handshake; works with Python's `ftplib` and curl), `requireTls requireDataTls`, REST, ASCII mode, limits and time outs (a listing over `maxList` is refused with 451) |
| `pop3` | a POP3 client ([NET.md](NET.md)): `connect("pop3://user:pw@host")` / `pop3s://`, `Client` (`count size uidl retr top dele reset noop quit`), STLS, APOP, USER / PASS only on TLS unless allowed, limits |
| `pop3d` | a POP3 server for a Maildir ([NET.md](NET.md)): `Server` (`addUser listen listenTls poll run`), USER / PASS / APOP / STAT / LIST / UIDL / RETR / TOP / DELE / RSET / QUIT / CAPA / STLS, messages streamed in blocks, the sizes at the login counted in slices (the other clients are served meanwhile), deletions at QUIT |
| `mqtt` | MQTT 3.1.1 client and codec ([NET.md](NET.md)): `connect("mqtt://user:pw@host:1883")` / `mqtts://`, `Client` (`publish publishWait subscribe subscribeWait unsubscribe waitMessage next poll flushAll disconnect`, callbacks, QoS 0 / 1 / 2 with DUP and resend, persistent sessions, will, keep-alive, `autoReconnect` with resubscribe, queue limits), `Options`, `Message`; the codec `Parser Packet put...` and `topicMatches validTopicFilter validTopicName validUtf8` |
| `mqttd` | an MQTT broker: `Server` (`listen listenTls poll run`) on `Broker` (`addUser authHook aclHook publish`, a topic tree with wildcards, retained messages, QoS 0 / 1 / 2 to subscribers, persistent sessions that belong to their user, wills checked like a PUBLISH, takeover, `$SYS` counters, limits for clients, packets, queues, subscriptions, retained messages (count and bytes), sessions); the core without sockets (`open feed closed tick`) |
| `redis` | a Redis client (RESP2) and the codec ([NET.md](NET.md)): `connect("redis://:pw@host:6379/2")` / `rediss://`, `Client` (`call callv` and helpers for strings, lists, hashes, sets, sorted sets, `multi exec discard`, time outs, reconnect with AUTH / SELECT), `Reply` (all types, binary safe), `pipeline(c)`, `pubsub(c)`; `ReplyParser CmdParser put...` with limits |
| `redisd` | a small Redis server: `Server` (`listen listenTls poll run`) on `Store` (strings with expiry, lists, hashes, sets, sorted sets, 16 databases, pub/sub, MULTI / EXEC, AUTH, KEYS globs, INFO; limits `maxBulk maxArgs maxMemory maxInput maxQueued maxSubs outHigh maxReply`, backpressure for clients that pipeline big replies; the buffer of a command grows with the bytes that arrive; an active expiry sweep; a secret hash seed); the core without sockets (`open feed resume`) |
| `syslog` | syslog messages and a sender ([NET.md](NET.md)): `build5424 build3164 parse buildSd sdParam parseTime5424 formatTime5424 formatTime3164`, the names of facilities and severities, `Message`, `Sender` (`newSender("udp:// tcp:// tls://host")`, octet counting or newline framing, queue limits, a connection that is made without waiting (`pump`), reconnect, a cut frame is sent again whole) |
| `syslogd` | a syslog collector: `Server` (`listenUdp listenTcp listenTls poll run`) on `Collector` (parsing, `Filter` by facility / severity / program / host / regex (with a step limit, `regexSteps`), `FileSink` with size based rotation, `Ring`, forwarding, line formats that cannot be forged, statistics), `FrameParser` for TCP streams; forwarding connections that are made without waiting (`pumpForwards`) |
| `netutil` | `ping(host, ms)` (ICMP: -1 no answer, -2 not allowed), `tcpPing`, `portOpen`, `wakeOnLan("aa:bb:..")`, `ntpTime(server)` |
| `rawnet` | raw Ethernet frames (Linux and Android, needs root / CAP_NET_RAW): `open("eth0") send recv`, `arping(interface, ip, ms, mac)`, `capture(interface, "dump.pcap", count, ms)` |

```c
import netif;  import netaddr;  import conn;  import websocket;

char mac[6];
if (netif.arpLookup(netaddr.ipParse("192.168.1.1"), mac)) println(netaddr.macToText(mac));    // the system's ARP cache

conn.Connection* c = conn.open("example.org", 80, 5000);
c->writeLine("GET / HTTP/1.0"); c->writeLine(""); c->flush();
char line[256];
while (c->readLine(line, 256) >= 0) println(line);

websocket.WebSocket* ws = websocket.connect("ws://localhost:8081/");
ws->sendText("hello");
```

Limits: IPv4 only for sockets (IPv6 addresses can be parsed and printed), no TCP implementation of your own
(`packet` builds the segments; `rawnet` can send them on Linux).

## 12c. The C library

`import clib;` provides the C standard library with its C names and behaviour (`<ctype.h> <errno.h> <limits.h> <locale.h>
<math.h> <setjmp.h> <signal.h> <stdio.h> <stdlib.h> <string.h> <time.h> <wchar.h>` and parts of `<unistd.h>`,
`<sys/stat.h>`, `<dirent.h>`): `malloc free`, `fopen fgets fprintf sscanf popen`, `strtol getenv system qsort`,
`strstr strtok memmove`, `time localtime strftime mktime`, `stat opendir getopt`, `<complex.h>`, and all of `<math.h>` — `sqrt sin cos pow exp
log erf tgamma ...` with **correctly rounded** results — and more. The modules (`cstring`, `cstdio`, `cmath` ...) can also be
imported one at a time. A has no floating point types, so a `double` is an `int` holding the IEEE 754 bit pattern and the
operations are functions (`dadd`, `dmul`, `sqrt`), printed with `printfd("%.3f", x)`. Everything is documented in
[CLIB.md](CLIB.md), including the places where A differs from C.

```c
import clib;

int main() {
    int x = sqrt(dlit("2"));                       // 1.4142135623730951
    printfd("%.17g %s\n", x, strerror(ENOENT));
    FILE* f = fopen("data.txt", "r");
    if (f == null) { perror("data.txt"); return 1; }
    char line[100];
    while (fgets(line, 100, f) != null) { fputs(line, stdout); }
    fclose(f);
    return 0;
}
```

## 13. Built-in runtime functions

These are provided by the compiler for the target platform; the standard library is built on them.
They are plain functions with a leading `__`.

| Function | Description |
|---|---|
| `__write(fd, buf, n)` | write to a file descriptor (0 = stdin, 1 = stdout, 2 = stderr; other values are handles from `__open`) |
| `__read(fd, buf, n)` | read |
| `__open(path, mode)` / `__close(h)` | files; `mode` is 0 read, 1 write, 2 append |
| `__exit(code)` | terminate the process |
| `__syscall(nr, a1, …, a6)` | raw system call (Linux and Android only; numbers differ between x86-64 and ARM64) |
| `__winapi(slot, a1, a2, a3, a4)` | call an imported Windows function by import-table slot (returns -1 elsewhere); used by `net` and the C library |
| `__winapix(slot, a1, …, a10)` | the same with up to ten arguments |
| `setjmp(buf)` / `longjmp(buf, value)` | non-local jump: `buf` is an array of 4 ints (`int env[4];`); `setjmp` returns 0, `longjmp` makes it return again with `value` (1 if 0). The frame that called `setjmp` must still be active |
| `__OS`, `__ARCH` | predefined constants: OS 0 Linux, 1 Windows, 2 Android; architecture 0 x86-64, 1 ARM64 |
| `__cmdline()` | the Windows command line (used to build `argv`; returns `null` elsewhere) |

## 14. Compile errors

The compiler stops at the first error and prints the position, the message, the source line and a
caret:

```
prog.a:3: error: expected ';'
      return x;
      ^
```

Typical messages: `undeclared identifier 'x'` (with `(did you mean 'y'?)` when a declared name differs by one letter, two swapped
letters or the case: `undeclared identifier 'cuont' (did you mean 'count'?)`), `wrong number of arguments in call`,
`member is private to its class 'balance'`, `access to private declaration 'helper'`,
`undefined function 'f'`, `left side of assignment is not assignable`,
`functions cannot return a struct by value, return a pointer`; for the second tier of the language see the sections on `var`,
tuples, lambdas and `$"..."` (every message is listed there with the situation that makes it).
The process exit code is 1; on success it is 0.

## 15. Differences from C

* Classes with methods, constructors and `public` / `private`; modules (`import`) as well as the C-style `#include`.
* `int` is 64-bit; `char` is unsigned; `bool` is a real type. The sized types `int8` ... `uint64` exist, `short` / `long` / `unsigned` do not change the size.
* All variables start zeroed; `new` returns zeroed memory; `new` has no `free` (`malloc` / `free` come with `cstdlib`).
* Functions may be used before their definition without prototypes.
* `const NAME = value;` declares a compile-time constant.
* Unsigned arithmetic only through `uint64` (and the narrower unsigned types), no bit-fields. Function pointers exist as the type `func`; parameters can have default values.
* Structs can be passed and returned by value (a hidden copy), `typedef`, `union`, `static` locals, default values (also text) and
  variadic functions (`...` with `va_arg`) exist; bit-fields do not. A C-style preprocessor (`#define`, `#include`, `#if` ...) is built in, and units can be compiled separately and linked (`ac -c`).
* `switch` labels must be constant expressions (like C); a switch can also be on text, a case can have several labels and `lo..hi` ranges, and duplicate labels are errors.
* `foreach`, labeled `break` / `continue`, `static_assert`, `||=` `&&=` `??=`, abstract classes, `override`, `final`, static class members and `is` / `as` exist.
* `var x = expr;`, tuples and multiple results (`(int, int) f()`, `(a, b) = (b, a)`), lambdas (`(a, b) => a + b`), `$"..."` interpolated strings, `printf`
  with any number of values and exact `%f %e %g` exist.
