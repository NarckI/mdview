// Large files are built in pieces (src/pieces.js): the reader's place first, then the rest. In the end, and for whatever
// asks about more than what is on the screen, the page has to be the one that is built at once. Real page, see browser.js;
// skipped when there is no Chromium. Hardly any times here: computers differ.
import test, { after, before } from "node:test";
import assert from "node:assert/strict";
import { openPage } from "./browser.js";
import { renderBody, renderParts } from "../src/render.js";
import { LARGE, PART } from "../src/pieces.js";
import { makeComment } from "../src/comments.js";

const URI = "content://a/big.md";
// Every kind of block, with a word that is only there once ("word17x") in each section.
function bigDoc(size = 1.1 * LARGE, extra = () => "") {
  const words = "one other text about nothing with some more words in a line that goes on for a while".split(" ");
  const say = (n, from) => Array.from({ length: n }, (_, i) => words[(i * 7 + from) % words.length]).join(" ");
  const out = ["# The document\n"];
  for (let i = 1, had = 0; had < size; i++) {
    const s = `## Section ${i}\n\nThe word${i}x and **bold** and \`code\`, [a link](https://e.example/${i}) and [section 3](#section-3). ${say(10 + i % 30, i)}.\n\n` +
      [`- ${say(9, i)}\n  - ${say(12, i)}\n- [ ] open ${i}\n- [x] done\n`, `| a | b |\n|---|---|\n| ${say(4, i)} | ${i} |\n| c | d |\n`,
        "```js\n" + `const a${i} = "${i}"; // ${say(3, i)}\n`.repeat(3 + i % 9) + "```\n", `> ${say(25, i)}\n>\n> > ${say(9, i)}\n`,
        `> [!TIP]\n> ${say(20, i)}\n`, `1. ${say(5, i)}\n\n   ${say(14, i)}\n2. b\n\n---\n`, `Some *more*[^n${i}] text.\n\n[^n${i}]: ${say(8, i)}\n`][i % 7] + "\n" + extra(i);
    out.push(s);
    had += s.length;
  }
  return out.join("\n");
}
const TEXT = bigDoc();
const lineOf = (s, text = TEXT) => text.slice(0, text.indexOf(s)).split("\n").length - 1;

test("the parts of a large file are together its HTML, each on its own lines", () => {
  const texts = [TEXT, "---\ntitle: x\n---\n\n" + TEXT, "---\ntitle: x\n---\n", "", "\n\n", "a", TEXT.replaceAll("\n\n", "\n"),
    bigDoc(3 * PART, (i) => ["<details><summary>s</summary>\n\n", "<b>\n\n", "text <br> <i>x\n\n", "</details>\n\n"][i % 4])];
  for (const text of texts) for (const front of [true, false]) {
    const parts = renderParts(text, front, "k", 300), lines = text.split("\n");
    assert.equal(parts.map((p) => p.html()).join(""), renderBody(text, front, "k"));
    parts.forEach((p, i) => {
      assert.equal(p.end, parts[i + 1]?.first ?? Infinity);
      for (const [, a] of p.html().replace(/<div class="footnote">[^]*$/, "").matchAll(/ data-line="(\d+)"/g)) assert.ok(+a >= p.first && +a < p.end);
      if (i) assert.ok(lines.slice(parts[i - 1].first, p.first).join("\n").length >= 299);
    });
  }
  assert.ok(renderParts(TEXT, true, "k", PART).length > 20);
});

