// Comments on passages in the real page at phone width (see browser.js). Skipped when there is no Chromium.
import test, { after, before } from "node:test";
import assert from "node:assert/strict";
import { openPage } from "./browser.js";

let page;
before(async () => { page = await openPage(); });
after(() => page?.close());
async function fresh({ width = 390 } = {}) {
  await page.send("Emulation.setDeviceMetricsOverride", { width, height: 800, deviceScaleFactor: 1, mobile: false });
  await page.run(() => localStorage.clear());
  await page.load();
  await helpers();
}
// C: what a user does. C.select(from, to?) selects text of the preview, from the first `from` to the end of `to`.
const helpers = () => page.run(() => {
  const { $ } = T, all = () => [...document.querySelectorAll("#n-list li button")];
  window.C = {
    select(from, to = from, root = $("article")) {
      const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT), r = document.createRange();
      let begun = false, n;
      while ((n = w.nextNode())) {
        if (!begun && n.data.includes(from)) { r.setStart(n, n.data.indexOf(from)); begun = true; }
        if (begun && n.data.includes(to)) { r.setEnd(n, n.data.indexOf(to) + to.length); break; }
      }
      getSelection().removeAllRanges(); getSelection().addRange(r);
    },
    button: () => T.until(() => !$("#b-comment").hidden, 2000),
    async start(from, to) { C.select(from, to); await C.button(); $("#b-comment").click(); await T.wait(20); return $("#n-quote").textContent; },
    write(note) { $("#n-text").value = note; $("#n-text").dispatchEvent(new Event("input")); },
    async add(note, from, to) { const q = await C.start(from, to); C.write(note); $("#n-save").click(); await T.wait(20); return q; },
    sheet: () => ($("#notes").hidden ? null : $("#n-title").textContent),
    error: () => ($("#n-error").hidden ? "" : $("#n-error").textContent),
    async list() { if (C.sheet()) T.onBack(); $("#d-comments").click(); await T.wait(20); return all().map((b) => [...b.children].map((x) => x.textContent)); },
    async tap(i) { all()[i].click(); await T.wait(30); },
    async copy() { let got; navigator.clipboard.writeText = async (t) => { got = t; }; await C.list(); $("#n-copy").click(); await T.wait(20); T.onBack(); return got; },
    marks: (name = "mdnote") => [...(CSS.highlights.get(name) || [])].map(String),
    outlined: () => [...document.querySelectorAll(".mdnote")].map((x) => x.tagName),
    toast: () => $("#toast").textContent,
    stored: (uri) => JSON.parse(localStorage.getItem("mdview.comments:" + uri) || "null"),
  };
});
function ui(name, fn, check, options) {
  test(name, async (t) => {
    if (!page) return t.skip("no Chromium here");
    await fresh(options);
    check(await page.run(fn));
    assert.deepEqual(page.errors, []);
  });
}

ui("select, comment, read, change, delete, copy as a prompt", async () => {
  await T.open("content://a/plan.md", "# Plan\n\nWe store the *tokens* in the database.\n\n- one\n- two\n");
  const before = T.$("article").innerHTML, idle = T.$("#b-comment").hidden;
  const quote = await C.add("How long?\nAnd why?", "store", "in the");
  const first = [C.sheet(), T.$("#b-comment").hidden, C.marks(), C.toast()];
  await C.add("Three?", "two");
  const prompt = await C.copy(), rows = await C.list();
  await C.tap(0);
  const read = [C.sheet(), T.$("#n-text").value, document.activeElement.id];
  C.write("How long, in days?"); T.$("#n-save").click();
  const listed = (await C.list())[0][2];
  await C.tap(1); T.$("#n-delete").click(); await T.press("Delete");
  const left = (await C.list()).length;
  T.onBack();
  return { idle, quote, first, prompt, rows, read, listed, left, same: T.$("article").innerHTML === before, stored: C.stored("content://a/plan.md").length, name: T.$("#d-comments").textContent };
}, (r) => {
  assert.deepEqual([r.idle, r.quote], [true, "store the tokens in the"]);
  assert.deepEqual(r.first, [null, true, ["store the tokens in the"], "Comment saved. ☰ → Comments lists them all."]);
  assert.equal(r.prompt, "Please address these comments on `plan.md`:\n\n1. Line 3:\n   > store the tokens in the\n\n   How long?\n   And why?\n\n2. Line 6:\n   > two\n\n   Three?\n");
  assert.deepEqual(r.rows, [["Line 3", "store the tokens in the", "How long?\nAnd why?"], ["Line 6", "two", "Three?"]]);
  assert.deepEqual(r.read, ["Comment", "How long?\nAnd why?", ""]);
  assert.deepEqual([r.listed, r.left, r.same, r.stored, r.name], ["How long, in days?", 1, true, 1, "Comments (1)"]);
});

