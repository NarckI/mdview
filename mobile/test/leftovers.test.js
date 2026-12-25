// [[#Heading]] where it isn't a link, very deep nesting, which expressions are quick, and undo.
import test from "node:test";
import assert from "node:assert/strict";
import { renderBody } from "../src/render.js";
import { isQuick, replaceMatches } from "../src/find.js";
import { difference, undoLog } from "../src/undo.js";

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
    assert.ok(h.length > 4 && performance.now() - began < 2000, `${mark} ${performance.now() - began} ms`);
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

// ---------- find and replace ----------
test("only expressions without repetition, and with few choices, are searched on the page", () => {
  for (const q of ["foo(?=bar)", "a|b", "colou?r", "(?<!x)y", "(?<n>a)\\k<n>", "[*+{?]", "[^\\]*]", "\\*\\+\\?\\{", ".\\d\\b$", "a".repeat(500)]) assert.ok(isQuick(q), q);
  for (const q of ["(a+)+$", "a*", "a{2,}", "x|(a|b)*", "[a]+", "\\\\+", "(a|a)".repeat(30), "a?".repeat(30), "[^]]*", "(?:a+)+"]) assert.ok(!isQuick(q), q);
});

test("a Replace All is one piece from the first match to the last", () => {
  const all = (text, q, rep, regex) => { const r = replaceMatches(text, q, rep, { regex }); return r.n && [r.n, text.slice(0, r.first) + r.out + text.slice(r.end)]; };
  assert.deepEqual(all("a.b axb a.b!", "a.b", "$&", false), [2, "$& axb $&!"]);
  assert.deepEqual(all("a.b axb a.b!", "(a).b", "<$1>", true), [3, "<a> <a> <a>!"]);
  assert.deepEqual(all("x ".repeat(6000), "\\w+", "yy", true), [6000, "yy ".repeat(6000)]);   // more than the 5,000 listed
  assert.equal(all("abc", "z", "", false), 0);
  assert.equal(replaceMatches("abc", "(", "", { regex: true }).error, "Invalid regular expression");
});

// ---------- undo ----------
test("the difference between two texts is at the caret", () => {
  assert.deepEqual(difference("aaaa", "aaaaa", 3), { at: 2, out: "", in: "a" });
  assert.deepEqual(difference("one two", "one 2", 5), { at: 4, out: "two", in: "2" });
  assert.deepEqual(difference("", "x", 1), { at: 0, out: "", in: "x" });
  const big = "0123456789\n".repeat(20000);
  assert.deepEqual(difference(big, big.slice(0, 100000) + "X" + big.slice(100001), 100001), { at: 100000, out: big[100000], in: "X" });
});

test("letters typed in a row are one step, a pause, a new line or another place starts the next", () => {
  const log = undoLog();
  let text = "", time = 0;
  const type = (s, at = text.length, wait = 100) => { for (const c of s) { log.note(text, [at, at]); text = text.slice(0, at) + c + text.slice(at); log.record(text, ++at, time += wait); wait = 100; } };
  const undo = () => { const c = log.undo(); text = c ? text.slice(0, c.start) + c.text + text.slice(c.end) : null; return text; };
  type("one"); type(" two", 3, 5000); type("\nx"); type("A", 0);
  assert.deepEqual([undo(), undo(), undo(), undo(), undo(), undo()], ["one two\nx", "one two\n", "one two", "one", "", null]);
});

test("any changes can be undone and redone; another text empties the history", () => {
  let seed = 7;
  const random = (n) => (seed = (seed * 1103515245 + 12345) % 2147483648) % n;
  for (let round = 0; round < 200; round++) {
    const log = undoLog(), first = "ab\n".repeat(random(20));
    let text = first;
    log.reset(text);
    const apply = (c) => { text = text.slice(0, c.start) + c.text + text.slice(c.end); assert.equal(text, c.whole); };
    for (let i = 0; i < 30; i++) {
      const at = random(text.length + 1), end = Math.min(text.length, at + random(4)), put = ["", "a", "b\n", "ab", "😀"][random(5)];
      log.note(text, [at, end]);
      text = text.slice(0, at) + put + text.slice(end);
      log.record(text, random(5) ? at + put.length : random(text.length + 1), i * random(1000));
      if (!random(4)) { const c = log.undo(); if (c) apply(c); }
    }
    const last = text;
    let c, n = 0;
    while ((c = log.undo())) { apply(c); n++; }
    assert.equal(text, first);
    while (n--) apply(log.redo());
    assert.equal(text, last);
    log.note(text + "x", [0, 0]);
    assert.equal(log.undo(), null);
  }
});

test("the history is bounded, but keeps the last step", () => {
  const log = undoLog({ steps: 5, size: 100 });
  let text = "";
  for (let i = 0; i < 20; i++) { log.note(text, [0, 0]); text += "\n"; log.record(text, text.length, i); }
  let n = 0; while (log.undo()) n++;
  assert.equal(n, 5);
  log.reset(""); log.note("", [0, 0]); log.record("x".repeat(1000), 1000, 0);
  assert.equal(log.undo().text, "");
});
