// Fenced code: words after the language, and blocks in lists. The desktop's rules are in tests/test_fences_find.py.
import { test } from "node:test";
import assert from "node:assert/strict";
import { renderBody } from "../src/render.js";

const F = "```";

test("only the name of the language counts", () => {
  for (const info of ['js title="a.js"', "js,ignore", "js{1,3}", "{.js hl_lines=\"1\"}", ".js", "JS", "js:a.js", " js "])
    assert.match(renderBody(`${F}${info}\nlet a\n${F}`), /<code class="language-js"><span class="hljs-keyword">let<\/span> a/, info);
  assert.match(renderBody(`${F}c++ x\nint a;\n${F}`), /class="language-c\+\+"><span class="hljs-type">int/);
  assert.match(renderBody(`${F}nosuch a="1"\n<b>\n${F}`), /<pre><code class="language-nosuch">&lt;b&gt;\n/);
  for (const info of ["", "{python}", '"><b>', '="a"'])
    assert.match(renderBody(`${F}${info}\nx\n${F}`), /<pre><code>x\n/, info);
});

test("diagrams and formulas with words after them", () => {
  for (const info of ['mermaid title="x"', "mermaid,x", "Mermaid"])
    assert.match(renderBody(`${F}${info}\na-->b\n${F}`), /<div class="mermaid-block" data-line="0">a--&gt;b<\/div>/, info);
  assert.match(renderBody(`${F}math x\ny^2\n${F}`), /<div class="math-block" data-line="0">y\^2<\/div>/);
});

test("blocks in lists", () => {
  const html = renderBody(`- a\n  ${F}js title="x"\n  let a\n\n    b\n  ${F}\n- b\n  1. c\n\n     ${F}mermaid\n     x\n       y\n     ${F}\n- ${F}\n  z\n  ${F}`);
  assert.match(html, /<li>a<div class="wrap-code"><pre class="hl"><code class="language-js"><span class="hljs-keyword">let<\/span> a\n\n  b\n<\/code>/);
  assert.match(html, /<div class="mermaid-block">x\n  y<\/div>/);
  assert.match(html, /<li>\n?<div class="wrap-code"><pre><code>z\n<\/code>/);
  assert.equal(html.match(/<li>/g).length, 4);
});
