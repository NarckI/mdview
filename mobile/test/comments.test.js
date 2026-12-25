// Comments on passages without the page: following them through edits, the prompt, stored lists. The tables and the
// prompt of the desktop are read with Python, so both apps stay the same (skipped if that isn't possible here).
import test from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { MAX_COMMENTS, cleanText, commentsPrompt, followComments, makeComment, nextId, readComments, validComment } from "../src/comments.js";

const root = new URL("../..", import.meta.url).pathname;
function python(t, code, input = "") {
  const r = spawnSync("python3", ["-B", "-c", code], { cwd: root + "tests", input, encoding: "utf8", maxBuffer: 1 << 28, env: { ...process.env, XDG_CONFIG_HOME: "/nonexistent" } });
  if (r.error || /ModuleNotFoundError/.test(r.stderr)) { t.skip("no Python with the desktop's modules here"); return null; }
  assert.equal(r.status, 0, r.stderr);
  return JSON.parse(r.stdout);
}
const on = (text, passage) => {   // a comment on the first place of these lines
  const line = ("\n" + text + "\n").slice(0, ("\n" + text + "\n").indexOf("\n" + passage + "\n") + 1).split("\n").length - 2;
  return makeComment({ line, end: line + passage.split("\n").length, quote: passage, note: "n" }, text);
};
const where = (c, text) => (c.stale ? null : text.split("\n").slice(c.line, c.end).join("\n"));
const DOC = "# Plan\n\nMove ten users first, wait one week, then move the rest of them.\n\n## Setup\n\n- [ ] Buy milk\n- [ ] Call the bank\n\n" +
  "The old server stays up for a month.\n\n## Risks\n\nNobody knows the admin password.\n";

test("the desktop's table of moves: the right place or stale, never another place", (t) => {
  const rows = python(t, "import json,comment_moves as m;print(json.dumps([[n,m.parse(o),m.parse(w)] for n,o,w in m.MOVES]))");
  if (!rows) return;
  const stale = [];
  for (const [name, [old, a, b], [now, line, end]] of rows) {
    let c = makeComment({ line: a, end: b, quote: "q", note: "n" }, old);
    const look = (text, place, what) => {
      [c] = followComments([c], text);
      if (c.stale && place[0] !== null) stale.push(name + what);
      else assert.deepEqual(c.stale ? [null, null] : [c.line, c.end], place, name + what);
    };
    look(now, [line, end], "");
    look(now, [line, end], ", looked at again");
    c = validComment(JSON.parse(JSON.stringify({ ...c, id: 1 })));
    look(now, [line, end], ", from the store");
    look(old, [a, b], ", undone");
  }
  const missed = ["heading renamed", "table column added"];   // the desktop finds these two
  assert.deepEqual([...new Set(stale.map((s) => s.split(",")[0]))].filter((s) => !missed.includes(s)), []);
  assert.ok(!stale.some((s) => s.endsWith("undone")));
});

test("an edited passage between the lines that were around it", () => {
  const long = "Move ten users first, wait one week, then move the rest of them.", five = long.replace("ten", "five");
  const more = "Something unrelated about lunch, dinner and the weather.";
  for (const [old, now, want = now] of [[long, "Move five users first, wait two weeks, then move the rest of them."],
    [long, "Move ten users first.\nWait one week, then move the rest of them."], [long, "- Move ten users first\n- Wait one week\n- Then move the rest"],
    ["- [ ] Call the bank", "- [x] Call the bank on Monday"], ["## Risks", "### Risks?"], [long, more + "\n\n" + five, five], [long, five + "\n\n" + more, five]]) {
    const text = DOC.replace(old, now);
    assert.equal(where(followComments([on(DOC, old)], text)[0], text), want);
  }
  for (const [old, now] of [["The old server stays up for a month.", "Lunch is at noon, and there will be cake."],
    ["The old server stays up for a month.", ""], ["- [ ] Call the bank", "- [ ] Paint a fence"], ["## Setup", "## Goals"]])
    assert.equal(followComments([on(DOC, old)], DOC.replace(old, now))[0].stale, true, now);
});

