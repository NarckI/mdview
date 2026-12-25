// Searching the text of a folder without a page: what is found (the desktop's cases, tests/test_search.py) and how the
// search goes through a folder.
import test from "node:test";
import assert from "node:assert/strict";
import { FolderSearch, locateLine, searchText, shortLine } from "../src/foldersearch.js";

const lines = (text, query, limit) => searchText(text, query, limit).lines.map((r) => [r.line, r.parts.join(""), r.match]);

test("lines and counts, like the desktop", () => {
  const text = "One fish\ntwo\n\n  red FISH, blue fish\nend fish";
  assert.equal(searchText(text, "fish").count, 4);
  assert.deepEqual(lines(text, "fish"), [[0, "One fish", "fish"], [3, "red FISH, blue fish", "FISH"], [4, "end fish", "fish"]]);
  assert.deepEqual(searchText(text, "fish").lines[1].parts, ["red ", "FISH", ", blue ", "fish", ""]);
  for (const [t, q] of [[text, "cat"], ["", "cat"], [text, ""]]) assert.deepEqual(searchText(t, q), { count: 0, lines: [], more: false });
  assert.deepEqual(lines("a.b\naxb (", "."), [[0, "a.b", "."]]);   // plain text, no expression
});

test("a limit says if there is more", () => {
  const { count, lines, more } = searchText("a x\nb x\nc x x\n", "x", 2);
  assert.deepEqual([count, lines.map((r) => r.line), more], [4, [0, 1], true]);
  assert.equal(searchText("a x\nb x\n", "x", 2).more, false);
});

test("letters that grow, like the desktop's casefold", () => {
  assert.deepEqual(lines("ß İ first\nDie Straße hier\nßß", "STRASSE"), [[1, "Die Straße hier", "Straße"]]);
  assert.deepEqual(lines("İİ ok Word", "word"), [[0, "İİ ok Word", "Word"]]);
  assert.deepEqual(lines("ab ß", "s"), [[0, "ab ß", "ß"]]);
  assert.deepEqual(lines("ﬃ x", "fi"), [[0, "ﬃ x", "ﬃ"]]);
  assert.deepEqual(lines("😀😀 Fuß 😀 end", "END"), [[0, "😀😀 Fuß 😀 end", "end"]]);
  assert.deepEqual(lines("ẞ", "ss"), [[0, "ẞ", "ẞ"]]);
  assert.deepEqual(lines("ΟΔΟΣ οδοσα", "οδος")[0][2], "ΟΔΟΣ");
  assert.equal(searchText("ΟΔΟΣ οδοσα", "οδος").count, 2);
});

test("every place agrees with a slow search, also over the edges of the pieces", () => {
  const some = ["aSs ßs", "ss", "", "İi i̇", "Maß\tund MASSE", "x"].join("\n") + "\n";
  for (const text of [some.repeat(3), ("plain words here\n".repeat(700) + some).repeat(40)]) {
    const all = text.split("\n");
    for (const query of ["ss", "s", "İ", "masse", "ß", "plain"]) {
      const f = (s) => s.toLowerCase().toUpperCase().toLowerCase();
      const want = all.flatMap((line, i) => (f(line).includes(f(query)) ? [i] : []));
      const { lines, count } = searchText(text, query);
      assert.deepEqual(lines.map((r) => r.line), want, query);
      assert.ok(count >= want.length);
      for (const r of lines) assert.ok(f(r.match).includes(f(query)) && all[r.line].includes(r.match), query);
    }
  }
});

test("long lines are cut around the match, never inside an emoji", () => {
  const [row] = lines("word ".repeat(100) + "needle " + "tail ".repeat(100), "needle");
  assert.ok(row[1].startsWith("…word word word needle tail") && row[1].endsWith("…") && row[1].length < 210, row[1]);
  assert.equal(lines("\t\ta\t b\u2028\u202ec\x01 needle\n", "needle")[0][1], "a b c needle");
  assert.ok(lines("n".repeat(300), "n".repeat(300))[0][1].includes("n".repeat(300)));
  for (let i = 0; i < 4; i++) {
    const text = "x".repeat(i) + "😀".repeat(30) + "needle" + "😀".repeat(200);
    assert.ok(shortLine(text, [[60 + i, 66 + i]]).every((s) => s.isWellFormed()), "from " + i);
  }
});

