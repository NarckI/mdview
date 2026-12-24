// The app's page in a headless Chromium with a fake storage app (see browser.js). Skipped when there is no Chromium.
import test, { after, before } from "node:test";
import assert from "node:assert/strict";
import { openPage } from "./browser.js";

let page;
before(async () => { page = await openPage(); });
after(() => page?.close());
// fn runs in the page, on a freshly started app; T is set up in browser.js.
function ui(name, fn, check, { wide } = {}) {
  test(name, async (t) => {
    if (!page) return t.skip("no Chromium here");
    await page.send("Emulation.setDeviceMetricsOverride", { width: wide ? 1100 : 390, height: 800, deviceScaleFactor: 1, mobile: false });
    await page.load();
    check(await page.run(fn));
    assert.deepEqual(page.errors, []);
  });
}

// ---------- unsaved text ----------
ui("text shared to the app leaves the draft of a new file alone", async () => {
  localStorage.setItem("draft:new", JSON.stringify({ name: "untitled.md", text: "my novel", t: Date.now() }));
  await T.simulateCrashRestart({ name: "s.md", text: "shared words", writable: false });
  const kept = JSON.parse(localStorage.getItem("draft:new")).text;
  T.type("shared words, edited");
  await T.wait(900);   // written a moment after the last key
  const session = localStorage.getItem("mdview.session");
  T.doc.open = false;
  localStorage.setItem("mdview.session", session);
  await T.simulateCrashRestart();
  const restored = T.$("#editor").value;
  T.$("#w-new").click();
  await T.press("Discard");   // the shared text
  await T.press("Restore");
  return [kept, restored, T.$("#editor").value];
}, (r) => assert.deepEqual(r, ["my novel", "shared words, edited", "my novel"]));

ui("an offered draft survives Back, and is offered again at the next edit", async () => {
  const key = "draft:content://a/1.md", draft = () => JSON.parse(localStorage.getItem(key) || "{}").text;
  localStorage.setItem(key, JSON.stringify({ name: "1.md", text: "old work", base: 5, t: Date.now() }));
  await T.open("content://a/1.md", "hello");
  await T.until(T.dialog);
  T.escape();
  T.setMode("edit");
  T.type("hello x");
  const again = await T.until(T.dialog);
  await T.wait(1000);
  T.escape();
  T.$("#d-close").click();
  await T.press("Discard");   // the text typed now, not the old draft
  const kept = [T.doc.open, draft()];
  await T.open("content://a/1.md", "hello");
  await T.until(T.dialog); T.escape();
  T.setMode("edit"); T.type("hello x");
  await T.press("Discard");
  return [again, kept, draft(), T.$("#editor").value];
}, (r) => assert.deepEqual(r, ["Unsaved changes", [false, "old work"], "hello x", "hello x"]));

ui("a new file's draft survives Back and closing", async () => {
  localStorage.setItem("draft:new", JSON.stringify({ name: "untitled.md", text: "my novel", t: Date.now() }));
  T.$("#w-new").click();
  await T.until(T.dialog);
  T.escape();
  await T.wait(50);
  T.$("#d-close").click();
  await T.wait(50);
  return JSON.parse(localStorage.getItem("draft:new"))?.text;
}, (r) => assert.equal(r, "my novel"));

ui("discarded text goes with its document, not before", async () => {
  const drafts = () => Object.keys(localStorage).filter((k) => k.startsWith("draft:"));
  await T.open("content://a/1.md", "one");
  T.setMode("edit"); T.type("one more");
  T.MdFile.pick = async () => { throw new Error("cancelled"); };
  T.$("#d-open").click();
  await T.press("Discard");
  const cancelled = [T.$("#editor").value, drafts().length];
  T.MdFile.pick = async () => ({ uri: "content://a/2.md", name: "2.md", text: "two", writable: true });
  T.$("#d-open").click();
  await T.press("Discard");
  return [...cancelled, T.doc.name, drafts().length];
}, (r) => assert.deepEqual(r, ["one more", 1, "2.md", 0]));

ui("a slow file never replaces the one opened after it, or text typed meanwhile", async () => {
  T.files["content://a/slow.md"] = { text: "slow" };
  T.files["content://a/fast.md"] = { text: "fast" };
  localStorage.setItem("mdview.recent", JSON.stringify(["slow.md", "fast.md"].map((name) => ({ uri: "content://a/" + name, name, t: 1 }))));
  const read = T.MdFile.read;
  T.MdFile.read = async (o) => { if (o.uri.includes("slow")) await T.wait(300); return read(o); };
  await T.open("content://a/0.md", "zero");
  const click = (n) => [...document.querySelectorAll("#recent .recent-item")].find((b) => b.textContent.includes(n)).click();
  click("slow"); await T.wait(30); click("fast"); await T.wait(500);
  const first = T.doc.name;
  T.setMode("edit"); click("slow"); await T.wait(30); T.type("typed"); await T.wait(500);
  const asked = T.dialog();
  await T.press("Cancel");
  return [first, asked, T.doc.name, T.$("#editor").value];
}, (r) => assert.deepEqual(r, ["fast.md", "Save changes?", "fast.md", "typed"]));

