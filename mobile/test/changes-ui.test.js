// Change marks in the real page (see browser.js). MDVIEW_SHOTS=<folder> also saves screenshots there.
import test, { after, before } from "node:test";
import assert from "node:assert/strict";
import { writeFileSync } from "node:fs";
import { openPage } from "./browser.js";

let page;
before(async () => { page = await openPage(); });
after(() => page?.close());
function ui(name, fn, check, { wide, dark, shot } = {}) {
  test(name, async (t) => {
    if (!page) return t.skip("no Chromium here");
    await page.send("Emulation.setDeviceMetricsOverride", { width: wide ? 1100 : 390, height: 800, deviceScaleFactor: 1, mobile: false });
    await page.send("Emulation.setEmulatedMedia", { media: "", features: [{ name: "prefers-color-scheme", value: dark ? "dark" : "light" }] });
    await page.load();
    await page.run(() => {
      const plain = (s) => [...document.querySelectorAll(s)].map((e) => e.textContent.trim().replace(/\s+/g, " "));
      Object.assign(T, { plain, marked: () => plain("#preview .mdnew"), cuts: () => plain("#preview .mdcut, #preview .mdcut-end"),
        bar: () => T.$("#changes").hidden ? "" : T.$("#c-count").textContent,
        // another app writes the file, and the user comes back
        rewrite: async (text) => { T.files[T.doc.uri].text = text; await T.checkDisk(); },
        seen: () => JSON.parse(localStorage.getItem("mdview.seen") || "[]").map((s) => s.u),
        hide: () => { Object.defineProperty(document, "hidden", { value: true, configurable: true });
          document.dispatchEvent(new Event("visibilitychange")); delete document.hidden; } });
    });
    const result = await page.run(fn);
    if (shot && process.env.MDVIEW_SHOTS) {
      const { data } = await page.send("Page.captureScreenshot", { format: "png" });
      writeFileSync(`${process.env.MDVIEW_SHOTS}/${shot}.png`, Buffer.from(data, "base64"));
    }
    check(result);
    assert.deepEqual(page.errors, []);
  });
}

ui("a reload marks paragraphs, items, rows and where text was removed", async () => {
  const old = "# Plan\n\nIntro.\n\n- one\n- two\n  - deep\n\n| a | b |\n|---|---|\n| x | 1 |\n| y | 2 |\n| z | 3 |\n\nBetween.\n\nOld note.\n\nEnd[^1].\n\n[^1]: note\n";
  await T.open("content://a/1.md", old);
  const first = [T.marked(), T.bar()];
  const height = T.$("article").getBoundingClientRect().height;
  await T.rewrite(old.replace("two", "TWO").replace("| x | 1 |\n", "").replace("z | 3", "z | 4").replace("Old note.\n\n", "").replace(": note", ": NOTE"));
  const box = (s) => document.querySelector(s).getBoundingClientRect();
  return [first, T.marked(), T.cuts(), T.bar(), T.plain("tr.mdcut"), height > 100, box("#c-next").height >= 44 && box("#c-clear").width >= 44,
    T.$("#c-next").getAttribute("aria-label"), T.$("#c-clear").getAttribute("aria-label")];
}, (r) => assert.deepEqual(r, [[[], ""], ["TWO deep", "z 4", "NOTE ↩"], ["y 2", "End1."], "5 changes", ["y 2"], true, true,
  "5 changes, go to the next one", "Clear the change marks"]));

ui("the marks don't move anything", async () => {
  const old = "# T\n\ntext\n\n- a\n- b\n\n| a |\n|---|\n| 1 |\n| 2 |\n\n> quote\n\n```js\nx\n```\n\nend\n";
  await T.open("content://a/1.md", "nothing alike\n");
  T.setMode("view");
  await T.rewrite(old);
  const tops = () => [...document.querySelectorAll("article *")].map((e) => { const r = e.getBoundingClientRect(); return [r.top, r.left, r.height, r.width].join(); }).join(";");
  const marked = tops(), n = T.marked().length;
  T.$("#c-clear").click();
  return [n > 8, marked === tops(), T.marked(), T.bar()];
}, (r) => assert.deepEqual(r, [true, true, [], ""]));

