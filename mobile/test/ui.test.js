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
  const kept = draft();
  await T.press("Discard");
  return [again, kept, draft(), T.$("#editor").value];
}, (r) => assert.deepEqual(r, ["Unsaved changes", "old work", "hello x", "hello x"]));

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
