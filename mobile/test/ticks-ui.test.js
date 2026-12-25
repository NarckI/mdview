// Ticking task boxes in the real page (see browser.js): real taps and keys. Skipped when there is no Chromium.
import test, { after, before } from "node:test";
import assert from "node:assert/strict";
import { openPage } from "./browser.js";

let page, wide;
before(async () => { page = await openPage(); if (page) wide = await openPage({ width: 1200 }); });
after(async () => { await page?.close(); await wide?.close(); });
const pause = (ms) => new Promise((ok) => setTimeout(ok, ms));

// p.run(fn): in the page, where B(name) is a box by its name. p.tap(name, dx, dy): a finger next to that box.
function ui(name, fn, { split = false } = {}) {
  test(name, async (t) => {
    const p = split ? wide : page;
    if (!p) return t.skip("no Chromium here");
    await p.load();
    await p.run(() => {
      window.boxes = () => [...document.querySelectorAll("article input")];
      window.B = (name) => boxes().find((b) => b.getAttribute("aria-label") === name);
      window.src = () => document.querySelector("#editor").value;
      window.toast = () => T.$("#toast").classList.contains("show") ? T.$("#toast").textContent : "";
    });
    const touch = async (x, y) => {
      await p.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x, y }] });
      await p.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
      await pause(60);
    };
    const at = (sel, dx = 0, dy = 0) => p.run((sel, dx, dy) => {
      const r = (B(sel) || document.querySelector(sel)).getBoundingClientRect();
      return [r.left + r.width / 2 + dx, r.top + r.height / 2 + dy];
    }, sel, dx, dy);
    const key = async (key, code = key) => {
      await p.send("Input.dispatchKeyEvent", { type: "keyDown", key, code, windowsVirtualKeyCode: key === "Tab" ? 9 : 32, ...(key === " " ? { text: " " } : {}) });
      await p.send("Input.dispatchKeyEvent", { type: "keyUp", key, code, windowsVirtualKeyCode: key === "Tab" ? 9 : 32 });
      await pause(40);
    };
    await fn({ ...p, touch, key, at, tap: async (...a) => touch(...await at(...a)), src: () => p.run(() => src()) });
    assert.deepEqual(p.errors, []);
  });
}

ui("a tap is an unsaved edit of one character; another tap takes it back", async (p) => {
  const text = "x\n\n".repeat(60) + "- [ ] one *item*\n  - [X] two\n    1. [ ] three\n\n> - [ ] four\n\n```mermaid\ngraph TD; A-->B\n```\n\n" + "y\n\n".repeat(60);
  await p.run(async (text) => {
    await T.open("content://a/t.md", text);
    await T.until(() => document.querySelector(".mermaid-block svg"), 20000);
    T.$("#preview").scrollTop = 1e4; T.$("#preview").scrollTop = B("one item").getBoundingClientRect().top + T.$("#preview").scrollTop - 300;
    window.nodes = [...document.querySelectorAll("article *")]; window.top0 = T.$("#preview").scrollTop;
  }, text);
  const state = () => p.run(() => [B("one item").checked, B("two").checked, T.$("#dirty").hidden, T.$("#b-save").hidden, !!localStorage.getItem("draft:content://a/t.md")]);
  assert.deepEqual(await state(), [false, true, true, true, false]);
  await p.tap("one item");
  assert.equal(await p.src(), text.replace("[ ] one", "[x] one"));
  assert.deepEqual(await state(), [true, true, false, false, true]);
  await p.tap("two"); await p.tap("three"); await p.tap("four");
  assert.equal(await p.src(), text.replace("[ ] one", "[x] one").replace("[X] two", "[ ] two").replace("[ ] three", "[x] three").replace("[ ] four", "[x] four"));
  await p.tap("one item"); await p.tap("three"); await p.tap("four");
  assert.equal(await p.src(), text.replace("[X]", "[ ]"));
  // The same page all the time, at the same place, and a render of the new text shows the same.
  assert.deepEqual(await p.run(async () => {
    T.render(); await T.wait(200);
    const same = [...document.querySelectorAll("article *")].every((n, i) => n === nodes[i]), top = T.$("#preview").scrollTop === top0;
    const before = boxes().map((b) => b.checked).join(); T.render(true);
    return [same, top, before === boxes().map((b) => b.checked).join(), document.activeElement === T.$("#editor")];
  }), [true, true, true, false]);
  await p.run(() => T.save());
  assert.deepEqual(await p.run(() => [writes.at(-1).text === src(), T.$("#dirty").hidden, localStorage.getItem("draft:content://a/t.md")]), [true, true, null]);
});

