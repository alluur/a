// Run:  npm install && npm test        (needs Node >= 16)
"use strict";
const fs = require("fs");
const path = require("path");
const assert = require("assert");
const { StreamLanguage, StringStream, indentUnit } = require("@codemirror/language");
const { classHighlighter, highlightTree } = require("@lezer/highlight");
const { EditorState } = require("@codemirror/state");
const plugin = require("../main.js");

let failed = 0;
function check(name, fn) {
  try { fn(); console.log("ok   " + name); }
  catch (e) { failed++; console.log("FAIL " + name + "\n     " + e.message); }
}

// Tokenize text with the raw tokenizer: [[text, token], ...] per line
function tokenize(text) {
  const t = plugin.createTokenizer();
  let state = t.startState();
  const out = [];
  for (const line of text.split("\n")) {
    const row = [];
    if (line === "") { t.blankLine(state); out.push(row); continue; }
    const stream = new StringStream(line, 4, 2);
    while (!stream.eol()) {
      stream.start = stream.pos;
      const tok = t.token(stream, state);
      assert(stream.pos > stream.start, "tokenizer made no progress at col " + stream.pos + " of: " + line);
      row.push([stream.current(), tok]);
    }
    out.push(row);
  }
  return { rows: out, state };
}
const kinds = (text) => tokenize(text).rows.flat().filter((x) => x[1]).map((x) => x.join("|"));
const has = (text, tok) => assert(kinds(text).includes(tok), tok + " not in " + JSON.stringify(kinds(text)));

check("keywords / types / atoms / builtins", () => {
  has("if (x) {}", "if|keyword");
  has("foreach (int i in xs)", "foreach|keyword");
  has("foreach (int i in xs)", "int|typeName");
  has("x = true;", "true|atom");
  has("println(1);", "println|variableName.standard");
  has("var p = new Point();", "new|keyword");
  has("defer free(p);", "defer|keyword");
  has("static if (a) {}", "static|keyword");
});
check("declared type names", () => {
  has("class Point {", "Point|typeName");
  has("enum Color {", "Color|typeName");
  has("a_module shapes {", "shapes|typeName");
});
check("numbers", () => {
  has("x = 0xFF_FFu;", "0xFF_FFu|number");
  has("x = 0b1010;", "0b1010|number");
  has("x = 1_000;", "1_000|number");
  has("x = 3.14;", "3.14|number");
  const k = kinds("for (i in 0..n)");
  assert(k.includes("0|number") && k.includes("..|operator"), "range: " + k);
});
check("operators", () => {
  for (const op of ["??=", "<=>", "??", "^^", "->", "=>", "||=", "&&="]) has("a " + op + " b", op + "|operator");
});
check("comments", () => {
  has("x // hi", "// hi|comment");
  const { rows, state } = tokenize("a /* one\ntwo */ b");
  assert.strictEqual(rows[1][0][1], "comment");
  assert.strictEqual(rows[1][rows[1].length - 1].join("|"), "b|variableName");
  assert.strictEqual(state.block, false);
  const unterminated = tokenize("/* open\nstill");
  assert.strictEqual(unterminated.state.block, true);
});
check("strings, chars, escapes", () => {
  has('s = "a\\nb";', "b|string");
  has('s = "a\\nb";', "\\n|escape");
  has("c = '\\x41';", "'\\x41'|string");
  has("c = '\\'';", "'\\''|string");
  has("a_import('shapes.am');", "'shapes.am'|string");
  const t = tokenize('s = "unterminated\nint x;').rows;
  assert.strictEqual(t[1][0].join("|"), "int|typeName"); // strings never span lines
});
check("interpolated strings", () => {
  const k = kinds('s = $"x = {p.x + 1}, {{lit}} y";');
  assert(k.includes("p|variableName"), k.join(","));
  assert(k.includes("x|propertyName"));
  assert(k.includes("1|number"));
  assert(k.includes("{{|string"));
  assert(k.includes("lit}} y|string"), k.join(","));
  assert.strictEqual(tokenize('s = $"a {b} c";').state.str, null);
  assert.strictEqual(tokenize('s = $"a {f({1})} c";').state.depth, 0);
});
check("preprocessor", () => {
  has('#include "x.am"', "#include|meta");
  has('#define MAX 10', "#define|meta");
  has('#define MAX 10', "10|number");
  const k = kinds("a = b # c"); // '#' not at line start is not a directive
  assert(!k.some((x) => x.endsWith("|meta")), k.join(","));
});
check("#if 0 dead code", () => {
  const { rows, state } = tokenize("#if 0\nx { ( broken\n#endif\nint y;");
  assert.strictEqual(rows[1][0][1], "comment");
  assert.strictEqual(state.depth, 0);
  assert.strictEqual(rows[3][0].join("|"), "int|typeName");
  const e = tokenize("#if 0\nA {\n#else\nint z;\n#endif");
  assert.strictEqual(e.rows[3][0].join("|"), "int|typeName");
});
check("calls / members", () => {
  has("foo(1);", "foo|variableName.function");
  has("asys.getcwd();", "getcwd|variableName.function");
  has("p.x = 1;", "x|propertyName");
});

