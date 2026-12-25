// What else comes back when Android makes the app's screen anew: Back, undo, the find bar, and the answer of the file picker
// that was open meanwhile. restore-ui.test.js has the document itself. Skipped when there is no Chromium.
import test, { after, before } from "node:test";
import assert from "node:assert/strict";
import { openPage } from "./browser.js";
import { undoLog } from "../src/undo.js";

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
const A = "content://a/1.md", B = "content://a/2.md", C = "content://a/3.md";
const RECREATED = { crashed: false, recreated: true }, FRESH = { crashed: false, recreated: false };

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
const state = () => page.run(() => ({ uri: T.doc.uri, name: T.doc.name, mode: T.doc.mode, text: T.$("#editor").value, dirty: !T.$("#dirty").hidden,
  open: T.doc.open, dialog: T.dialog(), toast: T.$("#toast").classList.contains("show") ? T.$("#toast").textContent : "",
  find: T.$("#findbar").hidden ? null : [T.$("#f-q").value, T.$("#f-r").value, T.$("#f-count").textContent, T.$("#f-case").classList.contains("on"),
    T.$("#f-regex").classList.contains("on"), !T.$("#f-replace-row").hidden],
  drafts: Object.keys(localStorage).filter((k) => k.startsWith("draft:")).sort() }));
const text = async () => (await state()).text;
const tap = (what) => page.run((what) => document.querySelector(`[data-fmt="${what}"]`).click(), what);
const stored = (key) => page.run((key) => localStorage.getItem(key), key);
// "one", then "one two", then "one two three", which is undone.
const edit = () => page.run(async (uri) => {
  await T.open(uri, "one");
  T.setMode("edit");
  T.type("one two"); await T.wait(1600);
  T.type("one two three");
  document.querySelector('[data-fmt="undo"]').click();
  await T.wait(900);
}, A);

ui("undo and redo go on where they were, again and again, and what is typed next is a new step", async () => {
  await edit();
  for (let i = 0; i < 2; i++) {
    await restart(RECREATED, { [A]: "one" });
    assert.equal(await text(), "one two");
  }
  await tap("redo");
  assert.equal(await text(), "one two three");
  await tap("undo"); await tap("undo");
  const r = await state();
  assert.deepEqual([r.text, r.dirty], ["one", false]);
  await tap("undo");
  assert.equal(await text(), "one");
  await tap("redo");
  await page.run(() => T.type("one two!"));
  await tap("undo");
  assert.equal(await text(), "one two");
});

ui("undo also comes back after saving, but not once another app changed the file", async () => {
  await edit();
  await page.run(() => T.save());
  await restart(RECREATED, { [A]: "one two" });
  assert.equal((await state()).dirty, false);
  await tap("undo");
  assert.equal(await text(), "one");
  await edit();
  await page.run(() => T.save());
  await restart(RECREATED, { [A]: "one TWO" });
  await tap("undo"); await tap("redo");
  assert.equal(await text(), "one TWO");
  assert.equal(await stored("mdview.undo"), null);
});

ui("another document with the same text doesn't get the steps", async () => {
  await edit();
  await page.run(async (uri) => { await T.save(); await T.open(uri, "one two"); T.setMode("edit"); }, B);
  await restart(RECREATED, { [B]: "one two" });
  await tap("undo");
  assert.deepEqual([(await state()).uri, await text()], [B, "one two"]);
});

ui("damaged storage: the document and its draft come back, the rest is dropped", async () => {
  await edit();
  const key = "draft:" + A, good = await stored("mdview.undo"), session = await stored("mdview.session"), draft = await stored(key);
  const screens = [null, [], 7, { key }, { key, find: 1, back: 2 }, { key, find: { q: 1, r: {} }, back: [null] },
    { key, find: null, back: [{ uri: "x", folder: { tree: 1 } }] }, { key, find: { q: "one", r: "", cur: 1e9, n: -4 }, back: [{ found: {} }, { uri: 5 }] }];
  for (const [name, value] of [...["{", "", "\n\n", good.replace("three", "THREE"), good.slice(0, -4), "null"].map((v) => ["mdview.undo", v]),
    ["mdview.screen", "{"], ...screens.map((s) => ["mdview.screen", JSON.stringify(s)])]) {
    await page.run((all) => { for (const [k, v] of all) localStorage.setItem(k, v); }, [["mdview.session", session], [key, draft], [name, value]]);
    await restart(RECREATED, { [A]: "one" }, { wait: 60 });
    const r = await state(), what = name + " " + value;
    assert.deepEqual([r.uri, r.text, r.mode, r.dirty, r.dialog, r.toast], [A, "one two", "edit", true, null, ""], what);
    if (name === "mdview.undo") { await tap("redo"); assert.equal(await text(), "one two", what); }
    assert.deepEqual(page.errors, [], what);
  }
});

