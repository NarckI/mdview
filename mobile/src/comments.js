// Comments on passages, like the desktop's (see "comments on passages" in src/mdview): what is kept of one, where its
// passage is in a new version of the text, and the prompt for the AI that wrote the file. Pure: runs in Node tests.
// Which lines were selected: passages.js; buttons and sheets: comments-ui.js.
//
// c = { id, line, end, quote, note, ... }: line and end are source lines (0-based, end not included), quote is the
// passage as it was shown. nth, of: which one, if the quote is in the passage more than once, and how often it is
// (0: not known, then only its blocks are marked).
// To find it again: source (its Markdown), more (lines after the ones in source), now (its Markdown today, if it was
// edited since), before and after (the lines around it, nearest first), copy and copies (which of how many equal
// passages). stale: it isn't in the text any more, line and end are its last place.
import { boxIn } from "./ticks.js";

export const MAX_COMMENTS = 200;   // per file; a new one is refused, never an old one dropped
export const NOTE_CHARS = 10000;
export const QUOTE_CHARS = 20000;
const SOURCE_CHARS = 8000, LINE_CHARS = 1000;
const QUOTE_SHOWN = 600;     // longer quotes are shortened in the prompt
const AROUND = 3;            // lines remembered on each side, and at most
const AROUND_COPY = 20;      // of a passage that is there more than once, until two of them are the only ones of their kind
const FAR = 80;              // lines looked through for them
const KEY_CHARS = 200;
const SAYS_MUCH = 20;        // letters in a passage that nobody writes a second time by chance
const CLOSE = 0.45;          // how similar an edited passage must be if all lines around it are as they were,
const CLOSE_PART = 0.6;      // and a part of what is there now
const MAX_COMPARE = 5000;    // equal passages (or their lines) looked at for one comment

const count = (v) => Number.isSafeInteger(v) && v >= 0;
const str = (v) => typeof v === "string" ? v : "";
const LONE = /[\ud800-\udfff]/gu;   // half an emoji
// Without control characters: in a terminal an escape sequence could end the paste and run the rest.
export const cleanText = (s) => s.replace(/\r\n|[\r\x0b\x0c\x85\u2028\u2029]/g, "\n")
  .replace(/[\0-\x08\x0e-\x1f\x7f-\x9f]/g, "").replace(LONE, "\ufffd");
const trimEnd = (s) => s.replace(/[^\S\ufeff]+$/, "");   // like Python's rstrip()