// Whole example corpus: no exceptions, no stuck tokenizer, balanced state.
const root = path.resolve(__dirname, "../../..");
const files = [];
(function walk(d) {
  for (const e of fs.readdirSync(d, { withFileTypes: true })) {
    const p = path.join(d, e.name);
    if (e.isDirectory() && !["build", ".git", "node_modules", "vendor"].includes(e.name)) walk(p);
    else if (/\.(a|am)$/.test(e.name)) files.push(p);
  }
})(root);
files.push(path.join(__dirname, "sample.a"));
check("corpus tokenizes cleanly (" + files.length + " files)", () => {
  let tokens = 0, unknown = [];
  for (const f of files) {
    const { rows, state } = tokenize(fs.readFileSync(f, "utf8"));
    // *_err_* files are compiler negative tests: deliberately malformed
    // t90_static_if.a holds a deliberately invalid, never compiled `static if` branch
    if (/_err_|^t90_static_if\.a$/.test(path.basename(f))) continue;
    assert.strictEqual(state.block, false, f + ": unterminated block comment state");
    assert.strictEqual(state.depth, 0, f + ": bracket depth " + state.depth + " at EOF");
    for (const r of rows) for (const [text, tok] of r) { tokens++; if (tok === null && /\S/.test(text)) unknown.push(f.slice(root.length) + ": " + text); }
  }
  console.log("     " + tokens + " tokens; unclassified non-space: " + unknown.length + (unknown.length ? " e.g. " + JSON.stringify(unknown.slice(0, 8)) : ""));
  assert.strictEqual(unknown.length, 0);
});

// Through the real CodeMirror StreamLanguage + highlighter.
check("StreamLanguage + highlightTree integration", () => {
  const lang = StreamLanguage.define(plugin.createTokenizer());
  const doc = fs.readFileSync(path.join(__dirname, "sample.a"), "utf8");
  const state = EditorState.create({ doc, extensions: [lang] });
  const tree = lang.parser.parse(doc);
  const seen = new Set();
  highlightTree(tree, classHighlighter, (from, to, cls) => cls.split(" ").forEach((c) => seen.add(c)));
  for (const c of ["tok-keyword", "tok-comment", "tok-string", "tok-number", "tok-typeName", "tok-operator", "tok-variableName", "tok-propertyName", "tok-atom", "tok-meta"])
    assert(seen.has(c), "no " + c + " in " + [...seen].join(" "));
  console.log("     classes: " + [...seen].sort().join(" "));
  assert.deepStrictEqual(state.languageDataAt("commentTokens", 0)[0].line, "//");
});
check("auto-indent", () => {
  const lang = StreamLanguage.define(plugin.createTokenizer());
  const { getIndentation } = require("@codemirror/language");
  const state = EditorState.create({ doc: "int main() {\n    if (a) {\n        b();\n    }\n}\n", extensions: [lang, indentUnit.of("    ")] });
  const want = [null, 4, 8, 4, 0];
  state.doc.toString().split("\n").slice(0, 5).forEach((l, i) => {
    if (want[i] === null) return;
    const line = state.doc.line(i + 1);
    assert.strictEqual(getIndentation(state, line.from), want[i], "line " + (i + 1) + ": " + l);
  });
});

console.log(failed ? "\n" + failed + " FAILED" : "\nall passed");
process.exit(failed ? 1 : 0);
