// Which source lines and which visible text a selection in the preview is, and back: where a comment's passage is drawn.
// Works on the article as render() in app.js leaves it (element.mdLines, .mdTex of formulas, .mdSrc of diagrams) and
// doesn't change it. Search marks split text nodes, so nothing here is kept longer than the article stays as it is.
import { QUOTE_CHARS } from "./comments.js";

const ATOM = ".math-inline, .math-display, .math-block, .mermaid-block";   // one piece each, with its source as the text
const SKIP = /^(style|script|template|title|textarea|select|button|datalist|audio|video|canvas|iframe|noscript)$/i;
const BLOCK = /^(P|LI|H[1-6]|PRE|BLOCKQUOTE|TD|TH|TR|DIV|TABLE|UL|OL|HR|DD|DT|DL|SECTION|ARTICLE|DETAILS|SUMMARY|FIGURE|FIGCAPTION)$/;
const ROOM = 200000;   // characters of a passage that are looked through for its quote
const bare = (s) => s.replace(/\s+/g, "");

// What the reader can see. Raw HTML can hide text, and a quote must not hold what nobody saw. These are the usual ways:
// display, visibility, opacity, clipping, tiny letters, the colour of the background.
let pixel = null;
const colours = new Map();
function rgba(css) {
  if (!colours.has(css)) {
    pixel ||= Object.assign(document.createElement("canvas"), { width: 1, height: 1 }).getContext("2d", { willReadFrequently: true });
    pixel.clearRect(0, 0, 1, 1); pixel.fillStyle = "#000"; pixel.fillStyle = css; pixel.fillRect(0, 0, 1, 1);
    const [r, g, b, a] = pixel.getImageData(0, 0, 1, 1).data;
    colours.set(css, [r, g, b, a / 255]);
  }
  return colours.get(css);
}
class Sight {
  constructor(article) { this.article = article; this.known = new Map(); }
  look(el) {   // { css, gone: it and all in it can't be seen, back: the colour behind its text or null, seen, faint }
    let x = this.known.get(el);
    if (x) return x;
    const css = getComputedStyle(el), up = el.parentElement ? this.look(el.parentElement) : { gone: false, back: [255, 255, 255, 1] };
    const clip = /^(absolute|fixed)$/.test(css.position) && /^rect\(([-\d.]+)px,? ([-\d.]+)px,? ([-\d.]+)px,? ([-\d.]+)px\)/.exec(css.clip);
    x = { css, back: up.back, gone: up.gone || css.display === "none" || css.opacity < 0.1 || css.contentVisibility === "hidden" ||
      /opacity\(0(\.0\d*)?%?\)/.test(css.filter) || /^(inset\((5\d|[6-9]\d|1\d\d)[\d.]*%|circle\(0)/.test(css.clipPath) ||
      !!clip && (+clip[1] + 2 > +clip[3] || +clip[4] + 2 > +clip[2]) };
    if (css.backgroundImage !== "none") x.back = null;
    else if (rgba(css.backgroundColor)[3] > 0.5) x.back = rgba(css.backgroundColor);
    x.seen = !x.gone && css.visibility === "visible" && parseFloat(css.fontSize) >= 4;
    if (x.seen && x.back) {   // not before a picture or a gradient: letters can be cut out of it
      const c = rgba(css.webkitTextFillColor || css.color);
      x.faint = ![0, 1, 2].some((i) => Math.abs(c[i] - x.back[i]) * c[3] > 20);
      if (x.faint) x.seen = false;
    }
    this.known.set(el, x);
    return x;
  }
  // Whether a piece has a place on the page now: not in a closed <details>, moved out of the page or cut off.
  laid(node) {
    const pane = this.article.parentElement, r = document.createRange(), cuts = [];
    if (shut(node, this.article, true)) return false;
    for (let el = node.parentElement; el && el !== this.article; el = el.parentElement) {
      const { css } = this.look(el);
      if (/hidden|clip/.test(css.overflowX + css.overflowY) && css.display !== "inline") cuts.push(el.getBoundingClientRect());
    }
    if (node.nodeType === 3 && !/\S/.test(node.data)) return true;
    r.selectNode(node);
    const box = pane.getBoundingClientRect(), x0 = box.left - pane.scrollLeft, y0 = box.top - pane.scrollTop;
    return [...r.getClientRects()].some((b) => {
      const w = Math.min(b.right, ...cuts.map((c) => c.right)) - Math.max(b.left, x0, ...cuts.map((c) => c.left));
      const h = Math.min(b.bottom, ...cuts.map((c) => c.bottom)) - Math.max(b.top, y0, ...cuts.map((c) => c.top));
      return w > 1 && h > 1;
    });
  }
}
// Whether the node is in the part of a <details> that can be hidden; now: only if it is hidden at the moment.
function shut(node, top, now) {
  for (let kid = node, el = node.parentElement; el && el !== top; kid = el, el = el.parentElement)
    if (el.tagName === "DETAILS" && !(now && el.open) && kid !== [...el.children].find((x) => x.tagName === "SUMMARY")) return true;
  return false;
}

// ---------- text of a formula or a diagram ----------
function visibleText(el, sight) {
  const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
  let t = "";
  while (w.nextNode()) if (sight.look(w.currentNode.parentElement).seen) t += w.currentNode.data;
  return t;
}
// The source of a formula, or what is drawn if there is more in the source: \phantom, macros, white letters.
function texOf(el, sight) {
  const tex = el.mdTex.replace(/(\\[^])|%.*\n?/g, (_, kept) => kept || ""), shown = bare(visibleText(el, sight));
  const words = tex.replace(/\\begin\s*\{(array|alignat\*?|alignedat|darray|subarray)\}\s*(\[\w\])?\s*\{[^}]*\}/g, " ")
    .replace(/\\(begin|end|(text|f)?color(box)?|(math|operator)?(size|class))\s*\{[^}]*\}/g, " ")
    .replace(/\\([a-zA-Z@]+|[^])/g, " ").replace(/[\d.]\s*(em|ex|mu|pt|px|mm|cm|in|bp|pc|dd|cc|nd|nc|sp)(?![a-z])/g, " ")
    .match(/\p{L}{2,}/gu) || [];
  return words.every((w) => shown.includes(w)) ? tex : shown;
}
function atomText(el, sight) {
  if (el.tagName === "BR") return "\n";
  if (typeof el.mdSrc === "string") return el.mdSrc.replace(/^[ \t]*(%%|acc(Title|Descr)\b).*\n?/gm, "");
  const d = el.classList.contains("math-inline") ? "$" : "$$";
  return d + (typeof el.mdTex === "string" ? texOf(el, sight) : visibleText(el, sight)) + d;
}