test("typed letter by letter; gone for a while; edited, moved and undone", () => {
  const old = "The old server stays up for a month.", more = " Then it is switched off.", first = on(DOC, old);
  let c = first;
  for (let n = 0; n <= more.length; n++) {
    const now = old + more.slice(0, n), text = DOC.replace(old, now);
    [c] = followComments([c], text);
    assert.equal(where(c, text), now);
  }
  const moved = DOC.replace(old, old + more).replace("# Plan", "# Plan\n\nMore.");
  [c] = followComments([c], moved);
  assert.equal(where(c, moved), old + more);
  for (const text of ["", "x", "# Other\n\nText.\n"]) { [c] = followComments([c], text); assert.equal(c.stale, true); }
  assert.deepEqual(followComments([c], DOC), [first]);
});

test("random edits: valid places, and next to never one of another passage", () => {
  let s = 7;
  const random = (n) => { s = (s + 0x6D2B79F5) | 0; let t = Math.imul(s ^ (s >>> 15), 1 | s); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) % n; };
  const same = ["", "", "Status: done", "- item", "```", "---", "| a | 1 |", "yes"], text = (lines) => lines.map((l) => l.t).join("\n");
  const n = { right: 0, wrong: 0 };
  for (let round = 0; round < 3000; round++) {
    let ids = 0;
    const make = (t) => ({ id: ids++, t: t ?? (random(3) ? `Sentence number ${random(4000)} about topic ${random(900)}` : same[random(same.length)]) });
    const lines = Array.from({ length: 4 + random(25) }, () => make()), at = random(lines.length), steps = 1 + random(4);
    if (!lines[at].t) continue;
    const { id } = lines[at];
    let c = makeComment({ line: at, end: at + 1, quote: "q", note: "n" }, text(lines));
    for (let k = 0; k < steps; k++) {
      const op = random(4), a = random(lines.length), m = 1 + random(3);
      if (op === 0) lines.splice(a, 0, make("Fresh words " + random(99)), make());
      else if (op === 1 && lines.length > m + 1) lines.splice(a, m);
      else if (op === 2) { const block = lines.splice(a, m); lines.splice(random(lines.length + 1), 0, ...block); }
      else if (lines[a].t) lines[a] = { id: lines[a].id, t: lines[a].t + " more" };
      [c] = followComments([c], text(lines));
      if (c.stale) continue;
      assert.ok(c.line < c.end && c.end <= lines.length && lines[c.line].t);
      const now = lines.findIndex((l) => l.id === id);
      n[now >= c.line && now < c.end ? "right" : "wrong"]++;
    }
  }
  // Now and then nobody could tell: the passage goes and an equal line with the same lines around it stays.
  assert.ok(n.right > 3000 && n.wrong < n.right / 200, JSON.stringify(n));
});

test("1 MB with 200 comments, also of lines that are all the same", () => {
  const prose = Array.from({ length: 14000 }, (_, i) => `Line ${i} has a few words about topic ${i % 97} and then some more of them, up to here.`).join("\n");
  for (const [text, span] of [[prose, 3], ["Status: done\n".repeat(80000), 300], ["```\nnpm i\n```\n\n".repeat(60000), 3]]) {
    const n = text.split("\n").length, one = makeComment({ line: n >> 1, end: (n >> 1) + span, quote: "q", note: "n" }, text);
    const all = Array.from({ length: MAX_COMMENTS }, (_, i) => ({ ...one, id: i + 1 }));
    const began = performance.now();
    followComments(all, text.split("\n").map((l, i) => (i % 3 ? l : l + " edited")).join("\n"));
    assert.ok(performance.now() - began < 4000);   // here about 0.4 s; the machine may be busy
  }
});

test("nothing but blank lines, lines past the end", () => {
  assert.equal(makeComment({ line: 1, end: 3, quote: "q" }, "a\n\n\nb"), null);
  const c = makeComment({ line: 1, end: 99, quote: "q" }, "a\n\nb\n\n");
  assert.deepEqual([c.id, c.line, c.end, c.source, c.before, c.after], [0, 2, 3, "b", ["a"], []]);
});

