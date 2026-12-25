// Searching a folder in the real page at phone width (see browser.js). Skipped when there is no Chromium.
import test, { after, before } from "node:test";
import assert from "node:assert/strict";
import { openPage } from "./browser.js";

let page;
before(async () => { page = await openPage(); });
after(() => page?.close());
// fn runs in the page. S: a folder kept in memory, answering one call at a time as the plugin does.
function ui(name, fn, check) {
  test(name, async (t) => {
    if (!page) return t.skip("no Chromium here");
    await page.load();
    await page.run(() => {
      const tree = "content://t", files = {}, calls = [];
      let line = Promise.resolve();
      const io = (work) => (line = line.catch(() => {}).then(async () => { if (S.slow) await T.wait(S.slow); return work(); }));
      const at = (path) => {
        const p = path.join("/");
        if (!(p in files)) throw new Error("Not found");
        return { uri: tree + "/" + p, name: path[path.length - 1], text: files[p], writable: true };
      };
      Object.assign(T.MdFile, {
        listFolder: ({ path, id }) => io(() => {
          calls.push("list " + path.join("/"));
          const prefix = (id ?? path.join("/")) && (id ?? path.join("/")) + "/", rows = new Map();
          for (const f of Object.keys(files)) if (f.startsWith(prefix)) {
            const [name, rest] = f.slice(prefix.length).split("/");
            rows.set(name, { name, dir: rest !== undefined, size: 1, id: prefix + name });
          }
          return { entries: [...rows.values()].sort((a, b) => b.dir - a.dir) };
        }),
        readPath: ({ path, id }) => io(() => { calls.push((id ? "read " : "open ") + path.join("/")); return at(path); }),
        read: async ({ uri }) => at(uri.slice(tree.length + 1).split("/")),
        write: async ({ uri, text }) => { files[uri.slice(tree.length + 1)] = text; },
        openFolder: async () => ({ tree, name: "Notes" }),
        folders: async () => ({ folders: [{ tree, name: "Notes" }] }),
        locate: async () => ({}),
      });
      const $ = T.$, input = $("#fs-q");
      window.filler = "x\n\n".repeat(80);
      window.S = { files, calls, tree, slow: 0, input,
        // ☰ → Open folder the first time, then ☰ → Folders
        browse: async () => { const known = $("#drawer .folders .recent-item"); (known || $("#d-folder")).click();
          await T.until(() => $("#drawer .folders .recent-item") && S.entries()?.length); },
        type: (q) => { input.focus(); input.value = q; input.dispatchEvent(new Event("input")); },
        enter: () => input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true })),
        status: () => $("#fs-status").textContent,
        done: () => T.until(() => $("#fs-status").getAttribute("aria-busy") === "false" && S.status()),
        search: async (q) => { S.type(q); S.enter(); await T.wait(30); return S.done(); },
        rows: () => [...document.querySelectorAll("#fs-found button, #fs-found p")].map((b) => b.className === "fs-file"
          ? [...b.children].map((x) => x.textContent).join("|") : b.textContent),
        all: async () => { const b = $("#browser"); for (let n = -1; n < S.rows().length;) { n = S.rows().length; b.scrollTop = b.scrollHeight; await T.wait(80); } },
        tap: (re) => { const b = [...document.querySelectorAll("#fs-found button")].find((x) => re.test(x.textContent)); b.click(); return b; },
        entries: () => $("#browser ul").hidden ? null : [...document.querySelectorAll("#browser ul .rname")].map((x) => x.textContent),
        open: (name) => T.until(() => T.doc.name === name && $("#browser").hidden),
        at: () => { const m = $("mark.cur"); if (!m) return null; const r = m.getBoundingClientRect(), v = $("#preview").getBoundingClientRect();
          return [m.textContent, r.top >= v.top && r.bottom <= v.bottom, m.closest("p, li, td, pre, h1, h2").textContent]; },
        back: async () => { await T.onBack(); await T.wait(30); } };
      S.shown = () => !$("#browser").hidden && !$("#fs-found").hidden;
    });
    const got = await page.run(fn);
    try { check(got); } catch (e) { e.message += "\n" + JSON.stringify(got); throw e; }
    assert.deepEqual(page.errors, []);
  });
}
ui("results by file, with their lines; clearing the box shows the files again", async () => {
  Object.assign(S.files, { "a.md": "One **needle**\n\nno\n\n<b>Needle</b> & needle\n", "sub/deep/b.md": "n\nneedle 0\n" + "needle\n".repeat(150), "c.md": "nothing" });
  await S.browse();
  const out = [S.entries()];
  S.type("n");
  await T.wait(30);
  out.push(S.status(), S.entries());
  out.push(await S.search("NEEDLE "), S.rows());   // phone keyboards add the space
  out.push([...T.$("#fs-found").querySelectorAll("mark")].slice(-2).map((m) => m.textContent), T.$("#fs-found b") === null);
  S.tap(/more lines/);
  out.push(S.rows().length, S.rows().slice(-1)[0]);
  S.type("");
  out.push(S.entries(), S.shown());
  return out;
}, ([entries, short, none, status, rows, marks, safe, opened, last, again, shown]) => {
  assert.deepEqual([entries, short, none], [["sub", "a.md", "c.md"], "Type at least 2 characters", null]);
  assert.equal(status, "154 matches in 2 of 3 files.");
  assert.deepEqual(rows, ["b.md|151|sub/deep", "2needle 0", "3needle", "4needle", "97+ more lines",
    "a.md|3", "1One **needle**", "5<b>Needle</b> & needle"]);
  assert.deepEqual([marks, safe], [["Needle", "needle"], true]);
  assert.deepEqual([opened, last], [1 + 100 + 1 + 3, "5<b>Needle</b> & needle"]);
  assert.deepEqual([again, shown], [["sub", "a.md", "c.md"], false]);
});