ui("a finger next to the box is enough, and a link or the text opens or does nothing", async (p) => {
  const text = "- [ ] a and more words\n- [ ] b\n- [ ] [link](https://x.y/) c\n- plain\n\npara\n\n- [ ] far\n";
  await p.run((text) => T.open("content://a/t.md", text), text);
  await p.tap("a and more words", -15, -10);
  await p.tap("b", 14, 5);
  assert.equal(await p.src(), text.replace("[ ] a", "[x] a").replace("[ ] b", "[x] b"));
  await p.tap("a and more words", 0, 11);   // still nearer to this one than to the next
  assert.equal(await p.src(), text.replace("[ ] b", "[x] b"));
  await p.tap("far", 5, -20);
  assert.equal(await p.src(), text.replace("[ ] b", "[x] b").replace("[ ] far", "[x] far"));
  await p.tap("a and more words", 60);
  await p.tap("far", 0, 40);
  await p.tap("article a");
  await p.tap("link c", 14);   // the link begins there
  assert.deepEqual(await p.run(() => window.opened), ["https://x.y/", "https://x.y/"]);
  assert.equal(await p.src(), text.replace("[ ] b", "[x] b").replace("[ ] far", "[x] far"));
});

ui("keyboard: Tab and Space, each box with the name of its item", async (p) => {
  const text = "- [ ] first `code` & more\n  - [x] below\n\n- [ ] ![](x.png)\n\n- [ ] loose\n\n  second paragraph\n";
  await p.run((text) => T.open("content://a/t.md", text), text);
  assert.deepEqual(await p.run(() => boxes().map((b) => b.getAttribute("aria-label"))), ["first code & more", "below", "Task", "loose"]);
  await p.run(() => B("first code & more").focus());
  await p.key(" ", "Space"); await p.key("Tab"); await p.key(" ", "Space");
  assert.equal(await p.src(), text.replace("[ ] first", "[x] first").replace("[x] below", "[ ] below"));
  assert.equal(await p.run(() => document.activeElement === B("below")), true);   // still there: the page wasn't made anew
});

ui("raw HTML has no boxes to tick, and can't send a tap to a real one", async (p) => {
  const text = '<input type="checkbox" class="task" data-mdtask="4" id="raw">\n\n<label>\n\n<b id="words">click here</b>\n\n- [ ] real\n\n</label>\n\n' +
    '<a href="https://x.y/">\n\n- [ ] in a link\n\n</a>\n\n- \\[ ] escaped\n';
  await p.run((text) => T.open("content://a/t.md", text), text);
  for (const sel of ["#raw", "#words", "#raw"]) await p.tap(sel);
  await p.touch(...await p.run(() => { const r = boxes().at(-1).getBoundingClientRect(); return [r.left + 5, r.top + 5]; }));
  assert.equal(await p.src(), text);
  assert.deepEqual(await p.run(() => boxes().map((b) => [b.checked, b.disabled, b.hasAttribute("data-mdtask")])),
    [[false, false, false], [false, false, false], [false, false, false], [false, true, false]]);
  await p.tap("real"); await p.tap("in a link");
  assert.equal(await p.src(), text.replace("[ ] real", "[x] real").replace("[ ] in", "[x] in"));
  assert.equal(await p.run(() => window.opened), undefined);
});

ui("front matter, footnotes and CRLF: the right line, and only that byte in the file", async (p) => {
  const text = "---\r\nt: 1\r\nl:\r\n  - [ ] no\r\n---\r\n- [ ] same[^1]\r\n- [ ] other\r\n\r\n[^1]: - [ ] note\r\n\r\n    - [x] note two\r\n";
  await p.run(async (text) => { await T.open("content://a/t.md", text); }, text);
  await p.tap("note"); await p.tap("note two"); await p.tap("other");
  await p.run(() => { T.$("#s-front").click(); });   // front matter hidden
  await p.tap("other"); await p.tap("same1");
  await p.run(() => T.save());
  assert.equal(await p.run(() => writes.at(-1).text), text.replace("[ ] same", "[x] same").replace("[ ] note", "[x] note").replace("[x] note two", "[ ] note two"));
});