test("real taps: the button takes the selection, a tap on the mark opens the comment, one on a link or a selection doesn't", async (t) => {
  if (!page) return t.skip("no Chromium here");
  await fresh();
  await page.send("Emulation.setTouchEmulationEnabled", { enabled: true });
  const tap = async (fn) => {
    const [x, y] = await page.run(fn);
    await page.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x, y }] });
    await page.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
    await page.run(() => T.wait(400));
    return page.run(() => [C.sheet(), T.$("#n-quote").textContent, document.activeElement.id, (window.opened || []).length]);
  };
  await page.run(async () => { await T.open("content://a/1.md", "Some words here, then [a link](https://example.invalid/) and more.\n\nOther text.\n"); C.select("words", "more"); await C.button(); });
  const middle = "(s) => { const b = document.querySelector(s).getBoundingClientRect(); return [b.x + b.width / 2, b.y + b.height / 2]; }";
  const at = (s) => `() => (${middle})(${JSON.stringify(s)})`;
  assert.deepEqual(await tap(at("#b-comment")), ["New comment", "words here, then a link and more", "n-text", 0]);
  await page.run(() => { C.write("n"); T.$("#n-save").click(); });
  const word = () => { const [r] = CSS.highlights.get("mdnote"), b = r.getClientRects()[0]; return [b.x + 5, b.y + b.height / 2]; };
  assert.deepEqual((await tap(word)).slice(0, 2), ["Comment", "words here, then a link and more"]);
  await page.run(() => { T.onBack(); C.select("Other"); });
  assert.equal((await tap(word))[0], null);
  await page.run(() => getSelection().removeAllRanges());
  const link = await tap(at("article a"));
  assert.deepEqual([link[0], link[3]], [null, 1]);
  await page.send("Emulation.setTouchEmulationEnabled", { enabled: false });
});

ui("what is quoted: only what can be seen, formulas and diagrams as their source", async () => {
  T.MdFile.openFolder = async () => { throw new Error("cancelled"); };
  await T.open("content://a/1.md", ["Start $x^2$ and $\\phantom{delete}y$ end.", "", "```js", "let a  = 1;", "b();", "```", "", "```mermaid", "%% secret", "graph TD; A-->B", "```", "",
    "Shown <span style='display:none'>H1</span><span style='opacity:0'>H2</span><span style='font-size:1px'>H3</span><span style='color:#fff'>H4</span><span style='position:absolute;left:-9999px'>H5</span>text ![pic](i.png).", "",
    "<details><summary>More</summary><p>closed</p></details>", "", "| a | b |", "|---|---|", "| c | d |", "", "Last[^1].", "", "[^1]: The note."].join("\n"));
  await T.until(() => document.querySelector("article svg"));
  await T.until(() => document.querySelector("article .image-placeholder"));
  const whole = await C.start("Start", "Last");
  T.$("#n-text").value = "x"; T.$("#n-save").click();
  const rows = await C.list(); T.onBack();
  const math = await C.start("Start", "end."); T.$("#n-cancel").click();
  const foot = await C.add("f", "The note"), found = C.marks();
  C.select("closed"); await T.wait(250);
  T.$("#b-comment").click();
  return { whole: whole.split("\n"), rows, math, foot, found, foots: (await C.list()).pop(), refused: C.toast() };
}, (r) => {
  assert.deepEqual(r.whole, ["Start $x^2$ and $y$ end.", "let a  = 1;", "b();", "graph TD; A-->B", "Shown text .", "More", "a\tb", "c\td", "Last"]);
  assert.deepEqual(r.rows[0][0], "Lines 1–21");
  assert.equal(r.math, "Start $x^2$ and $y$ end.");
  assert.deepEqual([r.foot, r.found.includes("The note"), r.foots[0]], ["The note", true, "Line 23"]);
  assert.equal(r.refused, "There is no text to comment on");
});