ui("changes made while the file was closed are marked once, without jumping", async () => {
  const text = Array.from({ length: 60 }, (_, i) => `Paragraph ${i}.`).join("\n\n");
  await T.open("content://a/closed.md", text);
  const first = T.bar();
  T.$("#preview").scrollTop = 900; await T.wait(400);
  T.$("#d-close").click(); await T.wait(50);
  await T.open("content://a/closed.md", text.replace("Paragraph 3.", "Three.").replace("Paragraph 50.", "Fifty."));
  await T.wait(300);
  const place = Math.abs(T.$("#preview").scrollTop - 900) < 60, news = [T.marked(), T.bar()];
  await T.open("content://a/2.md", "other");
  const other = T.bar();
  T.showDoc(await T.MdFile.read({ uri: "content://a/closed.md" }));
  return [first, place, news, other, T.bar(), T.seen()];
}, (r) => assert.deepEqual(r, ["", true, [["Three.", "Fifty."], "2 changes"], "", "", ["content://a/closed.md", "content://a/2.md"]]));

ui("the button goes from change to change and starts over", async () => {
  const text = Array.from({ length: 80 }, (_, i) => `Paragraph ${i}.`).join("\n\n");
  await T.open("content://a/1.md", text);
  await T.rewrite(text.replace("Paragraph 30.", "Thirty.").replace("Paragraph 60.", "Sixty."));
  const seen = [];
  for (let i = 0; i < 3; i++) {
    T.$("#c-next").click();
    const view = T.$("#preview").getBoundingClientRect();
    seen.push([T.bar(), [...document.querySelectorAll(".mdnew")].filter((e) => { const r = e.getBoundingClientRect(); return r.top >= view.top && r.bottom <= view.bottom; }).map((e) => e.textContent)]);
  }
  T.$("#preview").scrollTop = 1e6; await T.wait(50);
  T.$("#c-next").click();   // nothing below: the first one
  return [...seen, T.bar()];
}, (r) => assert.deepEqual(r, [["1 of 2", ["Thirty."]], ["2 of 2", ["Sixty."]], ["1 of 2", ["Thirty."]], "1 of 2"]));

ui("a change in closed details is opened, hidden HTML is passed over", async () => {
  const text = "a\n\n<div hidden>x</div>\n\nb\n\n<details><summary>more</summary>\n\ninside\n\n</details>\n\nend";
  await T.open("content://a/1.md", text);
  await T.rewrite(text.replace(">x<", ">y<").replace("inside", "INSIDE").replace("end", "END"));
  const all = T.bar(), steps = [];
  for (let i = 0; i < 3; i++) { T.nextChange(); steps.push(T.bar()); }
  return [all, steps, T.$("details").open];
}, (r) => assert.deepEqual(r, ["3 changes", ["2 of 3", "3 of 3", "2 of 3"], true]));

ui("a picture keeps its mark when it can't be loaded", async () => {
  T.MdFile.readImage = async () => { await T.wait(50); throw new Error("gone"); };
  const folder = { tree: "content://t", name: "N", path: ["1.md"] }, uri = "content://t/1.md";
  T.files[uri] = { text: "a\n\n<img src=a.png>\n\nb", folder };
  T.showDoc(await T.MdFile.read({ uri }));
  await T.rewrite("a\n\n<img src=b.png>\n\nb");
  const before = T.$(".mdnew").tagName;
  await T.until(() => T.$("button.image-placeholder"));
  T.nextChange();
  return [before, T.$(".mdnew").tagName, T.bar()];
}, (r) => assert.deepEqual(r, ["IMG", "BUTTON", "1 of 1"]));

