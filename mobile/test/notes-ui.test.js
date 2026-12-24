// Tapping [[Note]] links in the real page at phone width (see browser.js). Skipped when there is no Chromium.
import test, { after, before } from "node:test";
import assert from "node:assert/strict";
import { openPage } from "./browser.js";

let page;
before(async () => { page = await openPage(); });
after(() => page?.close());
// fn runs in the page. N: a folder kept in memory, as the native plugin gives it; N.tap(label) taps a link.
function ui(name, fn, check) {
  test(name, async (t) => {
    if (!page) return t.skip("no Chromium here");
    await page.load();
    await page.run(() => {
      const tree = "content://t", files = {}, listed = [];
      const at = (path) => {
        const p = path.join("/");
        if (!(p in files)) throw new Error("Not found");
        return { uri: tree + "/" + p, name: path[path.length - 1], text: files[p], writable: true };
      };
      Object.assign(T.MdFile, {
        listFolder: async ({ path, id }) => {
          listed.push(path.join("/"));
          await T.wait(N.slow);
          const prefix = (id ?? path.join("/")) && (id ?? path.join("/")) + "/", rows = new Map();
          for (const f of Object.keys(files)) if (f.startsWith(prefix)) {
            const [name, rest] = f.slice(prefix.length).split("/");
            rows.set(name, { name, dir: rest !== undefined, size: 1, id: prefix + name });
          }
          if (prefix && !rows.size) throw new Error("Not found");
          return { entries: [...rows.values()] };
        },
        readPath: async ({ path }) => at(path),
        read: async ({ uri }) => at(uri.slice(tree.length + 1).split("/")),
        folders: async () => ({ folders: [{ tree, name: "Notes" }] }),
      });
      window.N = { files, listed, slow: 0, tree,
        link: (label) => [...document.querySelectorAll("article a")].find((a) => a.textContent === label),
        tap: (label) => N.link(label).click(),
        open: (p) => T.showDoc({ ...at(p.split("/")), folder: { tree, name: "Notes", path: p.split("/") } }),
        at: (name) => T.until(() => T.doc.name === name && T.doc.name),
        toast: (re) => T.until(() => T.$("#toast").classList.contains("show") && re.test(T.$("#toast").textContent) && T.$("#toast").textContent) };
    });
    check(await page.run(fn));
    assert.deepEqual(page.errors, []);
  });
}

ui("[[Note]] opens the note, here or in another folder, at its heading, and Back returns", async () => {
  Object.assign(N.files, { "sub/Start.md": "[[Next note]] [[far away#Some Part|there]] [[missing]] `[[code]]`\n",
    "sub/Next note.md": "[[start]]", "Next note.md": "not this one", "deep/er/Far Away.md": "x\n\n".repeat(80) + "## Some Part\n\n[[Start]]\n" + "x\n\n".repeat(80) });
  N.open("sub/Start.md");
  const count = document.querySelectorAll("article a").length;
  N.tap("Next note");
  await N.at("Next note.md");
  const next = T.$("article").textContent.trim(), listed = N.listed.splice(0);
  N.tap("start");   // another case than the file's name
  await N.at("Start.md");
  N.tap("there");
  await N.at("Far Away.md");
  const place = () => Math.round(document.getElementById("some-part").getBoundingClientRect().top - T.$("#preview").getBoundingClientRect().top);
  await T.until(() => place() < 100);
  const top = place(), folder = T.doc.folder.path.join("/"), back = [];
  for (let i = 0; i < 4; i++) { T.onBack(); await T.wait(80); back.push(T.doc.open && T.doc.name); }
  N.open("sub/Start.md");
  N.tap("missing");
  return [count, next, listed, top, folder, back, await N.toast(/missing/), T.doc.name];
}, (r) => assert.deepEqual(r, [3, "start", ["sub"], 8, "deep/er/Far Away.md", ["Start.md", "Next note.md", "Start.md", false],
  "No note called missing.md was found.", "Start.md"]));

ui("a slow search says so, and another tap, Back or the editor ends it", async () => {
  Object.assign(N.files, { "a.md": "[[deep]] [[other]] [b](b.md) [[a#End]]\n\n" + "x\n\n".repeat(80) + "# End\n", "b.md": "b", "x/y/z/deep.md": "deep", "x/other.md": "other" });
  const out = [];
  N.slow = 300; N.open("a.md");
  N.tap("deep");
  out.push(await N.toast(/Looking for deep\.md/));
  N.tap("deep");   // impatient: it goes on
  await N.at("deep.md");
  out.push(N.listed.splice(0), T.$("#toast").classList.contains("show"));
  N.open("a.md"); N.tap("deep"); await T.wait(50); N.tap("other");
  out.push(await N.at("other.md")); await T.wait(1000); out.push(T.doc.name);
  N.open("a.md"); N.tap("deep"); await T.wait(50); N.tap("b");
  await N.at("b.md"); await T.wait(1000); out.push(T.doc.name);
  N.open("a.md"); N.tap("deep"); await T.wait(50); T.setMode("edit"); T.type("typed");
  await T.wait(1500); out.push(T.doc.name, T.$("#editor").value, T.dialog());
  T.type(T.doc.saved); await T.wait(1000);   // no edits, no draft
  N.open("a.md"); N.tap("deep"); await T.wait(50); T.onBack(); await T.wait(1500);
  out.push(T.doc.open);
  return out;
}, (r) => assert.deepEqual(r, ["Looking for deep.md…", ["", "", "x", "x/y", "x/y/z"], false, "other.md", "other.md", "b.md",
  "a.md", "typed", null, false]));

