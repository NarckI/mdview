import test from "node:test";
import assert from "node:assert/strict";
import { exportHtml, shareName } from "../src/exporthtml.js";

test("share names keep dots, replace unsafe characters and preserve the new extension", () => {
  assert.equal(shareName("notes.v2.MARKDOWN", ".html"), "notes.v2.html");
  assert.equal(shareName("a/b\\c\n\0\x7f.txt", ".md"), "a_b_c___.md");
  assert.equal(shareName("", ".md"), "untitled.md");
  for (const c of ["a", "漢", "🌙"]) {
    const name = shareName(c.repeat(300), ".html");
    assert.ok(name.length <= 100 && Buffer.byteLength(name) <= 255);
    assert.ok(name.endsWith(".html") && !name.includes("\ufffd"));
  }
});

test("standalone export escapes the title and preserves sanitized content and inline styles", () => {
  const body = '<table></table><span class="katex">x</span><svg></svg><img src="pic.png"><pre>graph LR</pre>';
  const html = exportHtml("</title><script>&", body, "table { color:red }");
  assert.match(html, /<meta charset="utf-8">/);
  assert.match(html, /Content-Security-Policy.*script-src 'none'/);
  assert.match(html, /<title>&lt;\/title&gt;&lt;script&gt;&amp;<\/title>/);
  assert.doesNotMatch(html, /<script/i);
  assert.ok(html.includes(body) && html.includes("table { color:red }"));
});