ui("full storage: the draft and the session are kept, the undo steps make room", async () => {
  await edit();
  assert.ok(await stored("mdview.undo"));
  const r = await page.run(async (uri) => {
    let lo = 0, hi = 6e6;
    const fill = (n) => { try { localStorage.setItem("filler", "x".repeat(n)); return true; } catch { return false; } };
    while (hi - lo > 50) { const mid = (lo + hi) >> 1; if (fill(mid)) lo = mid; else hi = mid; }
    fill(lo);
    T.type("one two and " + "more ".repeat(20));   // the draft needs 100 characters more
    await T.wait(900);
    return { draft: JSON.parse(localStorage.getItem("draft:" + uri)).text.length, undo: localStorage.getItem("mdview.undo"),
      session: JSON.parse(localStorage.getItem("mdview.session")).uri, toast: T.$("#toast").classList.contains("show") };
  }, A);
  assert.deepEqual(r, { draft: 112, undo: null, session: A, toast: false });
  await restart(RECREATED, { [A]: "one" });
  assert.equal((await text()).length, 112);
  await tap("undo");
  assert.equal((await text()).length, 112);
});

ui("the steps that are kept have a limit: the newest ones, and they still fit", async () => {
  await page.run(async (uri) => {
    await T.open(uri, "start");
    T.setMode("edit");
    for (let i = 0; i < 12; i++) T.type(String.fromCharCode(97 + i).repeat(40000));
    await T.wait(900);
  }, A);
  assert.ok((await stored("mdview.undo")).length < 301000);
  await restart(RECREATED, { [A]: "start" });
  await tap("undo"); await tap("undo");
  assert.equal(await text(), "j".repeat(40000));
  for (let i = 0; i < 12; i++) await tap("undo");
  assert.match(await text(), /^([d-i])\1{39999}$/);
});

test("steps: pack and unpack, and never on another text", () => {
  const log = undoLog(), other = undoLog(), last = "a\nb\nc\"\u2028\ud800";
  log.reset("a");
  log.record("a\nb", 3, 0);
  log.record(last, last.length, 5000);
  const json = log.pack(last, 1e5);
  assert.equal(log.pack("something else", 1e5), "");
  assert.equal(log.pack(last, 10), "");
  other.unpack(last, json);
  assert.deepEqual([other.undo().whole, other.undo().whole, other.redo().whole], ["a\nb", "a", "a\nb"]);
  other.unpack("another text", json);
  assert.deepEqual([other.undo(), other.redo()], [null, null]);
  for (const bad of ["", "null", "[]", '{"done":[{}],"undone":[]}', '{"done":[{"at":-1,"in":"","out":"","before":[0,0],"after":[0,0]}],"undone":[]}',
    '{"done":[{"at":0,"in":"x","out":"","before":[0],"after":null}],"undone":[]}']) {
    other.unpack("x", bad);
    assert.equal(other.undo(), null, bad);
  }
});

const FOUND = Array.from({ length: 120 }, (_, i) => `Line ${i} ${i % 10 ? "x" : "Needle"}\n\n`).join("");
const top = () => page.run(() => {
  const at = T.$("#preview").getBoundingClientRect().top;
  return [...document.querySelectorAll("article p")].find((p) => p.getBoundingClientRect().bottom > at + 4).textContent;
});
const current = () => page.run(() => document.querySelector("mark.cur").closest("p").textContent);
const search = (q) => page.run((q) => { T.$("#f-q").value = q; T.$("#f-q").dispatchEvent(new Event("input")); }, q);

ui("the find bar comes back in the preview: text, options, the match, and the page stays where it was", async () => {
  await page.run(async (uri, text) => { await T.open(uri, text); T.openFind(false); }, A, FOUND);
  await search("Needle");
  await page.run(async () => {
    T.$("#f-case").click();
    T.goFind(6);
    await T.wait(400);
    T.$("#preview").dispatchEvent(new Event("pointerdown"));
    T.$("#preview").scrollTop += 700;   // the reader went on
    await T.wait(400);
  });
  const before = await top();
  for (let i = 0; i < 2; i++) {
    await restart(RECREATED, { [A]: FOUND }, { wait: 400 });
    assert.deepEqual((await state()).find, ["Needle", "", "7 of 12", true, false, false]);
    assert.deepEqual([await top(), await current()], [before, "Line 60 Needle"]);
  }
  await page.run(() => T.$("#f-next").click());
  assert.equal((await state()).find[2], "8 of 12");
  await page.run(() => T.onBack());   // it closes and stays closed
  await restart(RECREATED, { [A]: FOUND });
  assert.deepEqual([(await state()).find, (await state()).open], [null, true]);
});