ui("lines: items with lists in them, rows, raw HTML, the second of two equal quotes", async () => {
  await T.open("content://a/1.md", "---\nk: v\n---\n- parent\n  - child\n- yes and yes\n\n| h |\n|---|\n| cell |\n\n<div>raw</div>\n\nend\n\n> quote\n> more\n");
  const line = async (from, to, root) => { C.select(from, to, root); await C.button(); T.$("#b-comment").click(); await T.wait(20); const l = T.$("#n-where").textContent; T.$("#n-cancel").click(); return l; };
  const out = [await line("parent"), await line("child"), await line("cell"), await line("raw"), await line("quote", "more"), await line("child", "cell"), await line("parent", "end")];
  const r = document.createRange(), n = [...document.querySelectorAll("article li")].pop().firstChild;
  r.setStart(n, 8); r.setEnd(n, 11); getSelection().removeAllRanges(); getSelection().addRange(r);
  await C.button(); T.$("#b-comment").click(); C.write("2nd"); T.$("#n-save").click(); await T.wait(20);
  const [m] = CSS.highlights.get("mdnote");
  return [...out, m.startOffset];
}, (r) => assert.deepEqual(r, ["Line 4", "Line 5", "Line 10", "Line 12", "Lines 16–17", "Lines 5–10", "Lines 4–14", 8]));

ui("a comment follows its passage: another app's version, own edits, a passage that goes and comes back", async () => {
  const uri = "content://a/1.md", text = "# T\n\nWe store tokens in the database for a day.\n\nEnd.\n";
  await T.open(uri, text);
  await C.add("n", "tokens");
  T.files[uri] = { text: "New first line.\n\n" + text };
  await T.checkDisk(); await T.wait(50);
  const moved = [(await C.list())[0][0], C.marks()]; T.onBack();
  T.setMode("edit"); T.type("New first line.\n\n# T\n\nWe store no tokens in the database, never.\n\nEnd.\n"); await T.wait(50);
  T.setMode("view"); await T.wait(50);
  const edited = [(await C.list())[0][0], C.marks()]; T.onBack();
  const dirty = await C.copy(), disk = C.stored(uri)[0].now;
  T.setMode("edit"); T.type("New first line.\n\n# T\n\nEnd.\n"); await T.wait(900);
  T.setMode("view"); await T.wait(50);
  const gone = [(await C.list())[0][0], C.marks(), C.outlined()];
  await C.tap(0);
  const sheet = T.$("#n-where").textContent; T.onBack(); T.onBack();
  const prompt = await C.copy();
  await T.save(); await T.wait(20);
  const kept = C.stored(uri)[0].stale;
  T.files[uri] = { text }; await T.checkDisk(); await T.wait(50);
  return { moved, edited, dirty: dirty.includes("aren't saved"), disk, gone, sheet, prompt: prompt.includes("Line 5 (this passage has changed since"), kept, back: [(await C.list())[0][0], C.marks()] };
}, (r) => {
  assert.deepEqual(r.moved, ["Line 5", ["tokens"]]);
  assert.deepEqual(r.edited, ["Line 5", ["tokens"]]);
  assert.deepEqual([r.dirty, r.disk], [true, ""]);   // the file doesn't have the edit yet
  assert.deepEqual(r.gone, ["Line 5 · passage changed", [], []]);
  assert.equal(r.sheet, "Line 5 · passage changed");
  assert.deepEqual([r.prompt, r.kept, r.back], [true, true, ["Line 3", ["tokens"]]]);
});