// Ticked or not, it is the same task, also behind the "> " of a quote or the label of a footnote, which stay in a line.
function unticked(line) {
  const at = /\[[xX]\]/.test(line) ? boxIn(line) : -1;
  return at < 0 ? line : line.slice(0, at) + " " + line.slice(at + 1);
}
// A line without what reformatting changes: indentation, list marker, check box, number, padding of table cells.
function plainLine(line) {
  line = unticked(line.slice(0, LINE_CHARS).trim());
  const first = line[0];
  if (first === "|") return /^[|:\- \t]+$/.test(line) ? "|---|" : line.replace(/^\|+|\|+$/g, "").split("|").map((x) => x.trim()).join(" | ");
  if (first === "#") return line.replace(/^(#{1,6}[ \t]+)\d{1,9}[.)][ \t]+(?=\S)/, "$1");
  return line.replace(/^(?:[-*+]|\d{1,9}[.)])[ \t]+(?:\[[ xX]\][ \t]+)?(?=\S)/, "");
}
const keyOf = (line) => plainLine(line).slice(0, KEY_CHARS).trimEnd();
const headingLevel = (key) => (/^#{1,6}(?=[ \t])/.exec(key) || [""])[0].length;
const wordsOf = (text) => text.toLowerCase().match(/[\p{L}\p{N}_]+/gu) || [];

// 0 to 1 for two lists of words: the most of what they share at both ends (typing), as words (rewriting) and, for short
// ones, as pairs of letters.
function similarity(a, b) {
  if (!a.length || !b.length) return 0;
  const x = a.join(" "), y = b.join(" "), least = Math.min(x.length, y.length);
  let start = 0, end = 0;
  while (start < least && x[start] === y[start]) start++;
  while (end < least - start && x[x.length - 1 - end] === y[y.length - 1 - end]) end++;
  const shared = (p, q) => {
    const have = new Map();
    let n = 0;
    for (const k of p) have.set(k, (have.get(k) || 0) + 1);
    for (const k of q) if (have.get(k) > 0) { have.set(k, have.get(k) - 1); n++; }
    return 2 * n / Math.max(p.length + q.length, 1);
  };
  const pairs = (s) => Array.from({ length: s.length - 1 }, (_, i) => s.slice(i, i + 2));
  const best = Math.max(2 * (start + end) / (x.length + y.length), shared(a, b));
  return Math.min(a.length, b.length) < 8 && x.length + y.length < 2000 ? Math.max(best, shared(pairs(x), pairs(y))) : best;
}

// Finds passages in one version of the text. A comment on the wrong passage is worse than a stale one, so this only
// takes a place if nothing else can be meant. It is stricter than the desktop's PassageFinder: an edited passage is only
// found between the lines that were around it.
class Finder {
  constructor(text) {
    this.lines = text.split("\n");
    this.keys = this.lines.map(keyOf);
    this.where = new Map();   // key: its lines
    this.keys.forEach((key, n) => {
      const at = this.where.get(key);
      if (at) at.push(n); else this.where.set(key, [n]);
    });
  }
  at(key) { return this.where.get(key) || []; }

  // The nearest lines before a and from b on.
  around(a, b, copies) {
    const collect = (n, step) => {
      const out = [];
      for (let i = 0, sure = 0; i < FAR && n >= 0 && n < this.keys.length; i++, n += step) {
        const key = this.keys[n];
        if (!key) continue;
        out.push(key);
        if (this.at(key).length === 1) sure++;
        if (out.length >= AROUND && (copies < 2 || sure >= 2 || out.length >= AROUND_COPY)) break;
      }
      return out;
    };
    return [collect(a - 1, -1), collect(b, 1)];
  }
  // Whether these are the lines next to n, in this order. Fewer than AROUND: the text began or ended there.
  beside(keys, n, step) {
    let i = 0;
    for (let k = 0; k < FAR && n >= 0 && n < this.keys.length; k++, n += step) {
      if (!this.keys[n]) continue;
      if (i === keys.length) return keys.length >= AROUND;
      if (this.keys[n] !== keys[i]) return false;
      if (++i === keys.length && i >= AROUND) return true;
    }
    return i === keys.length;
  }
  // The same, or at least the nearest one is there and nowhere else.
  touches(keys, n, step) {
    if (this.beside(keys, n, step)) return true;
    for (let k = 0; k < FAR && !this.keys[n] && n >= 0 && n < this.keys.length; k++) n += step;
    return keys.length > 0 && this.keys[n] === keys[0] && this.at(keys[0]).length === 1;
  }
  unmoved(c, a, b) { return this.beside(c.before, a - 1, -1) && this.beside(c.after, b, 1); }

  same(a, source) {
    return a >= 0 && a + source.length <= this.lines.length && source.every((line, k) => this.keys[a + k] === line.slice(0, KEY_CHARS).trimEnd() &&
      (line.length < KEY_CHARS || plainLine(this.lines[a + k]) === line));
  }
  // { starts: where these lines are, n: how often }. Too many to look at all of them: no starts.
  exact(text) {
    const source = text.split("\n").map(plainLine);
    let best = null, k = 0;
    source.slice(0, 300).forEach((line, i) => {
      const at = line && this.at(line.slice(0, KEY_CHARS).trimEnd());
      if (at && (!best || at.length < best.length)) { best = at; k = i; }
    });
    if (!best) return { starts: [], n: 0 };
    if (best.length > MAX_COMPARE || best.length * source.length > 20 * MAX_COMPARE) return { starts: [], n: best.length };
    const starts = best.map((n) => n - k).filter((a) => this.same(a, source));
    return { starts, n: starts.length };
  }

  // The comment with its passage at the lines a to b.
  placed(c, a, b) {
    let kept = a;
    for (let size = 0; kept < b && (kept === a || size + this.lines[kept].slice(0, LINE_CHARS).length < SOURCE_CHARS); kept++)
      size += this.lines[kept].slice(0, LINE_CHARS).length + 1;
    const source = this.lines.slice(a, kept).map((l) => l.slice(0, LINE_CHARS)).join("\n");
    c = { ...c, line: a, end: b, stale: false };
    if (c.source === undefined) Object.assign(c, { source, more: b - kept, now: "" });
    else c.now = c.more || source.replace(/[ \t]+$/gm, "") === c.source.replace(/[ \t]+$/gm, "") ? "" : source;
    const { starts, n } = this.exact(source);
    const others = c.now && plain(c.now) !== plain(c.source) ? this.exact(c.source).n : 0;   // equal ones that weren't edited
    c.copy = Math.max(starts.indexOf(a), 0);
    c.copies = Math.max(n + others, 1);
    [c.before, c.after] = this.around(a, b, c.copies);
    return c;
  }

  // Whether a is below the heading the passage was below, with the same lines in between, and there is one such heading.
  underItsHeading(c, own, a) {
    const near = this.around(a, a, 2)[0];
    for (let i = 0; i < c.before.length; i++) {
      if (c.before[i] !== near[i]) return false;
      const level = headingLevel(near[i]);
      if (level && (!own || level < own)) return this.at(near[i]).length === 1;
    }
    return false;
  }

  // Where the text of the passage is now; null: nowhere; -1: somewhere, but maybe not as this passage.
  equal(c, text) {
    const { starts, n } = this.exact(text), size = text.split("\n").length + c.more;
    if (!n) return null;
    if (n === c.copies && n === starts.length && this.unmoved(c, starts[c.copy], starts[c.copy] + size)) return starts[c.copy];
    const whole = [];
    for (const a of starts) if (this.unmoved(c, a, a + size) && whole.push(a) > 1) return -1;
    if (whole.length) return whole[0];
    if (n === 1 && c.copies === 1) {
      const [a] = starts, near = this.around(a, a + size, 1);
      const fit = c.before.filter((k) => near[0].includes(k)).length + c.after.filter((k) => near[1].includes(k)).length;
      const next = this.beside(c.before, a - 1, -1) || this.beside(c.after, a + size, 1);
      return next || wordsOf(text).join(" ").length >= SAYS_MUCH || (fit && fit * 2 >= c.before.length + c.after.length) ? a : -1;
    }
    const own = headingLevel(keyOf(text)), below = starts.filter((a) => this.underItsHeading(c, own, a));
    return below.length === 1 ? below[0] : -1;
  }

  // [first line, end] of what is now between the lines that were around the passage, if it is similar.
  edited(c) {
    const from = c.before.length ? this.at(c.before[0]).map((n) => n + 1) : [0];
    if (c.more || from.length > MAX_COMPARE) return null;
    const room = 3 * c.source.split("\n").length + 60, total = this.lines.length, gaps = [];
    for (const p of from) {
      let a = p;
      while (a < total && !this.keys[a]) a++;
      if (a >= total || !this.touches(c.before, p - 1, -1) || this.touches(c.after, a, 1)) continue;   // nothing in between
      for (let b = a + 1; b <= Math.min(a + room, total); b++) {
        if (b < total ? !this.keys[b] : c.after.length) continue;
        if (this.touches(c.after, b, 1)) { gaps.push([a, b]); break; }
      }
    }
    if (gaps.length !== 1) return null;
    const filled = [], own = c.source.split("\n").map(keyOf), known = wordsOf(c.source), size = own.filter(Boolean).length;
    for (let n = gaps[0][0]; n < gaps[0][1]; n++) if (this.keys[n]) filled.push(n);
    if (filled.some((n) => !own.includes(this.keys[n]) && (c.before.includes(this.keys[n]) || c.after.includes(this.keys[n])))) return null;   // was there before
    const words = filled.map((n) => wordsOf(this.lines[n].slice(0, LINE_CHARS)));
    let best = [similarity(known, words.flat()), 0, filled.length];
    const parts = [];
    if (filled.length > size && filled.length <= 40 && size <= 10)   // something new is next to it
      for (let i = 0; i + size <= filled.length; i++) parts.push([similarity(known, words.slice(i, i + size).flat()), i, i + size]);
    parts.sort((x, y) => y[0] - x[0]);
    if (parts.length && parts[0][0] >= CLOSE_PART && parts[0][0] > best[0]) {
      best = parts[0];
      if (parts.some(([alike, i, j]) => alike > best[0] - 0.1 && (i >= best[2] || j <= best[1]))) return null;   // which one?
    }
    return best[0] >= CLOSE ? [filled[best[1]], filled[best[2] - 1] + 1] : null;
  }

  find(c) {
    const text = c.now || c.source, texts = plain(text) === plain(c.source) ? [text] : [text, c.source];
    if (!c.source.trim()) return null;
    const size = (t) => t.split("\n").length + c.more;
    if (this.same(c.line, text.split("\n").map(plainLine)) && this.unmoved(c, c.line, c.line + size(text))) return [c.line, c.line + size(text)];
    let left = 0;
    for (const t of texts) {   // as it was edited earlier, or as it was when it was commented
      const a = this.equal(c, t);
      if (a !== null && a >= 0) return [a, Math.min(a + size(t), this.lines.length)];
      left += this.exact(t).n;
    }
    return left < c.copies ? this.edited(c) : null;   // else it is still there, but where?
  }
}
const plain = (text) => text.split("\n").map(plainLine).join("\n");

// The comments with their lines in a new version of the text. One whose passage is gone becomes stale, and normal again
// when the passage comes back.
export function followComments(comments, text) {
  if (!comments.length) return comments;
  const finder = new Finder(text);
  return comments.map((c) => {
    const place = finder.find(c);
    return place ? finder.placed(c, ...place) : { ...c, stale: true };
  });
}

// A comment on the lines line to end of the text, or null if there is nothing but blank lines.
export function makeComment({ line, end, quote, nth = 0, of = 1, note = "" }, text) {
  const finder = new Finder(text), { keys } = finder;
  let a = Math.max(line, 0), b = Math.min(end, keys.length);
  while (b > a && !keys[b - 1]) b--;
  while (a < b && !keys[a]) a++;
  return a < b ? finder.placed({ id: 0, line: a, end: b, quote, note, nth, of }, a, b) : null;
}

// ---------- kept on the phone ----------
// A stored comment, checked; null if there is nothing to show. A draft can be a new comment (id 0).
export function validComment(raw, draft = false) {
  if (!raw || typeof raw !== "object" || !count(raw.line) || !count(raw.end) || raw.end <= raw.line) return null;
  if (!(count(raw.id) && (raw.id || draft)) || !str(raw.note).trim()) return null;
  const keys = (v) => Array.isArray(v) ? v.filter((k) => typeof k === "string").slice(0, AROUND_COPY).map(unticked) : [];   // up to 1.39 they were kept with their tick
  const copies = Math.max(count(raw.copies) ? raw.copies : 1, 1), of = count(raw.of) ? raw.of : 1;
  return { id: raw.id, line: raw.line, end: raw.end, quote: str(raw.quote), note: raw.note, nth: count(raw.nth) ? raw.nth : 0, of,
    source: str(raw.source), more: count(raw.more) ? raw.more : 0, now: str(raw.now), before: keys(raw.before), after: keys(raw.after),
    copy: Math.min(count(raw.copy) ? raw.copy : 0, copies - 1), copies, stale: raw.stale === true };
}
// [comments, entries that can't be used] of a stored list; null: it can't be read at all.
export function readComments(json) {
  let rows;
  try { rows = JSON.parse(json || "[]"); } catch { return null; }
  if (!Array.isArray(rows)) return null;
  const good = [], bad = [], ids = new Set();
  for (const raw of rows) {
    const c = validComment(raw);
    if (c && !ids.has(c.id)) { ids.add(c.id); good.push(c); } else bad.push(raw);
  }
  return [good, bad];
}
export const nextId = (comments) => comments.reduce((n, c) => Math.max(n, c.id), 0) + 1;

// ---------- the prompt ----------
function codeSpan(s) {
  const ticks = "`".repeat((s.match(/`+/g) || []).reduce((n, m) => Math.max(n, m.length), 0) + 1);
  const pad = s.startsWith("`") || s.endsWith("`") ? " " : "";
  return ticks + pad + s + pad + ticks;
}
function shorten(quote) {
  const all = Array.from(quote);   // characters, not halves of them
  if (all.length <= QUOTE_SHOWN) return quote;
  const head = trimEnd(all.slice(0, QUOTE_SHOWN / 2).join("").replace(/(?<=\s)\S{1,40}$/u, ""));   // not in the middle of a word
  const tail = all.slice(-QUOTE_SHOWN / 3).join("").replace(/^\S{1,40}(?=\s)/u, "").trimStart();
  return head + " [...] " + tail;
}
function splitLines(s) {
  const lines = s.split("\n");
  if (!lines[lines.length - 1]) lines.pop();
  return lines;
}
// All comments as one Markdown text for an AI agent, exactly as the desktop's comments_prompt() writes it: quotes, notes
// and the file name can't be mistaken for anything else.
export function commentsPrompt(name, comments, dirty = false) {
  if (!comments.length) return "";
  const escapes = { "\t": "\\t", "\n": "\\n", "\r": "\\r" };
  name = name.replace(/[\0-\x1f\x7f-\x9f\u2028\u2029\ud800-\udfff]/gu, (ch) => {
    const n = ch.charCodeAt(0);
    return escapes[ch] || (n < 256 ? "\\x" + n.toString(16).padStart(2, "0") : "\\u" + n.toString(16));
  });
  const out = [`Please address these comments on ${codeSpan(name)}:`];
  if (dirty) out.push("", "(The line numbers include edits that aren't saved to the file yet.)");
  [...comments].sort((a, b) => a.line - b.line || a.end - b.end || a.id - b.id).forEach((c, i) => {
    const number = `${i + 1}. `, where = c.end - c.line > 1 ? `Lines ${c.line + 1}-${c.end}` : `Line ${c.line + 1}`;
    // Unicode has characters without a shape, which can spell a whole sentence for a model.
    const seen = cleanText(c.quote).replace(/[\u200b\u2060-\u2064\u202a-\u202e\u2066-\u206f\ufeff\u{e0000}-\u{e0fff}]/gu, "").replace(/^\n+|\n+$/g, "");
    const quote = splitLines(shorten(seen)).map((l) => "> " + l), note = splitLines(cleanText(c.note));
    if (note.length && /^[^\S\ufeff]*>/.test(note[0])) note.unshift("Comment:");
    out.push("", number + where + (c.stale ? " (this passage has changed since the comment was written)" : "") + ":");
    for (const line of [...quote, ...(quote.length ? [""] : []), ...note]) out.push(trimEnd(" ".repeat(number.length) + line));
  });
  return out.join("\n") + "\n";
}