let page;
before(async () => { page = await openPage(); });
after(() => page?.close());
// The app with an empty storage but for this. place: [line, offset] where the file was left.
async function start({ place, store = {}, wide } = {}) {
  // mobile: scroll bars take no room, as on Android
  await page.send("Emulation.setDeviceMetricsOverride", { width: wide ? 1100 : 390, height: 800, deviceScaleFactor: 1, mobile: true });
  await page.load();
  await page.run((items) => { for (const [k, v] of items) localStorage.setItem(k, v); }, Object.entries({ ...store,
    "mdview.positions": JSON.stringify(place ? [{ uri: URI, line: place[0], offset: place[1] || 0 }] : []) }));   // also over what the page before left
  await page.run(() => {
    const view = T.$("#preview"), article = T.$("article");
    const top = (e) => e.getBoundingClientRect().top - view.getBoundingClientRect().top;
    window.B = {
      view, article, top,
      blocks: () => article.children.length,
      find: (word) => [...article.querySelectorAll("p")].find((e) => e.textContent.includes(word)),
      done: async () => { if (!await T.until(() => !T.building(), 25000)) throw new Error("never whole"); await T.wait(60); },
      // Everything that can be compared: the HTML, the lines of the blocks, where each block is.
      look: () => { const from = article.getBoundingClientRect().top; return { html: article.innerHTML,
        lines: [...article.querySelectorAll("*")].map((e) => e.mdLines?.join("-") || "").join(),
        at: [...article.querySelectorAll("*")].map((e) => { const r = e.getBoundingClientRect(); return `${(r.top - from).toFixed(1)} ${r.height.toFixed(1)}`; }).join() }; },
      atOnce: () => { T.render(true); return B.look(); },
    };
  });
}
// fn(text, uri, extra) runs in the page and has the helpers in B.
function ui(name, fn, check, { text = TEXT, extra, ...how } = {}) {
  test(name, async (t) => {
    if (!page) return t.skip("no Chromium here");
    await start(how);
    check(await page.run(fn, text, URI, extra));
    assert.deepEqual(page.errors, []);
  });
}
const same = (a, b) => { for (const k of Object.keys(b)) assert.ok(a[k] === b[k], `other ${k}`); };

for (const [name, place] of [["the beginning", undefined], ["the middle", [lineOf("word150x"), 0.3]], ["the end", [TEXT.split("\n").length - 3]]]) {
  ui(`a large file opened at ${name} is there in pieces, and in the end the same page`, async (text, uri) => {
    await T.open(uri, text);
    const first = B.blocks(), building = T.building();
    await B.done();
    const now = B.look(), all = B.blocks();
    return { first, all, building, now, atOnce: B.atOnce() };
  }, ({ first, all, building, now, atOnce }) => {
    assert.ok(building && first * 5 < all, `${first} of ${all}`);
    same(now, atOnce);
  }, { place });
}
ui("a file below the limit is there at once, without anything else", async (text, uri) => {
  await T.open(uri, text);
  const building = T.building(), html = B.article.innerHTML;
  await T.wait(200);
  return [building, html === B.article.innerHTML, document.querySelectorAll("#preview > *").length];
}, (r) => assert.deepEqual(r, [false, true, 1]), { text: TEXT.slice(0, LARGE - 10) });

// HTML of the document that is open across parts or for good, or that the parser treats in a special way at the start.
const ODD = { details: (i) => i % 40 === 5 ? "<details open><summary>More</summary>\n\n" : i % 40 === 25 ? "</details>\n\n" : "",
  "a bold that never ends": (i) => i === 60 ? "<b>\n\n" : "", "a comment that never ends": (i) => i === 200 ? "<div>x <!--\n\n" : "",
  "a table of its own": (i) => i === 50 ? "<table><tr><td>\n\n" : i === 90 ? "</td></tr></table>\n\n" : "",
  "tags of a head and a frame": () => "<title>t</title>\n\n<frameset><frame></frameset>\n\n<style>p { color: red }</style>\n\n<link rel=x> <meta name=y>\n\n<!-- c -->\n\n",
  "a form, unknown and stray tags": (i) => ["<form>\n\n", "<foo>\n\n", "</p>\n\n", "</div>\n\n", "<div>\n\n", "</div>\n\n", "text <kbd>K</kbd> <span>open\n\n"][i % 7] };
