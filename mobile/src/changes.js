// What changed since a file was last read: the desktop's rules (Changes, line_steps, track_changes, change_ranges and
// ReadingDoc in src/mdview), so both mark the same lines. Pure: runs in Node tests; changemarks.js draws the marks.
// Of a file only a short hash per line is kept, never its text.
export const DIFF_AREA = 20000;    // old lines x new lines that are compared line by line at once
export const SEEN = {              // localStorage holds about 5 million characters, and drafts need them more
  files: 200,                      // files remembered; the ones not read for longest go first
  lines: 50000,                    // longer files aren't remembered
  chars: 300000,                   // for all of them together, two for each line
};

// Python's str.rstrip: not the same characters as trimEnd.
const isSpace = (c) => c === 32 || (c >= 9 && c <= 13) || (c >= 28 && c <= 31) || c === 0x85 || (c >= 0xa0 && c !== 0xfeff && /\s/.test(String.fromCharCode(c)));

// {keys: a hash per line that isn't blank, lines: their line numbers}
export function lineKeys(text) {
  const keys = [], lines = [];
  for (let start = 0, n = 0; start <= text.length; n++) {
    let end = text.indexOf("\n", start);
    if (end < 0) end = text.length;
    let last = end;
    while (last > start && isSpace(text.charCodeAt(last - 1))) last--;
    if (last > start) {
      let h = 0x811c9dc5;
      for (let i = start; i < last; i++) h = Math.imul(h ^ text.charCodeAt(i), 0x01000193);
      h = Math.imul(h ^ (h >>> 15), 0x85ebca6b);
      h = Math.imul(h ^ (h >>> 13), 0xc2b2ae35);
      keys.push(((h ^ (h >>> 16)) >>> 0) & 0x3fffffff);   // 30 bits: two characters in the store (see packKeys)
      lines.push(n);
    }
    start = end + 1;
  }
  return { keys, lines };
}

// Python's difflib.SequenceMatcher(None, old[a:b], new[c:d], autojunk=False).get_opcodes(), with the same choice among equals.
function smallDiff(old, a, b, fresh, c, d, steps) {
  const where = new Map(), found = [], todo = [[a, b, c, d]];
  for (let k = c; k < d; k++) where.has(fresh[k]) ? where.get(fresh[k]).push(k) : where.set(fresh[k], [k]);
  let row = new Int32Array(d - c + 1), next = new Int32Array(d - c + 1);   // length of the equal run that ends at line k
  while (todo.length) {
    const [a1, b1, c1, d1] = todo.pop();
    let bi = a1, bk = c1, size = 0, touched = [];
    for (let i = a1; i < b1; i++) {
      const now = [];
      for (const k of where.get(old[i]) || []) {
        if (k < c1) continue;
        if (k >= d1) break;
        const n = next[k - c + 1] = row[k - c] + 1;
        now.push(k - c + 1);
        if (n > size) { bi = i - n + 1; bk = k - n + 1; size = n; }
      }
      for (const t of touched) row[t] = 0;
      [row, next, touched] = [next, row, now];
    }
    for (const t of touched) row[t] = 0;
    if (!size) continue;
    found.push([bi, bk, size]);
    if (a1 < bi && c1 < bk) todo.push([a1, bi, c1, bk]);
    if (bi + size < b1 && bk + size < d1) todo.push([bi + size, b1, bk + size, d1]);
  }
  found.sort((x, y) => x[0] - y[0]);
  let i = a, k = c;
  for (const [bi, bk, size] of [...found, [b, d, 0]]) {
    if (i < bi || k < bk) steps.push([i === bi ? "insert" : k === bk ? "delete" : "replace", i, bi, k, bk]);
    if (size) steps.push(["equal", bi, bi + size, bk, bk + size]);
    i = bi + size; k = bk + size;
  }
}