ui("saving keeps Windows line endings and the encoding", async () => {
  await T.open("content://a/1.md", "one\r\ntwo\r\n", { encoding: "windows-1252" });
  T.setMode("edit"); T.type("one\ntwo\nthree\n");
  await T.save();
  let copy;
  T.MdFile.saveAs = async (o) => { copy = o.text; return { uri: "content://a/2.md", name: "2.md", writable: true }; };
  T.$("#d-saveas").click();
  await T.until(() => T.doc.name === "2.md");
  T.files["content://a/2.md"] = { text: copy };
  T.type("four\n");
  await T.save();
  return [window.writes, copy];
}, ([writes, copy]) => {
  assert.deepEqual(writes, [{ uri: "content://a/1.md", text: "one\r\ntwo\r\nthree\r\n", encoding: "windows-1252" },
    { uri: "content://a/2.md", text: "four\r\n", encoding: "" }]);
  assert.equal(copy, "one\r\ntwo\r\nthree\r\n");
});

// ---------- storage ----------
ui("full storage: files still open and save, settings still apply", async () => {
  localStorage.setItem("fill", "x".repeat(5 * 1024 * 1024 - 200));
  await T.open("content://a/1.md", "hello");
  T.MdFile.saveAs = async () => ({ uri: "content://a/2.md", name: "2.md", writable: true });
  T.setMode("edit"); T.type("changed");
  T.$("#d-saveas").click();
  await T.wait(200);
  T.$("[data-theme-set=dark]").click();
  return [T.$("#toast").textContent, document.documentElement.dataset.theme];
}, (r) => assert.deepEqual(r, ["Saved as 2.md", "dark"]));

ui("a damaged recent list is ignored", async () => {
  localStorage.setItem("mdview.recent", '[null,{"a":1},5]');
  await T.open("content://a/1.md", "x");
  return JSON.parse(localStorage.getItem("mdview.recent")).map((r) => r.uri);
}, (r) => assert.deepEqual(r, ["content://a/1.md"]));

// ---------- the document can't be mistaken for the app ----------
const SECTIONS = ["Links", "Images", "Outline", "Bookmarks", "Dialog", "Toast", "Title", "Method", "Editor"];
ui("headings named like parts of the app stay headings, and links to them work", async () => {
  const names = ["Links", "Images", "Outline", "Bookmarks", "Dialog", "Toast", "Title", "Method", "Editor"];
  await T.open("content://a/1.md", names.map((n) => `[${n}](#${n.toLowerCase()})`).join(" ") + "\n\n" +
    names.map((n) => `## ${n}\n\n${"text\n\n".repeat(30)}`).join("") + "<a name='old'></a>\n\n[old](#old)\n");
  T.$("#b-menu").click();
  await T.wait(50);
  const heads = [...document.querySelectorAll("article h2")], outline = document.querySelectorAll("nav #outline button").length;
  const jumps = names.map((n, i) => {
    T.$("#preview").scrollTop = 0;
    document.querySelector(`article a[href="#${n.toLowerCase()}"]`).click();
    return T.$("#preview").scrollTop > 0;
  });
  T.$("#preview").scrollTop = 0;
  document.querySelector('article a[href="#old"]').click();
  return { heads: heads.map((h) => h.textContent), fixed: heads.filter((h) => getComputedStyle(h).position !== "static").length,
    outline, jumps, old: T.$("#preview").scrollTop > 0, exported: names.filter((n) => T.snapshotHtml().includes(`id="${n.toLowerCase()}"`)).length };
}, (r) => {
  assert.deepEqual(r.heads, SECTIONS);
  assert.deepEqual([r.fixed, r.outline, r.exported, r.old], [0, 9, 9, true]);
  assert.deepEqual(r.jumps, SECTIONS.map(() => true));
});

ui("HTML in a document can't cover the app's buttons or leave the page", async () => {
  await T.open("content://a/1.md", "<div style='position:fixed;inset:0;z-index:99999;background:red'>x</div>\n\n" +
    "<map name='m'><area href='https://example.invalid/x'></map>\n");
  const top = document.elementFromPoint(20, 10).closest("header")?.id;
  let prevented;
  addEventListener("click", (e) => { prevented = e.defaultPrevented; e.preventDefault(); }, { once: true });
  document.querySelector("article area").click();
  return [top, prevented, window.opened];
}, (r) => assert.deepEqual(r, ["bar", true, ["https://example.invalid/x"]]));

ui("a link no app can open says so", async () => {
  await T.open("content://a/1.md", "[a](tel:123)");
  T.MdFile.openUrl = async () => { throw new Error("No app can open this link"); };
  document.querySelector("article a").click();
  await T.wait(50);
  return T.$("#toast").textContent;
}, (r) => assert.equal(r, "No app can open this link"));

ui("math still gets its styles under a heading called Katex css, diagrams under Mermaid", async () => {
  await T.open("content://a/1.md", "# Mermaid\n\n# Katex css\n\n$x$\n\n```mermaid\ngraph TD; A-->B\n```\n");
  await T.until(() => document.querySelector("article svg"));
  return [!!document.querySelector("head #katex-css"), document.querySelectorAll("article .mermaid-block svg").length];
}, (r) => assert.deepEqual(r, [true, 1]));

