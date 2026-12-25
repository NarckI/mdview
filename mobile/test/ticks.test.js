// Which line of the text each task box belongs to. Pure; the page itself is in ticks-ui.test.js.
import test from "node:test";
import assert from "node:assert/strict";
import { renderBody } from "../src/render.js";
import { boxAt, boxIn } from "../src/ticks.js";

const F = "```";
const boxes = (html) => [...html.matchAll(/<input type="checkbox" class="task"(?: data-mdtask="key:(\d+)")? disabled( checked)?> *([^<\n]*)/g)]
  .map(([, line, on, words]) => ({ line: line === undefined ? null : +line, on: !!on, words }));
// Every line with "=" is a box that can be ticked, and no other; without a key the page is the same without lines.
function check(text, front = true) {
  const html = renderBody(text, front, "key"), lines = text.split("\n"), found = boxes(html);
  assert.deepEqual(found.map((b) => b.line).filter((n) => n !== null).sort((a, b) => a - b), lines.flatMap((l, n) => l.includes("=") ? [n] : []), html);
  for (const { line, on, words } of found) {
    if (line === null) continue;
    assert.equal(words.split(" ")[0], /=\w+/.exec(lines[line])[0]);
    const at = boxAt(text, line);
    assert.deepEqual([text[at - 1], text[at] !== " ", text[at + 1]], ["[", on, "]"]);
    // A tick is one character, and the page of the new text differs in nothing but this box.
    const next = text.slice(0, at) + (on ? " " : "x") + text.slice(at + 1), mark = `data-mdtask="key:${line}" disabled`;
    assert.equal(renderBody(next, front, "key"), on ? html.replace(mark + " checked", mark) : html.replace(mark, mark + " checked"));
  }
  assert.equal(html.replace(/ data-(mdtask|lines)="[^"]*"/g, ""), renderBody(text, front));
  return found;
}

test("markers, numbers and capital X", () => {
  check("- [ ] =a\n- [x] =b\n- [X] =c\n\n* [ ] =d\n+ [x] =e\n\n1. [ ] =f\n2. [x] =g\n\n3) [ ] =h\n\n-\t[ ] =i\n-   [ ]  =j\n-\n  [ ] =k\n");
});
test("nested lists, the same words twice", () => {
  check("- [ ] =a\n  - [x] =a\n    1. [ ] =a\n  - d\n    - [ ] =a\n\n    more\n\n  - [ ] =f\n- - [ ] =g\n- 1. [x] =h");
  check("- [ ] =a\n\n  text\n  - [ ] =b\n\n- [x] =c\n\n      - [ ] code\n");
});
test("quotes and alerts", () => {
  check("> - [ ] =a\n>   - [x] =b\n>\n> text\n\n> [!NOTE]\n> - [ ] =c\n>\n> > 1. [ ] =d\n\n- > - [ ] =e");
  check(`> - [ ] =a\n>\n> ${F}\n> - [ ] code\n> ${F}\n> - [ ] =b`);
});
test("front matter, shown or not, and footnotes", () => {
  for (const front of [true, false]) check("---\ntitle: x\nlist:\n  - [ ] a\n---\n- [ ] =b\n", front);
  check("- [ ] =a[^1] [^two]\n\n[^1]: note\n\n    - [ ] =b\n      - [x] =bb\n\n- [ ] =c\n\n[^two]: - [ ] =d\n\n    - [X] =e\n[^unused]: - [ ] f\n");
});
test("what isn't a task has no line", () => {
  assert.equal(check(`[ ] a\n\n- [ ]\n- [] b\n- [y] c\n- [ ]d\n- e [ ] f\n- [x](http://h) i\n\ntext\n\n    - [ ] code\n\n${F}\n- [ ] x\n${F}\n`).length, 0);
  assert.equal(check("<!--\n- [ ] e\n-->\n\n<div>\n- [ ] f\n</div>\n\n<pre>\n- [x] g\n</pre>\n\n- [ ] =h\n").length, 1);
  // Drawn as a box, but the text has none in that place.
  assert.deepEqual(check("- \\[ ] a\n- &#91; ] b\n- [ ] =c\n").map((b) => b.line), [null, null, 2]);
  assert.equal(check("- [x] a\n- [ ] =b\n\n[x]: http://h\n".replace("- [ ] =b\n", "")).length, 0);
});
test("raw HTML can't name a line without the key", () => {
  const html = renderBody('<input type="checkbox" class="task" data-mdtask="0:2">\n\n- [ ] a\n', true, "key");
  assert.equal(html.match(/data-mdtask="key:/g).length, 1);
});
test("boxAt and boxIn", () => {
  const text = "a\n> 1. [x] b\n- c\n[^1]: - [ ] d";
  assert.deepEqual([0, 1, 2, 3, 4, 99].map((n) => boxAt(text, n)), [-1, 8, -1, text.length - 4, -1, -1]);
  assert.deepEqual(["", "[ ] a", "-[ ] a", "- [ ]", "- \\[ ] a", "text - [ ] a", "12345678901. [ ] a"].map(boxIn), [-1, 1, -1, -1, -1, -1, -1]);
});
test("long lines and many boxes take no time", () => {
  for (const text of ["- ".repeat(300000) + "[ ]", "> ".repeat(300000), "1".repeat(300000), "[^1]:".repeat(100000), "-" + " ".repeat(300000) + "x [ ] "]) {
    const start = performance.now();
    assert.equal(boxIn(text), -1);
    assert.ok(performance.now() - start < 1000, text.slice(0, 9));
  }
  const many = "- [ ] a\n".repeat(20000), ms = (key) => { const t = performance.now(); renderBody(many, true, key); return performance.now() - t; };
  ms("");
  assert.ok(ms("key") < ms("") * 3 + 500);
});
