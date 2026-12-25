// Found when the parts of 1.40 were reviewed together. Real page, see browser.js; skipped when there is no Chromium.
import test, { after, before } from "node:test";
import assert from "node:assert/strict";
import { openPage } from "./browser.js";
import { LARGE, PART } from "../src/pieces.js";

const URI = "content://a/big.md";
const doc = (extra = () => "") => {
  let out = "# Top\n\n";
  for (let i = 1; out.length < 1.1 * LARGE; i++) out += `## Section ${i}\n\nThe word${i}x. ${"some words in a line ".repeat(5 + i % 20)}\n\n${extra(out.length)}`;
  return out;
};
const lineOf = (s, text) => text.slice(0, text.indexOf(s)).split("\n").length - 1;

let page;
before(async () => { page = await openPage(); });
after(() => page?.close());
async function start(place, store = {}) {
  await page.send("Emulation.setDeviceMetricsOverride", { width: 390, height: 800, deviceScaleFactor: 1, mobile: true });
  await page.load();
  await page.run((items) => { for (const [k, v] of items) localStorage.setItem(k, v); }, Object.entries({ ...store,
    "mdview.positions": JSON.stringify(place === undefined ? [] : [{ uri: URI, line: place, offset: 0 }]) }));
  await page.run(() => {
    window.frame = () => new Promise((ok) => requestAnimationFrame(() => setTimeout(ok)));
    window.seen = () => { const top = T.$("#preview").getBoundingClientRect().top;
      return [...document.querySelectorAll("article p")].find((p) => p.getBoundingClientRect().bottom > top + 4).textContent.slice(0, 11); };
  });
}
function ui(name, fn) {
  test(name, async (t) => { if (!page) return t.skip("no Chromium here"); await fn(); assert.deepEqual(page.errors, []); });
}

ui("a drawing with blank lines is whole, wherever a part of the document ends", async () => {
  // It begins in the third part, the last one of the first piece.
  let drawn = false;
  const text = doc((had) => (!drawn && had > 2.5 * PART && (drawn = true) ? '<svg width="100" height="900">\n\n' + '<rect width="50" height="20"/>\n\n'.repeat(600) + "</svg>\n\n" : ""));
  await start();
  const n = await page.run(async (uri, text) => {
    await T.open(uri, text);
    const count = () => document.querySelectorAll("article svg > rect").length, building = T.building();
    await T.until(() => !T.building(), 20000);
    const pieces = count();
    T.render(true);
    return [building, pieces, count()];
  }, URI, text);
  assert.deepEqual(n, [true, 600, 600]);
});

ui("Restore of a draft while a large file is still built keeps the place", async () => {
  const text = doc(), place = lineOf("The word150x", text);
  await start(place, { ["draft:" + URI]: JSON.stringify({ name: "big.md", text: text + "more\n", t: Date.now() }) });
  const r = await page.run(async (uri, text) => {
    await T.open(uri, text); await frame(); await frame();
    const first = [T.building(), seen()];
    await T.press("Restore"); await T.wait(600);
    return [...first, seen(), JSON.parse(localStorage.getItem("mdview.positions"))[0].line];
  }, URI, text);
  assert.deepEqual(r, [true, "The word150", "The word150", place]);
});

ui("Save As while a large file is still built keeps the place", async () => {
  const text = doc(), place = lineOf("The word150x", text);
  await start(place);
  const r = await page.run(async (uri, text) => {
    T.MdFile.saveAs = async () => ({ uri: "content://a/copy.md", name: "copy.md", writable: true });
    await T.open(uri, text); await frame(); await frame();
    const first = [T.building(), seen()];
    T.$("#d-saveas").onclick(); await T.wait(600);
    return [...first, seen()];
  }, URI, text);
  assert.deepEqual(r, [true, "The word150", "The word150"]);
});

ui("the editor doesn't creep up a line each time a file is opened again where it was", async () => {
  await start();
  const lines = await page.run(async (uri, text) => {
    const out = [], e = T.$("#editor"), line = () => JSON.parse(localStorage.getItem("mdview.positions")).find((p) => p.uri === uri).line;
    const open = async () => { T.files[uri] = { text }; T.showDoc({ uri, name: "a.md", text, writable: true }, { mode: "edit" }); await T.wait(500); };
    await open();
    e.dispatchEvent(new Event("pointerdown")); e.scrollTop = e.scrollHeight / 2; await T.wait(400);
    out.push(line());
    for (let i = 0; i < 4; i++) { await open(); out.push(line()); }
    return out;
  }, URI, "a line\n\n".repeat(80));
  assert.ok(lines[0] - lines[4] <= 1, lines.join(" "));
});

ui("a piece that can't be built: the whole page at once, at the same place", async () => {
  const text = doc(), place = lineOf("The word150x", text);
  await start(place);
  const r = await page.run(async (uri, text) => {
    await T.open(uri, text); await frame();
    const broken = () => { throw new Error("no room"); };
    const article = document.querySelector("article"), first = [T.building(), seen()];
    article.append = article.prepend = broken;
    await T.until(() => !T.building(), 20000);
    delete article.append; delete article.prepend;
    await T.wait(400);
    return [...first, seen(), article.textContent.includes("The word1x")];
  }, URI, text);
  assert.deepEqual(r, [true, "The word150", "The word150", true]);
});

ui("full storage: the document that was open before doesn't come back instead of this one", async () => {
  await start();
  const uri = await page.run(async () => {
    await T.open("content://a/1.md", "one");
    localStorage.setItem("fill", "");
    for (let n = 1 << 22, all = ""; n; n >>= 1) { try { localStorage.setItem("fill", all + "x".repeat(n)); all += "x".repeat(n); } catch { /* less */ } }
    await T.open("content://a/" + "a long name ".repeat(9) + ".md", "two");
    localStorage.removeItem("fill");
    return JSON.parse(localStorage.getItem("mdview.session"))?.uri || "";
  });
  assert.ok(!uri.endsWith("/1.md"), uri);
});

ui("an old draft that was never answered for is offered again, not shown as if it was this text", async () => {
  await start(undefined, { "draft:content://a/1.md": JSON.stringify({ name: "1.md", text: "old draft", t: Date.now() }) });
  const r = await page.run(async () => {
    await T.open("content://a/1.md", "file");
    T.setMode("edit"); T.$("#editor").value = "file, typed"; T.$("#editor").dispatchEvent(new Event("input"));
    await T.wait(100);
    const session = localStorage.getItem("mdview.session");
    T.doc.open = false; localStorage.setItem("mdview.session", session);
    T.simulateCrashRestart();
    await T.wait(300);
    return [T.$("#editor").value, !T.$("#dialog").hidden, JSON.parse(localStorage.getItem("draft:content://a/1.md")).text];
  });
  assert.deepEqual(r, ["file", true, "old draft"]);
});