ui("the find bar comes back in the editor with the replacement; a wrong expression or other matches are said", async () => {
  await page.run(async (uri, text) => { await T.open(uri, text); T.setMode("edit"); T.openFind(true); T.$("#f-regex").click(); }, A, FOUND);
  await search("Need(le)");
  await page.run(() => { T.$("#f-r").value = "$1"; T.$("#f-r").dispatchEvent(new Event("input")); T.goFind(2); });
  await restart(RECREATED, { [A]: FOUND });
  assert.deepEqual((await state()).find, ["Need(le)", "$1", "3 of 12", false, true, true]);
  await page.run(() => T.$("#f-one").click());
  assert.equal(await text(), FOUND.replace("Line 20 Needle", "Line 20 le"));
  await search("Need(le");
  const { find } = await state();
  await restart(RECREATED, { [A]: FOUND });
  const r = await state();
  assert.deepEqual([r.find, r.uri, r.toast], [find, A, ""]);
  await page.run(async (uri) => { await T.save(); T.$("#f-regex").click(); }, A);
  await search("Needle");
  await restart(RECREATED, { [A]: "Needle and Needle" });
  assert.equal((await state()).find[2], "2 found");
});

ui("a large file: the find bar waits for all of the document, also when the screen is made again meanwhile", async () => {
  const big = Array.from({ length: 20000 }, (_, i) => `Paragraph ${i}${i % 1000 ? "" : " Needle"}\n\n`).join("");
  await page.run(async (uri, text) => { await T.open(uri, text); T.openFind(false); }, A, big);
  await search("Needle");
  await page.run(async () => { T.goFind(12); await T.wait(600); });
  const before = await top();
  for (let i = 0; i < 2; i++) {
    await restart(RECREATED, { [A]: big }, { wait: 0, slow: 500 });   // read slowly: a fast computer would be done before the look
    assert.deepEqual(await page.run(async () => { await T.until(() => T.doc.open); return [T.building(), T.$("#f-count").textContent]; }), [true, "…"]);
    assert.equal(JSON.parse(await stored("mdview.screen")).find.cur, 12);
  }
  await page.run(() => T.until(() => T.$("#f-count").textContent !== "…", 30000));
  assert.deepEqual([(await state()).find[2], await current(), await top()], ["13 of 20", "Paragraph 12000 Needle", before]);
});

const inNotes = (...path) => ({ tree: "tree:a", name: "Notes", path });
ui("Back goes through the files that were open before, then closes", async () => {
  const files = { [A]: "[two](2.md)", [B]: "[three](3.md)", [C]: "three" };
  await page.run(async (files, folder) => {
    T.MdFile.readPath = async ({ path }) => ({ uri: "content://a/" + path[0], name: path[0], text: files["content://a/" + path[0]], persisted: true });
    T.showDoc({ uri: "content://a/1.md", name: "1.md", text: files["content://a/1.md"], folder }, { mode: "view" });
    for (const name of ["2.md", "3.md"]) {
      document.querySelector("article a").click();
      await T.until(() => T.doc.name === name);
    }
  }, files, inNotes("1.md"));
  await restart(RECREATED, files);
  const names = [];
  for (let i = 0; i < 3; i++) {
    await restart(RECREATED, files);
    names.push((await state()).name);
    await page.run(async () => { await T.onBack(); await T.wait(50); });
  }
  assert.deepEqual(names, ["3.md", "2.md", "1.md"]);
  await restart(RECREATED, files);
  assert.equal((await state()).open, false);
});