ui("a result opens at its match, marked; Back returns to the results at the same place", async () => {
  for (let i = 10; i < 60; i++) S.files[`n${i}.md`] = `needle ${i}\n\n${filler}first needle, [link](needle) and needle here ${i}\n\n${filler}`;
  localStorage.setItem("mdview.positions", JSON.stringify([{ uri: S.tree + "/n40.md", line: 300, offset: 0 }]));   // the match wins
  await S.browse();
  const out = [await S.search("needle")];
  await S.all();
  const row = [...document.querySelectorAll(".fs-line")].find((b) => /here 40/.test(b.textContent));
  row.scrollIntoView({ block: "center" });
  await T.wait(100);
  const top = Math.round(row.getBoundingClientRect().top);
  row.click();
  await S.open("n40.md");
  await T.until(S.at);
  await T.wait(150);
  out.push(S.at(), T.$("#f-count").textContent, document.activeElement.id === "f-q");
  await S.back();
  out.push(S.shown(), S.input.value, S.status(), Math.abs(row.getBoundingClientRect().top - top) < 3, row.classList.contains("fs-last"));
  const calls = S.calls.length;
  S.tap(/needle 12/);
  await S.open("n12.md"); await T.until(S.at);
  out.push(S.at()[2], S.calls.slice(calls));
  await S.back();
  out.push(S.shown());
  await S.back();   // from the results to the files, then out of the browser: the document is still there
  out.push(S.shown(), S.entries().length);
  await S.back();
  out.push(T.$("#browser").hidden, T.doc.name);
  await S.back();
  return [...out, T.doc.open];
}, (r) => assert.deepEqual(r, ["200 matches in 50 of 50 files.", ["needle", true, "first needle, link and needle here 40"], "2 of 3", false,
  true, "needle", "200 matches in 50 of 50 files.", true, true, "needle 12", ["open n12.md"], true, false, 50, true, "n12.md", false]));

ui("many results: rows are made as the user scrolls, none is lost, and Back still finds the place", async () => {
  for (let i = 0; i < 400; i++) S.files[`n${i}.md`] = "needle " + i;
  await S.browse();
  const out = [await S.search("needle")], b = T.$("#browser"), files = () => document.querySelectorAll(".fs-file").length;
  await T.wait(100);
  out.push(files() < 80);
  while (files() < 200) { b.scrollTop = b.scrollHeight; await T.wait(20); }
  const row = [...document.querySelectorAll(".fs-line")][150];
  row.scrollIntoView({ block: "center" });
  const top = row.getBoundingClientRect().top;
  row.click(); await S.open("n150.md"); await S.back();
  out.push(Math.abs(row.getBoundingClientRect().top - top) < 3);
  await S.all();
  return [...out, new Set([...document.querySelectorAll(".fs-line")].map((x) => x.textContent)).size];
}, (r) => assert.deepEqual(r, ["400 matches in 400 of 400 files.", true, true, 400]));

ui("links from a result go back through it to the results", async () => {
  Object.assign(S.files, { "a.md": "needle [b](b.md)", "b.md": "other" });
  await S.browse(); await S.search("needle");
  S.tap(/needle/); await S.open("a.md");
  document.querySelector("article a").click(); await S.open("b.md");
  const out = [];
  await S.back(); out.push(await S.open("a.md"), S.shown());
  await S.back(); out.push(S.shown());
  return out;
}, (r) => assert.deepEqual(r, [true, false, true]));

