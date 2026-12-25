// Slow regular expressions, undo and redo, and very deep nesting in the real page (see browser.js). Skipped when there is no Chromium.
import test, { after, before } from "node:test";
import assert from "node:assert/strict";
import { openPage } from "./browser.js";

let page;
before(async () => { page = await openPage(); });
after(() => page?.close());
function ui(name, fn, check, { wide, keys } = {}) {
  test(name, async (t) => {
    if (!page) return t.skip("no Chromium here");
    await page.send("Emulation.setDeviceMetricsOverride", { width: wide ? 1100 : 390, height: 800, deviceScaleFactor: 1, mobile: false });
    await page.load();
    await page.run(() => {
      const e = T.$("#editor"), count = () => T.$("#f-count").textContent;
      window.F = { e, count,
        edit: async (text, caret = text.length) => { await T.open("content://a/1.md", text); T.setMode("edit"); await T.wait(60); e.focus(); e.setSelectionRange(caret, caret); },
        fill: (q, rep, regex) => { T.findState.regex = regex; T.$("#f-r").value = rep; T.$("#f-q").value = q; T.$("#f-q").dispatchEvent(new Event("input")); },
        done: () => T.until(() => count() !== "…", 9000),
        click: (id) => T.$("#" + id).click(),
        type: (s) => { for (const c of s) document.execCommand("insertText", false, c); },
        fmt: (name) => document.querySelector(`[data-fmt=${name}]`).click(),
        toast: () => T.$("#toast").textContent };
    });
    check(await page.run(fn), keys && await keys());
    assert.deepEqual(page.errors, []);
  });
}

// ---------- slow expressions ----------
ui("an expression that never ends stops after a moment, and the page goes on meanwhile", async () => {
  await F.edit("a".repeat(5000) + "! foo bar\nfoo\n", 0);
  T.openFind(true);
  let ticks = 0;
  const clock = setInterval(() => ticks++, 20), began = performance.now();
  F.fill("(a+)+$", "x", true);
  const waiting = [F.count(), performance.now() - began < 300];
  F.click("f-all"); F.click("f-one"); F.click("f-next");   // nothing to work on yet
  await F.done();
  const took = performance.now() - began;
  const slow = [F.count(), T.$("#f-count").className, F.toast(), took > 900 && took < 4000, ticks > 30, F.e.value.length];
  F.fill("fo+", "x", true);
  await F.done();
  const next = [F.count(), T.$("#f-count").className, F.e.selectionStart];
  T.setMode("view");
  await F.done();
  const preview = [F.count(), document.querySelectorAll("mark.mdfind").length];
  F.fill("(a+)+$", "x", true); await F.done();
  clearInterval(clock);
  return [waiting, slow, next, preview, F.count(), document.querySelectorAll("mark.mdfind").length];
}, (r) => assert.deepEqual(r, [["…", true], ["Took too long", "err", "This expression takes too long on this text. Try a simpler one.", true, true, 5014],
  ["1 of 2", "", 5002], ["2 found", 2], "Took too long", 0]));

ui("typing on ends the search before", async () => {
  await F.edit("a".repeat(5000) + "! abc abd\n", 0);
  T.openFind(false);
  const out = [];
  for (const q of ["(a+)+$", "(a+)+b", "(a+)+$", "ab+", "abd"]) { F.fill(q, "", true); out.push(F.count()); await T.wait(30); }
  await T.wait(2500);   // no late answer, no message
  out.push(F.count(), F.toast());
  F.fill("(", "", true); out.push(F.count());
  F.fill("(a+)+$", "", true); F.fill("", "", true); out.push(F.count()); await T.wait(100); out.push(F.count());
  F.fill("(a+)+$", "", true); F.click("f-close"); T.openFind(false); F.fill("ab", "", false); await T.wait(1800);
  return [...out, F.count()];
}, (r) => assert.deepEqual(r, ["…", "…", "…", "…", "1 of 1", "1 of 1", "", "Invalid regular expression", "", "", "2 of 2"]));

