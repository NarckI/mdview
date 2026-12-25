// Undo and redo for the editor. The browser's own can't take back a change made by code: it needs minutes to insert
// thousands of lines undoably, and after a quick setRangeText its older steps do nothing or put text in twice. Here a
// step is a piece of text replaced at a place, and it only runs on the very text it left.

const own = (s, whole) => s.length > 12 && s.length * 2 < whole.length ? JSON.parse(JSON.stringify(s)) : s;   // a slice keeps the whole text in memory
const BLOCKS = [65536, 4096, 256, 16, 1];
function samePrefix(a, b, max) {
  let n = 0;
  for (const k of BLOCKS) while (n + k <= max && a.slice(n, n + k) === b.slice(n, n + k)) n += k;
  return n;
}
function sameSuffix(a, b, max) {
  let n = 0;
  for (const k of BLOCKS) while (n + k <= max && a.slice(a.length - n - k, a.length - n) === b.slice(b.length - n - k, b.length - n)) n += k;
  return n;
}
// { at, out, in }: b is a with `in` instead of `out`. The text after the caret (in b) is taken as unchanged first.
export function difference(a, b, caret = b.length) {
  const max = Math.min(a.length, b.length), tail = sameSuffix(a, b, Math.min(max, b.length - caret));
  const at = samePrefix(a, b, max - tail);
  return { at, out: own(a.slice(at, a.length - tail), a), in: own(b.slice(at, b.length - tail), b) };
}

// Letters typed or deleted one after another are one step; a pause, another place or a new line starts the next.
function joins(last, c) {
  if (!last || c.time - last.time > 1500 || (c.in + c.out).length > 40 || (last.in + last.out).length > 200) return false;
  if (!last.out && !c.out) return c.at === last.at + last.in.length && !c.in.includes("\n") && !last.in.includes("\n");
  return !last.in && !c.in && (c.at + c.out.length === last.at || c.at === last.at);
}

const isStep = (c) => Number.isInteger(c?.at) && c.at >= 0 && typeof c.in === "string" && typeof c.out === "string" &&
  [c.before, c.after].every((s) => Array.isArray(s) && s.length === 2 && s.every(Number.isInteger));

export function undoLog({ steps = 2000, size = 2e7 } = {}) {
  let now = "", before = [0, 0], after = null, done = [], undone = [], chars = 0;
  const log = {
    reset(text) { now = text; done = []; undone = []; chars = 0; },
    // Before a change: the text (another one than the last known makes every step wrong) and the selection to go back to.
    // keep: the caret stays there after the change as well.
    note(text, selection, keep = false) {
      if (text !== now) log.reset(text);
      before = selection; after = keep ? selection : null;
    },
    record(text, caret, time) {
      if (text === now) return;
      const c = { ...difference(now, text, caret), time, before, after: after || [caret, caret] }, last = done[done.length - 1];
      now = text; undone = []; chars += c.in.length + c.out.length;
      if (joins(last, c)) {
        if (c.in) last.in += c.in;
        else { last.out = c.at < last.at ? c.out + last.out : last.out + c.out; last.at = c.at; }
        last.time = time; last.after = c.after;
      } else done.push(c);
      while (done.length > 1 && (done.length > steps || chars > size)) { const old = done.shift(); chars -= old.in.length + old.out.length; }
    },
    // What to do to the text: put `text` in place of [start, end] and select `selection`. Null: nothing to undo.
    undo() { return step(done, undone, "in", "out", "before"); },
    redo() { return step(undone, done, "out", "in", "after"); },
    // The steps nearest to this text as JSON of about `max` characters at most, "" if there are none. unpack takes them
    // back; the caller makes sure that the text is the same.
    pack(text, max) {
      if (text !== now) return "";
      let room = max;
      const last = (from, least) => {   // the end of the list, until less than `least` is left
        const out = [];
        for (let i = from.length - 1; i >= 0; i--) {
          const { at, out: old, in: put, before, after } = from[i];
          if (old.length + put.length > room - least) break;
          const json = JSON.stringify({ at, out: old, in: put, before, after });
          if (json.length + 1 > room - least) break;
          room -= json.length + 1;
          out.unshift(json);
        }
        return out;
      };
      const redo = last(undone, max / 2), undo = last(done, 0);
      return redo.length || undo.length ? `{"done":[${undo}],"undone":[${redo}]}` : "";
    },
    unpack(text, json) {
      log.reset(text);
      let steps;
      try { steps = JSON.parse(json); } catch { return; }
      if (![steps?.done, steps?.undone].every((list) => Array.isArray(list) && list.every(isStep))) return;
      ({ done, undone } = steps);
      for (const c of [...done, ...undone]) { c.time = -Infinity; chars += c.in.length + c.out.length; }
    },
  };
  function step(from, to, old, next, selection) {
    const c = from.pop();
    if (!c) return null;
    const start = c.at, end = c.at + c[old].length;
    if (now.slice(start, end) !== c[old]) { log.reset(now); return null; }   // never put text where it doesn't belong
    to.push(c);
    c.time = -Infinity;   // what is typed now is a new step
    now = now.slice(0, start) + c[next] + now.slice(end);
    return { start, end, text: c[next], selection: c[selection], whole: now };
  }
  return log;
}

// Puts text in place of the selection. execCommand scrolls to the caret, but its time grows with the square of the
// number of lines (1,000 lines: seconds, 6,000: minutes).
export function putText(e, text) {
  let lines = 0;
  for (let i = text.indexOf("\n"); i >= 0 && lines <= 100; i = text.indexOf("\n", i + 1)) lines++;
  if (lines <= 100 && document.execCommand("insertText", false, text)) return;
  const top = e.scrollTop;
  e.setRangeText(text, e.selectionStart, e.selectionEnd, "end");
  e.scrollTop = top;
  e.dispatchEvent(new Event("input"));
}

// The log of a textarea.
export function editorHistory(e) {
  const log = undoLog();
  let applying = false;
  function go(way) {
    e.focus();
    log.note(e.value, [e.selectionStart, e.selectionEnd]);
    const c = log[way]();
    if (!c) return;
    applying = true;
    try {
      e.setSelectionRange(c.start, c.end);
      putText(e, c.text);
      if (e.value !== c.whole) { e.value = c.whole; e.dispatchEvent(new Event("input")); }
    } finally { applying = false; }
    e.setSelectionRange(...c.selection);
  }
  const edits = {
    undo: () => go("undo"), redo: () => go("redo"),
    reset: () => log.reset(e.value),
    pack: (max) => log.pack(e.value, max),
    unpack: (json) => log.unpack(e.value, json),
    // Call it before changing the text by code; caret: where the caret is before and after, if not at the change.
    note: (caret) => log.note(e.value, caret === undefined ? [e.selectionStart, e.selectionEnd] : [caret, caret], caret !== undefined),
  };
  e.addEventListener("beforeinput", (ev) => {
    const way = { historyUndo: "undo", historyRedo: "redo" }[ev.inputType];   // from the keyboard app or a menu
    if (way) { ev.preventDefault(); go(way); } else edits.note();
  });
  e.addEventListener("input", () => { if (!applying) log.record(e.value, e.selectionEnd, performance.now()); });
  e.addEventListener("keydown", (ev) => {
    const key = ev.key.toLowerCase();
    if (!(ev.ctrlKey || ev.metaKey) || ev.altKey || ev.isComposing || (key !== "z" && (key !== "y" || ev.shiftKey))) return;
    ev.preventDefault();
    go(key === "y" || ev.shiftKey ? "redo" : "undo");
  });
  return edits;
}