for (const [name, extra] of Object.entries(ODD)) for (const middle of [false, true]) {
  const text = bigDoc(1.05 * LARGE, extra);
  ui(`the parser makes the same page of it: ${name}, ${middle ? "opened in the middle" : "from the top"}`, async (text, uri) => {
    await T.open(uri, text);
    await B.done();
    return [B.look(), B.atOnce()];
  }, ([now, atOnce]) => same(now, atOnce), { text, place: middle && [lineOf("word120x", text)] });
}

ui("what the reader sees stays where it is while the rest comes, also above it", async (text, uri) => {
  await T.open(uri, text);
  await new Promise((ok) => requestAnimationFrame(() => setTimeout(ok)));
  const p = B.find("word150x"), seen = [B.top(p)], before = B.blocks();
  while (T.building()) { await new Promise((ok) => requestAnimationFrame(ok)); seen.push(B.top(p)); }
  await T.wait(300);
  seen.push(B.top(p));
  return { seen, before, above: B.view.scrollTop, all: B.blocks() };
}, ({ seen, before, above, all }) => {
  assert.ok(seen.length > 3 && before * 5 < all && above > 10000, `${seen.length} ${before} ${all} ${above}`);
  assert.ok(Math.max(...seen) - Math.min(...seen) < 1, seen.join(" "));
  assert.ok(Math.abs(seen[0]) < 2, `${seen[0]}`);
}, { place: [lineOf("The word150x")] });

// Each jump right after opening, while most is missing, against the same jump on the whole page, then and later.
const JUMPS = {
  "a link to a heading": () => { B.article.querySelector('a[href="#section-3"]').click(); },
  "the outline": () => { T.$("#b-menu").click(); [...document.querySelectorAll("#outline button")].find((b) => b.textContent === "Section 170").click(); },
  "a line, after the editor": async () => { T.setMode("edit"); const p = T.$("#editor").value.indexOf("The word170x"); T.$("#editor").setSelectionRange(p, p); T.setMode("view"); await T.wait(80); },
  "a word that is searched": () => { T.openFind(); T.$("#f-q").value = "word180x"; T.runFind(); },
  "the last of many matches": () => { T.openFind(); T.$("#f-q").value = "the word"; T.runFind(true); T.goFind(-1); },
  "a footnote": () => {   // of the first reference from the reader's place on
    [...document.querySelectorAll(".footnote-ref")].find((e) => B.top(e) > 0).click();
  },
  "a bookmark": () => { T.$("#b-menu").click(); T.$("#bookmarks .recent-item").click(); },
  "a comment": () => { T.$("#d-comments").click(); T.$("#n-list li button").click(); },
  "the next change": () => { T.nextChange(); },
  "the second change": () => { T.nextChange(); T.nextChange(); },
};
const at = (word) => lineOf("The " + word);
const NOTES = [["word190x", 1], ["word6x", 2]].map(([quote, id]) => ({ ...makeComment({ line: at(quote), end: at(quote) + 1, quote, note: "n" }, TEXT), id }));
const MARKS = { "mdview.comments:content://a/big.md": JSON.stringify(NOTES),
  "mdview.bookmarks": JSON.stringify({ [URI]: [{ line: at("word160x"), label: "x" }] }) };
const OLD = TEXT.replace("The word50x", "Old").replace("The word130x", "Old").replace("The word210x", "Old");
// Opens the file, which changed since it was read, and jumps. whole: when all of it is on the page.
async function jumped(text, uri, old, whole) {
  const other = () => T.showDoc({ uri: "content://a/other.md", name: "o", text: "other", writable: true });   // the file counts as read
  const place = localStorage.getItem("mdview.positions"), seen = () => document.elementFromPoint(195, 400)?.textContent.slice(0, 60);
  T.showDoc({ uri, name: "big.md", text: old, writable: true });
  other();
  localStorage.setItem("mdview.positions", place);
  await T.open(uri, text);
  if (whole) T.wholePage();
  const building = T.building();
  await JUMP();
  await B.done(); await T.wait(300);
  return { building, top: B.view.scrollTop, seen: seen() };
}
for (const [name, jump] of Object.entries(JUMPS)) for (const middle of [false, true]) {
  test(`a jump while most is missing ends at the same place: ${name}${middle ? ", from the middle" : ""}`, async (t) => {
    if (!page) return t.skip("no Chromium here");
    const ends = [];
    for (const whole of [false, true]) {
      await start({ place: middle && [at("word100x")], store: MARKS });
      ends.push(await page.run(String(jumped).replace("JUMP()", `(${jump})()`), TEXT, URI, OLD, whole));
    }
    const [now, then] = ends;
    assert.deepEqual([now.building, then.building], [true, false]);
    assert.ok(then.top > 300, "it has gone somewhere");
    assert.ok(Math.abs(now.top - then.top) <= 1, `${now.top} ${then.top}`);
    assert.equal(now.seen, then.seen);
    assert.deepEqual(page.errors, []);
  });
}