const c = (line, end, quote, note, id = 1, stale = false) => ({ id, line, end, quote, note, stale });
test("the prompt: order, lines, stale ones, unsaved edits", () => {
  assert.equal(commentsPrompt("a.md", []), "");
  assert.equal(commentsPrompt("a.md", [c(29, 30, "gone", "Third", 1, true), c(11, 14, "one\n\ntwo\n", "Second\n\nmore", 2), c(11, 12, "one", "First", 3)], true),
    "Please address these comments on `a.md`:\n\n(The line numbers include edits that aren't saved to the file yet.)\n\n1. Line 12:\n   > one\n\n   First\n\n" +
    "2. Lines 12-14:\n   > one\n   >\n   > two\n\n   Second\n\n   more\n\n3. Line 30 (this passage has changed since the comment was written):\n   > gone\n\n   Third\n");
});
test("the prompt is the desktop's, letter for letter, also for hostile text", (t) => {
  const bits = ["a", "word ", "  ", "\n", "\n\n", "> ", "1. ", "```", "`", "\t", "\r\n", "\r", "\x1b[201~", "\x85", "\u2028", "\x0b", "\0", "\x9b", "\u200b", "\u200d", "\u202e", "\u2066", "\ufeff",
    "\u{e0041}", "😀", "é", "\u202f", "\u00a0", "\ud83d.", "\udc00.", "Comment:", "\x1c", "x".repeat(50), "long ".repeat(40), "😀".repeat(30)];
  let s = 3;
  const random = (n) => { s = (s * 48271) % 2147483647; return s % n; }, words = (n) => Array.from({ length: random(n) }, () => bits[random(bits.length)]).join("");
  const cases = Array.from({ length: 1500 }, () => ({ name: words(6), dirty: !random(2), comments: Array.from({ length: random(13) }, (_, id) => {
    const line = random(30);
    return c(line, line + 1 + random(3), words(40), words(12), id + 1, !random(3));
  }) }));
  const want = python(t, `import importlib.machinery as m, importlib.util as u, json, sys
l = m.SourceFileLoader("mdview", "../src/mdview"); M = u.module_from_spec(u.spec_from_loader("mdview", l)); l.exec_module(M)
print(json.dumps([M.comments_prompt(c["name"], [M.Comment(x["id"], x["line"], x["end"], x["quote"], x["note"], "", x["stale"])
    for x in c["comments"]], c["dirty"]) for c in json.load(sys.stdin)]))`, JSON.stringify(cases));
  want?.forEach((text, i) => assert.equal(commentsPrompt(cases[i].name, cases[i].comments, cases[i].dirty), text));
});
test("the limit is the desktop's", () => {
  assert.equal(+readFileSync(root + "src/mdview", "utf8").match(/^MAX_COMMENTS = (\d+)/m)[1], MAX_COMMENTS);
});

test("stored comments: broken ones are kept aside, equal numbers don't count twice", () => {
  assert.equal(readComments("{"), null);
  assert.equal(readComments("{}"), null);
  assert.deepEqual(readComments(null), [[], []]);
  const good = { ...makeComment({ line: 0, end: 1, quote: "a", note: "n" }, "a"), id: 4 };
  const bad = [null, 5, { ...good, id: 0 }, { ...good, note: " " }, { ...good, id: 5, end: 0 }, good];
  const [kept, odd] = readComments(JSON.stringify([good, ...bad]));
  assert.deepEqual([kept, odd], [[good], bad]);
  const [[c]] = readComments(JSON.stringify([{ id: 1, line: 0, end: 1, note: "n", before: "x", after: [1, "y"], copy: 9, copies: -1, source: 3 }]));
  assert.deepEqual([c.before, c.after, c.copy, c.copies, c.source, followComments([c], "a")[0].stale], [[], ["y"], 0, 1, "", true]);
  assert.equal(nextId([good]), 5);
  assert.equal(cleanText("a\r\nb\x1b[0m\ud800\u2028c"), "a\nb[0m\ufffd\nc");
});