ui("Replace and Replace All with an expression from the worker, and one that is too slow", async () => {
  await F.edit("x1 y22 z333\n".repeat(3000), 0);
  T.openFind(true);
  F.fill("([a-z])(\\d+)", "$2$1", true); await F.done();
  const found = F.count();
  F.click("f-one"); await F.done();
  const one = [F.e.value.slice(0, 12), F.count(), F.e.selectionStart];
  F.click("f-all"); await F.done();
  const all = [F.e.value === "1x 22y 333z\n".repeat(3000), F.toast()];
  F.fmt("undo");
  const undone = F.e.value === "1x y22 z333\n" + "x1 y22 z333\n".repeat(2999);
  await F.edit("ab\n" + "a".repeat(5000) + "!\n", 0);   // the first match is quick to find, the end of the text isn't
  T.openFind(true); F.fill("(a+)+b", "x", true); await F.done();
  return [found, one, all, undone, F.count(), F.e.value.length];
}, (r) => assert.deepEqual(r, ["1 of 5000+", ["1x y22 z333\n", "1 of 5000+", 3], [true, "Replaced 8999"], true, "Took too long", 5005]));

ui("a late result doesn't select a match under the user's caret", async () => {
  await F.edit("foo and food\n", 13);
  T.openFind(false);
  T.$("#f-q").focus();
  F.fill("fo+", "", true);
  F.e.focus(); F.e.setSelectionRange(4, 4);
  await F.done();
  const moved = [F.count(), F.e.selectionStart, F.e.selectionEnd];
  F.click("f-next");
  T.$("#f-q").focus(); F.fill("fo+d", "", true); await F.done();
  return [moved, F.count(), F.e.selectionStart];
}, (r) => assert.deepEqual(r, [["2 found", 4, 4], "1 of 1", 8]));

ui("without a worker expressions still work", async () => {
  window.Worker = class { constructor() { setTimeout(() => this.onerror(new Event("error"))); } postMessage() {} terminate() {} };
  await F.edit("foo fooo\n", 0);
  T.openFind(false); F.fill("fo+", "", true); await F.done();
  const first = F.count();
  F.fill("fo{3}", "", true);
  return [first, F.count()];
}, (r) => assert.deepEqual(r, ["1 of 2", "1 of 1"]));

// ---------- undo ----------
ui("Replace All over 20,000 lines of a 1 MB file is quick, one undo step, and can be redone", async () => {
  const line = "some word and forty more letters to fill it up\n", start = line.repeat(20000), took = [];
  await F.edit(start, 100);
  F.type("New");
  const typed = F.e.value;
  T.openFind(true); F.fill("word", "longer word", false);
  F.e.setSelectionRange(50, 50);
  const time = (f) => { const s = performance.now(); f(); took.push(performance.now() - s); };
  time(() => F.click("f-all"));
  const all = [F.toast(), F.e.value.length - typed.length, F.e.selectionStart];   // the next match, as always
  const replaced = F.e.value;
  F.e.setSelectionRange(50, 50); F.type("!");
  time(() => F.fmt("undo")); const a = F.e.value === replaced;
  time(() => F.fmt("undo")); const b = F.e.value === typed && F.e.selectionStart === 50;
  time(() => F.fmt("redo")); const c = F.e.value === replaced;
  time(() => F.fmt("redo")); const d = F.e.value === replaced.slice(0, 50) + "!" + replaced.slice(50);
  F.fmt("undo"); F.fmt("undo"); F.fmt("undo"); const e = F.e.value === start && T.$("#dirty").hidden;
  F.fmt("undo"); const f = F.e.value === start;
  return { all, steps: [a, b, c, d, e, f], took: took.map(Math.round) };
}, (r) => {
  assert.deepEqual([r.all, r.steps], [["Replaced 20000", 140000, 66], [true, true, true, true, true, true]]);
  assert.ok(Math.max(...r.took) < 5000, r.took.join(" "));
});

