// Found in the audit of 2026-12-24: odd documents and searches that crashed or froze the app.
import test from "node:test";
import assert from "node:assert/strict";
import { renderBody, findAll, frontMatter, replacer } from "../src/render.js";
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

test("a regex replacement sees the text around the match", () => {
  const one = (text, q, rep, at) => replacer(text, findAll(text, q, { regex: true }).re, rep)(at);
  assert.equal(one("foobar", "foo(?=bar)", "[$&]", 0), "[foo]");
  assert.equal(one("a foo", "(?<=a )(f)(o+)", "$2$1$$ $3 $10", 2), "oof$ $3 f0");
  assert.equal(one("k=v", "(?<key>\\w)=(?<val>\\w)", "$<val>:$<key>", 0), "v:k");
  for (const [text, q, rep] of [["ab ab", "(a)(b)?", "$2-$1-$0-$01"], ["x1y", "\\d", "$`|$'"], ["aa", "a", "$<n>$"]])
    assert.equal(one(text, q, rep, text.search(q)) + "", text.replace(new RegExp(q, "u"), rep).slice(text.search(q)).slice(0, one(text, q, rep, text.search(q)).length));
});

test("front matter keys in any script, like the desktop", () => {
  assert.deepEqual(frontMatter("---\név: 2026\nназвание: x\n---\nhi"), [[["év", "2026"], ["название", "x"]], 4]);
  assert.equal(frontMatter("---\n- a: b\n---\n"), null);
});