ui("marks and comments of what is on the page are there at once, the button when all changes are counted", async (text, uri, old) => {
  await T.open(uri, old);
  await B.done();
  T.showDoc({ uri: "content://a/other.md", name: "o", text: "other", writable: true });
  localStorage.removeItem("mdview.positions");
  await T.open(uri, text);
  const look = () => [T.building(), document.querySelectorAll(".mdnew, .mdcut").length, [...(CSS.highlights.get("mdnote") || [])].map(String), T.$("#changes").hidden, T.$("#c-count").textContent];
  const first = look();
  await B.done();
  return [first, look()];
}, ([first, then]) => {
  assert.deepEqual(first.slice(0, 4), [true, 1, ["word6x"], true]);
  assert.deepEqual(then, [false, 2, ["word190x", "word6x"], false, "2 changes"]);
}, { store: MARKS, extra: TEXT.replace("The word4x", "Old").replace("The word210x", "Old") });

ui("shared HTML and paper have all of the document", async (text, uri) => {
  await T.open(uri, text);
  const building = T.building(), html = T.snapshotHtml(), whole = !T.building();
  T.render(true);
  const same = html === T.snapshotHtml();
  T.setMode("edit"); T.showDoc({ uri, name: "big.md", text, writable: true });
  let printed;
  T.MdFile.print = async () => { printed = [T.building(), B.blocks()]; };
  const again = T.building();
  T.$("#d-print").click();
  await T.until(() => printed);
  return { building, whole, same, again, printed, all: B.blocks() };
}, ({ building, whole, same, again, printed, all }) => {
  assert.deepEqual([building, whole, same, again, printed], [true, true, true, true, [false, all]]);
});

test("Select all takes all of the document, also right after opening", async (t) => {
  if (!page) return t.skip("no Chromium here");
  await page.load();
  const [building, had] = await page.run(async (text, uri) => {
    await T.open(uri, text);
    const had = T.building(); document.activeElement?.blur();
    document.execCommand("selectAll");
    return [T.building(), had, getSelection().toString().length];
  }, TEXT, URI);
  assert.deepEqual([had, building], [true, false]);
  const [last, first] = await page.run(() => { const s = getSelection().toString(); return [/word2\d\dx/.test(s) && s.includes("Section 230"), s.includes("The document")]; });
  assert.deepEqual([first, last], [true, true]);
});

ui("a box can be ticked while the rest is still coming", async (text, uri) => {
  await T.open(uri, text);
  const box = document.querySelector("article input.task:not(:checked)");
  box.click();
  const during = [T.building(), box.checked];
  await B.done();
  const now = B.article.innerHTML.replaceAll(/ data-line="\d+"/g, ""), value = T.$("#editor").value;
  T.render(true);
  return { during, changed: [...value].filter((c, i) => c !== text[i]).length, lines: B.look().lines.length > 0, boxes: document.querySelectorAll("article input:checked").length, now: now.length };
}, ({ during, changed, boxes }) => { assert.deepEqual(during, [true, true]); assert.equal(changed, 1); assert.ok(boxes > 30); });