test("a huge line and a huge file are quick", () => {
  const began = performance.now();
  assert.equal(searchText("ß" + "word ".repeat(400000), "word").lines.length, 1);
  assert.equal(searchText("some words in a line\n".repeat(450000), "words", 100).count, 450000);
  assert.ok(performance.now() - began < 5000);
});

test("a line is found again: the same, moved, changed or gone", () => {
  const again = (before, after, n = 0) => locateLine(after, "fish", searchText(before, "fish").lines[n])?.line ?? null;
  const before = "a\none fish\nb\ntwo fish";
  assert.equal(again(before, before, 1), 3);
  assert.equal(again(before, "new\n" + before), 2);
  assert.equal(again(before, "x fish\ny fish\n" + before), 3);   // not a neighbour that also has it
  assert.equal(again(before, "a\none big fish\nb\ntwo fish"), 1);
  assert.equal(again(before, "a\nb\ntwo fish"), 2);
  assert.equal(again(before, "fish", 1), 0);
  assert.equal(again(before, "a\nb"), null);
  assert.equal(again(before, "", 1), null);
});

// A folder in memory, as the plugin gives it: ids, folders first. files: { path: text, or an Error }.
function folder(files, more = {}) {
  const calls = [], at = { now: 0, most: 0 };
  const list = async ({ path, id }) => {
    calls.push("list " + path.join("/"));
    assert.equal(id, path.length === (more.path || []).length ? undefined : "id:" + path.join("/"));
    await more.wait?.();
    const prefix = path.map((p) => p + "/").join(""), rows = new Map();
    if (files[prefix] instanceof Error) throw files[prefix];
    for (const f of Object.keys(files)) if (f.startsWith(prefix) && f !== prefix) {
      const [name, rest] = f.slice(prefix.length).split("/");
      rows.set(name, { name, dir: rest !== undefined, size: String(files[f]).length, id: "id:" + prefix + name });
    }
    return [...rows.values()].sort((a, b) => b.dir - a.dir || (a.name.toLowerCase() < b.name.toLowerCase() ? -1 : 1));
  };
  const read = async ({ path, id }) => {
    const p = path.join("/");
    calls.push("read " + p);
    assert.equal(id, "id:" + p);
    at.most = Math.max(at.most, ++at.now);
    try { await more.wait?.(); } finally { at.now--; }
    if (files[p] instanceof Error) throw files[p];
    return files[p];
  };
  return { calls, at, job: (query = "needle", o = {}) => new FolderSearch(query, { list, read, ...more, ...o }) };
}
const paths = (job) => job.found.map((f) => f.path.join("/"));

test("files in the order of the browser, without hidden ones and node_modules", async () => {
  const f = folder(Object.fromEntries(["b.md", "A.TXT", "z/deep/one.markdown", "z/a.md", "Y/b.txt", ".x.md", ".git/c.md",
    "node_modules/d.md", "code.py", "z/.hidden/e.md"].map((name) => [name, "a needle\r\n\rneedle"])));
  const job = f.job();
  await job.run();
  assert.deepEqual(paths(job), ["Y/b.txt", "z/deep/one.markdown", "z/a.md", "A.TXT", "b.md"]);
  assert.deepEqual(job.found[0].lines.map((r) => r.line), [0, 2]);   // as the editor counts lines
  assert.deepEqual([job.files, job.matched, job.matches, job.stopped], [5, 5, 10, ""]);
  assert.equal(job.status(), "10 matches in 5 of 5 files.");
  assert.ok(!f.calls.some((c) => /git|node_modules|hidden|code/.test(c)));
});

test("a subfolder is searched from there on", async () => {
  const job = folder({ "a.md": "needle", "s/b.md": "needle", "s/t/c.md": "needle" }, { path: ["s"] }).job();
  await job.run();
  assert.deepEqual(paths(job), ["s/t/c.md", "s/b.md"]);
});

test("what can't be read is skipped and counted", async () => {
  const f = folder({ "binary.md": "needle\0", "gone.md": new Error("Not found"), "large.md": "needle ".repeat(30), "shut/": new Error("no"),
    "shut/a.md": "needle", "sub/a.md": "needle" });
  const job = f.job("needle", { limits: { bytes: 100 } });
  await job.run();
  assert.deepEqual([paths(job), job.skipped, job.closed], [["sub/a.md"], 3, 1]);
  assert.equal(job.status(), "1 match in 1 of 4 files. 3 files could not be read or are too large. 1 folder could not be opened.");
  assert.ok(!f.calls.includes("read large.md"));
  const none = folder({ "": new Error("Cannot list folder"), "a.md": "x" }).job();
  await none.run();
  assert.equal(none.status(), "This folder can't be read: Cannot list folder");
});

