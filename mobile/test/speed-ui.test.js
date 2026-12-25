// What makes large files open fast must not change what is drawn (real page, see browser.js). Behaviour only, no times:
// computers differ. Skipped when there is no Chromium.
import test, { after, before } from "node:test";
import assert from "node:assert/strict";
import { openPage } from "./browser.js";
import { makeComment } from "../src/comments.js";

const URI = "content://a/x.md";
let page;
before(async () => { page = await openPage(); });
after(() => page?.close());
// quotes: [line, quote] of the comments that are there when fn runs in the page with the text.
function ui(name, text, quotes, fn, check, { wide } = {}) {
  test(name, async (t) => {
    if (!page) return t.skip("no Chromium here");
    await page.send("Emulation.setDeviceMetricsOverride", { width: wide ? 1100 : 390, height: 800, deviceScaleFactor: 1, mobile: false });
    await page.load();
    const comments = quotes.map(([line, quote], i) => ({ ...makeComment({ line, end: line + 1, quote, note: "n" }, text), id: i + 1 }));
    await page.run((key, json) => localStorage.setItem(key, json), "mdview.comments:" + URI, JSON.stringify(comments));
    await page.run(() => {
      window.S = { drawn: 0, marks: () => [...(CSS.highlights.get("mdnote") || [])].map(String),
        lines: () => [...document.querySelectorAll("article *")].filter((e) => e.mdLines).map((e) => `${e.tagName} ${e.mdLines.join("-")}`) };
      const set = CSS.highlights.set;
      CSS.highlights.set = function (...a) { S.drawn++; return set.apply(this, a); };
    });
    check(await page.run(fn, text, URI));
    assert.deepEqual(page.errors, []);
  });
}

const RAW = `# a

<p data-lines="k0:1-2" DATA-LINE="7">forged</p>

<form data-lines="x"><input name="getAttribute"><input name="removeAttribute"><input name="attributes">a form with fields named like methods</form>

- one
  - two

<div data-lines="a:b:c">

in *it*

</div>

| a |
|---|
| b |
`;
for (const github of [false, true]) {
  ui("blocks know their lines, raw HTML has none and leaves no trace" + (github ? " (GitHub)" : ""), RAW, [], github ? async (text, uri) => {
    T.showDoc({ uri, name: "x.md", text, folder: { github: true, tree: "github:o/r", name: "o/r", path: ["x.md"] } });
    return [S.lines(), T.$("article").innerHTML];
  } : async (text, uri) => { await T.open(uri, text); return [S.lines(), T.$("article").innerHTML]; }, ([lines, html]) => {
    assert.deepEqual(lines, ["H1 0-1", "UL 6-8", "LI 6-8", "UL 7-8", "LI 7-8", "P 11-12", "TABLE 15-18", "THEAD 15-16", "TR 15-16", "TBODY 17-18", "TR 17-18"]);
    assert.ok(html.includes("forged"));
    assert.doesNotMatch(html, /data-lines|<form/);
  });
}

ui("DOMPurify still takes out what could run", `<a href="javascript:alert(1)" onclick="alert(1)">x</a> <img src="data:text/html,x" onerror="alert(1)"> [y](javascript:alert(1))

<svg><a xlink:href="javascript:alert(1)"><text>z</text></a><script>alert(1)</script></svg><iframe src="//e.example"></iframe><object data="x"></object><style>*{}</style>
`, [], async (text, uri) => { await T.open(uri, text); return T.$("article").innerHTML; },
(html) => assert.doesNotMatch(html, /href="javascript|onclick|onerror|<script|<iframe|<object|<style/i));

const NOTES = "# Title with `code`\n\nsome **bold words** here[^1]\n\n- one *soft* item\n  - nested item\n\n<div>raw text</div>\n\n> quoted words\n\n" +
  "| a | b |\n|---|---|\n| cell one | two |\n\n```js\nconst a = \"text\"; // end\n```\n\nlast words\n\n[^1]: the footnote says\n";
const QUOTES = [[0, "with code"], [2, "some bold words"], [4, "one soft"], [5, "nested"], [7, "raw text"], [9, "quoted"], [13, "one"], [16, 'a = "text"; // end'], [19, "last"], [21, "footnote"]];
ui("comments are drawn once when a file opens, each at its passage", NOTES, QUOTES, async (text, uri) => {
  await T.open(uri, text);
  await T.wait(200);
  return [S.drawn, S.marks()];
}, ([drawn, marks]) => {
  assert.equal(drawn, 1);
  assert.deepEqual(marks, QUOTES.map(([, q]) => q));
});
ui("they have their colour in whatever is inside the article, in both themes", NOTES, QUOTES, async (text, uri) => {
  await T.open(uri, text);
  const at = (s, name) => getComputedStyle(T.$("article " + s), `::highlight(${name})`).backgroundColor, out = [];
  for (const theme of ["light", "dark"]) {
    document.documentElement.dataset.theme = theme;
    out.push(["mdnote", "mddraft"].map((name) => [...new Set(["h1 code", "p strong", "li em", "td", "pre code span", "blockquote p"].map((s) => at(s, name)))]));
  }
  return out;
}, (colours) => assert.deepEqual(colours, [[["rgba(130, 80, 223, 0.16)"], ["rgba(130, 80, 223, 0.34)"]], [["rgba(171, 125, 248, 0.24)"], ["rgba(171, 125, 248, 0.46)"]]]));
ui("comments come back after the editor, a search, a change of the text and a clean copy", NOTES, QUOTES, async (text, uri) => {
  await T.open(uri, text);
  const out = [], look = async () => { await T.wait(100); out.push(S.marks().length); };
  T.setMode("edit"); await look();
  T.setMode("view"); await look();
  T.setMode("edit"); T.setMode("view"); await look();
  T.openFind(); T.$("#f-q").value = "words"; T.runFind(); await T.until(() => T.$("mark.mdfind")); await look();
  T.onBack(); await look();
  T.snapshotHtml(); await look();
  T.setMode("edit"); T.type("new first line\n\n" + text); T.setMode("view"); await look();
  return out;
}, (counts) => assert.deepEqual(counts, [0, 10, 10, 10, 10, 10, 10]));
ui("beside the editor they follow the text", NOTES, QUOTES, async (text, uri) => {
  await T.open(uri, text);
  T.setMode("edit"); await T.wait(100);
  const before = S.marks().length;
  T.type("new first line\n\n" + text);
  await T.until(() => T.$("article").textContent.includes("new first line")); await T.wait(100);
  return [before, S.marks()];
}, ([before, marks]) => { assert.equal(before, 10); assert.deepEqual(marks, QUOTES.map(([, q]) => q)); }, { wide: true });