ui("the editor stops the work, the preview goes on with it; another document ends it", async (text, uri) => {
  await T.open(uri, text);
  T.setMode("edit");
  await T.wait(300);
  const paused = [T.building(), B.blocks()];
  await T.wait(200);
  paused.push(B.blocks());
  T.setMode("view");
  await B.done();
  const now = B.look(), atOnce = B.atOnce();
  T.showDoc({ uri: "content://a/other.md", name: "o", text: "other", writable: true });
  await T.open(uri, text);
  T.showDoc({ uri: "content://a/other.md", name: "o", text: "other", writable: true });
  await T.wait(300);
  return { paused, now, atOnce, other: B.article.textContent.trim(), building: T.building() };
}, ({ paused, now, atOnce, other, building }) => {
  assert.equal(paused[0], true); assert.equal(paused[1], paused[2]);
  same(now, atOnce);
  assert.deepEqual([other, building], ["other", false]);
});

ui("leaving at once keeps the place", async (text, uri) => {
  await T.open(uri, text);
  await new Promise((ok) => requestAnimationFrame(() => setTimeout(ok)));
  const { building } = T, had = building();
  T.showDoc({ uri: "content://a/other.md", name: "o", text: "other", writable: true });
  return [had, JSON.parse(localStorage.getItem("mdview.positions")).find((p) => p.uri === uri)];
}, ([had, place]) => { assert.equal(had, true); assert.equal(place.line, at("word150x")); assert.ok(Math.abs(place.offset) < 0.1); }, { place: [at("word150x")] });

// Pictures, formulas and diagrams get their size late, some of them above the reader.
const LATE = bigDoc(1.05 * LARGE, (i) => [`![p](p${i % 5}.svg)\n\n`, "", "$$\n\\frac{a}{b}\n$$\n\n", i % 40 === 3 ? "```mermaid\ngraph TD\n  A-->B\n```\n\n" : ""][i % 4]);
for (const wait of [0, 300, 1500]) ui(`the place is kept when pictures and diagrams above it come ${wait} ms late`, async (text, uri, wait) => {
  const svg = btoa('<svg xmlns="http://www.w3.org/2000/svg" width="200" height="170"/>'), folder = { tree: "content://a", name: "a", path: ["big.md"] };
  T.MdFile.readImage = async () => { await T.wait(wait); return { mime: "image/svg+xml", data: svg }; };
  T.showDoc({ uri, name: "big.md", text, folder, writable: true });
  await B.done();
  const late = () => [...document.querySelectorAll("article img")].some((i) => !i.naturalWidth) || [...document.querySelectorAll(".mermaid-block")].some((m) => !m.querySelector("svg"));
  await T.until(() => !late(), 20000);
  await T.wait(400);
  return [late(), document.querySelectorAll("article img").length > 20, B.top(B.find("word120x")), document.querySelectorAll(".katex").length > 20];
}, ([late, images, top, math]) => {
  assert.deepEqual([late, images, math], [false, true, true]);
  assert.ok(Math.abs(top) <= 2, `${top}`);
}, { text: LATE, place: [lineOf("The word120x", LATE)], extra: wait });

ui("a piece that fails doesn't leave half a page", async (text, uri) => {
  await T.open(uri, text);
  B.article.append = () => { throw new Error("no"); };
  await B.done();
  delete B.article.append;
  return [B.look(), B.atOnce()];
}, ([now, atOnce]) => same(now, atOnce));

ui("a search in a large file doesn't take the square of its size", async (text, uri) => {
  await T.open(uri, text);
  T.render();
  T.openFind(); T.$("#f-q").value = "word150x";
  const began = performance.now();
  T.runFind();
  return [T.$("#f-count").textContent, performance.now() - began];
}, ([count, ms]) => { assert.equal(count, "1 of 1"); assert.ok(ms < 4000, `${ms} ms`); }, { text: bigDoc(5 * LARGE) });   // was 10 s, is 0.2 s

ui("beside the editor the page is there at once", async (text, uri) => {
  await T.open(uri, text);
  T.setMode("edit");
  return [document.body.dataset.mode, T.building()];
}, (r) => assert.deepEqual(r, ["split", false]), { wide: true });