// ---------- pieces ----------
// Every piece of text in the article, in order: { n: text node, formula, diagram or line break, atom, a, b: the source
// lines it is on (NaN: unknown), el: the element to mark if the passage itself can't be }. Text directly in a list item
// is on the lines before the lists in it; raw HTML is on the lines between the blocks around it.
// first: the first line that is shown (after hidden front matter), total: how many lines the text has.
export function readArticle(article, first, total) {
  const pieces = [];
  function open(el, a, b) { return { el, a, b, from: a, waiting: [] }; }
  function put(n, atom, block) {
    const p = { n, atom, a: block.from, b: block.b, el: block.el || n.parentElement, block };
    pieces.push(p); block.waiting.push(p);
  }
  function until(block, line) {
    for (const p of block.waiting) p.b = line;
    block.waiting.length = 0;
  }
  (function visit(parent, block) {
    for (let n = parent.firstChild; n; n = n.nextSibling) {
      if (n.nodeType === 3) { if (n.data) put(n, false, block); continue; }
      if (n.nodeType !== 1 || SKIP.test(n.tagName) || n.classList.contains("footnote-backref")) continue;
      const lines = n.mdLines, inner = lines ? open(n, ...lines) : block, atom = n.tagName === "BR" || n.matches(ATOM);
      if (lines) until(block, lines[0]);
      if (atom) put(n, true, inner); else visit(n, inner);
      if (lines) block.from = lines[1];
    }
  })(article, open(null, first, total));
  for (const p of pieces) {   // blocks out of order (footnotes are drawn at the end): all lines of the block, if there is one
    if (p.b <= p.a) [p.a, p.b] = p.block.el ? [p.block.a, p.block.b] : [NaN, NaN];
    delete p.block;
  }
  return pieces;
}
// The first number below n that passes a test which all after it pass too; n if there is none.
function firstOf(n, test) {
  let lo = 0, hi = n;
  while (lo < hi) { const m = (lo + hi) >> 1; if (test(m)) hi = m; else lo = m + 1; }
  return lo;
}
// A function that gives the pieces on some lines, and those of unknown lines among them. Neighbours on the same lines are
// looked at together: a large file has 100,000 pieces and 200 comments.
function byLines(pieces) {
  const runs = [];
  pieces.forEach((p, i) => {
    const last = runs[runs.length - 1];
    if (last && last.a === p.a && last.b === p.b) last.to = i + 1; else runs.push({ a: p.a, b: p.b, from: i, to: i + 1 });
  });
  // Most runs end before the line or begin after it. until[i]: the last line of the runs up to i, from[i]: the first of
  // those from i on, both in order (NaN: unknown, never compares), so the search can begin close to the passage.
  const until = new Float64Array(runs.length), from = new Float64Array(runs.length);
  for (let i = 0, last = -Infinity; i < runs.length; i++) until[i] = last = runs[i].b > last ? runs[i].b : last;
  for (let i = runs.length - 1, first = Infinity; i >= 0; i--) from[i] = first = runs[i].a < first ? runs[i].a : first;
  return (line, end) => {
    let i = firstOf(runs.length, (n) => until[n] > line), j = firstOf(runs.length, (n) => from[n] >= end);
    const out = [], on = (r) => r.a < end && r.b > line;
    while (i < j && !on(runs[i])) i++;
    while (j > i && !on(runs[j - 1])) j--;
    for (; i < j; i++) if (on(runs[i]) || runs[i].a !== runs[i].a) for (let k = runs[i].from; k < runs[i].to; k++) out.push(pieces[k]);
    return out;
  };
}
// The pieces a range touches. By halves: the browser counts all blocks before one to compare it.
function within(range, pieces) {
  const first = (test) => firstOf(pieces.length, (i) => test(pieces[i].n));
  return pieces.slice(first((n) => range.comparePoint(n, n.nodeType === 3 ? n.length : n.childNodes.length) >= 0), first((n) => range.comparePoint(n, 0) > 0));
}