test("limits are said", async () => {
  const files = Object.fromEntries(Array.from({ length: 6 }, (_, i) => [`${i}.md`, "needle\n".repeat(5)]));
  const go = async (limits, more = files) => { const job = folder(more).job("needle", { limits }); await job.run(); return job; };
  let job = await go({ fileLines: 2 });
  assert.deepEqual([job.found.length, job.matches, job.lines, job.stopped, job.found[0].more], [6, 30, 12, "", true]);
  job = await go({ lines: 12 });
  assert.deepEqual([job.lines, job.found.length, job.found[2].lines.length, job.status()], [12, 3, 2, "15 matches in 3 of 3 files. Stopped at 12 lines."]);
  job = await go({ files: 4 });
  assert.equal(job.status(), "20 matches in 4 of 4 files. Stopped after 4 files.");
  job = await go({ folders: 3 }, { "a/1.md": "needle", "b/2.md": "needle", "c/3.md": "needle" });
  assert.equal(job.status(), "2 matches in 2 of 2 files. Stopped after 3 folders.");
  assert.equal((await go({})).status(), "30 matches in 6 of 6 files.");
  assert.equal((await go({}, { "a.md": "x" })).status(), "Nothing found in 1 file.");
  assert.equal((await go({}, {})).status(), "No Markdown files here.");
});

test("a folder that shows itself inside itself ends", async () => {
  let n = 0;
  const job = new FolderSearch("x", { list: async () => { n++; return [{ name: "again", dir: true, id: "same" }, { name: "a.md", id: "a" }]; }, read: async () => "x" });
  await job.run();
  assert.deepEqual([n, job.matches], [2, 2]);
});

test("unsaved text is searched instead of the file", async () => {
  const f = folder({ "open.md": "old", "other.md": "needle" });
  const job = f.job("needle", { own: (path) => (path.join("/") === "open.md" ? "a new needle" : null) });
  await job.run();
  assert.deepEqual([paths(job), f.calls.includes("read open.md")], [["open.md", "other.md"], false]);
});

test("three files are asked for at a time; stopping ends it and late answers are ignored", async () => {
  const files = Object.fromEntries(Array.from({ length: 50 }, (_, i) => [`${i}.md`, "needle"]));
  const f = folder(files, { wait: () => new Promise((ok) => setTimeout(ok, 2)) }), job = f.job();
  let changes = 0;
  await job.run(() => { if (++changes && job.files === 10) job.stop(); });
  const [reads, at] = [f.calls.length, changes];
  assert.deepEqual([f.at.most, job.files, job.found.length, reads <= 14], [3, 10, 10, true]);
  await new Promise((ok) => setTimeout(ok, 20));
  assert.deepEqual([f.calls.length, changes], [reads, at]);
});

test("a search can wait and go on, or be stopped while it waits", async () => {
  const files = Object.fromEntries(Array.from({ length: 30 }, (_, i) => [`${i}.md`, "needle"]));
  const wait = () => new Promise((ok) => setTimeout(ok, 1));
  for (const stop of [false, true]) {
    const f = folder(files, { wait }), job = f.job();
    const end = job.run(() => { if (job.files === 5) job.hold(); });
    await new Promise((ok) => setTimeout(ok, 60));
    const reads = f.calls.length;
    assert.ok(reads < 12 && !job.done, `${reads} calls`);
    await new Promise((ok) => setTimeout(ok, 20));
    assert.equal(f.calls.length, reads);
    if (stop) job.stop(); else job.go();
    await end;
    assert.equal(job.files === 30, !stop);
  }
});

test("a large file does not keep the page waiting", async () => {
  const text = "some words in a line\n".repeat(450000), job = folder({ "a.md": text }).job("words");
  let last = performance.now(), longest = 0;
  const tick = setInterval(() => { const t = performance.now(); longest = Math.max(longest, t - last); last = t; }, 1);
  await job.run();
  clearInterval(tick);
  assert.equal(job.matches, 450000);
  assert.ok(longest < 250, `${Math.round(longest)} ms without a turn`);
});