ui("Back keeps a half-typed note, also through closing the app; Cancel doesn't", async () => {
  const uri = "content://a/1.md";
  await T.open(uri, "First words.\n\nSecond words.\n");
  await C.start("First"); C.write("half a");
  T.onBack(); await T.wait(20);
  const after = [T.doc.open, C.sheet(), C.toast(), C.marks("mddraft"), C.stored(uri)];
  await C.add("done", "Second");
  await C.list(); await C.tap(1); C.write("done, or not"); T.escape(); await T.wait(20);   // back in the list
  const rows = await C.list();
  T.onBack();
  let copied = await C.copy(); const said = C.toast();
  await T.open("content://a/2.md", "First words.\n");
  const other = await C.list(); T.onBack();
  await T.open(uri, "New\n\nFirst words.\n\nSecond words.\n"); await T.wait(30);
  await C.list(); await C.tap(0);
  const again = [C.sheet(), T.$("#n-where").textContent, T.$("#n-text").value];
  C.write("half a thought"); T.$("#n-save").click(); await T.wait(20);
  await C.list(); await C.tap(1);
  const second = [C.sheet(), T.$("#n-text").value];
  T.$("#n-cancel").click();
  return { after, rows, said, copied: copied.includes("half"), other, again, second, end: await C.list(), left: Object.keys(localStorage).filter((k) => k.includes("Drafts")) };
}, (r) => {
  assert.deepEqual(r.after, [true, null, "Kept unfinished in ☰ → Comments", ["First"], null]);
  assert.deepEqual(r.rows, [["Line 1 · unfinished", "First", "half a"], ["Line 3 · unfinished", "Second", "done, or not"]]);
  assert.deepEqual([r.said, r.copied, r.other], ["1 comment copied, without the unfinished ones", false, []]);
  assert.deepEqual(r.again, ["New comment", "Line 3", "half a"]);
  assert.deepEqual(r.second, ["Comment, not saved yet", "done, or not"]);
  assert.deepEqual(r.end, [["Line 3", "First", "half a thought"], ["Line 5", "Second", "done"]]);
  assert.deepEqual(r.left, []);
});

test("comments and drafts are there after the app was closed", async (t) => {
  if (!page) return t.skip("no Chromium here");
  await fresh();
  const text = "One.\n\nTwo.\n";
  await page.run(async (text) => { await T.open("content://a/1.md", text); await C.add("kept", "One"); await C.start("Two"); C.write("typing"); await T.wait(400); }, text);
  await page.load({ keep: true });
  await helpers();
  assert.deepEqual(await page.run(async (text) => { await T.open("content://a/1.md", text); await T.wait(30); return [C.marks(), await C.list()]; }, text),
    [["One"], [["Line 1", "One", "kept"], ["Line 3 · unfinished", "Two", "typing"]]]);
});

ui("full storage: said in the sheet, and the note stays there", async () => {
  await T.open("content://a/1.md", "One.\n\nTwo.\n");
  localStorage.setItem("fill", "x".repeat(5 * 1024 * 1024 - 400));
  await C.start("One"); C.write("w".repeat(600)); T.$("#n-save").click();
  const full = [C.sheet(), C.error(), T.$("#n-text").value.length, C.stored("content://a/1.md")];
  T.onBack(); await T.wait(20);
  const said = C.toast();
  await T.open("content://a/2.md", "x"); await T.open("content://a/1.md", "One.\n\nTwo.\n");
  const kept = (await C.list())[0][2].length;
  localStorage.removeItem("fill");
  await C.tap(0); T.$("#n-save").click(); await T.wait(20);
  const list = await C.list(); T.onBack();
  navigator.clipboard.writeText = async () => { throw new Error("no"); };
  await C.list(); T.$("#n-copy").click(); await T.wait(20);
  return [full, said, kept, list.length, C.stored("content://a/1.md").length, C.toast()];
}, ([full, said, kept, ...rest]) => {
  assert.deepEqual([full[0], full[2], full[3]], ["New comment", 600, null]);
  assert.match(full[1], /^Not saved\. The storage of mdview/);
  assert.match(said, /kept until you close mdview/);
  assert.deepEqual([kept, ...rest], [301, 1, 1, "Could not copy the comments. Try Share… instead."]);
});

