// Found in the review of 1.41: what still goes wrong when the file picker's answer reaches a new page. Skipped without Chromium.
import test, { after, before } from "node:test";
import assert from "node:assert/strict";
import { openPage } from "./browser.js";

let page;
before(async () => { page = await openPage(); });
after(() => page?.close());
function ui(name, fn) {
  test(name, async (t) => {
    if (!page) return t.skip("no Chromium here");
    await page.load();
    await fn();
  });
}
const A = "content://a/1.md", B = "content://a/2.md", RECREATED = { crashed: false, recreated: true };
const SAVED = { uri: B, name: "2.md", writable: true, persisted: true };

// A new page, as Android makes it. files: what can be read, slow: how long that takes. incoming: from launchFile.
async function restart(notice, files = {}, { incoming = {}, slow = 0, wait = 200 } = {}) {
  const source = `(${(notice, files, incoming, slow) => {
    let hooks;
    Object.defineProperty(window, "mdviewTest", { configurable: true, get: () => hooks, set(t) {   // just before start()
      hooks = t;
      Object.assign(t.MdFile, { takeCrashNotice: async () => notice, launchFile: async () => incoming,
        async read({ uri }) {
          await new Promise((ok) => setTimeout(ok, slow));
          if (!(uri in files)) throw new Error("gone");
          return { uri, name: uri.split("/").pop(), writable: true, persisted: true, text: files[uri] };
        } });
    } });
  }})(${[notice, files, incoming, slow].map((x) => JSON.stringify(x)).join()})`;
  const { identifier } = await page.send("Page.addScriptToEvaluateOnNewDocument", { source });
  try { await page.load({ keep: true }); } finally { await page.send("Page.removeScriptToEvaluateOnNewDocument", { identifier }); }
  await page.run((files, ms) => {   // for the storage app browser.js has put in place of this one
    for (const uri in files) T.files[uri] = { text: files[uri] };
    return T.wait(ms);
  }, files, wait);
}
const now = () => page.run(() => ({ uri: T.doc.uri, dialog: T.dialog() }));

// An older draft was offered and the question closed. The new page asks again, and then the answer comes.
for (const [method, options, more] of [["pick", { discarded: "" }, { text: "second" }], ["saveAs", { key: "draft:" + A, id: null }, {}]]) {
  ui(`${method}: no question about the document before stays over the new one`, async () => {
    await page.run(async (uri) => {
      localStorage.setItem("draft:" + uri, JSON.stringify({ name: "1.md", text: "old draft", base: "x", t: Date.now() - 1e6 }));
      await T.open(uri, "disk");
      await T.until(() => T.dialog());
      await T.onBack();
      T.MdFile.saveAs = async (o) => { window.asked = o; throw new Error("cancelled"); };
      document.querySelector("#d-saveas").click();
      await T.until(() => window.asked);
    }, A);
    const id = await page.run(() => window.asked.id);
    await restart(RECREATED, { [A]: "disk", [B]: "disk" }, { incoming: { answer: { ...SAVED, ...more, method, options: { ...options, ...(options.key ? { id } : {}) } } } });
    assert.deepEqual(await now(), { uri: B, dialog: null });
  });
}

ui("a pick that arrives while the user is asked about the edits: Save keeps those edits", async () => {
  const discarded = await page.run(async (uri) => {
    let asked;
    T.MdFile.pick = (o) => { asked = o; return new Promise(() => {}); };
    await T.open(uri, "one");
    T.setMode("edit");
    T.type("one two");
    document.querySelector("#d-open").click();
    await T.press("Discard");
    await T.until(() => asked);
    return asked.discarded;
  }, A);
  await restart(RECREATED, { [A]: "one", [B]: "second" });
  const kept = await page.run(async (a) => {
    T.onBack(); await T.wait(30); T.onBack(); await T.wait(30);
    if (T.dialog() !== "Save changes?") throw new Error("not asked");
    T.pickerAnswer(a); await T.wait(100);
    if (T.dialog()) { await T.press("Save"); await T.wait(200); }
    return T.files["content://a/1.md"].text === "one two" || !(window.writes || []).length;   // saved, or nothing was said to be saved
  }, { ...SAVED, text: "second", method: "pick", options: { discarded } });
  assert.ok(kept, "another file was saved and the edits are gone");
});

ui("nearly full storage: the undo steps go before the change marks", async () => {
  const seen = await page.run(async (uri) => {
    const lines = (name) => Array.from({ length: 300 }, (_, i) => `${name} ${i}`).join("\n");
    for (let i = 0; i < 30; i++) await T.open("content://z/" + i, lines("line " + i));
    await T.open(uri, "start");
    T.setMode("edit");
    for (let i = 0; i < 12; i++) T.type(String.fromCharCode(97 + i).repeat(40000));
    T.type("small"); await T.wait(900);
    const used = Object.entries(localStorage).filter(([k]) => k !== "mdview.undo").reduce((n, [k, v]) => n + k.length + v.length, 0);
    localStorage.setItem("filler", "x".repeat(5242880 - used - 280500));
    await T.save();
    await T.open("content://z/new", lines("new"));
    return localStorage.getItem("mdview.seen");
  }, A);
  assert.ok(seen, "all change marks are gone");
});
