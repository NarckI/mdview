import test from "node:test";
import assert from "node:assert/strict";
import { editorText, textId, draftBase, changedOnDisk, returnAction, saveQuestion, SAVE_CHOICES } from "../src/diskcheck.js";

test("a fingerprint follows the contents, not the line endings", () => {
  assert.equal(editorText("a\r\nb\rc\n"), "a\nb\nc\n");
  assert.equal(editorText(undefined), "");
  assert.equal(textId("a\r\nb\r\n"), textId("a\nb\n"));
  const texts = ["", "a", "b", "ab", "ba", "- [ ] one", "- [x] one", "漢", "🌙"];
  assert.equal(new Set(texts.map(textId)).size, texts.length);
  assert.ok(textId("x".repeat(2e6)).length < 30);
});

test("saving asks only when the file differs from the version edited and from the editor", () => {
  const base = textId("one\n");
  assert.equal(changedOnDisk(base, "one\n", "mine\n"), false);
  assert.equal(changedOnDisk(base, "one\r\n", "mine\n"), false);
  assert.equal(changedOnDisk(base, "two\n", "mine\n"), true);   // the same length
  assert.equal(changedOnDisk(base, "", "mine\n"), true);
  assert.equal(changedOnDisk(base, "mine\r\n", "mine\n"), false);
});

test("a draft remembers the version it was written over", () => {
  const old = textId("old\n");
  assert.equal(draftBase({ base: old }, "new\n"), old);
  assert.equal(changedOnDisk(draftBase({ base: old }, "new\n"), "new\n", "draft\n"), true);
  // Drafts from older versions: only the length is known.
  assert.equal(draftBase({ base: 4 }, "new\n"), textId("new\n"));
  assert.equal(changedOnDisk(draftBase({ base: 9 }, "new\n"), "new\n", "draft\n"), true);
  assert.equal(changedOnDisk(draftBase({}, "new\n"), "new\n", "draft\n"), true);
});

test("back in the app: reload when clean, warn once per version when there are edits", () => {
  const base = textId("one\n");
  const at = (disk, mine, dirty, warned = "") => returnAction({ base, disk, mine, dirty, warned });
  assert.equal(at("one\r\n", "one\n", false), "none");
  assert.equal(at("one\n", "mine\n", true), "none");
  assert.equal(at("two\n", "one\n", false), "reload");
  assert.equal(at("two\n", "mine\n", true), "warn");
  assert.equal(at("two\n", "mine\n", true, textId("two\n")), "none");
  assert.equal(at("three\n", "mine\n", true, textId("two\n")), "warn");
  assert.equal(at("mine\r\n", "mine\n", true), "reload");   // the same edit arrived from elsewhere
});

test("Cancel is the last button, which the dialog makes the default", () => {
  assert.equal(SAVE_CHOICES.at(-1), "Cancel");
  assert.match(saveQuestion("a.md")[0], /a\.md changed/);
  assert.match(saveQuestion("a.md", "no permission")[1], /no permission/);
});