ui("Back after a search result returns to the results, searched again", async () => {
  await page.run((folder, screen) => {
    T.showDoc({ uri: "content://a/2.md", name: "2.md", text: "a Needle", folder }, { mode: "view" });
    localStorage.setItem("mdview.screen", JSON.stringify(screen));
  }, inNotes("2.md"), { key: "draft:" + B, find: { q: "Needle", r: "", landed: true, cur: 0, n: 1 }, back: [{ found: { query: "Needle", folder: inNotes() } }] });
  await restart(RECREATED, { [B]: "a Needle" });
  assert.equal((await state()).find[2], "1 of 1");
  const r = await page.run(async () => {
    T.MdFile.listFolder = async () => ({ entries: [{ name: "2.md", dir: false, size: 9, id: "2" }] });
    T.MdFile.readPath = async () => ({ uri: "content://a/2.md", name: "2.md", text: "a Needle", persisted: true });
    await T.onBack();
    await T.until(() => T.$("#fs-found .fs-file"));
    return [T.$("#browser").hidden, T.$("#fs-q").value, T.$("#fs-found .fs-file")?.textContent, T.$("#findbar").hidden];
  });
  assert.deepEqual(r, [false, "Needle", "2.md1", true]);
});

ui("a fresh start and a file from another app begin without any of it", async () => {
  for (const [notice, incoming] of [[FRESH, {}], [RECREATED, { uri: B, name: "2.md", text: "second" }]]) {
    await edit();
    await page.run(() => T.openFind(true));
    await search("one");
    const files = { [A]: "one", [B]: "second" };
    for (const more of [{ incoming }, {}]) {
      await restart(more.incoming ? notice : RECREATED, files, more);
      const r = await state();
      assert.deepEqual([r.uri ?? null, r.find, await stored("mdview.undo")], [incoming.uri ?? null, null, null]);
    }
  }
});

ui("a deleted file: nothing of it stays behind; with unsaved text it is a new file that can be undone", async () => {
  await edit();
  await page.run(async () => { await T.save(); T.openFind(true); });
  await restart(RECREATED);
  assert.equal((await state()).open, false);
  assert.deepEqual([await stored("mdview.undo"), await stored("mdview.screen"), await stored("mdview.session")], [null, null, null]);
  await edit();
  await restart(RECREATED);
  assert.deepEqual([(await state()).uri, await text()], [null, "one two"]);
  await tap("undo");
  assert.equal(await text(), "one");
});

// ---------- the file picker ----------
// Opens a picker from the menu and leaves the page behind it. Returns what was asked.
const behind = (button) => page.run(async (button) => {
  let asked;
  for (const method of ["pick", "saveAs", "openFolder"]) T.MdFile[method] = (o) => { asked = { method, options: { ...o } }; return new Promise(() => {}); };
  T.$(button).click();
  await T.until(() => asked || T.dialog());
  if (!asked) { await T.press("Discard"); await T.until(() => asked); }
  return asked;
}, button);
// As MdFilePlugin.answer() gives it to the next page.
const answer = ({ method, options: { text, ...options } }, result) => ({ answer: { ...result, method, options } });
const SAVED = { uri: B, name: "2.md", writable: true, persisted: true };
const novel = () => page.run(() => { T.showDoc({ name: "untitled.md", text: "" }, { mode: "edit" }); T.type("my novel"); });

ui("the screen was made again behind Save As: the document is in the new file, and saved", async () => {
  await novel();
  const asked = await behind("#d-saveas");
  assert.deepEqual([asked.method, asked.options.text], ["saveAs", "my novel"]);
  await restart(RECREATED, { [B]: "my novel" }, { incoming: answer(asked, SAVED) });
  const r = await state();
  assert.deepEqual([r.uri, r.name, r.text, r.dirty, r.toast, r.drafts, r.mode], [B, "2.md", "my novel", false, "Saved as 2.md", [], "edit"]);
  await tap("undo");
  assert.deepEqual([await text(), (await state()).dirty], ["", true]);
});

ui("Save As that failed: the text is still unsaved, and the error is said", async () => {
  await novel();
  const asked = await behind("#d-saveas");
  await restart(RECREATED, {}, { incoming: answer(asked, { error: "no space left" }) });
  const r = await state();
  assert.deepEqual([r.uri, r.text, r.dirty, r.toast, r.drafts], [null, "my novel", true, "Could not save: no space left", ["draft:new"]]);
});