ui("undo after a replacement never brings back or loses other text", async () => {
  const out = [], lines = "a b\n".repeat(300);
  await F.edit(lines + "end", 0);
  F.type("one"); F.type(" two");
  const typed = F.e.value;
  T.openFind(true); F.fill("a", "xx", false); F.click("f-all"); F.click("f-close");
  const replaced = F.e.value;
  F.e.setSelectionRange(3, 3); F.fmt("bold");
  const bold = F.e.value;
  F.fmt("undo"); out.push(F.e.value === replaced);
  F.e.setSelectionRange(0, 0); F.type("Z");
  F.fmt("redo"); out.push(F.e.value === "Z" + replaced);   // the bold is gone for good, not put into the new text
  F.fmt("undo"); F.fmt("undo"); out.push(F.e.value === typed, bold !== replaced);
  F.fmt("undo"); out.push(F.e.value === lines + "end");
  for (let i = 0; i < 5; i++) F.fmt("undo");
  out.push(F.e.value === lines + "end");
  for (let i = 0; i < 9; i++) F.fmt("redo");
  out.push(F.e.value === "Z" + replaced);
  await F.edit("another file\n"); F.fmt("undo"); F.fmt("redo"); out.push(F.e.value);
  F.type("!"); F.e.value = "reloaded"; F.fmt("undo"); out.push(F.e.value);   // changed without the history knowing
  F.type("?"); F.fmt("undo"); out.push(F.e.value);
  T.type(""); F.fmt("undo"); out.push(F.e.value);
  return out;
}, (r) => assert.deepEqual(r, [true, true, true, true, true, true, true, "another file\n", "reloaded", "reloaded", "reloaded"]));

ui("Ctrl+Z, Ctrl+Shift+Z and Ctrl+Y take back and repeat a replacement", async () => {
  await F.edit("a\n".repeat(700), 0);
  T.openFind(true); F.fill("a", "b", false); F.click("f-all");
  F.e.focus();
}, (_, r) => assert.deepEqual(r, ["b", "a", "b", "a", "b"]), { keys: async () => {
  const out = [], key = async (k, modifiers, commands) => {
    for (const type of ["rawKeyDown", "keyUp"]) await page.send("Input.dispatchKeyEvent", { type, key: k, code: "Key" + k.toUpperCase(), modifiers, windowsVirtualKeyCode: k.toUpperCase().charCodeAt(0), ...(type === "keyUp" ? {} : { commands }) });
    out.push(await page.run(() => new Set(F.e.value).size === 2 && F.e.value.length === 1400 && F.e.value[0]));
  };
  out.push(await page.run(() => F.e.value[0]));
  await key("z", 2, ["undo"]); await key("Z", 10, ["redo"]); await key("z", 2, ["undo"]); await key("y", 2, ["redo"]);
  return out;
} });

ui("undo of text from the keyboard app's composition, and its own Undo", async () => {
  await F.edit("one\n", 0);
}, (_, r) => assert.deepEqual(r, ["hello there one\n", "one\n", "hello there one\n"]), { keys: async () => {
  const value = () => page.run(() => F.e.value), out = [];
  for (const text of ["h", "he", "hel", "hello"]) await page.send("Input.imeSetComposition", { text, selectionStart: text.length, selectionEnd: text.length });
  await page.send("Input.insertText", { text: "hello " });
  await page.send("Input.imeSetComposition", { text: "there ", selectionStart: 6, selectionEnd: 6 });
  out.push(await value());
  await page.run(() => { for (let i = 0; i < 9; i++) F.fmt("undo"); }); out.push(await value());
  await page.run(() => { for (let i = 0; i < 9; i++) F.e.dispatchEvent(new InputEvent("beforeinput", { inputType: "historyRedo", cancelable: true })); }); out.push(await value());
  return out;
} });

// ---------- very deep nesting ----------
ui("a very deep document shows its text", async () => {
  const out = [], tex = "$" + "\\frac{".repeat(300) + "x" + "}{y}".repeat(300) + "$";
  for (const text of ["> ".repeat(2000) + "END", Array.from({ length: 500 }, (_, i) => "  ".repeat(i) + "- a").join("\n") + "END", "[".repeat(20000) + "END",
    "<a ".repeat(6000) + "END", "<div>".repeat(4000) + "END", "a <b>".repeat(4000) + "END", "*a **b ".repeat(3000) + "END", tex + " END"]) {
    const began = performance.now();
    await T.open("content://a/1.md", text);
    out.push([T.$("article").textContent.includes("END"), T.$("article").getBoundingClientRect().height > 10, performance.now() - began < 3000 || performance.now() - began]);
  }
  return out;
}, (r) => assert.deepEqual(r, Array(8).fill([true, true, true])));
