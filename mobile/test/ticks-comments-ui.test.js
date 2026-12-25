// Comments on passages with a task box: a tick must not lose them (see browser.js). Skipped when there is no Chromium.
import test, { after, before } from "node:test";
import assert from "node:assert/strict";
import { openPage } from "./browser.js";
import { followComments, makeComment, readComments } from "../src/comments.js";

let page;
before(async () => { page = await openPage(); });
after(() => page?.close());
function ui(name, fn, check) {
  test(name, async (t) => {
    if (!page) return t.skip("no Chromium here");
    await page.load();
    await page.run(() => {
      window.K = {
        async comment(words, note) {
          const w = document.createTreeWalker(T.$("article"), NodeFilter.SHOW_TEXT), r = document.createRange();
          let n;
          while ((n = w.nextNode()) && !n.data.includes(words));
          const at = n.data.indexOf(words);
          r.setStart(n, at); r.setEnd(n, at + words.length);
          getSelection().removeAllRanges(); getSelection().addRange(r);
          await T.until(() => !T.$("#b-comment").hidden);
          T.$("#b-comment").click(); T.$("#n-text").value = note; T.$("#n-text").dispatchEvent(new Event("input")); T.$("#n-save").click();
          getSelection().removeAllRanges(); await T.wait(30);
        },
        tick(name) { [...document.querySelectorAll("article input")].find((b) => b.getAttribute("aria-label").startsWith(name)).click(); },
        async where() {
          await T.wait(900);   // comments follow the text a little later
          T.$("#d-comments").click(); await T.wait(30);
          const rows = [...document.querySelectorAll("#n-list .n-where")].map((x) => x.textContent);
          T.onBack();
          return [rows, [...(CSS.highlights.get("mdnote") || [])].map(String)];
        } };
    });
    check(await page.run(fn));
    assert.deepEqual(page.errors, []);
  });
}

const line = (text, words) => text.split("\n").findIndex((l) => l.includes(words)) + 1;
const SAME = "same\n\nsame\n\nsame\n\nsame\n\n";
const NOTE = `See[^1].\n\n${SAME}[^1]: - [ ] Buy the milk\n\n${SAME}`, QUOTE = `${SAME}> - [ ] Buy the milk\n\n${SAME}`;

for (const [what, text] of [["a footnote", NOTE], ["a quote", QUOTE]])
  ui(`ticking a box in ${what} between equal lines keeps its comment, also after a restart`, `async () => {
    const uri = "content://a/n.md", out = [];
    await T.open(uri, ${JSON.stringify(text)});
    await K.comment("the milk", "how much?");
    out.push(await K.where());
    K.tick("Buy"); out.push(await K.where());
    const session = localStorage.getItem("mdview.session");
    T.doc.open = false; localStorage.setItem("mdview.session", session);
    await T.simulateCrashRestart(); out.push(await K.where());   // the tick is in the draft
    K.tick("Buy"); out.push(await K.where());
    K.tick("Buy"); await T.save(); out.push(await K.where());
    return [T.$("#editor").value, out];
  }`, ([now, out]) => {
    assert.equal(now, text.replace("[ ]", "[x]"));
    for (const x of out) assert.deepEqual(x, [["Line " + line(text, "Buy")], ["the milk"]]);
  });

const passage = (text, n) => makeComment({ line: n, end: n + 1, quote: "q", note: "n" }, text);
test("a box counts as the same line in either state, but another line never does", () => {
  const n = line(QUOTE, "Buy") - 1, c = passage(QUOTE, n);
  const at = (text, from = c) => { const [x] = followComments([from], text); return x.stale ? null : x.line; };
  assert.equal(at(QUOTE.replace("[ ]", "[x]")), n);
  assert.equal(at(QUOTE.replace("Buy the milk", "Call the bank")), null);
  // Two items that differ only in their tick: the comment stays with its own one, or with none if they can't be told apart.
  const two = `${SAME}> - [ ] Buy the milk\n> - [x] Buy the milk\n\n${SAME}`, second = passage(two, n + 1);
  assert.equal(at(two.replace("[ ]", "[x]"), second), n + 1);
  assert.equal(at(two.replace("[x]", "[ ]"), second), n + 1);
  assert.equal(at(two.replace("> - [x] Buy the milk\n", ""), second), null);
});
test("comments stored by 1.39 next to a ticked box are still found", () => {
  const text = `${SAME}[^1]: - [x] Buy the milk\n\nPay\n\n${SAME}`, n = line(text, "Pay") - 1, c = { ...passage(text, n), id: 1 };
  c.before = c.before.map((k) => k.replace("[ ]", "[x]"));   // as it was kept then
  const [[old]] = readComments(JSON.stringify([c]));
  assert.deepEqual(followComments([old], "New\n\n" + text).map((x) => [x.line, x.stale]), [[n + 2, false]]);
});