ui("Save as: a new file's comments go with it, a copied file keeps its own, thrown away text takes them along", async () => {
  const keys = () => Object.keys(localStorage).filter((k) => k.startsWith("mdview.comment")).sort();
  T.showDoc({ uri: null, name: "untitled.md", text: "" }, { mode: "edit" });
  T.type("Hello there.\n"); T.setMode("view"); await T.wait(30);
  await C.add("n1", "Hello");
  await C.start("there"); C.write("half"); T.onBack();
  const untitled = keys();
  let n = 0;
  T.MdFile.saveAs = async ({ text }) => { const uri = `content://a/${++n}.md`; T.files[uri] = { text }; return { uri, name: n + ".md", writable: true }; };
  T.$("#d-saveas").click(); await T.until(() => T.doc.uri === "content://a/1.md"); await T.wait(30);
  const saved = [keys(), C.marks(), C.marks("mddraft")];
  T.$("#d-saveas").click(); await T.until(() => T.doc.uri === "content://a/2.md"); await T.wait(30);
  const copied = [C.stored("content://a/1.md").length, C.stored("content://a/2.md").length, (await C.list()).length];
  T.onBack();
  T.showDoc({ uri: null, name: "untitled.md", text: "" }, { mode: "edit" });
  T.type("Bad idea.\n"); T.setMode("view"); await T.wait(30); await C.add("x", "idea");
  T.$("#d-close").click(); await T.press("Discard"); await T.wait(30);
  return { untitled, saved, copied, end: keys() };
}, (r) => {
  assert.deepEqual(r.untitled, ["mdview.commentDrafts:draft:new", "mdview.comments:draft:new"]);
  assert.deepEqual(r.saved, [["mdview.commentDrafts:content://a/1.md", "mdview.comments:content://a/1.md"], ["Hello"], ["there"]]);
  assert.deepEqual(r.copied, [1, 1, 2]);
  assert.deepEqual(r.end, ["mdview.commentDrafts:content://a/2.md", "mdview.comments:content://a/1.md", "mdview.comments:content://a/2.md"]);
});

ui("comments of restored text: a new file, and a file that can't be read any more after a crash", async () => {
  T.showDoc({ uri: null, name: "untitled.md", text: "" }, { mode: "edit" });
  T.type("My novel.\n"); T.setMode("view"); await T.wait(30); await C.add("n1", "novel");
  T.$("#w-new").click(); await T.press("Cancel");
  T.doc.open = false;   // the app was ended
  T.$("#w-new").click(); await T.press("Restore"); T.setMode("view"); await T.wait(50);
  const novel = [T.doc.newKey, C.marks()];
  T.doc.open = false;
  const uri = "content://a/lent.md";
  await T.open(uri, "Borrowed text.\n"); await C.add("n2", "text");
  T.setMode("edit"); T.type("Borrowed text.\n\nMore.\n"); await T.wait(900);
  delete T.files[uri]; T.doc.open = false;
  await T.simulateCrashRestart(); T.setMode("view"); await T.wait(50);
  return [novel, T.doc.uri, C.marks(), C.stored(T.doc.newKey).length, C.stored(uri).length];
}, (r) => assert.deepEqual(r, [["draft:new", ["novel"]], null, ["text"], 1, 1]));

ui("GitHub files have comments, named with their repository; Share sends the prompt; Delete all asks", async () => {
  const uri = "https://github.com/o/r/tree/main/docs/a.md", folder = { tree: "https://github.com/o/r/tree/main", name: "o/r", github: true, path: ["docs", "a.md"] };
  const show = () => T.showDoc({ uri, name: "a.md", text: "Read me.\n", writable: false, folder });
  show();
  await C.add("n", "Read");
  await T.open("content://a/1.md", "x"); show(); await T.wait(30);
  let sent; T.MdFile.share = async (o) => { sent = o; };
  await C.list(); T.$("#n-share").click(); await T.wait(20);
  T.$("#n-clear").click(); await T.press("Cancel");
  const kept = C.stored(uri).length;
  T.$("#n-clear").click(); const asked = T.dialog(); await T.press("Delete");
  return [C.marks(), sent, kept, asked, C.stored(uri), await C.list(), T.$("#n-none").hidden, T.$("#n-copy").hidden];
}, ([, sent, ...rest]) => {
  assert.deepEqual([sent.name, sent.mime, sent.asFile], ["a-comments.txt", "text/plain", false]);
  assert.ok(sent.text.startsWith("Please address these comments on `o/r: docs/a.md`:\n\n1. Line 1:\n   > Read\n\n   n\n"));
  assert.deepEqual(rest, [1, "Delete the comment?", null, [], false, true]);
});