ui("each tick is one step for Undo in the editor, and the caret stays", async (p) => {
  const text = "start\n\n- [ ] a\n- [ ] b\n\n" + "long line\n".repeat(400);
  await p.run(async (text) => { await T.open("content://a/t.md", text); T.$("#editor").setSelectionRange(2, 4); }, text);
  await p.tap("a"); await p.tap("b");
  const states = await p.run(() => {
    const e = T.$("#editor"), out = [[e.selectionStart, e.selectionEnd]];
    T.setMode("edit");
    const press = (f) => { T.$(`[data-fmt=${f}]`).click(); out.push(src().slice(7, 23)); };
    for (const f of ["undo", "undo", "undo", "redo", "redo", "undo"]) press(f);
    out.push(e.selectionStart, src().length);
    T.setMode("view");
    return [...out, boxes().map((b) => b.checked)];
  });
  const [none, one, two] = ["- [ ] a\n- [ ] b\n", "- [x] a\n- [ ] b\n", "- [x] a\n- [x] b\n"];
  assert.deepEqual(states, [[2, 4], one, none, none, one, two, one, 18, text.length, [true, false]]);
});

ui("files from GitHub are read only; a copy saved here isn't", async (p) => {
  await p.run(() => {
    const folder = { tree: "https://github.com/demo/book/tree/main", name: "demo/book", github: true, path: ["R.md"] };
    T.showDoc({ uri: folder.tree + "/R.md", name: "R.md", text: "- [ ] a\n", folder });
  });
  assert.equal(await p.run(() => boxes().filter((b) => !b.disabled).length), 0);
  await p.touch(30, 85);
  assert.equal(await p.src(), "- [ ] a\n");
  await p.run(async () => { T.MdFile.saveAs = async () => ({ uri: "content://a/copy.md", name: "copy.md", writable: true }); await T.save(); });
  await p.tap("a");
  assert.equal(await p.src(), "- [x] a\n");
});

ui("files from GitHub show which tasks are done, and no other fields", async (p) => {
  const shown = await p.run(async () => {
    const folder = { tree: "https://github.com/demo/book/tree/main", name: "demo/book", github: true, path: ["R.md"] };
    const raw = '<input type="image" src="/spy.png"><input type="checkbox" class="task" data-mdtask="k0:1" checked>';
    T.showDoc({ uri: folder.tree + "/R.md", name: "R.md", text: `- [ ] a\n- [x] b\n\n${raw}\n\n<p>c ${raw}</p>\n`, folder });
    await T.wait(200);
    return boxes().map((b) => [b.checked, b.disabled, b.closest("li").textContent.trim(), b.hasAttribute("data-mdtask")]);
  });
  assert.deepEqual(shown, [[false, true, "a", false], [true, true, "b", false]]);
  assert.ok(!p.requests.includes("/spy.png"));
});

ui("where [x] is a link the page shows that", async (p) => {
  await p.run(() => T.open("content://a/t.md", "x\n\n".repeat(60) + "- [ ] a\n- [ ] b\n\n[x]: https://x.y/\n\n" + "y\n\n".repeat(60)));
  await p.run(() => B("a").scrollIntoView({ block: "center" }));
  const top = await p.run(() => T.$("#preview").scrollTop);
  await p.tap("a");
  assert.deepEqual(await p.run(() => [src().includes("- [x] a"), !!B("a"), !!document.querySelector('article a[href="https://x.y/"]'), T.$("#preview").scrollTop]), [true, false, true, top]);
  await p.tap("b");
  assert.equal(await p.run(() => boxes().length), 0);
});

ui("shared HTML and paper look as before; boxes can be ticked again afterwards", async (p) => {
  await p.run(() => T.open("content://a/t.md", "- [ ] a\n- [x] b\n- [ ] c\n\n<input type=checkbox id=raw>\n"));
  await p.tap("a"); await p.tap("b");
  const { html, paper, shared, after } = await p.run(async () => {
    const out = { html: T.snapshotHtml().match(/<article.*<\/article>/s)[0], after: boxes().map((b) => b.disabled) };
    T.MdFile.share = async (o) => { out.shared = o.text.match(/<article.*<\/article>/s)[0]; };
    T.MdFile.print = async () => { out.paper = boxes().map((b) => b.disabled); };
    T.shareDoc(); await T.press("HTML (.html)"); await T.until(() => out.shared);
    T.$("#d-print").click(); await T.until(() => out.paper); await T.wait(50);
    out.after.push(...boxes().map((b) => b.disabled));
    return out;
  });
  const item = (s, on) => `<li class="task-item"><input type="checkbox" class="task" disabled=""${on ? ' checked=""' : ""}> ${s}</li>`;
  assert.ok(html.includes([item("a", true), item("b"), item("c")].join("\n")), html);
  assert.equal(shared, html);
  assert.deepEqual([paper, after], [[true, true, true, false], Array(8).fill(false)]);
  await p.tap("c");
  assert.match(await p.src(), /\[x\] c/);
});