ui("a late answer to Save As: what was typed since stays unsaved, and another document stays what it is", async () => {
  const late = async (meanwhile) => {
    await page.load();
    await novel();
    const asked = await behind("#d-saveas");
    await restart(RECREATED);
    await page.run((uri) => { T.files[uri] = { text: "my novel" }; }, B);
    await page.run(meanwhile);
    await page.run(async (a) => { await T.pickerAnswer(a); await T.wait(50); }, answer(asked, SAVED).answer);
    return state();
  };
  let r = await late(() => T.type("my novel goes on"));
  assert.deepEqual([r.uri, r.text, r.dirty, r.toast, r.drafts], [B, "my novel goes on", true, "Saved as 2.md", ["draft:" + B]]);
  for (const other of ["other text", "my novel"]) {
    r = await late(`() => { T.showDoc({ name: "untitled.md", text: "" }, { mode: "edit" }); T.type(${JSON.stringify(other)}); }`);
    assert.deepEqual([r.uri, r.name, r.text, r.dirty, r.toast], [null, "untitled.md", other, true, "Saved as 2.md"]);
  }
});

ui("Save As when the draft had no place in the storage: the saved file is shown, the old text can't replace it", async () => {
  await page.run(async (uri) => { await T.open(uri, "old"); T.setMode("edit"); T.type("old and new"); }, A);
  const asked = await behind("#d-saveas");
  await page.run((key) => localStorage.removeItem(key), "draft:" + A);
  await restart(RECREATED, { [A]: "old", [B]: "old and new" }, { incoming: answer(asked, SAVED), slow: 50 });
  const r = await state();
  assert.deepEqual([r.uri, r.text, r.dirty, r.toast], [B, "old and new", false, "Saved as 2.md"]);
});

ui("a picked file opens, without asking again about text thrown away; a newer file from another app wins", async () => {
  const unsaved = () => page.run(async (uri) => { await T.open(uri, "old"); T.setMode("edit"); T.type("old and new"); }, A);
  const files = { [A]: "old", [B]: "second" };
  await unsaved();
  const asked = await behind("#d-open"), picked = answer(asked, { ...SAVED, text: "second" });
  assert.equal(asked.method, "pick");
  await restart(RECREATED, files, { incoming: picked });
  let r = await state();
  assert.deepEqual([r.uri, r.text, r.dialog, r.drafts], [B, "second", null, []]);

  await unsaved();   // edits nobody has asked about
  await restart(RECREATED, files, { incoming: { answer: { ...picked.answer, options: { discarded: "" } } } });
  r = await state();
  assert.deepEqual([r.uri, r.text, r.dialog], [A, "old and new", "Save changes?"]);
  await page.run(() => T.press("Cancel"));
  assert.equal(await text(), "old and new");

  await page.load();
  await page.run((uri) => T.open(uri, "old"), A);
  await restart(RECREATED, files, { incoming: { uri: C, name: "3.md", text: "third", ...picked } });
  assert.equal((await state()).uri, C);
  await restart(RECREATED, {}, { incoming: answer(asked, { error: "no access" }) });
  assert.equal((await state()).toast, "Could not open the file: no access");
});

