// Searching the text of the files in a folder, by the same rules as the desktop's FolderSearch. Pure: runs in Node
// tests; app.js gives it the functions that list and read, foldersearch-ui.js shows what it finds.
import { editorText } from "./diskcheck.js";
import { isMarkdownName } from "./render.js";

// The search ends early at these, and says so. bytes: larger files are skipped. fileLines: lines listed of one file.
export const LIMITS = { files: 20000, folders: 5000, bytes: 10_000_000, lines: 10000, fileLines: 100 };
const AHEAD = 3;          // files asked for at once (see run)
const PIECE = 200_000;    // characters searched before the page gets a turn
const TURN_MS = 8;
const HITS = 100;         // matches marked in one line
const GAPS = /[\s\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]+/g;   // with the signs that turn text around

// Compares text without case, like Python's casefold: "STRASSE" finds "Straße". Never makes a text shorter, and gives a
// letter the same result everywhere (toLowerCase alone has another sigma at the end of a word).
const fold = (s) => s.toLowerCase().toUpperCase().toLowerCase().replace(/ς/g, "σ");
const amount = (n, one, many = one + "s") => `${n.toLocaleString("en")} ${n === 1 ? one : many}`;

function newlines(text, from, to) {
  let n = 0;
  for (let i = text.indexOf("\n", from); i >= 0 && i < to; i = text.indexOf("\n", i + 1)) n++;
  return n;
}

// Where matches in the folded line are in the line itself, in which ß is one letter and not two.
function places(line, hits, size) {
  const out = [];
  let h = 0, start = -1, at = 0, folded = 0;
  for (const c of line) {
    const next = folded + (c < "\x80" ? 1 : fold(c).length);
    for (; h < hits.length; h++, start = -1) {
      if (start < 0 && hits[h] < next) start = at;
      if (start < 0 || hits[h] + size > next) break;
      if (!out.length || start >= out[out.length - 1][1]) out.push([start, at + c.length]);
    }
    if (h === hits.length) break;
    at += c.length;
    folded = next;
  }
  return out;
}

// A line for a narrow list, from shortly before its first match on: [text, match, text, match, … text].
export function shortLine(line, hits, before = 16, size = 200) {
  const start = hits[0][0], low = (i) => /[\udc00-\udfff]/.test(line[i] || "") && /[\ud800-\udbff]/.test(line[i - 1] || "");
  let first = Math.min(line.length - line.trimStart().length, start), dots = "";
  if (start - first > before) {
    first = start - before;
    const space = line.slice(first, start).indexOf(" ");
    first += space >= 0 ? space + 1 : low(first) ? 1 : 0;
    dots = "…";
  }
  let last = Math.max(first + size, hits[0][1]), at = first;
  if (low(last)) last--;   // not half an emoji
  const parts = [];
  for (const [a, b] of hits) {
    if (b > last) break;
    parts.push(line.slice(at, a), line.slice(a, b));
    at = b;
  }
  parts.push(line.slice(at, last));
  const n = parts.length - 1, out = parts.map((s) => s.replace(GAPS, " "));
  out[0] = dots + out[0].trimStart();
  out[n] = out[n].trimEnd() + (last < line.trimEnd().length ? "…" : "");
  return out;
}

// Looks for one line of plain text: { count: matches in the text, lines: [{ line (0-based), parts (see shortLine), match }] of
// the first `limit` lines with one, more: whether there are more such lines }. Yields between pieces of a long text.
function* searching(text, query, limit) {
  const needle = fold(query), lines = [];
  let count = 0, more = false, number = 0;
  for (let from = 0; needle && from < text.length;) {
    const to = text.length - from > PIECE ? text.indexOf("\n", from + PIECE) + 1 || text.length : text.length;
    const piece = text.slice(from, to), folded = fold(piece), top = number;
    let split = null, counted = 0, at = folded.indexOf(needle);
    while (at >= 0) {
      const start = folded.lastIndexOf("\n", at) + 1, stop = folded.indexOf("\n", at), end = stop < 0 ? folded.length : stop, hits = [];
      number += newlines(folded, counted, start);
      counted = start;
      for (; at >= 0 && at < end; at = folded.indexOf(needle, at + needle.length)) {
        count++;
        if (hits.length < HITS) hits.push(at - start);
      }
      if (lines.length >= limit) { more = true; continue; }
      let line, found;
      if (folded.length === piece.length) {   // no letter grew, so every one kept its place
        line = piece.slice(start, end);
        found = hits.map((a) => [a, a + needle.length]);
      } else {
        line = (split ||= piece.split("\n"))[number - top];
        found = places(line, hits, needle.length);
      }
      lines.push({ line: number, parts: shortLine(line, found), match: line.slice(...found[0]) });
    }
    number += newlines(folded, counted, folded.length);
    from = to;
    if (from < text.length) yield;
  }
  return { count, lines, more };
}

export function searchText(text, query, limit = Infinity) {
  const work = searching(text, query, limit);
  for (;;) {
    const { done, value } = work.next();
    if (done) return value;
  }
}

// Where a line that was found is now that the text may have changed: the same line, else the nearest one that reads the
// same, else the nearest one with a match. Null: there is no match any more.
export function locateLine(text, query, found) {
  const reads = (row) => row.parts.join(""), was = reads(found);
  const line = text.split("\n", found.line + 1)[found.line];
  if (line !== undefined && searchText(line, query).lines.some((row) => reads(row) === was)) return found;
  let best = null, score = Infinity;
  for (const row of searchText(text, query).lines) {
    const s = Math.abs(row.line - found.line) + (reads(row) === was ? 0 : 1e9);
    if (s < score) { best = row; score = s; }
  }
  return best;
}