// Lines that occur once in old[a:b] and once in fresh[c:d]: the longest run in the same order, as [i, k] pairs.
function uniquePairs(old, a, b, fresh, c, d) {
  const count = (list, from, to) => {
    const n = new Map();
    for (let i = from; i < to; i++) n.set(list[i], (n.get(list[i]) || 0) + 1);
    return n;
  };
  const many = count(old, a, b), more = count(fresh, c, d), where = new Map();
  for (let k = c; k < d; k++) if (more.get(fresh[k]) === 1) where.set(fresh[k], k);
  const ends = [];   // the longest increasing run: ends[n] = the pair a run of n + 1 pairs ends with
  for (let i = a; i < b; i++) {
    const k = many.get(old[i]) === 1 ? where.get(old[i]) : undefined;
    if (k === undefined) continue;
    let lo = 0, hi = ends.length;
    while (lo < hi) { const mid = (lo + hi) >> 1; if (ends[mid].k < k) lo = mid + 1; else hi = mid; }
    ends[lo] = { i, k, before: ends[lo - 1] };
  }
  const out = [];
  for (let pair = ends[ends.length - 1]; pair; pair = pair.before) out.push([pair.i, pair.k]);
  return out.reverse();
}

// [step, a, b, c, d]: old lines a to b became new lines c to d. In bounded time: lines that occur once in both versions
// are paired first, and only the short stretches between them are compared line by line.
export function lineSteps(old, fresh) {
  const steps = [];
  function compare(a, b, c, d, depth) {
    let start = 0, end = 0;
    while (a + start < b && c + start < d && old[a + start] === fresh[c + start]) start++;
    if (start) steps.push(["equal", a, a + start, c, c + start]);
    a += start; c += start;
    while (a < b - end && c < d - end && old[b - 1 - end] === fresh[d - 1 - end]) end++;
    b -= end; d -= end;
    if (a === b || c === d) {
      if (a < b || c < d) steps.push([a < b ? "delete" : "insert", a, b, c, d]);
    } else if ((b - a) * (d - c) <= DIFF_AREA) {
      smallDiff(old, a, b, fresh, c, d, steps);
    } else {
      const pairs = depth < 10 ? uniquePairs(old, a, b, fresh, c, d) : [];
      if (!pairs.length) steps.push(["replace", a, b, c, d]);
      else {
        for (const [i, k] of pairs) {
          compare(a, i, c, k, depth + 1);
          steps.push(["equal", i, i + 1, k, k + 1]);
          a = i + 1; c = k + 1;
        }
        compare(a, b, c, d, depth + 1);
      }
    }
    if (end) steps.push(["equal", b, b + end, d, d + end]);
  }
  compare(0, old.length, 0, fresh.length, 0);
  return steps;
}

// One version of a file: {keys, lines, fresh, cut}. fresh: positions in keys of new or rewritten lines. cut: positions
// something was removed before (keys.length: at the end). before: the version it follows (null: the first one seen);
// marks already there move with their lines. mark = false: an edit made in mdview, which isn't news and only moves them.
export function trackChanges(before, text, mark = true) {
  const { keys, lines } = lineKeys(text), fresh = new Set(), cut = new Set();
  if (before) {
    const marked = before.fresh.size || before.cut.size, all = before.keys.length;
    for (const [step, a, b, c, d] of lineSteps(before.keys, keys)) {
      if (step === "equal") {
        if (!marked) continue;
        for (let k = a; k < b; k++) {
          if (before.fresh.has(k)) fresh.add(k - a + c);
          if (before.cut.has(k)) cut.add(k - a + c);
        }
        if (b === all && before.cut.has(all)) cut.add(keys.length);
      } else if (mark && step === "delete") cut.add(c);
      else if (mark) for (let k = c; k < d; k++) fresh.add(k);
    }
  }
  return { keys, lines, fresh, cut };
}

// [[first line, line after the last], ...]: neighbouring new lines as one range, [n, n] where something was removed
// before line n and [-1, -1] if that was at the end.
export function changeRanges(changes) {
  if (!changes) return [];
  const { keys, lines, fresh, cut } = changes, out = [];
  let last = -2;
  for (const k of [...fresh].sort((x, y) => x - y)) {
    if (k === last + 1) out[out.length - 1][1] = lines[k] + 1;
    else out.push([lines[k], lines[k] + 1]);
    last = k;
  }
  let end = false;
  for (const k of cut) {
    if (fresh.has(k) || fresh.has(k - 1)) continue;   // part of the same rewrite
    if (k < keys.length) out.push([lines[k], lines[k]]);
    else end = keys.length > 0;
  }
  out.sort((x, y) => x[0] - y[0] || x[1] - y[1]);
  return end ? [...out, [-1, -1]] : out;
}