ui("own edits and saves aren't marked, and move the marks", async () => {
  await T.open("content://a/1.md", "one\n\ntwo\n\nthree");
  await T.rewrite("one\n\nTWO\n\nthree");
  T.setMode("edit");
  const editing = getComputedStyle(T.$("#changes")).display;
  T.type("mine\n\none\n\nTWO\n\nthree");
  await T.save();
  T.setMode("view");
  const moved = T.marked();
  await T.rewrite("mine\n\none\n\nTWO\n\nTHREE");
  const more = T.marked();
  T.setMode("edit"); T.type("mine 2\n\none\n\nTWO\n\nTHREE");
  T.files["content://a/1.md"].text = "mine\n\nONE\n\nTWO\n\nTHREE"; await T.checkDisk();   // only a warning
  T.$("#d-close").click(); await T.press("Discard");
  await T.open("content://a/1.md", T.files["content://a/1.md"].text);
  return [editing, moved, more, T.marked()];
}, (r) => assert.deepEqual(r, ["none", ["TWO"], ["TWO", "THREE"], ["ONE"]]));

ui("typing what another app wrote too isn't news", async () => {
  await T.open("content://a/1.md", "one\n\ntwo");
  T.setMode("edit"); T.type("one\n\nTWO");
  await T.rewrite("one\n\nTWO");
  T.setMode("view");
  return [T.marked(), T.$("#dirty").hidden];
}, (r) => assert.deepEqual(r, [[], true]));

ui("leaving the app counts as read, a crash before that doesn't", async () => {
  const uri = "content://a/1.md";
  await T.open(uri, "one\n\ntwo");
  await T.rewrite("one\n\nTWO");
  const session = localStorage.getItem("mdview.session"), seen = localStorage.getItem("mdview.seen");
  T.hide();
  return [T.bar(), seen !== localStorage.getItem("mdview.seen"), JSON.parse(session).uri];
}, (r) => assert.deepEqual(r, ["1 change", true, "content://a/1.md"]));

test("after a crash the marks are there again", async (t) => {
  if (!page) return t.skip("no Chromium here");
  await page.load();
  const kept = await page.run(async () => {
    await T.open("content://a/1.md", "one\n\ntwo");
    await T.open("content://a/2.md", "x");
    await T.open("content://a/1.md", "one\n\nTWO");
    return Object.fromEntries(Object.entries(localStorage));
  });
  await page.load();
  assert.deepEqual(await page.run(async (kept) => {
    for (const k in kept) localStorage.setItem(k, kept[k]);
    T.files["content://a/1.md"] = { text: "one\n\nTWO" };
    await T.simulateCrashRestart();
    return [...document.querySelectorAll(".mdnew")].map((e) => e.textContent);
  }, kept), ["TWO"]);
});

ui("marks stay with search marks, diagrams, pictures and a new layout", async () => {
  const text = "# T\n\nfind me\n\n![p](p.png)\n\n```mermaid\ngraph TD; A-->B\n```\n\n$$x$$\n";
  await T.open("content://a/1.md", text.replace("find me", "find you").replace("A-->B", "A-->C").replace("![p]", "![q]").replace("$$x$$", "$$y$$"));
  await T.rewrite(text);
  const tags = () => [...document.querySelectorAll(".mdnew")].map((e) => e.tagName + (e.className.includes("mermaid") ? " mermaid" : "")).join();
  const before = tags();
  T.openFind(false); T.$("#f-q").value = "find"; T.runFind(true);
  const finding = [tags(), document.querySelectorAll(".mdnew mark.mdfind").length];
  T.$("#f-close").click();
  await T.until(() => T.$(".mermaid-block svg, .mermaid-msg"), 15000);
  document.documentElement.dataset.theme = "dark"; await T.wait(100);
  T.render(true);
  return [before === finding[0] && before === tags(), before.includes("mermaid"), finding[1]];
}, (r) => assert.deepEqual(r, [true, true, 1]));