// The text of pieces without white space, and where each starts in it. how: 0 = what can be seen, with what is in a
// <details>; 1 = without that; 2 = also letters in the colour behind them, which can be read in the other theme.
function textOf(pieces, sight, how) {
  const t = { s: "", at: [], ps: [] };
  for (const p of pieces) {
    if (t.s.length > ROOM) break;
    const x = sight.look(p.atom ? p.n : p.n.parentElement);
    if (!(x.seen || (how === 2 && x.faint)) || (how === 1 && shut(p.n, sight.article))) continue;
    const s = bare(p.atom ? atomText(p.n, sight) : p.n.data);
    if (s) { t.at.push(t.s.length); t.ps.push(p); t.s += s; }
  }
  return t;
}
function places(s, quote) {
  const out = [];
  for (let i = s.indexOf(quote); quote && i >= 0 && out.length < 1000; i = s.indexOf(quote, i + 1)) out.push(i);
  return out;
}
function rangeOf(t, from, to) {   // characters of textOf() as a range of the document
  const r = document.createRange();
  function spot(i, end) {
    let lo = 0, hi = t.at.length;
    while (hi - lo > 1) { const m = (lo + hi) >> 1; if (t.at[m] > i) hi = m; else lo = m; }
    const p = t.ps[lo];
    if (p.atom) return end ? r.setEndAfter(p.n) : r.setStartBefore(p.n);
    let o = 0;
    for (i -= t.at[lo]; i > 0 || /\s/.test(p.n.data[o]); o++) if (/\S/.test(p.n.data[o])) i--;
    return end ? r.setEnd(p.n, o + 1) : r.setStart(p.n, o);
  }
  spot(from, false); spot(to - 1, true);
  return r;
}