ui("search marks, drawing again and the editor beside the preview leave the marks right", async () => {
  const at = () => { const [r] = CSS.highlights.get("mdnote") || []; return r ? [String(r), r.getClientRects().length > 0] : null; };
  await T.open("content://a/1.md", "alpha beta gamma\n\nbeta\n");
  await C.add("n", "pha beta ga", "pha beta ga");
  T.openFind(false); T.$("#f-q").value = "beta"; T.runFind(true); await T.wait(30);
  const finding = [at(), await C.start("alpha", "gamma")]; T.$("#n-cancel").click();
  T.escape(); await T.wait(30);
  const closed = at();
  T.setMode("edit"); await T.wait(50);
  T.type("new\n\nalpha beta gamma\n\nbeta\n"); await T.wait(300);
  const split = [document.body.dataset.mode, at()];
  C.select("alpha"); await C.button();
  const b = T.$("#b-comment").getBoundingClientRect(), f = T.$("#fmt").getBoundingClientRect(), free = b.bottom < f.top;
  T.setMode("view"); await T.wait(50);
  return [finding, closed, split, free, at()];
}, (r) => {
  const good = ["pha beta ga", true];
  assert.deepEqual(r, [[good, "alpha beta gamma"], good, ["split", good], true, good]);
}, { width: 1100 });

// share() gives whether the shared HTML has anything of a comment in it.
const paper = async () => {
  let html, during;
  T.MdFile.share = async (o) => { html = o.text; };
  T.MdFile.print = async () => { during = [CSS.highlights?.size || 0, document.querySelectorAll(".mdnote").length]; };
  await T.open("content://a/1.md", "One two.\n\nMove ten users first.\n");
  await C.add("private remark", "One"); await C.add("private too", "Move ten");
  T.files["content://a/1.md"] = { text: "One two.\n\nMove five users first.\n" };   // this quote isn't there any more
  await T.checkDisk(); await T.wait(50);
  const marks = CSS.highlights ? C.marks() : [], outlined = C.outlined();
  T.$("#d-print").click(); await T.until(() => during); await T.wait(50);
  T.$("#d-share").click(); await T.press("HTML (.html)"); await T.until(() => html); await T.wait(50);
  const after = C.outlined();
  document.querySelector(".mdnote").click(); await T.wait(20);
  return [marks, outlined, during, /private|mdnote/.test(html.split("</style>")[1]), after, C.sheet()];
};
ui("not in print or shared HTML; an edited passage whose words are gone is outlined", paper,
  (r) => assert.deepEqual(r, [["One"], ["P"], [0, 0], false, ["P"], "Comment"]));
test("a WebView without the highlight API outlines the blocks", async (t) => {
  if (!page) return t.skip("no Chromium here");
  const { identifier } = await page.send("Page.addScriptToEvaluateOnNewDocument", { source: "delete CSS.__proto__.highlights; delete CSS.highlights; delete window.Highlight;" });
  try {
    await fresh();
    assert.deepEqual(await page.run(paper), [[], ["P", "P"], [0, 0], false, ["P", "P"], "Comment"]);
    assert.equal(await page.run(() => "highlights" in CSS), false);
    assert.deepEqual(page.errors, []);
  } finally { await page.send("Page.removeScriptToEvaluateOnNewDocument", { identifier }); }
});

