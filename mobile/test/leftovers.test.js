// [[#Heading]] where it isn't a link, and very deep nesting.
import test from "node:test";
import assert from "node:assert/strict";
import { renderBody } from "../src/render.js";

const html = (text) => renderBody(text).replace(/ data-line="\d+"/g, "").trim();

// ---------- [[#Heading|label]] ----------
test("[[#Heading]] in code, HTML and formulas stays as written, like the desktop", () => {
  for (const [text, want] of [
    ["`[[#A b|c]]` x", "<p><code>[[#A b|c]]</code> x</p>"],
    ["```\n[[#A b|c]]\n```", '<div class="wrap-code"><pre><code>[[#A b|c]]\n</code></pre>\n</div>'],
    ["    [[#A b|c]]", "<pre><code>[[#A b|c]]\n</code></pre>"],
    ["<div>\n[[#A b|c]]\n</div>", "<div>\n[[#A b|c]]\n</div>"],
    ["<!-- [[#A|c]] -->", "<!-- [[#A|c]] -->"],
    ['a <img alt="[[#A|c]]" src="p.png"> b', '<p>a <img alt="[[#A|c]]" src="p.png"> b</p>'],
    ["$x [[#b|c]]$ $`[[#b]]`$", '<p><span class="math-inline">x [[#b|c]]</span> <span class="math-inline">[[#b]]</span></p>'],
    ["$$x [[#b|c]]$$", '<p><span class="math-display">x [[#b|c]]</span></p>'],
    ["```math\n[[#b|c]]\n```", '<div class="math-block">[[#b|c]]</div>'],
    ["[[#a `b]] c` d", "<p>[[#a <code>b]] c</code> d</p>"],
    ["[[#A $x]] b$", '<p>[[#A <span class="math-inline">x]] b</span></p>'],
    ['[x](<u> "[[#A|c]]")', '<p><a href="u" title="[[#A|c]]">x</a></p>'],
    ["[see [[#A|c]] now](https://x.y)", '<p><a href="https://x.y">see [[#A|c]] now</a></p>'],
    ["![[#A|c]]", "<p>![[#A|c]]</p>"], ["\\[[#A|c]]", "<p>[[#A|c]]</p>"],
    ["[[#]] [[#|x]] [[#A] [[#a\\]b]]", "<p>[[#]] [[#|x]] [[#A] [[#a]b]]</p>"],
  ]) assert.equal(html(text), want, text);
});

test("[[#Heading|label]] elsewhere is the link it was", () => {
  for (const [text, want] of [
    ["see [[#My Part|here]] and [[#Other]]", 'see <a href="#my-part">here</a> and <a href="#other">Other</a>'],
    ["[[#A|**bold** `code` _x_]]", '<a href="#a"><strong>bold</strong> <code>code</code> <em>x</em></a>'],
    ["[[#The **big** `one`]]", '<a href="#the-big-one">The <strong>big</strong> <code>one</code></a>'],
    ["[[#Using `a[0]` here|x]]", '<a href="#using-a0-here">x</a>'],
    ["[[#a|b|c]] [[#a|]] [[#A#B|c]]", '<a href="#a">b|c</a> <a href="#a">a</a> <a href="#ab">c</a>'],
    ["**[[#A|c]]** x[[#B]]y [[#A|c]][[#B|d]]", '<strong><a href="#a">c</a></strong> x<a href="#b">B</a>y <a href="#a">c</a><a href="#b">d</a>'],
    ["[[#A|c]](https://x.y/)", '<a href="#a">c</a>(<a href="https://x.y/">https://x.y/</a>)'],
    ["[[#A|https://x.y]] [[#é b|c < d]]", '<a href="#a">https://x.y</a> <a href="#%C3%A9-b">c &lt; d</a>'],
    ["[[#a\nb|c\nd]]", '<a href="#ab">c\nd</a>'],
    ["[[#A $x$|y]] [[#A|$x$]]", '<a href="#a-x">y</a> <a href="#a"><span class="math-inline">x</span></a>'],
  ]) assert.equal(html(text), `<p>${want}</p>`, text);
  assert.equal(html("# T [[#A b|c]] u"), '<h1 id="t-c-u">T <a href="#a-b">c</a> u</h1>');
  assert.match(html("x[^1]\n\n[^1]: see [[#A|c]]"), /<p>see <a href="#a">c<\/a>/);
});

