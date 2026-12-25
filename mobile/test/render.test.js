import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { bookmarkAt, updateBookmarks, resolveRel, isMarkdownName, isImageName, recentPositions, ghSlug, renderBody, frontMatter, versionTuple, newer, parseRelease, findAll } from "../src/render.js";
import { readVersion } from "../build.mjs";

test("GitHub slugs, like the desktop gh_slug", () => {
  assert.equal(ghSlug("Hello, World!"), "hello-world");
  assert.equal(ghSlug("Ünïcode 2 go"), "ünïcode-2-go");
  assert.equal(ghSlug("a <b>bold</b> one"), "a-bold-one");
});

test("heading ids, duplicates numbered", () => {
  const h = renderBody("# Intro\n\n## Intro\n\n### `code` here");
  assert.match(h, /<h1 [^>]*id="intro"/);
  assert.match(h, /<h2 [^>]*id="intro-1"/);
  assert.match(h, /<h3 [^>]*id="code-here"/);
});

test("Obsidian [[#Heading|label]] links", () => {
  assert.match(renderBody("see [[#My Part|here]] and [[#Other]]"), />see <a href="#my-part">here<\/a> and <a href="#other">Other<\/a></);
});

test("fenced code: colours only when the language is named", () => {
  const named = renderBody("```python\ndef f(): pass\n```");
  assert.match(named, /class="wrap-code" data-line="0"/);
  assert.match(named, /hljs-keyword/);
  const plain = renderBody("```\ndef f(): pass\n```");
  assert.doesNotMatch(plain, /hljs-/);
  assert.match(plain, /<pre><code>def f\(\): pass/);
});

test("tables and data-line on top-level blocks", () => {
  const h = renderBody("para\n\n| a | b |\n|---|---|\n| 1 | 2 |\n");
  assert.match(h, /<p data-line="0">/);
  assert.match(h, /<table data-line="2">/);
  assert.match(h, /<td>1<\/td>/);
});

test("version compare and release parsing", () => {
  assert.deepEqual(versionTuple("v1.2"), [1, 2, 0]);
  assert.equal(versionTuple("1.2.x"), null);
  assert.ok(newer("1.16.0", "1.15.9"));
  assert.ok(!newer("1.15.0", "1.15.0"));
  assert.ok(!newer("bad", "1.0.0"));
  const rel = parseRelease({ tag_name: "v1.16.0", html_url: "page", body: " notes ",
    assets: [{ name: "mdview_1.16.0_all.deb", browser_download_url: "deb" }, { name: "mdview-1.16.0.apk", browser_download_url: "apk" }] });
  assert.deepEqual(rel, { version: "1.16.0", page: "page", notes: "notes", download: "apk", sha256: null });
  const asset = { name: "mdview-1.16.0.apk", browser_download_url: "apk" };
  const sum = (digest) => parseRelease({ tag_name: "v1.16.0", assets: [{ ...asset, digest }] }).sha256;
  assert.deepEqual([sum("sha256:" + "AB".repeat(32)), sum("sha256:12"), sum("md5:" + "ab".repeat(32))], ["ab".repeat(32), null, null]);
  assert.equal(parseRelease({ tag_name: "v2.0.0", prerelease: true }), null);
  assert.equal(parseRelease({ tag_name: "v2.0.0", assets: [] }).download, null);
});

test("find: plain text is escaped, regex and case options, zero-width safe", () => {
  assert.deepEqual(findAll("a.b a.b axb", "a.b").matches, [[0, 3], [4, 7]]);
  assert.equal(findAll("a.b axb", "a.b", { regex: true }).matches.length, 2);
  assert.equal(findAll("Foo foo", "foo", { caseSensitive: true }).matches.length, 1);
  assert.equal(findAll("abc", "x*", { regex: true }).matches.length, 0);
  assert.equal(findAll("abc", "(", { regex: true }).error, "Invalid regular expression");
});

