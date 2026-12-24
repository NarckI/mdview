// [[Note]] links: what counts as one (the desktop's cases, tests/test_mdview.py WikiLinks) and how the note is found.
import test from "node:test";
import assert from "node:assert/strict";
import { renderBody, plainHref } from "../src/render.js";
import { noteLink, findNote, findRepoNote, noteAt } from "../src/notes.js";

const links = (text) => [...renderBody(text).matchAll(/<a href="([^"]*)">(.*?)<\/a>/g)].map((m) => [m[1], m[2]]);

test("[[Note]] links to other files, like the desktop", () => {
  assert.deepEqual(links("[[Note]], [[a/My Note#Some Heading|see it]]: [[b.md#x]] [[pic.png]]"), [
    ["Note.md?wiki", "Note"], ["a/My%20Note.md?wiki#some-heading", "see it"], ["b.md?wiki#x", "b.md &gt; x"], ["pic.png", "pic.png"]]);
  assert.deepEqual(links("| a |\n|---|\n| [[N\\|label]] |"), [["N.md?wiki", "label"]]);
  assert.deepEqual(links("[[#Here|x]]"), [["#here", "x"]]);
  assert.deepEqual(links("[[/top/N]] [[javascript:alert(1)]]"),
    [["top/N.md?wiki", "/top/N"], ["javascript%3Aalert%281%29.md?wiki", "javascript:alert(1)"]]);
  assert.deepEqual(links("(see [[Note]]) ".repeat(3)).length, 3);
  assert.deepEqual(links("[a] [[Note]] [b](u)"), [["Note.md?wiki", "Note"], ["u", "b"]]);
  assert.deepEqual(links("[[2026-12-24]] [[x.MD]]"), [["2026-12-24.md?wiki", "2026-12-24"], ["x.MD?wiki", "x.MD"]]);
  assert.deepEqual(links("[[a]][[b]] **[[my_note_a]]**"), [["a.md?wiki", "a"], ["b.md?wiki", "b"], ["my_note_a.md?wiki", "my_note_a"]]);
  assert.deepEqual(links("[[Note#`run()` now|`run`]] [[Note#A#The $x$ case|y]]"),
    [["Note.md?wiki#run-now", "<code>run</code>"], ["Note.md?wiki#the-x-case", "y"]]);
  assert.match(renderBody("## See [[Note|the x]]"), /id="see-the-x"/);
  assert.deepEqual(links("[[<b>x]]"), [["%3Cb%3Ex.md?wiki", "&lt;b&gt;x"]]);
});

test("things that are not [[Note]] links", () => {
  for (const text of ["`[[Note]]`", "```\n[[bin]]\n```", "    [[code]]", "if [[ -f x ]]; then", "[[1]]", "x[[i]]", "![[pic.png]]",
    "\\[[Note]]", "[[]]", "[[a\nb]]", "[[1, 2]]", "[[1-3]]", "[[:space:]]", 'x <img alt="[[x]]" src="a.png"> y', "[[a `b]] c` d",
    "$x [[b]]$", "| a | b |\n|---|---|\n| [[N|label]] |", "[[\ud800]]"]) assert.deepEqual(links(text), [], text);
  assert.deepEqual(links("[[1]](https://x.y)"), [["https://x.y", "[1]"]]);
  assert.deepEqual(links("[see [[Note]] now](https://x.y)"), [["https://x.y", "see [[Note]] now"]]);
  assert.deepEqual(links("see [[ref]]\n\n[ref]: https://x.y"), [["https://x.y", "ref"]]);   // GitHub's reading of it
  assert.match(renderBody("a [[^1]]\n\n[^1]: note"), /class="footnote-ref"/);
});

test("shared files get plain links", () => {
  assert.deepEqual(["N.md?wiki#part", "a/N.md?wiki", "https://x.y/p?wiki#a", "//x.y/p?wiki", "N.md?wikis", "#a?wiki"].map(plainHref),
    ["N.md#part", "a/N.md", "https://x.y/p?wiki#a", "//x.y/p?wiki", "N.md?wikis", "#a?wiki"]);
});

