// The preview of a large file, built in pieces: first what the reader sees, then the rest, a little at a time, so that the
// page is there soon and answers in between. When it is done the page is the same, node for node, as one that was built
// at once. Whatever needs more than what is on the screen calls whole() first, which builds the rest immediately.

export const LARGE = 200000;   // characters of a text; smaller ones are built at once
export const PART = 6000;      // characters of a part: the least that is built at a time
const FIRST = 3;               // parts from the reader's place on that are built at once, with one before them
const SLICE = [100, 400];      // ms of work before the page can answer again, about: the least and the most

// Whether what follows this HTML would be outside of all its elements. A document can open a <details> in one block and
// close it many blocks later, or leave a <b> open for good; the parser knows.
let n = 0;
function closed(html) {
  const id = "end" + ++n + Math.random().toString(36).slice(2);
  return new DOMParser().parseFromString(`x${html}<x-end id="${id}"></x-end>`, "text/html").body?.lastChild?.id === id;   // not a known element: those end an open <svg>
}

// view: scrolls, article: holds the document. parts: from renderParts. make(html): a fragment for the page.
// ready(): the page is whole. failed(): it can't be. line: the reader's place in the text.
export function buildPieces({ view, article, parts, make, ready, failed, line }) {
  const groups = [];   // parts that can only be built together: [first, end) of parts
  const html = [];
  const htmlOf = (i) => html[i] ??= parts[i].html();
  const textOf = (from, to) => { let s = ""; for (let i = from; i < to; i++) { s += htmlOf(i); html[i] = null; } return s; };
  function group(i) {   // the group i, or undefined after the last
    while (groups.length <= i) {
      const from = groups.length ? groups[groups.length - 1][1] : 0;
      if (from === parts.length) return undefined;
      let to = from + 1, raw = parts[from].raw;
      for (let more = 1; raw && to < parts.length; more *= 2) {
        if (closed(parts.slice(from, to).map((_, k) => htmlOf(from + k)).join(""))) break;
        to = Math.min(parts.length, to + more);
      }
      groups.push([from, to]);
    }
    return groups[i];
  }

  let lo = 0, hi = 0, size = 1, ended = Infinity, timer = 0, frame = 0;   // the groups [lo, hi) are on the page; size: how many come next;
  // ended: when the last work did
  const above = () => lo > 0, below = () => !!group(hi);
  function fragment(from, to) {
    // After the first part something has to stand before the HTML: at the beginning of a page the parser treats white
    // space and some elements in a special way.
    const dom = make((from ? "x" : "") + textOf(from, to));
    if (from) {
      const x = dom.firstChild;
      if (x.data === "x") x.remove(); else x.data = x.data.slice(1);
    }
    return dom;
  }
  function addBelow(to) {
    article.append(fragment(groups[hi][0], groups[to - 1][1]));
    hi = to;
  }
  // What the reader sees stays where it is. Scroll positions are rounded to pixels, which would add up: owed is what was
  // rounded off the last time.
  let owed = 0;
  function addAbove(from) {
    let mark = article.firstElementChild;
    while (mark && !mark.getClientRects().length) mark = mark.nextElementSibling;
    const due = mark && mark.getBoundingClientRect().top + owed;
    const dom = fragment(groups[from][0], groups[lo - 1][1]);
    article.prepend(dom);
    lo = from;
    if (!mark) return;
    view.scrollTop += mark.getBoundingClientRect().top - due;
    owed = due - mark.getBoundingClientRect().top;
  }
  function stop() { cancelAnimationFrame(frame); clearTimeout(timer); }
  function finish() { stop(); ready(); }
  function later() {   // after the next picture
    stop();
    frame = requestAnimationFrame(() => { timer = setTimeout(() => guarded(step)); });
  }
  const guarded = (work) => { try { work(); } catch { stop(); failed(); } };
  function step() {
    if (!view.getClientRects().length) return;   // in the editor: resume() goes on
    const began = performance.now(), slice = Math.min(SLICE[1], Math.max(SLICE[0], 3 * (began - ended)));   // most of the time is for work
    if (below()) {
      let to = hi + 1;
      while (to < hi + size && group(to)) to++;
      addBelow(to);
    }
    if (above()) addAbove(Math.max(0, lo - size));
    if (!above() && !below()) return finish();
    article.getBoundingClientRect();   // the layout is part of the work
    ended = performance.now();
    size = Math.max(1, Math.round(size * Math.min(2, slice / (ended - began))));
    later();
  }

  // The first piece: around the place of the reader.
  let mine = 0;
  while (group(mine + 1) && parts[groups[mine][1]].first <= line) mine++;
  lo = Math.max(0, mine - 1);
  for (hi = mine + 1; hi < mine + FIRST && group(hi);) hi++;
  article.replaceChildren(fragment(groups[lo][0], groups[hi - 1][1]));
  later();

  return {
    above,
    // The lines that are on the page: [first, end)
    lines: () => [parts[groups[lo][0]].first, parts[groups[hi - 1][1] - 1].end],
    resume: later,
    stop,
    whole: () => guarded(() => {
      if (below()) {
        let to = hi;
        while (group(to)) to++;
        addBelow(to);
      }
      if (above()) addAbove(0);
      finish();
    }),
  };
}