test("app version comes from the desktop VERSION and Gradle reads the same line", () => {
  const v = readVersion();
  assert.match(v, /^\d+\.\d+\.\d+$/);
  const control = readFileSync(new URL("../../packaging/DEBIAN/control", import.meta.url), "utf8");
  assert.match(control, new RegExp(`^Version: ${v.replace(/\./g, "\\.")}$`, "m"));
});

test("task lists become checkboxes", () => {
  const h = renderBody("- [ ] todo\n- [x] done\n- [link](x)\n");
  assert.match(h, /<li class="task-item"><input type="checkbox" class="task" disabled> todo/);
  assert.match(h, /<input type="checkbox" class="task" disabled checked> done/);
  assert.match(h, /<li><a href="x">link<\/a>/);
});

test("YAML front matter becomes a table, like the desktop", () => {
  const doc = '---\ntitle: "Hi: there"\ntags:\n  - a\n  - b\nd: >\n  one\n  two\n# c\n---\n\n# Heading\n';
  assert.deepEqual(frontMatter(doc), [[["title", "Hi: there"], ["tags", "- a\n- b"], ["d", "one two"]], 10]);
  const html = renderBody(doc);
  assert.match(html, /^<table class="front-matter" data-line="0">/);
  assert.match(html, /<h1 data-line="11" id="heading">/);
  assert.doesNotMatch(html, /<hr/);
  for (const d of ["---\n\ntext\n\n---\n", "---\nSome para\n---\n", "a\n---\nb: c\n---\n", "---\ntitle: x\n"])
    assert.equal(frontMatter(d), null, d);
  assert.doesNotMatch(renderBody("---\ntitle: <b>x</b>\n---\n"), /<b>/);
});