ui("a passage that is changed and commented shows both, after a reload and beside each other's buttons; neither is shared", async () => {
  const uri = "content://a/1.md", old = "# T\n\nMove ten users first.\n\n![p](p.png)\n\n- same\n- [ ] Call the bank\n";
  const both = () => [...document.querySelectorAll("article .mdnew")].map((x) => [x.tagName, x.classList.contains("mdnote"), C.marks().some((m) => x.textContent.includes(m))]);
  await T.open(uri, old);
  await C.add("n1", "ten users"); await C.add("n2", "Call the bank");
  T.files[uri] = { text: old.replace("Move ten users first.", "Move ten users first, then wait.").replace("Call the", "Phone the") };
  await T.checkDisk(); await T.wait(80);
  const reloaded = both(), html = T.snapshotHtml().split("</style>")[1], after = both();
  await T.open("content://a/2.md", "x"); await T.open(uri, old + "\nMore.\n"); await T.wait(50);   // read again, changed again
  const again = both();
  C.select("More"); await C.button();
  const a = T.$("#changes").getBoundingClientRect(), b = T.$("#b-comment").getBoundingClientRect();
  return { reloaded, html: /mdnew|mdnote|mdcut/.test(html), after, again, marks: C.marks(), apart: a.width > 0 && a.right <= b.left };
}, (r) => {
  const both = [["P", false, true], ["LI", true, false]];
  assert.deepEqual([r.reloaded, r.html, r.after], [both, false, both]);
  assert.deepEqual([r.again.length > 0, r.marks, r.apart], [true, ["ten users", "Call the bank"], true]);
});

ui("on a small phone there is room for a long count of changes beside the button", async () => {
  await T.open("content://a/1.md", Array.from({ length: 1200 }, (_, i) => "x" + i).join("\n\n"));
  T.files["content://a/1.md"] = { text: Array.from({ length: 1200 }, (_, i) => (i % 2 ? "x" : "y") + i).join("\n\n") };
  await T.checkDisk(); T.nextChange();
  C.select("y"); await C.button();
  const a = T.$("#changes").getBoundingClientRect(), b = T.$("#b-comment").getBoundingClientRect();
  return [T.$("#c-count").textContent, a.right < b.left, b.right <= innerWidth];
}, (r) => { assert.match(r[0], /^1 of \d{3}$/); assert.deepEqual(r.slice(1), [true, true]); }, { width: 320 });

ui("undo and redo in the editor, and search marks that come late", async () => {
  await T.open("content://a/1.md", "One line of text here.\n\nMove ten users first.\n\nThe end of it.\n");
  await C.add("n", "ten users");
  const see = async () => { await T.wait(900); T.setMode("view"); await T.wait(50); const r = [C.marks(), (await C.list())[0][0]]; T.onBack(); T.setMode("edit"); await T.wait(30); return r; };
  T.setMode("edit");
  const e = T.$("#editor"); e.focus(); e.setSelectionRange(0, 48); document.execCommand("insertText", false, "New\n\nNew");
  const gone = await see();
  T.$("[data-fmt=undo]").click(); const undone = await see();
  T.$("[data-fmt=redo]").click(); const again = await see();
  T.$("[data-fmt=undo]").click(); await T.wait(50); T.setMode("view"); await T.wait(50);
  T.openFind(false); T.findState.regex = true; T.$("#f-q").value = "(t\\w+ )+users"; T.runFind(true);
  await T.until(() => document.querySelector("mark.mdfind")); await T.wait(30);
  return [gone, undone, again, document.querySelectorAll("mark.mdfind").length > 0, C.marks(), CSS.highlights.get("mdnote").values().next().value.getClientRects().length > 0];
}, (r) => {
  const stale = [[], "Line 3 · passage changed"], good = [["ten users"], "Line 3"];
  assert.deepEqual(r, [stale, good, stale, true, ["ten users"], true]);
});

ui("text nested too deeply to be drawn", async () => {
  await T.open("content://a/1.md", "Before.\n\n" + ">".repeat(130) + " deep words\n\nAfter.\n");
  const quote = await C.add("n", "deep words");
  return [quote, (await C.list())[0][0]];
}, (r) => assert.deepEqual(r, ["deep words", "Line 3"]));

ui("full storage: the hashes of change marks make room for a comment", async () => {
  localStorage.setItem("mdview.seen", JSON.stringify([{ u: "content://x", k: "y".repeat(3000) }]));
  localStorage.setItem("fill", "x".repeat(5 * 1024 * 1024 - 3400));
  await T.open("content://a/1.md", "One.\n");
  await C.add("w".repeat(600), "One");
  return [C.sheet(), C.stored("content://a/1.md").length];
}, (r) => assert.deepEqual(r, [null, 1]));

