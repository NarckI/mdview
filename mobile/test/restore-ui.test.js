// What was open comes back when Android makes the app's screen anew (see browser.js). Each restart is a new page that gets
// the answers of MdFilePlugin.java before it starts. Skipped when there is no Chromium.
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
    assert.deepEqual(page.errors, []);
  });
}
const A = "content://a/1.md";
const LONG = Array.from({ length: 80 }, (_, i) => `Paragraph ${i}\n\n`).join("");

// notice: what takeCrashNotice says. files: what can still be read. slow: how long that takes. during: runs in the page at once.
async function restart(notice, { incoming = {}, files = {}, slow = 0, during } = {}) {
  const source = `(${(notice, incoming, files, slow) => {
    let hooks;
    window.reads = [];
    Object.defineProperty(window, "mdviewTest", { configurable: true, get: () => hooks, set(t) {   // just before start()
      hooks = t;
      Object.assign(t.MdFile, { takeCrashNotice: async () => notice, launchFile: async () => incoming,
        async read({ uri }) {
          window.reads.push(uri);
          await new Promise((ok) => setTimeout(ok, slow));
          if (!(uri in files)) throw new Error("Permission Denial: opening provider com.example requires that you obtain access");
          return { uri, name: uri.split("/").pop(), writable: true, persisted: true, text: files[uri] };
        } });
    } });
  }})(${[notice, incoming, files, slow].map((x) => JSON.stringify(x)).join()})`;
  const { identifier } = await page.send("Page.addScriptToEvaluateOnNewDocument", { source });
  try { await page.load({ keep: true }); } finally { await page.send("Page.removeScriptToEvaluateOnNewDocument", { identifier }); }
  if (during) await page.run(during);
  return page.run(async (wait) => {
    await T.wait(wait);
    const { open, uri, name, mode, folder } = T.doc, top = T.$("#preview").getBoundingClientRect().top;
    const first = [...document.querySelectorAll("article p")].find((p) => p.getBoundingClientRect().bottom > top + 4);
    return { open, uri, name, mode, folder, text: T.$("#editor").value, dirty: !T.$("#dirty").hidden, start: !T.$("#welcome").hidden,
      toast: T.$("#toast").classList.contains("show") ? T.$("#toast").textContent : "", dialog: T.dialog(),
      top: first?.textContent, session: localStorage.getItem("mdview.session") !== null, drafts: Object.keys(localStorage).filter((k) => k.startsWith("draft:")).sort() };
  }, 300 + slow);
}
const scrollTo = (n) => page.run(async (n) => {
  const p = [...document.querySelectorAll("article p")].find((p) => p.textContent === "Paragraph " + n);
  const kept = () => localStorage.getItem("mdview.positions") + JSON.stringify(T.doc.place), before = kept();
  T.$("#preview").dispatchEvent(new Event("pointerdown"));
  T.$("#preview").scrollTop += p.getBoundingClientRect().top - T.$("#preview").getBoundingClientRect().top;
  await T.until(() => kept() !== before);   // it is stored a little later
}, n);
const RECREATED = { crashed: false, recreated: true }, CRASHED = { crashed: true, recreated: true }, FRESH = { crashed: false, recreated: false };

ui("a file comes back as it was: folder, mode and place, without a word; again and again", async () => {
  const folder = { tree: "tree:a", name: "Notes", path: ["1.md"] };
  await page.run(async (uri, text, folder) => { T.files[uri] = { text }; T.showDoc({ uri, name: "1.md", text, folder }, { mode: "view" }); await T.wait(100); }, A, LONG, folder);
  await scrollTo(40);
  for (let i = 0; i < 3; i++) {
    const r = await restart(RECREATED, { files: { [A]: LONG } });
    assert.deepEqual([r.open, r.uri, r.mode, r.folder, r.text === LONG, r.dirty, r.start], [true, A, "view", folder, true, false, false]);
    assert.deepEqual([r.top, r.toast, r.dialog], ["Paragraph 40", "", null]);
  }
});

ui("unsaved text comes back in the editor without a question, and Save writes it", async () => {
  await page.run(async (uri) => { await T.open(uri, "old"); T.setMode("edit"); T.type("old and new"); await T.wait(900); }, A);
  const r = await restart(RECREATED, { files: { [A]: "old" } });
  assert.deepEqual([r.uri, r.mode, r.text, r.dirty, r.toast, r.dialog], [A, "edit", "old and new", true, "", null]);
  assert.equal(await page.run(async (uri) => { T.files[uri] = { text: "old" }; await T.save(); return window.writes[0].text; }, A), "old and new");
});

ui("text without a file comes back in its own draft, at its place", async () => {
  await page.run(async (text) => {
    localStorage.setItem("draft:new", JSON.stringify({ name: "untitled.md", text: "my novel", t: Date.now() }));
    await T.simulateCrashRestart({ name: "s.md", text, writable: false });
  }, LONG);
  await scrollTo(50);
  for (let i = 0; i < 2; i++) {
    const r = await restart(RECREATED);
    assert.deepEqual([r.open, r.uri, r.name, r.mode, r.text === LONG, r.dirty, r.top, r.toast, r.drafts.length], [true, null, "s.md", "view", true, true, "Paragraph 50", "", 2]);
  }
  // Another new document begins at its top.
  await page.run(() => T.showDoc({ name: "t.md", text: Array(80).fill("other").join("\n\n") }, { mode: "view" }));
  assert.equal(await page.run(async () => { await T.wait(200); return T.$("#preview").scrollTop; }), 0);
});