ui("the right match in lists, tables, code and closed details; one the preview can't show", async () => {
  S.files["a.md"] = ["- needle one", "  - needle two", "- needle three", "", "| needle | b |", "|---|---|", "| c | the needle |", "",
    "```", "needle", "code needle", "```", "", "<details><summary>s</summary>", "", "in needle", "", "</details>", "", "[x](needle.md)"].join("\n") + "\n\n" + filler;
  await S.browse(); await S.search("needle");
  document.querySelector(".fs-more").click();
  const out = [], n = document.querySelectorAll(".fs-line").length;
  for (let i = 0; i < n; i++) {
    document.querySelectorAll(".fs-line")[i].click();
    await S.open("a.md"); await T.wait(120);
    const cur = T.$("mark.cur"), all = [...document.querySelectorAll("mark.mdfind")];
    out.push(cur ? all.indexOf(cur) : -1);
    if (i === n - 2) out.push(cur.getClientRects().length > 0);
    if (i === n - 1) out.push(cur?.closest("p").textContent);
    await S.back();
  }
  S.files["u.md"] = filler + "[x](onlyhere)\n\n" + filler;
  await S.search("onlyhere");
  S.tap(/onlyhere/); await S.open("u.md"); await T.wait(100);
  out.push(T.$("#findbar").hidden, T.$("#toast").textContent, T.$("#preview").scrollTop > 500);
  await S.back();
  return [...out, S.shown()];
}, (r) => {
  assert.deepEqual(r.slice(0, 7), [0, 1, 2, 3, 4, 5, 6]);
  assert.deepEqual(r.slice(-4), [true, "This match can't be shown in the preview, only in the editor.", true, true]);
  assert.equal(r[7], 7);
  assert.equal(r[8], true);
});

ui("a file that changed or went away meanwhile", async () => {
  Object.assign(S.files, { "a.md": `${filler}the needle\n`, "b.md": "needle\n", "c.md": `${filler}Straße\n` });
  await S.browse(); await S.search("needle");
  S.files["a.md"] = `needle\n\n${filler}${filler}the needle\n\n${filler}`;
  S.tap(/the needle/); await S.open("a.md"); await T.until(S.at);
  const out = [S.at()];
  await S.back();
  S.files["a.md"] = "nothing";
  S.tap(/the needle/); await S.open("a.md"); await T.wait(80);
  out.push(T.$("#toast").textContent, T.$("#findbar").hidden);
  await S.back();
  delete S.files["b.md"];
  const b = [...document.querySelectorAll(".fs-file")].find((x) => /b\.md/.test(x.textContent));
  b.click();
  await T.until(() => /b\.md/.test(T.$("#toast").textContent));
  out.push(T.$("#toast").textContent, S.shown());
  await S.search("STRASSE");
  S.tap(/Straße/); await S.open("c.md"); await T.until(S.at);
  return [...out, S.at(), T.$("#f-q").value];
}, (r) => assert.deepEqual(r, [["needle", true, "the needle"], "“needle” is no longer in a.md.", true, "Can't open b.md: Not found", true,
  ["Straße", true, "Straße"], "Straße"]));

ui("unsaved edits are searched as they are, kept by a result in the same file, and asked about by another", async () => {
  Object.assign(S.files, { "a.md": "old", "b.md": "needle b" });
  await S.browse();
  document.querySelectorAll("#browser ul .recent-item")[0].click(); await S.open("a.md");
  T.setMode("edit"); T.type(filler + "my needle\n"); T.setMode("view");
  await S.browse();
  const out = [await S.search("needle"), S.rows()];
  S.tap(/my needle/); await S.open("a.md"); await T.until(S.at);
  out.push(S.at(), T.dialog(), T.$("#dirty").hidden);
  await S.back();
  out.push(S.shown());
  S.tap(/needle b/);
  await T.press("Cancel");
  out.push(T.doc.name, S.shown());
  S.tap(/needle b/);
  await T.press("Save"); await S.open("b.md");
  return [...out, S.files["a.md"].endsWith("my needle\n")];
}, (r) => assert.deepEqual(r, ["2 matches in 2 of 2 files.", ["a.md|1", "161my needle", "b.md|1", "1needle b"], ["needle", true, "my needle"], null, false,
  true, "a.md", true, true]));

