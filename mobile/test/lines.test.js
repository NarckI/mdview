// data-lines: which source lines each rendered block shows.
import test from "node:test";
import assert from "node:assert/strict";
import { renderBody } from "../src/render.js";

const lines = (text, front = true) => [...renderBody(text, front, "K").matchAll(/<(\w+)[^>]*? data-lines="K:(\d+)-(\d+)"/g)]
  .map(([, tag, a, b]) => `${tag} ${a}-${b}`);

test("blocks, items, rows and code carry their lines", () => {
  assert.deepEqual(lines("# a\n\ntext\nmore\n\n- one\n- two\n  - deep\n\n\n| a |\n|---|\n| b |\n\n```js\nx\n```\n\n    code\n\n---\n> q\n"),
    ["h1 0-1", "p 2-4", "ul 5-8", "li 5-6", "li 6-8", "ul 7-8", "li 7-8", "table 10-13", "thead 10-11", "tr 10-11", "tbody 12-13", "tr 12-13",
      "div 14-17", "pre 18-19", "hr 20-21", "blockquote 21-22", "p 21-22"]);
});
test("a loose item ends before its blank lines, a footnote points to its definition", () => {
  assert.deepEqual(lines("- a\n\n- b\n\nx[^1]\n\n[^1]: note\n    more\n"), ["ul 0-3", "li 0-1", "p 0-1", "li 2-3", "p 2-3", "p 4-5", "li 6-8"]);
});
test("front matter counts, shown or hidden", () => {
  const text = "---\na: 1\n---\n# t\n```math\nx\n```\n";
  assert.deepEqual(lines(text), ["table 0-3", "h1 3-4", "div 4-7"]);
  assert.deepEqual(lines(text, false), ["h1 3-4", "div 4-7"]);
});
test("nothing extra without a key", () => {
  assert.ok(!renderBody("# a\n\n- b[^1]\n\n```js\nx\n```\n\n[^1]: n\n").includes("data-lines"));
});