ui("shared HTML and prints have no marks", async () => {
  await T.open("content://a/1.md", "one\n\n<p class=\"own\">raw</p>\n\ntwo\n\nthree");
  await T.rewrite("one\n\n<p class=\"own\">RAW</p>\n\nTWO");
  const html = T.snapshotHtml(), marks = [T.marked(), T.cuts(), T.bar()];
  return [marks, /mdnew|mdcut|--new|--cut|class=""/.test(html), html.includes('class="own"')];
}, (r) => assert.deepEqual(r, [[["RAW", "TWO"], [], "1 change"], false, true]));

test("nothing of it on paper", async (t) => {
  if (!page) return t.skip("no Chromium here");
  const look = () => [getComputedStyle(document.querySelector(".mdnew")).boxShadow, getComputedStyle(document.querySelector(".mdnew")).backgroundColor,
    getComputedStyle(document.querySelector("#changes")).display];
  const screen = await page.run(look);
  await page.send("Emulation.setEmulatedMedia", { media: "print" });
  const paper = await page.run(look);
  await page.send("Emulation.setEmulatedMedia", { media: "" });
  assert.notEqual(screen[0], "none");
  assert.deepEqual(paper, ["none", "rgba(0, 0, 0, 0)", "none"]);
});

ui("raw HTML, front matter, link definitions and code", async () => {
  const marks = async (a, b) => { await T.open("content://a/" + Math.random(), a); await T.rewrite(b); return [T.marked(), T.cuts()]; };
  return [
    await marks("a\n\n<div>\n<b>x</b>\n</div>\n\nb", "a\n\n<div>\n<b>y</b>\n</div>\n\nb"),
    await marks("<div align=center>\n\ntext\n\n</div>\n\nb", "<div align=left>\n\ntext\n\n</div>\n\nb"),
    await marks("---\nt: 1\n---\n\nb", "---\nt: 2\n---\n\nb"),
    await marks("a [x][x]\n\n<p>raw</p>\n\n[x]: http://a\n\nb", "a [x][x]\n\n<p>raw</p>\n\n[x]: http://b\n\nb"),
    await marks("a\n\n```\none\ntwo\n```\n", "a\n\n```\none\n```\n"),
    await marks("- a\n- b\n- c", "- a\n- c"),
    // only raw HTML: which part changed can't be told, so it is one change
    [...await marks("<p>1</p>\n<p>2</p>\n<p>3</p>", "<p>x</p>\n<p>2</p>\n<p>y</p>"), T.bar()],
    // footnotes come last, wherever they are written
    [...await marks("a[^2] b[^1]\n\n[^1]: one\n\n[^2]: two\n\nend", "a[^2] b[^1]\n\n[^1]: ONE\n\n[^2]: TWO\n\nEND"), T.bar()],
  ];
}, (r) => assert.deepEqual(r.splice(-2), [[["x", "2", "y"], [], "1 change"], [["END", "TWO ↩", "ONE ↩"], [], "3 changes"]]) || assert.deepEqual(r, [[["y"], []], [["text"], []], [["t2"], []], [[], []], [["one"], []], [[], ["c"]]]));

ui("full storage: a draft wins over what was read", async () => {
  await T.open("content://a/1.md", "one\n\ntwo\n\n" + "words\n".repeat(40000));
  const before = T.seen().length;
  let free = 6e6;   // fill it to the last character
  for (let i = 0; free >= 1; i++) try { localStorage.setItem("fill" + i, "x".repeat(free)); } catch { free = Math.floor(free / 2); }
  T.setMode("edit"); T.type("my work " + "w".repeat(3000)); await T.wait(900);
  const draft = JSON.parse(localStorage.getItem("draft:content://a/1.md") || "{}").text;
  return [before, draft?.length, T.seen()];
}, (r) => assert.deepEqual(r, [1, 3008, []]));

