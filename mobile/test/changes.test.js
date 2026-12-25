// What changed since a file was last read: which lines, and when a version counts as read.
import test from "node:test";
import assert from "node:assert/strict";
import { trackChanges, changeRanges, lineKeys, packKeys, unpackKeys, readSeen, addSeen, ReadingChanges } from "../src/changes.js";

const ranges = (a, b) => changeRanges(trackChanges(trackChanges(null, a), b));
const store = () => {
  const seen = new Map();
  return { seen, enabled: true, on() { return this.enabled; }, get: (u) => seen.get(u) || null, put: (u, k) => seen.set(u, k) };
};

test("new, rewritten and removed lines", () => {
  assert.deepEqual(changeRanges(trackChanges(null, "a\nb")), []);
  assert.deepEqual(ranges("a\n\nb\n\nc", "a\n\nB\n\nc"), [[2, 3]]);
  assert.deepEqual(ranges("a\nb\nc", "a\nx\n\ny\nb\nc"), [[1, 4]]);
  assert.deepEqual(ranges("a\nb\nc", "a\nc"), [[1, 1]]);
  assert.deepEqual(ranges("a\nb", "a"), [[-1, -1]]);
  assert.deepEqual(ranges("a\nb", ""), []);
  assert.deepEqual(ranges("a\nb", "a  \n\n\nb\t"), []);   // blank lines and spaces at the end draw nothing
  assert.deepEqual(ranges("", "a"), [[0, 1]]);
});
test("an edit only moves the marks", () => {
  const news = trackChanges(trackChanges(null, "a\nb\nc\nd"), "a\nB\nd\nnew");
  assert.deepEqual(changeRanges(news), [[1, 2], [3, 4]]);
  assert.deepEqual(changeRanges(trackChanges(news, "mine\na\nB\nd\nnew", false)), [[2, 3], [4, 5]]);
  const cut = trackChanges(trackChanges(null, "a\nb\nc"), "a\nb");
  assert.deepEqual(changeRanges(trackChanges(cut, "mine\na\nb", false)), [[-1, -1]]);
});
test("half of a long file rewritten is compared quickly", () => {
  const old = Array.from({ length: 5000 }, (_, i) => `line ${i}`), before = trackChanges(null, old.join("\n"));
  const start = performance.now();
  const c = trackChanges(before, old.map((l, i) => i % 2 ? l : l + "!").join("\n"));
  const same = trackChanges(trackChanges(null, old.map((_, i) => "x" + i % 5).join("\n")), old.map((_, i) => "x" + (i * 3) % 5).join("\n"));
  assert.ok(performance.now() - start < 500);
  assert.equal(c.fresh.size, 2500);
  assert.ok(same.keys.length === 5000);
});
test("the store has hashes only, in two characters per line, and stays small", () => {
  const { keys } = lineKeys("secret words\n\nmore\ud800\n" + "x\n".repeat(5000));
  const packed = packKeys(keys);
  assert.deepEqual(unpackKeys(packed), keys);
  assert.equal(packed.length, 2 * keys.length);
  assert.equal(JSON.stringify(packed).length, packed.length + 2);
  let list = [];
  for (const u of ["a", "b", "c", "a"]) list = addSeen(list, u, [1, 2], { files: 2, lines: 9, chars: 99 });
  assert.deepEqual(list.map((s) => s.u), ["a", "c"]);
  assert.deepEqual(addSeen(list, "d", [1, 2, 3], { files: 9, lines: 9, chars: 12 }).map((s) => s.u), ["d", "a"]);
  assert.deepEqual(addSeen(list, "a", Array(10).fill(1), { files: 9, lines: 9, chars: 99 }).map((s) => s.u), ["c"]);
  for (const bad of [null, "", "{", "{}", "[null, 1, {}]", '[{"u":"a","k":"x"}]']) assert.deepEqual(readSeen(bad), []);
});