test("GitHub extras: strikethrough, bare links (scheme needed), footnotes", () => {
  const html = renderBody("a ~~b~~ https://x.org/a_b. README.md `https://c.com`\n\nText[^n] again[^n].\n\n" +
    "[^n]: The note\n    more\n\n    second\n\nAfter\n");
  assert.match(html, /a <s>b<\/s>/);
  assert.match(html, /<a href="https:\/\/x.org\/a_b">https:\/\/x.org\/a_b<\/a>\./);
  assert.doesNotMatch(html, /href="http:\/\/README/);
  assert.match(html, /<code>https:\/\/c.com<\/code>/);
  assert.match(html, /Text<sup id="fnref:n"><a class="footnote-ref" href="#fn:n">1<\/a><\/sup> again<sup><a/);
  assert.match(html, /<li id="fn:n"><p data-line|<li id="fn:n"><p>The note\nmore<\/p>\n<p>second <a class="footnote-backref"/);
  assert.match(html, /<p data-line="\d+">After<\/p>/);
  assert.equal((html.match(/The note/g) || []).length, 1);
  assert.doesNotMatch(renderBody("x[^none]\n"), /<sup/);
});

test("math: inline, $$ and ```math, GitHub's dollar rules (same as the desktop)", () => {
  const html = renderBody("E $e^{i\\pi}_1$ and $`a_b`$.\n\n$$\nx_1 * y_2\n$$\n\n```math\na < b\n```\n");
  assert.match(html, /E <span class="math-inline">e\^\{i\\pi\}_1<\/span> and <span class="math-inline">a_b<\/span>\./);
  assert.match(html, /<p data-line="2"><span class="math-display">x_1 \* y_2<\/span><\/p>/);
  assert.match(html, /<div class="math-block" data-line="6">a &lt; b<\/div>/);
  assert.doesNotMatch(html, /<em>/);
  for (const t of ["costs $5 and $10\n", "a $ b $ c\n", "US$5\n", "\\$x$\n", "`$x$`\n", "    $a_b$\n", "say '$ns'\nlater x$.\n"])
    assert.doesNotMatch(renderBody(t), /math-/, t);
});

test("mermaid: ```mermaid becomes a .mermaid-block with the escaped source and its line", () => {
  const html = renderBody("Text\n\n```mermaid\ngraph TD\n  A-->B & C<D\n```\n");
  assert.match(html, /<div class="mermaid-block" data-line="2">graph TD\n  A--&gt;B &amp; C&lt;D<\/div>/);
  assert.doesNotMatch(renderBody("```text\nmermaid\n```\n"), /mermaid-block/);
});

test("GitHub alerts require a standalone marker on the first quote line", () => {
  for (const name of ["Note", "Tip", "Important", "Warning", "Caution"]) {
    const html = renderBody(`> [!${name}]  \n> **body**\n>\n> more`);
    assert.ok(html.includes(`class="markdown-alert markdown-alert-${name.toLowerCase()}"`));
    assert.match(html, new RegExp(`<p class="markdown-alert-title">.+ ${name}</p>`));
    assert.match(html, /<p><strong>body<\/strong><\/p>\s*<p>more<\/p>/);
    assert.match(html, /data-line="0"/);
  }
  assert.match(renderBody("> [!TIP]\n>\n> - item"), /Tip<\/p>\s*<ul>/);
  for (const text of ["> [!NOTE] same line", "> before\n> [!NOTE]", ">\n> [!NOTE]", "> [!other]", "```\n> [!TIP]\n```"])
    assert.doesNotMatch(renderBody(text), /markdown-alert/);
});

test("reading positions are unique by URI and capped at 200", () => {
  let list = [];
  for (let i = 0; i <= 200; ++i) list = recentPositions(list, { uri: String(i), line: i });
  list = recentPositions(list, { uri: "1", line: 42 });
  assert.equal(list.length, 200);
  assert.equal(list[0].line, 42);
  assert.equal(list.filter(p => p.uri === "1").length, 1);
  assert.ok(!list.some(p => p.uri === "0"));
});

test("relative links stay inside the selected tree", () => {
  const dir = ["docs"];
  for (const href of ["a.md", "./a.md", "a.md?x=y"])
    assert.deepEqual(resolveRel(dir, href), { path: ["docs", "a.md"], fragment: "" });
  assert.deepEqual(resolveRel(dir, "../my%20file.md?q#part%20two"), { path: ["my file.md"], fragment: "part two" });
  assert.deepEqual(resolveRel(dir, "a\\b.md#x"), { path: ["docs", "a\\b.md"], fragment: "x" });
  for (const href of ["", "#x", "?q", "../../a.md", "../%2e%2e/a.md", "bad%", "a#%", "a%2fb", "/x", "//x",
    "http://x", "content:x", "file:x", "javascript:x"]) assert.equal(resolveRel(dir, href), null, href);
});

test("folder file extensions", () => {
  for (const ext of ["MD", "markdown", "mdown", "mkd", "txt"]) assert.ok(isMarkdownName("a." + ext));
  for (const ext of ["png", "jpg", "JPEG", "gif", "webp", "svg", "bmp"]) assert.ok(isImageName("a." + ext));
  for (const name of ["md", "a.md.exe", "png", "b.png.zip"]) {
    assert.equal(isMarkdownName(name), false);
    assert.equal(isImageName(name), false);
  }
});

test("bookmarks use source headings, per-URI limits and removal", () => {
  const heads = [{ line: 2, label: "One" }, { line: 5, label: "Two" }];
  assert.equal(bookmarkAt("x".repeat(60), heads, 0).label, "x".repeat(40));
  assert.equal(bookmarkAt("", heads, 4).label, "One");
  let saved = updateBookmarks({}, "b", 5, bookmarkAt("", heads, 5));
  for (let line = 0; line <= 100; line++) saved = updateBookmarks(saved, "a", line, bookmarkAt("", heads, line));
  assert.equal(saved.a.length, 100);
  assert.equal(saved.a[0].line, 1);
  saved = updateBookmarks(JSON.parse(JSON.stringify(saved)), "a", 5);
  assert.equal(saved.a.some(m => m.line === 5), false);
  assert.deepEqual(saved.b, [{ line: 5, label: "Two" }]);
});

test("hiding front matter preserves source lines", () => {
  const src = "---\ntitle: SecretValue\n---\n# Heading";
  assert.match(renderBody(src), /SecretValue/);
  assert.doesNotMatch(renderBody(src, false), /SecretValue|<table/);
  for (const show of [true, false]) assert.match(renderBody(src, show), /data-line="3"/);
});