ui("the switch turns it off and forgets, and GitHub files aren't followed", async () => {
  await T.open("content://a/1.md", "one");
  T.showDoc({ uri: "https://github.com/o/r/a.md", name: "a.md", text: "x", folder: { tree: "https://github.com/o/r", name: "r", path: ["a.md"], github: true } });
  const seen = T.seen();
  T.showDoc(await T.MdFile.read({ uri: "content://a/1.md" }));
  await T.rewrite("two");
  const on = T.bar();
  T.$("#b-menu").click();
  T.$("#s-changes").click();
  const off = [T.bar(), T.seen(), T.settings().markChanges];
  await T.rewrite("three");
  const still = [T.bar(), T.seen()];
  T.$("#s-changes").click();
  await T.rewrite("four");
  return [seen, on, off, still, T.bar()];
}, (r) => assert.deepEqual(r, [["content://a/1.md"], "1 change", ["", [], false], ["", []], "1 change"]));

ui("forgetting a folder forgets what was read in it", async () => {
  const folder = { tree: "content://t/tree/1", name: "Notes" };
  Object.assign(T.MdFile, { openFolder: async () => folder, folders: async () => ({ folders: [folder] }), locate: async () => ({}),
    listFolder: async () => ({ entries: [] }) });
  await T.open("content://t/tree/12/document/a", "a");
  await T.open("content://t/tree/1/document/a", "a");
  await T.open("content://t/tree/1/document/b", "b");
  const before = T.seen().length;
  T.$("#d-folder").click();
  (await T.until(() => T.$("#drawer .folders .recent-x"))).click();
  await T.press("Forget");
  T.hide();
  return [before, T.seen()];
}, (r) => assert.deepEqual(r, [3, ["content://t/tree/12/document/a"]]));

const LONG = "# Release plan\n\nIntro text that stays the same for the whole file.\n\n- keep this\n- change this item\n  - nested, unchanged\n- last\n\n| step | state |\n|---|---|\n| build | todo |\n| gone | x |\n| test | todo |\n\nA paragraph before.\n\nThis one goes away.\n\nAnd one after it.\n\n> A quote to change\n\n```js\nlet a = 1;\n```\n\n" + "More text here.\n\n".repeat(20);
const NEWER = LONG.replace("change this item", "**changed** this item, with enough words to need a second line").replace("| build | todo |", "| build | done |").replace("| gone | x |\n", "").replace("This one goes away.\n\n", "").replace("quote to change", "quote that was changed").replace("a = 1", "a = 2");
for (const dark of [false, true]) {
  ui(`a phone in ${dark ? "dark" : "light"}: the button is clear of the edges and the toast`, `async () => {
    await T.open("content://a/plan.md", ${JSON.stringify(LONG)});
    await T.rewrite(${JSON.stringify(NEWER)});
    await T.wait(300);
    const b = T.$("#changes").getBoundingClientRect(), t = T.$("#toast").getBoundingClientRect();
    return [T.bar(), b.left >= 8, b.right < 195, b.bottom <= 792, t.bottom <= b.top];
  }`, (r) => assert.deepEqual(r, ["5 changes", true, true, true, true]), { dark, shot: dark ? "dark" : "light" });
}
ui("side by side the button is in the preview", async () => {
  await T.open("content://a/1.md", "one\n\ntwo");
  await T.rewrite("one\n\nTWO");
  T.setMode("edit"); await T.wait(50);
  T.type("mine\n\none\n\nTWO"); await T.wait(300);
  const b = T.$("#changes").getBoundingClientRect(), p = T.$("#preview").getBoundingClientRect();
  return [T.marked(), b.left > p.left, b.bottom < p.bottom, T.bar()];
}, (r) => assert.deepEqual(r, [["TWO"], true, true, "1 change"]), { wide: true, shot: "split" });