test("the name and heading in a link", () => {
  assert.deepEqual(noteLink("a/My%20Note.md?wiki#some-part"), { name: ["a", "My Note.md"], fragment: "some-part" });
  assert.deepEqual(noteLink("../a/../b//N.md?wiki"), { name: ["b", "N.md"], fragment: "" });
  for (const href of ["N.md", "N.md#x?wiki", "%zz.md?wiki", "..?wiki", "#a"]) assert.equal(noteLink(href), null, href);
});

// A fake folder: lists what listFolder would, and counts.
function folder(...files) {
  const list = async ({ path, id }) => {
    list.calls.push(path.join("/"));
    assert.equal(id, path.length ? "id:" + path.join("/") : undefined);
    const prefix = path.map((p) => p + "/").join(""), rows = new Map();
    if (list.broken === path.join("/")) throw new Error("Cannot list folder");
    for (const f of files) if (f.startsWith(prefix)) {
      const [name, rest] = f.slice(prefix.length).split("/");
      rows.set(name, { name, dir: rest !== undefined, id: "id:" + prefix + name });
    }
    return [...rows.values()];
  };
  list.calls = [];
  return list;
}

test("a note is found by name: the nearest one, ignoring case (the desktop's test_find_note)", async () => {
  const list = folder("a/Plan.md", "a/b/plan.md", "a/b/Other.md", "x/b/Other.md", ".git/hidden.md", "node_modules/pkg.md", "z/straße.md");
  const find = async (name, more) => (await findNote(noteLink(encodeURI(name) + "?wiki").name, list, more)).path?.join("/");
  assert.equal(await find("PLAN.md"), "a/Plan.md");
  assert.equal(await find("../x/b/other.md"), "x/b/Other.md");
  assert.equal(await find("b/Other.md"), "a/b/Other.md");
  assert.equal(await find("STRASSE.md"), "z/straße.md");
  for (const missing of ["hidden.md", "pkg.md", "nope.md", "lan.md", "q/Plan.md"]) assert.equal(await find(missing), undefined, missing);
  list.broken = "a/b";
  assert.equal(await find("other.md"), "x/b/Other.md");
  list.broken = "";
  await assert.rejects(find("Plan.md"), /Cannot list/);
});

test("the search is bounded and can be ended", async () => {
  const list = folder(...Array.from({ length: 50 }, (_, i) => `d${i}/n${i}.md`));
  assert.deepEqual(await findNote(["n49.md"], list, { folders: 10 }), { more: true });
  assert.equal(list.calls.length, 10);
  assert.deepEqual(await findNote(["n49.md"], list, { files: 2 }), { more: true });
  list.calls.length = 0;
  assert.deepEqual(await findNote(["n49.md"], list, { stop: () => list.calls.length === 5 }), {});
  assert.equal(list.calls.length, 5);
  assert.deepEqual((await findNote(["n49.md"], list)).path, ["d49", "n49.md"]);
});

test("a note next to the file, and in a repository", async () => {
  const list = async ({ path }) => { if (path[0] !== "a") throw new Error("Not found"); return [{ name: "N.md", dir: false }, { name: "D.md", dir: true }]; };
  assert.deepEqual([await noteAt(["a", "N.md"], list), await noteAt(["a", "n.md"], list), await noteAt(["a", "D.md"], list), await noteAt(["b", "N.md"], list)],
    [true, false, false, false]);
  const paths = ["z/y/Note.md", "b/note.md", "a/Note.md", "a/MyNote.md"];
  assert.deepEqual(findRepoNote(["NOTE.md"], paths), ["a", "Note.md"]);
  assert.deepEqual(findRepoNote(["y", "note.md"], paths), ["z", "y", "Note.md"]);
  assert.equal(findRepoNote(["ote.md"], paths), null);
});