// ---------- when a version counts as read ----------
test("a change made while the file was closed is news once", () => {
  const s = store(), r = new ReadingChanges(s);
  r.open("u", "a\nb");
  assert.deepEqual(r.show("a\nb"), []);
  r.close();
  r.open("u", "a\nB");
  assert.deepEqual(r.show("a\nB"), [[1, 2]]);
  assert.deepEqual(new ReadingChanges(s).store.get("u"), lineKeys("a\nb").keys);   // a crash now: still news
  r.open("v", "other");
  r.open("u", "a\nB");
  assert.deepEqual(r.show("a\nB"), []);
});
test("a reload adds to the marks, and is news again until the user leaves", () => {
  const s = store(), r = new ReadingChanges(s);
  r.open("u", "a\nb\nc\nd");
  r.reload("a\nB\nc\nd");
  r.reload("a\nB\nc\nD");
  assert.deepEqual(r.show("a\nB\nc\nD"), [[1, 2], [3, 4]]);
  assert.deepEqual(s.get("u"), lineKeys("a\nb\nc\nd").keys);
  r.read();   // to the background
  assert.deepEqual(s.get("u"), lineKeys("a\nB\nc\nD").keys);
  assert.deepEqual(r.show("a\nB\nc\nD"), [[1, 2], [3, 4]]);   // still there when the user comes back
  r.open("u", "a\nB\nc\nD\ne");   // the same file from another app
  assert.deepEqual(r.show("a\nB\nc\nD\ne"), [[1, 2], [3, 5]]);
  r.clear();
  assert.deepEqual(r.show("a\nB\nc\nD\ne"), []);
});
test("own edits and saves are never news", () => {
  const s = store(), r = new ReadingChanges(s);
  r.open("u", "a\nb");
  assert.deepEqual(r.show("mine\na\nb"), []);
  r.saved("u", "mine\na\nb");
  r.close();
  r.open("u", "mine\na\nb");
  assert.deepEqual(r.show("mine\na\nb"), []);
  r.show("typed\nmine\na\nb");
  r.reload("mine\na\nb");   // edits thrown away
  assert.deepEqual(r.show("mine\na\nb"), []);
  r.show("typed\nmine\na\nb");
  r.close();                // left without saving while the file is newer: that version was never shown
  r.open("u", "mine\na\nB");
  assert.deepEqual(r.show("mine\na\nB"), [[2, 3]]);
  r.wrote("w", "x\ny");     // left while it was written
  r.open("w", "x\ny");
  assert.deepEqual(r.show("x\ny"), []);
});
test("Save a copy takes the marks along", () => {
  const s = store(), r = new ReadingChanges(s);
  r.open("u", "a\nb");
  r.reload("a\nB");
  r.saved("copy", "a\nB");
  assert.deepEqual(r.show("a\nB"), [[1, 2]]);
  assert.deepEqual([...s.seen].map(([u, k]) => [u, k.length]), [["u", 2], ["copy", 2]]);
  assert.deepEqual(s.get("u"), lineKeys("a\nB").keys);
});
test("a file caught while it is empty isn't all new afterwards", () => {
  const s = store(), r = new ReadingChanges(s);
  r.open("u", "a\nb\nc");
  r.reload("a\nB\nc");
  r.reload("");
  assert.deepEqual(r.show(""), []);
  r.read();
  assert.deepEqual(s.get("u"), lineKeys("a\nB\nc").keys);
  r.reload("a\nB\nC");
  assert.deepEqual(r.show("a\nB\nC"), [[1, 3]]);
});
test("nothing is kept for a file without a uri, or when marks are off", () => {
  const s = store(), r = new ReadingChanges(s);
  r.open(null, "a"); r.reload("b"); r.close();
  s.enabled = false;
  r.open("u", "a"); r.reload("b"); r.saved("u", "c"); r.wrote("u", "c");
  assert.deepEqual(r.show("c"), []);
  assert.equal(s.seen.size, 0);
});
