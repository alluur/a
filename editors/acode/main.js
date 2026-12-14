/*
 * A language support for Acode
 *
 * Syntax highlighting, comment toggling, bracket closing and auto-indent for
 * the A programming language (https://github.com/alluur/a), source files
 * `.a` and module files `.am`.
 *
 * Acode >= 1.11 uses CodeMirror 6: the language is registered through
 * `editorLanguages` as a StreamLanguage. Older, Ace based Acode builds get an
 * equivalent Ace mode through `aceModes`. Both are generated from the single
 * word table below, so the two can never drift apart.
 *
 * The tokenizer (`createTokenizer`) has no dependency on Acode, CodeMirror or
 * Ace, which is what lets test/test.js run it under plain Node.
 */

(function (root) {
  "use strict";

  const PLUGIN_ID = "fi.aytict.a-language";
  const MODE_NAME = "a";
  const MODE_CAPTION = "A";
  const EXTENSIONS = ["a", "am"];

  // ------------------------------------------------------------------ words
  // Source of truth: editors/vim/syntax/a.vim and docs/LANGUAGE.md of A.
  const w = (s) => s.split(/\s+/).filter(Boolean);

  const WORDS = {
    // control flow, declarations, modifiers, word operators
    keyword: w(`
      if else switch case default while do for foreach in rev break continue
      return goto defer struct class enum union typedef const static extern
      asm public private protected virtual abstract override final
      module import a_module a_import new sizeof is as static_assert
      and or not xor this super`),
    // built-in types
    type: w(`
      int long char byte bool void func var double float
      int8 int16 int32 int64 uint8 uint16 uint32 uint64
      size_t ssize_t intptr_t uintptr_t ptrdiff_t`),
    // literals / constants
    atom: w(`
      true false null NULL EOF errno stdin stdout stderr
      EXIT_SUCCESS EXIT_FAILURE INT_MAX M_PI M_E INFINITY NAN
      FILE_READ FILE_WRITE FILE_APPEND
      ANSI_RESET ANSI_BOLD ANSI_DIM ANSI_RED ANSI_GREEN ANSI_YELLOW ANSI_BLUE
      ANSI_MAGENTA ANSI_CYAN ANSI_WHITE ANSI_GRAY ANSI_UNDERLINE
      __OS __ARCH`),
    // compiler intrinsics and the standard library
    builtin: w(`
      __write __read __exit __open __close __syscall __cmdline __winapi __winapix
      setjmp longjmp va_arg va_count
      print println printInt printlnInt printChar printBool printHex eprint
      eprintln readChar readLine atoi strlen streq strcmp strcpy strcat strdup
      memcpy memset indexOf startsWith endsWith intToStr isDigit isAlpha isUpper
      isLower isSpace toUpper toLower abs min max srand rand exit alloc fileOpen
      fileRead fileWrite fileClose readFile writeFile input askInt confirm
      readAll parseInt format printf printRepeat printColor clearScreen cursorTo
      isTerminal ansiInit argIndex hasArg argValue millis sleepMs getEnv
      fileExists fileDelete makeDir find contains substr trim strUpper strLower
      streqi hexToStr
      malloc calloc realloc free qsort sqrt sin cos tan pow floor ceil`),
  };

  const PREPROC = w(`
    if ifdef ifndef elif else endif define undef include pragma error warning line`);

  const WORD_KIND = Object.create(null);
  for (const kind of Object.keys(WORDS)) {
    for (const word of WORDS[kind]) WORD_KIND[word] = kind;
  }
  const PREPROC_SET = new Set(PREPROC);
  // words after which the next identifier names a type
  const DECLARES_TYPE = new Set(["class", "struct", "enum", "union"]);

  // Longest first, so `??=` wins over `??` wins over `?`.
  const OPERATORS = [
    "<=>", "??=", "||=", "&&=", "<<=", ">>=", "...",
    "??", "^^", "->", "=>", "++", "--", "==", "!=", "<=", ">=", "&&", "||",
    "<<", ">>", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "..", "##",
    "+", "-", "*", "/", "%", "&", "|", "^", "~", "!", "<", ">", "=", "?", ":", "#", "\\",
  ];

  const OPENERS = "([{";
  const CLOSERS = ")]}";

  // ------------------------------------------------------------- tokenizer
  /*
   * Returns { startState, copyState, blankLine, token, indent, languageData }
   * which is exactly the shape CodeMirror's StreamLanguage.define() wants.
   * `token(stream, state)` consumes input from a CodeMirror StringStream and
   * returns a token name from CodeMirror's legacy-mode vocabulary (keyword,
   * atom, number, string, comment, meta, operator, typeName, variableName ...).
   */
  function createTokenizer() {
    const RE_IDENT = /[A-Za-z_][A-Za-z0-9_]*/y;
    const RE_NUMBER =
      /0[xX][0-9A-Fa-f_]+(?:[uU]?[lL]{0,2})|0[bB][01_]+(?:[uU]?[lL]{0,2})|\d[\d_]*(?:\.\d[\d_]*)?(?:[eE][+-]?\d+)?(?:[uU]?[lL]{0,2}|[fF])/y;
    const RE_ESCAPE = /\\(?:x[0-9A-Fa-f]{1,2}|[\s\S])/y;
    const RE_PRE = /#[ \t]*([A-Za-z]+)/y;

    function match(stream, re) {
      re.lastIndex = stream.pos;
      const m = re.exec(stream.string);
      if (m && m.index === stream.pos) {
        stream.pos += m[0].length;
        return m;
      }
      return null;
    }

    function track(state, ch) {
      if (OPENERS.indexOf(ch) >= 0) state.depth++;
      else if (CLOSERS.indexOf(ch) >= 0 && state.depth > 0) state.depth--;
    }

    // Inside "..." or $"...". `st` is the string frame being scanned.
    function tokenString(stream, state) {
      const st = state.str;
      const ch = stream.peek();
      if (ch === "\\") {
        match(stream, RE_ESCAPE);
        return "escape";
      }
      if (ch === '"') {
        stream.next();
        state.str = null;
        return "string";
      }
      if (st.interp && ch === "{") {
        if (stream.string[stream.pos + 1] === "{") {
          stream.pos += 2; // `{{` is a literal brace
          return "string";
        }
        stream.next();
        state.expr = { str: st, brace: 1 };
        state.str = null;
        return "bracket";
      }
      while (!stream.eol()) {
        const c = stream.peek();
        if (c === "\\" || c === '"' || (st.interp && c === "{")) break;
        stream.next();
      }
      return "string";
    }

    function token(stream, state) {
      if (stream.sol()) {
        // strings and char literals never span lines; block comments do
        state.str = null;
        state.expr = null;
        state.prevType = false;
        state.afterDot = false;
        state.lineStart = true;
      }

      // `#if 0` ... `#endif` is skipped by the compiler: show it as a comment
      // and keep it out of the bracket count so indentation does not drift.
      if (state.dead > 0) {
        const d = /^\s*#\s*([A-Za-z]+)/.exec(stream.string);
        if (d) {
          const dir = d[1];
          if (dir === "if" || dir === "ifdef" || dir === "ifndef") state.dead++;
          else if (dir === "endif") state.dead--;
          else if ((dir === "else" || dir === "elif") && state.dead === 1) state.dead = 0;
          stream.skipToEnd();
          return "meta";
        }
        stream.skipToEnd();
        return "comment";
      }

      if (state.block) {
        while (!stream.eol()) {
          if (stream.match("*/")) {
            state.block = false;
            break;
          }
          stream.next();
        }
        return "comment";
      }

      if (state.str) return tokenString(stream, state);

      if (stream.eatSpace()) return null;

      const atLineStart = state.lineStart;
      state.lineStart = false;
      const ch = stream.peek();

      // comments
      if (stream.match("//")) {
        stream.skipToEnd();
        return "comment";
      }
      if (stream.match("/*")) {
        state.block = true;
        return token(stream, state);
      }

      // preprocessor directive (first thing on a line)
      if (ch === "#" && atLineStart) {
        const m = match(stream, RE_PRE);
        if (m && m[1] === "if" && /^\s*0\s*(?:\/\/.*)?$/.test(stream.string.slice(stream.pos))) {
          state.dead = 1;
          stream.skipToEnd();
          return "meta";
        }
        if (m && PREPROC_SET.has(m[1])) return "meta";
        if (m) return "meta";
        stream.next();
        return "meta";
      }

      // strings
      if (ch === '"') {
        stream.next();
        state.str = { interp: false };
        return "string";
      }
      if (ch === "$" && stream.string[stream.pos + 1] === '"') {
        stream.pos += 2;
        state.str = { interp: true };
        return "string";
      }
      // char literal
      if (ch === "'") {
        stream.next();
        // 'x' is a char; 'text' (e.g. a_import('file.am')) is a string. Same token.
        while (!stream.eol()) {
          const c = stream.peek();
          if (c === "\\") {
            match(stream, RE_ESCAPE);
          } else if (c === "'") {
            stream.next();
            return "string";
          } else {
            stream.next();
          }
        }
        return "string";
      }

      // numbers
      if (/[0-9]/.test(ch)) {
        if (match(stream, RE_NUMBER)) return "number";
        stream.next();
        return "number";
      }

      // identifiers and keywords
      if (/[A-Za-z_]/.test(ch)) {
        const word = match(stream, RE_IDENT)[0];
        const afterDot = state.afterDot;
        state.afterDot = false;
        const declared = state.prevType;
        state.prevType = false;

        if (declared) return "typeName";
        if (afterDot) {
          return /^\s*\(/.test(stream.string.slice(stream.pos))
            ? "variableName.function"
            : "propertyName";
        }
        const kind = WORD_KIND[word];
        if (kind) {
          if (DECLARES_TYPE.has(word)) state.prevType = true;
          if (word === "a_module") state.prevType = true;
          if (kind === "keyword") return "keyword";
          if (kind === "type") return "typeName";
          if (kind === "atom") return "atom";
          return /^\s*\(/.test(stream.string.slice(stream.pos)) || word.startsWith("__")
            ? "variableName.standard"
            : "variableName";
        }
        if (/^\s*\(/.test(stream.string.slice(stream.pos))) return "variableName.function";
        return "variableName";
      }

      // brackets, with nesting depth for auto-indent and interpolation exit
      if (OPENERS.indexOf(ch) >= 0 || CLOSERS.indexOf(ch) >= 0) {
        stream.next();
        if (state.expr) {
          if (ch === "{") state.expr.brace++;
          else if (ch === "}" && --state.expr.brace === 0) {
            state.str = state.expr.str;
            state.expr = null;
            return "bracket";
          }
        }
        track(state, ch);
        return "bracket";
      }

      // `.` member access (but not the `..` range operator)
      if (ch === "." && stream.string[stream.pos + 1] !== ".") {
        stream.next();
        state.afterDot = true;
        return "operator";
      }

      for (const op of OPERATORS) {
        if (stream.match(op)) return "operator";
      }
      if (ch === ";" || ch === ",") {
        stream.next();
        return "punctuation";
      }

      stream.next();
      return null;
    }

    return {
      name: MODE_NAME,
      startState() {
        return {
          block: false,
          str: null,
          expr: null,
          prevType: false,
          afterDot: false,
          lineStart: true,
          depth: 0,
          dead: 0,
        };
      },
      copyState(s) {
        return {
          block: s.block,
          str: s.str,
          expr: s.expr && { str: s.expr.str, brace: s.expr.brace },
          prevType: s.prevType,
          afterDot: s.afterDot,
          lineStart: s.lineStart,
          depth: s.depth,
          dead: s.dead,
        };
      },
      blankLine(state) {
        state.str = null;
        state.expr = null;
      },
      token,
      indent(state, textAfter, cx) {
        if (state.block) return null; // inside /* ... */: keep what the user typed
        const closes = /^\s*[)\]}]/.test(textAfter);
        const levels = Math.max(0, state.depth - (closes ? 1 : 0));
        return levels * cx.unit;
      },
      languageData: {
        commentTokens: { line: "//", block: { open: "/*", close: "*/" } },
        closeBrackets: { brackets: ["(", "[", "{", '"', "'"] },
        indentOnInput: /^\s*[)\]}]$/,
      },
    };
  }

  // -------------------------------------------------------------- Ace mode
  // Only used on old Ace based Acode builds. Same word table, Ace token names.
  function defineAceMode(ace) {
    ace.define("ace/mode/a_highlight_rules", ["require", "exports", "module", "ace/lib/oop", "ace/mode/text_highlight_rules"], function (require, exports) {
      const oop = require("../lib/oop");
      const TextHighlightRules = require("./text_highlight_rules").TextHighlightRules;
      const mapper = {
        keyword: "keyword",
        type: "storage.type",
        atom: "constant.language",
        builtin: "support.function",
      };
      const keywordMap = Object.create(null);
      for (const kind of Object.keys(WORDS)) {
        for (const word of WORDS[kind]) keywordMap[word] = mapper[kind];
      }
      const ident = "[a-zA-Z_][a-zA-Z0-9_]*";
      const HighlightRules = function () {
        this.$rules = {
          start: [
            { token: "comment", regex: "//.*$" },
            { token: "comment", regex: "/\\*", next: "comment" },
            { token: "meta.preprocessor", regex: "^\\s*#\\s*[a-zA-Z]+.*?(?=//|$)" },
            { token: "string", regex: '\\$"', next: "interp" },
            { token: "string", regex: '"', next: "string" },
            { token: "string", regex: "'(?:\\\\.|[^'\\\\])*'" },
            { token: "constant.numeric", regex: "0[xX][0-9a-fA-F_]+(?:[uU]?[lL]{0,2})\\b" },
            { token: "constant.numeric", regex: "0[bB][01_]+(?:[uU]?[lL]{0,2})\\b" },
            { token: "constant.numeric", regex: "\\d[\\d_]*(?:\\.\\d[\\d_]*)?(?:[eE][+-]?\\d+)?(?:[uU]?[lL]{0,2}|[fF])?\\b" },
            { token: ["keyword", "text", "entity.name.type"], regex: "(\\b(?:class|struct|enum|union|a_module))(\\s+)(" + ident + ")" },
            { token: function (v) { return keywordMap[v] || "identifier"; }, regex: ident },
            { token: "keyword.operator", regex: "<=>|\\?\\?=|\\|\\|=|&&=|<<=|>>=|\\?\\?|\\^\\^|->|=>|\\+\\+|--|[<>=!+\\-*/%&|^]=|&&|\\|\\||<<|>>|\\.\\.|[+\\-*/%&|^~!<>=?:]" },
            { token: "paren.lparen", regex: "[\\[({]" },
            { token: "paren.rparen", regex: "[\\])}]" },
            { token: "text", regex: "\\s+" },
          ],
          comment: [
            { token: "comment", regex: "\\*/", next: "start" },
            { defaultToken: "comment" },
          ],
          string: [
            { token: "constant.language.escape", regex: "\\\\(?:x[0-9a-fA-F]{1,2}|.)" },
            { token: "string", regex: '"', next: "start" },
            { defaultToken: "string" },
          ],
          interp: [
            { token: "constant.language.escape", regex: "\\\\(?:x[0-9a-fA-F]{1,2}|.)" },
            { token: "string", regex: "\\{\\{" },
            { token: "paren.lparen", regex: "\\{", push: "start_expr" },
            { token: "string", regex: '"', next: "start" },
            { defaultToken: "string" },
          ],
          start_expr: [
            { token: "paren.rparen", regex: "\\}", next: "pop" },
            { include: "start" },
          ],
        };
        this.normalizeRules();
      };
      oop.inherits(HighlightRules, TextHighlightRules);
      exports.HighlightRules = HighlightRules;
    });

    ace.define("ace/mode/a", ["require", "exports", "module", "ace/lib/oop", "ace/mode/text", "ace/mode/a_highlight_rules", "ace/mode/behaviour/cstyle", "ace/mode/folding/cstyle"], function (require, exports) {
      const oop = require("../lib/oop");
      const TextMode = require("./text").Mode;
      const Rules = require("./a_highlight_rules").HighlightRules;
      const Mode = function () {
        this.HighlightRules = Rules;
        // cstyle helpers ship with Acode's bundled Ace; skip them if absent
        try {
          this.$behaviour = new (require("./behaviour/cstyle").CstyleBehaviour)();
          this.foldingRules = new (require("./folding/cstyle").FoldMode)();
        } catch (e) { /* highlighting works without them */ }
      };
      oop.inherits(Mode, TextMode);
      (function () {
        this.lineCommentStart = "//";
        this.blockComment = { start: "/*", end: "*/" };
        this.$id = "ace/mode/a";
        this.getNextLineIndent = function (state, line, tab) {
          let indent = this.$getIndent(line);
          const stripped = line.replace(/\/\/.*$/, "").trimEnd();
          if (state === "start" && /[{(\[]$/.test(stripped)) indent += tab;
          return indent;
        };
      }).call(Mode.prototype);
      exports.Mode = Mode;
    });
  }

  // ------------------------------------------------------------ Acode glue
  const api = {
    PLUGIN_ID,
    MODE_NAME,
    EXTENSIONS,
    WORDS,
    createTokenizer,
    defineAceMode,
  };

  if (typeof module === "object" && module.exports) module.exports = api;

  const acodeGlobal = root && root.acode;
  if (!acodeGlobal || typeof acodeGlobal.setPluginInit !== "function") return;

  let registeredWith = null; // "editorLanguages" | "aceModes" | null

  function init() {
    let editorLanguages = null;
    try {
      editorLanguages = acode.require("editorLanguages");
    } catch (e) {
      editorLanguages = null;
    }

    if (editorLanguages && typeof editorLanguages.register === "function") {
      editorLanguages.register(MODE_NAME, EXTENSIONS, MODE_CAPTION, () => {
        const { StreamLanguage } = acode.require("@codemirror/language");
        return StreamLanguage.define(createTokenizer());
      });
      registeredWith = "editorLanguages";
      return;
    }

    // Old Ace based Acode
    const aceModes = acode.require("aceModes");
    if (root.ace && typeof root.ace.define === "function") defineAceMode(root.ace);
    aceModes.addMode(MODE_NAME, EXTENSIONS, MODE_CAPTION);
    registeredWith = "aceModes";
  }

  function destroy() {
    try {
      if (registeredWith === "editorLanguages") {
        acode.require("editorLanguages").unregister(MODE_NAME);
      } else if (registeredWith === "aceModes") {
        acode.require("aceModes").removeMode(MODE_NAME);
      }
    } catch (e) {
      /* nothing left to clean up */
    }
    registeredWith = null;
  }

  acodeGlobal.setPluginInit(PLUGIN_ID, async () => {
    init();
  });
  acodeGlobal.setPluginUnmount(PLUGIN_ID, destroy);
})(typeof window !== "undefined" ? window : typeof globalThis !== "undefined" ? globalThis : this);