ui("change marks: the user's own tick is no news, other marks stay on their lines", async (p) => {
  await p.run(async () => {
    T.files["content://a/t.md"] = { text: "- [ ] a\n- [ ] b\n\nold\n" };
    await T.open("content://a/t.md", "- [ ] a\n- [ ] b\n\nold\n");
    T.files["content://a/t.md"].text = "- [ ] a\n- [ ] b\n\nnew\n\nmore\n";
    await T.checkDisk();
  });
  const marks = () => p.run(() => [...document.querySelectorAll(".mdnew, .mdcut")].map((e) => e.textContent));
  assert.deepEqual(await marks(), ["new", "more"]);
  await p.tap("a");
  assert.deepEqual(await marks(), ["new", "more"]);
  assert.equal(await p.run(() => { T.render(true); return T.$("#c-count").textContent; }), "1 change");
  await p.run(() => T.save());
  assert.deepEqual(await marks(), ["new", "more"]);
  await p.run(async () => { T.onBack(); await T.open("content://a/t.md", T.files["content://a/t.md"].text); });
  assert.deepEqual(await marks(), []);
  // A tick in a new item: its line is the user's now, as after typing in it.
  await p.run(async () => { T.files["content://a/t.md"].text += "\n- [ ] c\n- [ ] d\n"; await T.checkDisk(); });
  await p.tap("c");
  const now = await marks();
  await p.run(() => { T.render(true); });
  assert.deepEqual([now, await marks()], [[" d"], [" d"]]);
});

ui("find marks and a comment on the item stay", async (p) => {
  await p.run(async () => {
    await T.open("content://a/t.md", "- [ ] buy milk today\n- [ ] milk again\n");
    const n = T.$("article li").lastChild, r = document.createRange();
    r.setStart(n, n.data.indexOf("milk")); r.setEnd(n, n.data.indexOf("milk") + 4);
    getSelection().removeAllRanges(); getSelection().addRange(r);
    await T.until(() => !T.$("#b-comment").hidden);
    T.$("#b-comment").click(); T.$("#n-text").value = "which?"; T.$("#n-text").dispatchEvent(new Event("input")); T.$("#n-save").click();
    await T.wait(100); getSelection().removeAllRanges();
    T.openFind(false); T.$("#f-q").value = "milk"; T.runFind(true); T.goFind(1);
  });
  const look = () => p.run(() => [T.$("#f-count").textContent, document.querySelectorAll("mark.mdfind").length, T.$("mark.cur").closest("li").textContent.trim(),
    [...(CSS.highlights.get("mdnote") || [])].map(String).join(), T.$("#notes").hidden]);
  const was = ["2 of 2", 2, "milk again", "milk", true];
  assert.deepEqual(await look(), was);
  await p.tap("buy milk today");
  await p.run(() => T.wait(1000));   // comments follow the text a little later
  assert.deepEqual(await look(), was);
  assert.match(await p.src(), /^- \[x\] buy/);
  await p.run(() => { T.render(true); });
  assert.deepEqual((await look())[3], "milk");
});

ui("side by side: the editor follows without the focus, and typed text is never mistaken for the page's", async (p) => {
  await p.run(async () => { await T.open("content://a/t.md", "- [ ] a\n- [ ] b\n"); T.setMode("edit"); T.openFind(false); T.$("#f-q").value = "zz"; T.$("#f-q").focus(); });
  assert.equal(await p.run(() => document.body.dataset.mode), "split");
  await p.tap("b", 10, 0);
  assert.deepEqual(await p.run(() => [src(), T.$("#f-q").value, boxes().map((b) => b.checked)]), ["- [ ] a\n- [x] b\n", "zz", [false, true]]);
  // A line was typed above, and the preview doesn't show it yet.
  assert.deepEqual(await p.run(() => { T.type("- [ ] new\n" + src()); B("a").click(); return [src(), /not ticked/.test(toast()), boxes().map((b) => b.checked)]; }),
    ["- [ ] new\n- [ ] a\n- [x] b\n", true, [false, false, true]]);
  await p.tap("a");
  assert.equal(await p.src(), "- [ ] new\n- [x] a\n- [x] b\n");
}, { split: true });

ui("a long file with thousands of boxes: a tap is quick", async (p) => {
  await p.run(() => T.open("content://a/t.md", ("- [ ] task\n" + "words and words ".repeat(12) + "\n\n").repeat(3000) + "- [ ] last\n"));
  await p.run(() => B("last").scrollIntoView());
  const ms = await p.run(async () => { const t = performance.now(); B("last").click(); return performance.now() - t; });
  assert.match((await p.src()).slice(-12), /\[x\] last/);
  assert.ok(ms < 1500, ms + " ms");
  await p.tap("last", 8, 4);
  assert.match((await p.src()).slice(-12), /\[ \] last/);
});