// ---------- find and replace ----------
ui("typing beside the preview with a search open leaves the caret alone", async () => {
  const e = T.$("#editor");
  await T.open("content://a/1.md", "alpha beta alpha gamma\n");
  T.setMode("edit"); await T.wait(100);
  T.openFind(false); T.$("#f-q").value = "alpha"; T.runFind(true);
  e.focus(); e.setSelectionRange(5, 5);
  document.execCommand("insertText", false, "X");
  await T.wait(400);   // the preview is drawn again
  document.execCommand("insertText", false, "Y");
  return [document.body.dataset.mode, e.value];
}, (r) => assert.deepEqual(r, ["split", "alphaXY beta alpha gamma\n"]), { wide: true });

ui("replace: regex with context, more than 5,000 matches, thousands of lines without a freeze", async () => {
  const e = T.$("#editor"), fill = (q, rep, regex) => { T.findState.regex = regex; T.$("#f-q").value = q; T.$("#f-r").value = rep; T.runFind(true); };
  await T.open("content://a/1.md", "foobar foobaz foobar\n");
  T.setMode("edit"); T.openFind(true);
  fill("foo(?=bar)", "X", true);
  T.$("#f-one").click();
  const one = e.value;
  T.$("#f-all").click();
  const all = e.value;
  document.execCommand("undo");
  const undone = e.value;
  T.type("a\n".repeat(6000));
  fill("a", "b", false);
  const began = performance.now();
  T.$("#f-all").click();
  return [one, all, undone, e.value === "b\n".repeat(6000), performance.now() - began < 5000, T.$("#toast").textContent, T.$("#dirty").hidden];
}, (r) => assert.deepEqual(r, ["Xbar foobaz foobar\n", "Xbar foobaz Xbar\n", "Xbar foobaz foobar\n", true, true, "Replaced 6000", false]));

ui("a search goes on working after switching between reading and editing", async () => {
  await T.open("content://a/1.md", "a b a");
  T.openFind(false); T.$("#f-q").value = "a"; T.runFind(true);
  T.setMode("edit"); T.$("#f-next").click(); T.$("#f-next").click();
  const edit = [T.$("#f-count").textContent, T.$("#editor").selectionStart];
  T.setMode("view"); T.$("#f-next").click();
  return [...edit, T.$("#f-count").textContent, document.querySelectorAll("article mark.cur").length];
}, (r) => assert.deepEqual(r, ["2 of 2", 4, "1 of 2", 1]));

// ---------- sharing ----------
ui("shared HTML has the diagrams, drawn for a light page, also straight from the editor", async () => {
  let got;
  T.MdFile.share = async (o) => { got = o.text; };
  T.$("[data-theme-set=dark]").click();
  await T.open("content://a/1.md", "x");
  T.setMode("edit"); T.type("# D\n\n```mermaid\ngraph TD; A-->B\n```\n");
  T.shareDoc();
  await T.press("HTML (.html)");
  await T.until(() => got, 10000);
  return [got.includes("<svg"), /fill:\s*#ECECFF/i.test(got), document.documentElement.dataset.theme];
}, (r) => assert.deepEqual(r, [true, true, "dark"]));

// ---------- links in a folder ----------
ui("links, images and Back in a folder; a file that is gone doesn't block Back", async () => {
  const folder = { tree: "content://t", name: "Notes" }, files = { "a.md": "[b](sub/b.md#end)", "sub/b.md": "![i](../i.png)\n\n[c](c.md)\n\n" + "x\n\n".repeat(80) + "# End\n", "sub/c.md": "c" };
  const at = (path) => ({ uri: "content://t/" + path, name: path.split("/").pop(), text: files[path], writable: true });
  T.MdFile.readPath = async ({ path }) => { if (!(path.join("/") in files)) throw new Error("Not found"); return at(path.join("/")); };
  T.MdFile.read = async ({ uri }) => { const p = uri.slice(12); if (!(p in files)) throw new Error("gone"); return at(p); };
  T.MdFile.readImage = async ({ path }) => { window.image = path.join("/"); return { mime: "image/gif", data: "R0lGODlhAQABAAAAACw=" }; };
  T.showDoc({ ...at("a.md"), folder: { ...folder, path: ["a.md"] } });
  document.querySelector("article a").click();
  await T.until(() => T.doc.name === "b.md" && T.$("#preview").scrollTop > 0);
  const jumped = T.$("#preview").scrollTop > 0, image = window.image;
  [...document.querySelectorAll("article a")].find((a) => a.textContent === "c").click();
  await T.until(() => T.doc.name === "c.md");
  const back = async () => { T.onBack(); await T.wait(80); return T.doc.open && T.doc.name; };
  delete files["sub/b.md"];
  return [jumped, image, await back(), await back(), await back()];
}, (r) => assert.deepEqual(r, [true, "i.png", "c.md", "a.md", false]));
