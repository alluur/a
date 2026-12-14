# A Language for Acode

Syntax highlighting and editing support for **A**, the systems language from
<https://github.com/alluur/a>.

## What you get

- Files ending in **`.a`** (source) and **`.am`** (module files) open in the **A** mode
  automatically.
- Highlighting for keywords, types, `true`/`false`/`null`, the standard library and
  compiler intrinsics (`__write`, `__syscall` …), numbers (`0xFF`, `0b1010`, `1_000`,
  `3.14`), strings and chars (with escapes), single-quoted strings such as
  `a_import('file.am')`, comments (`//`, `/* */`), preprocessor lines
  (`#define`, `#include`, `#if` …), and `class` / `struct` / `enum` / `a_module` names.
- Interpolated strings `$"x = {x}, pi = {pi:.3f}"` — code inside `{ }` is highlighted
  as code, `{{` is a literal brace.
- `#if 0 … #endif` blocks are shown as comments (the compiler skips them).
- Line comment toggling with `//`, block comments `/* */`, auto-closing brackets and
  quotes, and automatic indentation after `{`, `(` and `[`.

Colours come from your Acode theme.

## Compatibility

- **Current Acode (CodeMirror 6):** registered through `editorLanguages`.
- **Older Ace based Acode:** falls back to an equivalent Ace mode via `aceModes`.

## Installing

Install from the Acode plugin store, or from a zip:
*Settings → Plugins → ＋ → pick `acode-a-language-1-release.zip`*.

## Source and tests

Part of the A repository: `editors/acode/`. `npm install && npm test` runs the
tokenizer over every `.a` / `.am` file in the repository.