ui("document text can't pose as the app: headings and boxes with its names", async () => {
  await T.open("content://a/1.md", "# Notes\n\n# B comment\n\n<div id='n-text'>x</div>\n\nabc\n");
  await C.add("n", "abc");
  return [T.$("article h1").id, T.$("#notes").tagName, C.stored("content://a/1.md")[0].note];
}, (r) => assert.deepEqual(r, ["doc:notes", "DIV", "n"]));

ui("a large file with 200 comments: 200 is the most, and it stays quick", async () => {
  const uri = "content://a/big.md", par = (i) => `Paragraph ${i} says a few words about topic ${i % 97}, and more words after them.`;
  const text = Array.from({ length: 3000 }, (_, i) => par(i)).join("\n\n");
  localStorage.setItem("mdview.comments:" + uri, JSON.stringify(Array.from({ length: 200 }, (_, i) => ({ id: i + 1, line: i * 20, end: i * 20 + 1, quote: `Paragraph ${i * 10} says`, note: "n", source: par(i * 10) }))));
  await T.open(uri, text); await T.until(() => !T.building()); await T.wait(50);
  const marks = C.marks().length;
  C.select("Paragraph 1 "); await C.button(); T.$("#b-comment").click();
  const refused = [C.sheet(), C.toast()];
  const began = performance.now();
  T.$("article").append("x"); await T.wait(0);
  return [marks, refused, performance.now() - began < 1500];
}, (r) => assert.deepEqual(r, [200, [null, "This file has 200 comments, and mdview keeps no more than that per file. Delete some to add this one."], true]));

ui("Save As with full storage keeps the comments of a new file, and stores them when there is room", async () => {
  T.$("#w-new").click(); await T.wait(50); T.type("one\n\ntwo\n"); await T.wait(900); T.setMode("view"); await T.wait(30);
  await C.add("my long note ".repeat(300), "two");
  T.MdFile.saveAs = async (o) => { T.files["content://a/9.md"] = { text: o.text }; return { uri: "content://a/9.md", name: "9.md", writable: true }; };
  // Room for as much as the note takes, but not for a second copy of it.
  const set = Storage.prototype.setItem, size = () => Object.values(localStorage).join("").length;
  let most = size() + 1000;
  Storage.prototype.setItem = function (k, v) { if (size() - (this.getItem(k) || "").length + v.length > most) throw new DOMException("full", "QuotaExceededError"); set.call(this, k, v); };
  T.$("#d-saveas").click();
  const told = await T.until(T.dialog); await T.press("OK");
  const now = (await C.list()).length; T.onBack();
  most = 100;
  await T.open("content://a/2.md", "x");
  await T.open("content://a/9.md", "one\n\ntwo\n");
  const back = [(await C.list()).length, C.stored("content://a/9.md")]; T.onBack();
  most = 1e6;
  await T.open("content://a/2.md", "x");
  Storage.prototype.setItem = set;
  return [told, now, back, C.stored("content://a/9.md")?.length];
}, (r) => assert.deepEqual(r, ["Comments not stored", 1, [1, null], 1]));

ui("raw HTML can't look like a mark of the app", async () => {
  await T.open("content://a/1.md", "<p class='mdnew mdnote x'>a</p>\n\n<p class='mdcut mdcut-end'>b</p>\n");
  return document.querySelectorAll("article .mdnew, article .mdnote, article .mdcut, article .mdcut-end").length + T.$("article p").className;
}, (r) => assert.equal(r, "0x"));

ui("a draft that can't be stored is said once", async () => {
  await T.open("content://a/1.md", "x"); T.setMode("edit");
  const set = Storage.prototype.setItem, said = [];
  Storage.prototype.setItem = function (k, v) { if (k.startsWith("draft:")) throw new DOMException("full", "QuotaExceededError"); set.call(this, k, v); };
  for (const text of ["x1", "x12"]) { T.$("#toast").textContent = ""; T.type(text); await T.wait(900); said.push(/storage .* is full/.test(C.toast())); }
  Storage.prototype.setItem = set;
  T.type("x123"); await T.wait(900);
  return [said, JSON.parse(localStorage.getItem("draft:content://a/1.md")).text];
}, (r) => assert.deepEqual(r, [[true, false], "x123"]));