test("the | of a [[#Heading|label]] doesn't end a table cell", () => {
  const cells = (text) => [...html(text).matchAll(/<t[hd]>(.*?)<\/t[hd]>/g)].map((m) => m[1]);
  assert.deepEqual(cells("| [[#H|h]] | b |\n|---|---|\n| [[#A b\\|c]] | `[[#q|r]]` |\n| [[#A|**x**]] | [[#x] | y |\n"),
    ['<a href="#h">h</a>', "b", '<a href="#a-b">c</a>', "<code>[[#q|r]]</code>", '<a href="#a"><strong>x</strong></a>', "[[#x]"]);
  assert.match(html("> | a |\n> |---|\n> | [[#A|c]] |\n\n[[#B|d]] | e"), /<td><a href="#a">c<\/a><\/td>[^]*<p><a href="#b">d<\/a> \| e<\/p>/);
  assert.match(renderBody("a\n\n| [[#A\\|b]] |\n|---|\n\n[[#C]]", true, "K"), /<table data-line="2" data-lines="K:2-4">[^]*<p data-line="5" data-lines="K:5-6">/);
});

// ---------- very deep nesting ----------
test("what is nested too deeply is shown as text, and the rest of the file as always", () => {
  const list = Array.from({ length: 500 }, (_, i) => "  ".repeat(i) + "- item" + i).join("\n") + "\n\nafter **it**";
  const h = renderBody(list, true, "K");
  assert.equal(h.match(/Nested too deeply/g).length, 1);
  for (let i = 0; i < 500; i++) assert.ok(h.includes("item" + i), "item" + i);
  assert.match(h, /<pre data-lines="K:49-500">item49\n- item50\n  - item51\n/);
  assert.match(h, /<p data-line="501" data-lines="K:501-502">after <strong>it<\/strong><\/p>/);
  for (const text of ["> ".repeat(2000) + "END", ">".repeat(2000) + "END", "- ".repeat(2000) + "END", "1. ".repeat(2000) + "END", "> - ".repeat(1000) + "END <b>"]) {
    assert.match(renderBody(text), /<pre>[^<]*END( &lt;b&gt;)?<\/pre>/, text.slice(0, 5));
  }
  assert.doesNotMatch(renderBody("> ".repeat(90) + "- ok"), /too deeply/);
});

test("20 KB of the same mark renders in a moment", () => {
  for (const mark of ["[", "<a ", "*", "[]", "[a](", "*a **b ", "`", "$", "![", "[^", "[[a", "[[#a", "[[#a`", "[[#a$x", "[[#a]]", "<", "<!--", "_*", "~~a", "|", "\\", "> ", "- "]) {
    const began = performance.now(), h = renderBody(mark.repeat(20000 / mark.length));
    assert.ok(h.length > 10 && performance.now() - began < 2000, `${mark} ${performance.now() - began} ms`);
  }
});

test("a formula nested too deeply stays TeX", () => {
  const tex = (n) => "\\frac{".repeat(n) + "x" + "}{y}".repeat(n);
  assert.match(renderBody(`$${tex(100)}$`), /class="math-inline"/);
  for (const text of [`$${tex(101)}$`, `$$${tex(300)}$$`, "```math\n" + tex(300) + "\n```"]) assert.match(renderBody(text), /class="math-error"[^>]*>\\frac\{/);
  assert.match(renderBody("$" + "{x}\\{".repeat(150) + "$"), /class="math-inline"/);   // many, not deep
});

test("an error while rendering shows the source", () => {
  const h = renderBody("a[^\ud800] <b>\n\n[^\ud800]: x");
  assert.match(h, /The preview failed: .*Shown as text/);
  assert.match(h, /<pre data-line="0">a\[\^\ud800\] &lt;b&gt;\n/);
});