ui("an empty new file comes back; a closed one doesn't", async () => {
  await page.run(() => T.showDoc({ name: "untitled.md", text: "" }, { mode: "edit" }));
  let r = await restart(RECREATED);
  assert.deepEqual([r.open, r.mode, r.text, r.dirty], [true, "edit", "", false]);
  await page.run(async (uri) => { await T.open(uri, "x"); await T.onBack(); await T.wait(30); }, A);
  r = await restart(RECREATED, { files: { [A]: "x" } });
  assert.deepEqual([r.open, r.start, r.toast], [false, true, ""]);
});

ui("a fresh start shows the start page, also when Android makes the screen anew after it", async () => {
  for (const incoming of [{}, { error: "no access" }]) {
    await page.run(async (uri) => { await T.open(uri, "x"); }, A);
    let r = await restart(FRESH, { files: { [A]: "x" }, incoming });
    assert.deepEqual([r.open, r.start, r.session], [false, true, false]);
    r = await restart(RECREATED, { files: { [A]: "x" } });
    assert.deepEqual([r.open, r.start, r.toast], [false, true, ""]);
  }
});

ui("a file or text from another app wins; the unsaved text is offered when its file is opened", async () => {
  await page.run(async (uri) => { await T.open(uri, "old"); T.setMode("edit"); T.type("old and new"); }, A);
  const r = await restart(RECREATED, { files: { [A]: "old" }, incoming: { uri: "content://b/2.md", name: "2.md", text: "second" } });
  assert.deepEqual([r.uri, r.text, r.mode, r.toast, r.dialog], ["content://b/2.md", "second", "view", "", null]);
  assert.deepEqual(await page.run(async (uri) => { T.open(uri, "old"); await T.press("Restore"); return T.$("#editor").value; }, A), "old and new");
});

ui("a file from another app that can't be read: what was open comes back, and the problem is said", async () => {
  await page.run((uri) => T.open(uri, "old"), A);
  const r = await restart(RECREATED, { files: { [A]: "old" }, incoming: { error: "no access" } });
  assert.deepEqual([r.uri, r.text, r.toast], [A, "old", "Could not open the file: no access"]);
});

ui("access has ended: a plain message once, or the unsaved text as a new file", async () => {
  await page.run((uri) => T.open(uri, "old"), A);
  for (const notice of [RECREATED, CRASHED]) {
    const session = await page.run(() => localStorage.getItem("mdview.session"));
    let r = await restart(notice);
    assert.deepEqual([r.open, r.start, r.toast], [false, true, "Can't open 1.md again: it was moved or deleted, or access to it has ended."]);
    r = await restart(RECREATED);
    assert.deepEqual([r.open, r.toast], [false, ""]);
    await page.run((s) => localStorage.setItem("mdview.session", s), session);
  }
  await page.run(async (uri) => { await T.open(uri, "old"); T.setMode("edit"); T.type("old and new"); }, A);
  for (let i = 0; i < 2; i++) {
    const r = await restart(RECREATED);
    assert.deepEqual([r.open, r.uri, r.name, r.text, r.dirty, r.toast, r.dialog], [true, null, "1.md", "old and new", true, "", null]);
    assert.ok(r.drafts.includes("draft:" + A));
  }
});

ui("a file that takes long doesn't replace what was opened meanwhile", async () => {
  await page.run((uri) => T.open(uri, "old"), A);
  let r = await restart(RECREATED, { files: { [A]: "old" }, slow: 1500, during: () => T.open("content://b/2.md", "second") });
  assert.deepEqual([r.uri, r.text], ["content://b/2.md", "second"]);
  await page.run((uri) => T.open(uri, "old"), A);   // the same if it can't be read in the end: no message about it
  r = await restart(RECREATED, { slow: 1500, during: () => T.open("content://b/2.md", "second") });
  assert.deepEqual([r.uri, r.toast], ["content://b/2.md", ""]);
});

ui("GitHub files stay closed until the user opens them", async () => {
  await page.run(() => T.showDoc({ uri: "https://github.com/o/r/blob/HEAD/a.md", name: "a.md", text: "x", folder: { tree: "https://github.com/o/r", name: "o/r", path: ["a.md"], github: true } }));
  const r = await restart(RECREATED);
  assert.deepEqual([r.open, r.start, r.toast, await page.run(() => window.reads)], [false, true, "", []]);
});

ui("after a crash the user is still told", async () => {
  await page.run((uri) => T.open(uri, "old"), A);
  const r = await restart(CRASHED, { files: { [A]: "old" } });
  assert.deepEqual([r.uri, r.toast], [A, "The page stopped unexpectedly and was reloaded."]);
});

ui("a large text without a file: its place is on the page first, and it comes back there", async () => {
  const text = Array.from({ length: 20000 }, (_, i) => `Paragraph ${i}\n\n`).join("");
  const first = await page.run((text) => {
    T.showDoc({ name: "untitled.md", text: "", place: { line: 24000, offset: 0 } }, { mode: "view", draft: { text } });
    const all = [...document.querySelectorAll("article p")].map((p) => p.textContent);
    return [T.building(), all.includes("Paragraph 12000"), all.includes("Paragraph 0")];
  }, text);
  assert.deepEqual(first, [true, true, false]);
  await restart(FRESH, { incoming: { name: "untitled.md", text, writable: false, persisted: false } });
  await page.run(() => T.until(() => !T.building(), 30000));
  await scrollTo(15000);
  const r = await restart(RECREATED);
  await page.run(() => T.until(() => !T.building(), 30000));
  assert.deepEqual([r.uri, r.dirty, r.text === text, r.toast, r.dialog], [null, true, true, "", null]);
  assert.equal(r.top, "Paragraph 15000");
  assert.equal(await page.run(() => {
    const top = T.$("#preview").getBoundingClientRect().top;
    return [...document.querySelectorAll("article p")].find((p) => p.getBoundingClientRect().bottom > top + 4).textContent;
  }), "Paragraph 15000");
});