ui("a new query, closing and another folder stop a slow search; an open result makes it wait", async () => {
  for (let i = 10; i < 60; i++) S.files[`d/n${i}.md`] = "needle";
  S.slow = 10;
  await S.browse(); await T.wait(80);
  const out = [], quiet = async () => { await T.wait(80); const n = S.calls.length; await T.wait(150); return S.calls.length === n; };
  S.type("needle"); S.enter();
  await T.until(() => S.rows().length > 6);
  out.push(/^Searching… \d+ match(es)? in \d+ of \d+ files$/.test(S.status()) || S.status(), await quiet());
  S.type("other");
  await T.wait(600);
  out.push(S.rows().length, await S.done());
  S.type("needle"); S.enter(); await T.until(() => S.rows().length > 6);
  S.tap(/needle/); await S.open("n10.md");
  out.push(await quiet());
  await S.back();
  out.push(await S.done());
  await S.all(); out.push(S.rows().length);
  S.type("needles"); S.enter(); await T.wait(60);
  S.type(""); out.push(await quiet(), S.shown());
  S.type("needle"); S.enter(); await T.wait(60);
  T.$("#browser header button").click(); out.push(await quiet(), S.calls.length);
  return out;
}, (r) => { assert.deepEqual(r.slice(0, -1), [true, false, 0, "Nothing found in 50 files.", true, "50 matches in 50 of 50 files.", 100, true, false, true]); });

ui("typing waits for a pause; Enter does not, and searches nothing twice", async () => {
  S.files["a.md"] = "needle";
  await S.browse();
  S.calls.length = 0;
  for (const q of ["ne", "nee", "need"]) { S.type(q); await T.wait(60); }
  const out = [S.calls.length];
  await T.until(() => S.rows().length);
  out.push(S.calls.splice(0), S.rows());
  S.enter(); await T.wait(100);
  out.push(S.calls.length, document.activeElement === S.input);
  T.escape(); await T.wait(30);
  out.push(S.entries(), S.input.value, T.$("#browser").hidden);
  return out;
}, (r) => assert.deepEqual(r, [0, ["list ", "read a.md"], ["a.md|1", "1needle"], 0, false, ["a.md"], "", false]));

ui("results open in the preview, also with files set to open in the editor; a find bar the user typed in closes first", async () => {
  S.files["a.md"] = filler + "a needle\n\n" + filler;
  T.$("#s-openedit").click();
  await S.browse(); await S.search("needle");
  S.tap(/needle/); await S.open("a.md"); await T.until(S.at);
  const out = [T.doc.mode, S.at()];
  T.setMode("edit"); T.type(filler + filler + "a needle, edited\n");
  await S.back(); await S.back(); out.push(S.shown());   // the find bar with the editor, then the document
  S.tap(/needle/); await S.open("a.md"); await T.wait(150);   // the same file: the edits stay
  out.push(T.doc.mode, S.at(), T.dialog(), T.$("#editor").value.endsWith("edited\n"), T.$("#f-count").textContent);
  T.$("#f-q").dispatchEvent(new Event("input"));
  await S.back(); out.push(T.$("#findbar").hidden, S.shown());
  await S.back(); out.push(S.shown());
  return out;
}, (r) => assert.deepEqual(r, ["view", ["needle", true, "a needle"], true, "view", ["needle", true, "a needle, edited"], null, true, "1 of 1",
  true, false, true]));

ui("a touch while images still load keeps the page where the user put it", async () => {
  let give;
  T.MdFile.readImage = () => new Promise((ok) => { give = ok; });
  S.files["a.md"] = "![x](x.png)\n\n" + filler + "a needle\n\n" + filler;
  await S.browse(); await S.search("needle");
  S.tap(/needle/); await S.open("a.md"); await T.until(S.at);
  const p = T.$("#preview"), out = [S.at()[1]];
  p.dispatchEvent(new Event("pointerdown")); p.scrollTop = 100;
  await T.wait(50); give({ mime: "image/png", data: "" }); await T.wait(300);
  return [...out, Math.abs(p.scrollTop - 100) < 60];   // the browser follows the image's height
}, (r) => assert.deepEqual(r, [true, true]));

ui("a GitHub repository has no search", async () => {
  window.fetch = async () => new Response(JSON.stringify({ tree: [{ path: "a.md", type: "blob" }] }));
  T.showDoc({ uri: "https://github.com/demo/book/tree/main/a.md", name: "a.md", text: "x",
    folder: { tree: "https://github.com/demo/book/tree/main", name: "demo/book", github: true, path: ["a.md"] } });
  T.$("#d-repo").click();
  await T.until(() => S.entries()?.length);
  const out = [T.$("#fs-box").hidden, S.entries()];
  S.files["b.md"] = "needle";
  await S.browse();
  return [...out, T.$("#fs-box").hidden, await S.search("needle")];
}, (r) => assert.deepEqual(r, [true, ["a.md"], false, "1 match in 1 of 1 file."]));