ui("unsaved edits: asked before leaving, kept by a link to the same file or to a missing note", async () => {
  Object.assign(N.files, { "a.md": "a", "b.md": "b" });
  N.open("a.md");
  T.setMode("edit"); T.type("[[b]] [[A#End|end]] [[none]]\n\n" + "x\n\n".repeat(80) + "# End\n"); T.setMode("view");
  T.$("#preview").scrollTop = 0;
  N.tap("end");
  await T.until(() => T.$("#preview").scrollTop > 0);
  const out = [T.$("#preview").scrollTop > 0, T.dialog(), T.$("#dirty").hidden];
  N.tap("none");
  out.push(await N.toast(/none/), T.dialog());
  N.tap("b");
  await T.press("Cancel");
  out.push(T.doc.name);
  N.tap("b");
  await T.press("Save");
  out.push(await N.at("b.md"), window.writes.length);
  return out;
}, (r) => assert.deepEqual(r, [true, null, false, "No note called none.md was found.", null, "a.md", "b.md", 1]));

ui("a file opened alone asks for its folder first", async () => {
  Object.assign(N.files, { "s/a.md": "[[b]]", "t/b.md": "b" });
  T.MdFile.openFolder = async () => ({ tree: N.tree, name: "Notes" });
  T.MdFile.locate = async ({ tree }) => tree ? { tree, path: ["s", "a.md"] } : {};
  T.showDoc({ uri: "content://t/s/a.md", name: "a.md", text: "[[b]]" });
  N.tap("b");
  await T.press("Open folder");
  return [await N.at("b.md"), T.doc.folder.path.join("/")];
}, (r) => assert.deepEqual(r, ["b.md", "t/b.md"]));

ui("a repository's notes are found in its file list", async () => {
  const paths = ["docs/README.md", "docs/guide/Set Up.md", "old/x/y/set up.md", "setup.png"], asked = [];
  window.fetch = async (url) => {
    asked.push(url.split("/book")[1]);
    if (url.includes("/git/trees/")) return new Response(JSON.stringify({ tree: paths.map((path) => ({ path, type: "blob" })) }));
    return new Response(url.includes("README") ? "[[set up#two|go]] [[nope]]" : "x\n\n".repeat(80) + "# Two\n" + "x\n\n".repeat(80));
  };
  const folder = { tree: "https://github.com/demo/book/tree/main", name: "demo/book", github: true, path: ["docs", "README.md"] };
  T.showDoc({ uri: folder.tree + "/docs/README.md", name: "README.md", text: "[[set up#two|go]] [[nope]]", folder });
  N.tap("nope");
  const none = await N.toast(/nope/);
  N.tap("go");
  await N.at("Set Up.md");
  await T.until(() => T.$("#preview").scrollTop > 0);
  const out = [none, T.doc.folder.path.join("/"), T.$("#preview").scrollTop > 0, [...asked], N.listed.length];
  T.onBack();
  return [...out, await N.at("README.md")];
}, (r) => assert.deepEqual(r, ["No note called nope.md in this repository.", "docs/guide/Set Up.md", true,
  ["/git/trees/main?recursive=1", "/contents/docs/guide/Set%20Up.md?ref=main"], 0, "README.md"]));

ui("shared HTML has plain links, shared text the source", async () => {
  const got = [];
  T.MdFile.share = async (o) => { got.push(o.text); };
  N.files["a.md"] = "[[N#Part|x]] `?wiki` [w](https://x.y/?wiki)";
  N.open("a.md");
  for (const kind of ["HTML (.html)", "Plain text"]) { T.shareDoc(); await T.press(kind); await T.wait(300); }
  return [got[0].match(/<article.*<\/article>/s)[0], got[1], N.link("x").getAttribute("href")];
}, ([html, text, here]) => {
  assert.match(html, /<a href="N\.md#part">x<\/a> <code>\?wiki<\/code> <a href="https:\/\/x\.y\/\?wiki">/);
  assert.equal(text, "[[N#Part|x]] `?wiki` [w](https://x.y/?wiki)");
  assert.equal(here, "N.md?wiki#part");
});