// A function that finds the passages of comments in the article: { range, els: the blocks it is in }, or null if it is
// drawn nowhere. range is null if the quote isn't there exactly once more (edited since): then only the blocks are known.
export function finder(article, pieces) {
  const sight = new Sight(article), between = byLines(pieces);
  return ({ line, end, quote, nth, of }) => {
    const mine = between(line, end), q = bare(quote);
    if (!mine.length) return null;
    for (const how of [0, 1, 2]) {
      const t = textOf(mine, sight, how), at = places(t.s, q);
      if (at.length && at.length === of) return { range: rangeOf(t, at[nth] ?? at[0], (at[nth] ?? at[0]) + q.length), els: [] };
    }
    return { range: null, els: [...new Set(mine.filter((p) => p.atom ? p.n.tagName !== "BR" : /\S/.test(p.n.data)).map((p) => p.el))].filter((el) => el !== article) };
  };
}

// The pieces as the reader sees them: a line for each block, a tab between table cells.
function join(parts, article) {
  let s = "", was = null;
  for (const { p, t: text } of parts) {
    let el = p.atom ? p.n : p.n.parentElement, t = text;
    if (p.n.tagName === "BR") { s += "\n"; continue; }
    while (el !== article && !BLOCK.test(el.tagName)) el = el.parentElement;
    if (el !== was) {
      if (!/\S/.test(t)) continue;   // the line breaks between two blocks
      if (was) s = s.trimEnd() + (/^T[DH]$/.test(el.tagName) && el.parentElement === was.parentElement ? "\t" : "\n");
      was = el;
    }
    if (!p.atom && !el.closest("pre")) { t = t.replace(/\s+/g, " "); if (!s || /\s$/.test(s)) t = t.replace(/^ /, ""); }
    s += t;
  }
  return s.trim();
}

// { line, end, quote, nth, of } for a selected range of the article; of is 0 if it isn't clear which one it is. null: no visible text; false: nobody can tell
// which lines it is on.
export function pickPassage(article, range, pieces) {
  const sight = new Sight(article);
  const cut = (p) => p.atom ? atomText(p.n, sight)
    : p.n.data.slice(p.n === range.startContainer ? range.startOffset : 0, p.n === range.endContainer ? range.endOffset : undefined);
  const shown = (p) => sight.look(p.atom ? p.n : p.n.parentElement).seen && sight.laid(p.n);
  const mine = within(range, pieces), solid = (p) => /\S/.test(cut(p)) && shown(p);
  const i = mine.findIndex(solid);
  if (i < 0) return null;
  let j = mine.length - 1;
  while (!solid(mine[j])) j--;
  const parts = [];
  for (let k = i, size = 0; k <= j && size < 2 * QUOTE_CHARS; k++) {
    const t = cut(mine[k]);
    if (t && (mine[k].n.tagName === "BR" || shown(mine[k]))) { parts.push({ p: mine[k], t }); size += t.length; }
  }
  const line = Math.min(mine[i].a, mine[j].a), end = Math.max(mine[i].b, mine[j].b);
  if (line !== line || end !== end) return false;
  const quote = join(parts, article).slice(0, QUOTE_CHARS).replace(/[\ud800-\udbff]$/, "").trim();
  const t = textOf(byLines(pieces)(line, end), sight, 0), at = places(t.s, bare(quote)), first = t.ps.indexOf(mine[i]);
  const start = first < 0 ? 0 : t.at[first] + (mine[i].atom ? 0 : bare(mine[i].n.data.slice(0, mine[i].n === range.startContainer ? range.startOffset : 0)).length);
  const nth = at.length > 1 ? at.indexOf(start) : 0;
  return { line, end, quote, nth: Math.max(nth, 0), of: nth < 0 ? 0 : Math.max(at.length, 1) };
}
