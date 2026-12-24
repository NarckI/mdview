// Found in the audit of 2026-12-24: odd documents and searches that crashed or froze the app.
import test from "node:test";
import assert from "node:assert/strict";
import { renderBody, findAll } from "../src/render.js";
import { newlineOf, withNewline } from "../src/diskcheck.js";

test("footnote labels named like object properties render", () => {
  const h = renderBody("Hi [^constructor] and [^a].\n\n[^a]: see [^toString]\n");
  assert.match(h, /Hi \[\^constructor\] and <sup/);
  assert.match(renderBody("x[^toString]\n\n[^toString]: the note\n"), /<li id="fn:toString"><p>the note/);
});

test("a search that can match nothing gets past an emoji", () => {
  assert.deepEqual(findAll("😀 ax", "x*", { regex: true, limit: 10 }).matches, [[4, 5]]);
});

test("a long line of prices renders quickly, and formulas on it stay formulas", () => {
  const began = performance.now();
  const h = renderBody("$x$ and " + "$a ".repeat(20000));
  assert.ok(performance.now() - began < 3000);
  assert.equal(h.match(/math-inline/g).length, 1);
  assert.match(renderBody("[a $b](u\n$d$ e"), /<span class="math-inline">d<\/span>/);
});

test("the line ending most lines have is kept", () => {
  assert.equal(newlineOf("a\r\nb\r\nc\n"), "\r\n");
  assert.equal(newlineOf("a\nb\r\n"), "\n");
  assert.equal(newlineOf("a\rb"), "\r");
  assert.equal(newlineOf(undefined), "\n");
  assert.equal(withNewline("a\nb\n", "\r\n"), "a\r\nb\r\n");
});