ui("a picked folder is shown, or belongs to the document that needed it", async () => {
  await page.run((uri) => T.open(uri, "text"), A);
  const picked = (attach) => ({ incoming: answer({ method: "openFolder", options: { attach } }, { tree: "tree:a", name: "Notes" }) });
  await restart(RECREATED, { [A]: "text" }, picked(false));
  assert.deepEqual(await page.run(() => [T.$("#browser").hidden, T.$("#browser strong").textContent, T.doc.uri]), [false, "Notes", A]);
  await restart(RECREATED, { [A]: "text" }, picked(true));
  assert.match(await page.run(() => T.$("#toast").textContent), /doesn't contain this file|Not found/);   // the web fallback has no such folder
});

ui("a file from another app that arrives while the old one is still read is the one that opens", async () => {
  await edit();
  await restart(RECREATED, { [A]: "one" }, { slow: 700, wait: 0 });
  await page.run(async () => { await T.fileOpened({ uri: "content://b/9.md", name: "9.md", text: "nine" }); await T.wait(1000); });
  const r = await state();
  assert.deepEqual([r.uri, r.text, r.dialog, await stored("mdview.undo")], ["content://b/9.md", "nine", null, null]);
  assert.ok(r.drafts.includes("draft:" + A));   // offered when its file is opened
});

ui("unsaved text of a file that can't be read any more: Discard and Save As also end the old draft, nothing else does", async () => {
  const drafts = async () => (await state()).drafts, full = () => page.run(() => {
    for (const k of ["undo", "seen", "screen"]) localStorage.removeItem("mdview." + k);   // those would make room
    let lo = 0, hi = 6e6;
    const fill = (n) => { try { localStorage.setItem("filler", "x".repeat(n)); return true; } catch { return false; } };
    while (hi - lo > 20) { const mid = (lo + hi) >> 1; if (fill(mid)) lo = mid; else hi = mid; }
    fill(lo - 500);   // the session fits, a copy of the text doesn't
  });
  const close = (answer) => page.run(async (answer) => { T.$("#d-close").click(); await T.press(answer); }, answer);
  await edit();
  await restart(RECREATED);
  assert.deepEqual(await drafts(), ["draft:" + A, "draft:new"]);
  await close("Cancel");
  await restart(RECREATED);   // the copy knows where it is from
  await close("Discard");
  assert.deepEqual([await drafts(), (await state()).open], [[], false]);

  await edit();   // Android ended the app after the copy was written, before the session named it
  const session = await stored("mdview.session");
  await restart(RECREATED);
  await page.run((s) => localStorage.setItem("mdview.session", s), session);
  await restart(RECREATED);
  assert.deepEqual([await text(), await drafts()], ["one two", ["draft:" + A, "draft:new"]]);

  await restart(FRESH);   // left without an answer: New offers it, and Discard there ends both
  await page.run(async () => { T.$("#d-new").click(); await T.press("Discard"); });
  assert.deepEqual(await drafts(), []);

  await edit();
  await restart(RECREATED);
  await page.run((key) => localStorage.setItem(key, JSON.stringify({ name: "1.md", text: "newer edits", t: 1 })), "draft:" + A);
  await close("Discard");
  assert.deepEqual(await drafts(), ["draft:" + A]);   // another draft than the one that was copied

  await page.run(() => localStorage.clear());
  await edit();
  await restart(RECREATED);
  await page.run(async (saved) => { T.MdFile.saveAs = async () => saved; T.$("#d-saveas").click(); await T.wait(50); }, SAVED);
  assert.deepEqual([(await state()).uri, await drafts()], [B, []]);

  await page.run(async (uri) => { await T.open(uri, "one"); T.setMode("edit"); T.type("words ".repeat(300)); await T.wait(900); }, A);
  await full();   // no room for a copy
  for (let i = 0; i < 2; i++) {
    await restart(RECREATED);
    assert.deepEqual([(await text()).length, await drafts()], [1800, ["draft:" + A]]);
  }
  await close("Discard");
  assert.deepEqual(await drafts(), []);
});

ui("a slow pick in the same page: a question asked meanwhile is asked again, and never about another document", async () => {
  const pick = (press) => page.run(async (uri, press) => {
    let answer;
    localStorage.clear();
    T.MdFile.pick = () => new Promise((ok) => { answer = ok; });
    await T.open(uri, "one");
    window.writes = [];
    T.setMode("edit"); T.type("one two");
    T.$("#d-open").click();
    await T.press("Discard");
    await T.until(() => answer);
    T.$("#d-close").click(); await T.wait(30);
    answer({ uri: "content://a/2.md", name: "2.md", text: "second", writable: true, persisted: true });
    await T.wait(50);
    const asked = [T.dialog(), T.doc.uri];
    await T.press(press); await T.wait(100);
    return [...asked, T.doc.uri, T.files[uri].text, localStorage.getItem("draft:" + uri) !== null, T.dialog(), window.writes.map((w) => w.uri)];
  }, A, press);
  assert.deepEqual(await pick("Save"), ["Save changes?", A, B, "one two", false, null, [A]]);
  assert.deepEqual(await pick("Cancel"), ["Save changes?", A, A, "one", true, null, []]);
  assert.deepEqual(await pick("Discard"), ["Save changes?", A, B, "one", false, null, []]);
});

ui("another document closes any question about the one before, and a save that ends late doesn't close it", async () => {
  const r = await page.run(async (uri) => {
    await T.open(uri, "one");
    T.setMode("edit"); T.type("one two");
    const write = T.MdFile.write;
    let go;
    T.MdFile.write = (o) => new Promise((ok) => { go = () => ok(write(o)); });
    T.$("#d-close").click(); await T.press("Save"); await T.until(() => go);
    T.showDoc({ uri: "content://a/2.md", name: "2.md", text: "second", writable: true });
    go(); await T.wait(50);
    const after = [T.doc.open, T.doc.uri, T.files[uri].text];
    T.type("second!"); T.$("#d-close").click(); await T.wait(30);
    T.showDoc({ uri: "content://a/3.md", name: "3.md", text: "third", writable: true });
    await T.wait(30);
    return [...after, T.dialog(), T.doc.uri, T.$("#editor").value];
  }, A);
  assert.deepEqual(r, [true, B, "one two", null, C, "third"]);
});