// One search in the files below a folder, in the order the folder browser shows them. No page here.
export class FolderSearch {
  // path: the folder, from the root of the tree. list({ path, id }) gives { name, dir, size, id } entries, read({ path, id })
  // the text of a file; id is what the entry had. own(path): text to look into instead of the file (unsaved edits), or null.
  constructor(query, { path = [], list, read, own = () => null, limits = {} }) {
    Object.assign(this, { query, path, list, readFile: read, own, limits: { ...LIMITS, ...limits } });
    this.files = this.skipped = this.closed = this.matched = this.matches = this.lines = 0;
    this.stopped = "";    // why it ended early
    this.failed = "";     // the folder itself can't be read
    this.done = this.cancelled = false;
    this.found = [];      // { path, count, lines, more } of files with a match; whoever shows them takes them out
    this.held = null;
    this.turn = 0;
  }

  async run(changed = () => {}) {
    const reading = [];
    const full = () => this.cancelled || this.lines >= this.limits.lines;
    const look = async () => {
      const { file, text } = reading.shift();
      await this.look(file, await text);
      if (!this.cancelled) changed();
    };
    try {
      let asked = 0;
      for await (const file of this.paths(changed)) {
        if (full()) break;
        if (asked++ >= this.limits.files) { this.stopped = `Stopped after ${amount(this.limits.files, "file")}`; break; }
        // The plugin reads one file at a time. Having the next ones wait there saves the way through the bridge in
        // between; more of them would only hold up a file the user opens.
        reading.push({ file, text: this.read(file) });
        if (reading.length >= AHEAD) await look();
      }
      while (reading.length && !full()) await look();
      if (this.lines >= this.limits.lines) this.stopped = `Stopped at ${amount(this.limits.lines, "line")}`;
    } catch (e) { this.failed = (e && e.message) || String(e); }
    this.done = true;
    if (!this.cancelled) changed();
  }

  stop() { this.cancelled = true; this.go(); }
  // Waits, for example while a file that was found is open, and goes on.
  hold() { this.held ||= new Promise((go) => { this.release = go; }); }
  go() { if (this.held) { this.held = null; this.release(); } }

  // Gives the page its turn.
  async breathe() {
    if (performance.now() - this.turn > TURN_MS) {
      await new Promise((ok) => setTimeout(ok));
      this.turn = performance.now();
    }
    while (this.held) await this.held;
  }

  async *paths(changed) {
    const pending = [{ path: this.path, dir: true }], seen = new Set();
    let folders = 0;
    while (pending.length && !this.cancelled) {
      const at = pending.pop();
      if (!at.dir) { yield at; continue; }
      if (at.id !== undefined && seen.has(at.id)) continue;   // some storage apps show a folder in several places
      seen.add(at.id);
      if (folders++ >= this.limits.folders) { this.stopped = `Stopped after ${amount(this.limits.folders, "folder")}`; return; }
      await this.breathe();
      if (this.cancelled) return;
      let entries;
      try { entries = await this.list({ path: at.path, id: at.id }); }
      catch (e) {
        if (at.path === this.path) throw e;
        this.closed++;
        continue;
      }
      changed();
      for (const { name, dir, size, id } of [...entries].reverse()) {
        if (name.startsWith(".") || name === "node_modules" || !(dir || isMarkdownName(name))) continue;
        pending.push({ path: [...at.path, name], dir, size, id });
      }
    }
  }

  // The text of a file, or null if it can't be read, is too large or isn't text.
  async read({ path, id, size }) {
    try {
      const mine = this.own(path);
      if (typeof mine === "string") return mine;
      if (size > this.limits.bytes) return null;
      const text = await this.readFile({ path, id });
      return text.length > this.limits.bytes || text.includes("\0") ? null : editorText(text);
    } catch { return null; }
  }

  async look({ path }, text) {
    if (this.cancelled) return;
    this.files++;
    if (text === null) { this.skipped++; return this.breathe(); }
    const work = searching(text, this.query, Math.min(this.limits.fileLines, this.limits.lines - this.lines));
    let step;
    do {
      step = work.next();
      await this.breathe();
      if (this.cancelled) return;
    } while (!step.done);
    const { count, lines, more } = step.value;
    if (!count) return;
    this.matched++;
    this.matches += count;
    this.lines += lines.length;
    this.found.push({ path, count, lines, more });
  }

  status() {
    const files = amount(this.files, "file");
    const found = this.matches ? `${amount(this.matches, "match", "matches")} in ${this.matched.toLocaleString("en")} of ${files}` : "";
    if (!this.done) return `Searching… ${found || files}`;
    if (this.failed) return `This folder can't be read: ${this.failed}`;
    const out = [found || (this.files ? `Nothing found in ${files}` : "No Markdown files here")];
    if (this.stopped) out.push(this.stopped);
    if (this.skipped) out.push(`${amount(this.skipped, "file")} could not be read or ${this.skipped === 1 ? "is" : "are"} too large`);
    if (this.closed) out.push(`${amount(this.closed, "folder")} could not be opened`);
    return out.join(". ") + ".";
  }
}