// ---------- the store: [{u: uri, k: packed keys}, ...], the file read last first ----------
// 15 bits per character, from a range without surrogates or anything JSON would escape.
const BASE = 0x3400;
export const packKeys = (keys) => {
  const out = [];
  for (let i = 0; i < keys.length; i += 4096) {
    out.push(String.fromCharCode(...keys.slice(i, i + 4096).flatMap((k) => [BASE + (k >>> 15), BASE + (k & 0x7fff)])));
  }
  return out.join("");
};
export function unpackKeys(packed) {
  const keys = [];
  for (let i = 0; i + 1 < packed.length; i += 2) keys.push(((packed.charCodeAt(i) - BASE) << 15) | (packed.charCodeAt(i + 1) - BASE));
  return keys;
}
export function readSeen(json) {
  try {
    const list = JSON.parse(json);
    if (Array.isArray(list)) return list.filter((s) => typeof s?.u === "string" && typeof s.k === "string" && s.k.length % 2 === 0);
  } catch { /* damaged: as if nothing was read */ }
  return [];
}
export function addSeen(list, uri, keys, limits = SEEN) {
  const out = list.filter((s) => s.u !== uri);
  if (keys.length <= limits.lines) out.unshift({ u: uri, k: packKeys(keys) });
  let chars = 0;
  const end = out.findIndex((s) => (chars += s.u.length + s.k.length) > limits.chars);
  return out.slice(0, Math.min(limits.files, end < 0 ? Infinity : end));
}

// The marks of the open document. store: {on(), get(uri) -> keys or null, put(uri, keys)}.
// A version counts as read once the user leaves it: another file, closing, saving, or the app going to the background,
// after which Android may end it at any time. A reload alone doesn't count, nor does opening a file that has news (on
// the desktop it does): if the page crashes the marks are there again when it is back.
export class ReadingChanges {
  constructor(store) { this.store = store; this.reset(null); }
  reset(uri) {
    this.uri = uri;       // null: not a file, or one that isn't followed
    this.changes = null;  // what is marked, for the text last given to show()
    this.disk = null;     // the version of the file last loaded or saved, without marks
    this.held = null;     // marks put aside while the file is empty
    this.stored = null;   // the keys last written to the store
  }
  // A document takes the place of the one before; also the same file, opened once more from another app.
  open(uri, text) {
    if (uri && uri === this.uri) return this.reload(text);
    this.close();
    this.reset(uri);
    this.first(text);
  }
  first(text) {
    if (!this.uri || !this.store.on()) return;
    const keys = this.store.get(this.uri);
    this.changes = trackChanges(keys && { keys, fresh: new Set(), cut: new Set() }, text);
    this.disk = { ...this.changes, fresh: new Set(), cut: new Set() };   // the same lines: no need to hash them twice
    if (!this.changes.fresh.size && !this.changes.cut.size) this.read();
  }
  // Another app changed the file.
  reload(text) {
    if (!this.disk) return this.first(text);
    if (this.disk.keys.length && !text.trim()) {
      // Often a file that is just being written: compare the next version with the last good one.
      this.held = this.changes || this.held; this.changes = null;
      return;
    }
    // Only what differs from the last version on disk is news. Unsaved edits that go away aren't.
    const news = trackChanges(this.disk, text), kept = trackChanges(this.changes || this.held, text, false);
    for (const k of kept.fresh) news.fresh.add(k);
    for (const k of kept.cut) news.cut.add(k);
    this.changes = news;
    this.disk = trackChanges(null, text); this.held = null;
  }
  // The user's own text is in the file now (uri: a new one after Save a copy).
  saved(uri, text) {
    if (uri !== this.uri) { this.read(); this.uri = uri; this.stored = null; }
    if (!uri || !this.store.on()) return;
    this.changes = trackChanges(this.changes, text, false);
    this.disk = trackChanges(null, text); this.held = null;
    this.read();
  }
  // The same for a file that was left while it was being written.
  wrote(uri, text) {
    if (uri && this.store.on()) this.store.put(uri, lineKeys(text).keys);
  }
  // The version on disk counts as read: what changes from here on is news.
  read() {
    if (!this.uri || !this.disk || this.disk.keys === this.stored) return;
    this.stored = this.disk.keys;
    this.store.put(this.uri, this.stored);
  }
  close() { this.read(); this.reset(null); }
  clear() { this.changes = this.held = null; this.read(); }
  // The marks for the text on screen, as changeRanges gives them.
  show(text) {
    if (this.changes && (this.changes.fresh.size || this.changes.cut.size)) this.changes = trackChanges(this.changes, text, false);
    return changeRanges(this.changes);
  }
}
