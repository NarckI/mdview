// Marks what changed (see changes.js) in the rendered document, through the source lines of its blocks (element.mdLines).
const BLOCKS = "p, h1, h2, h3, h4, h5, h6, li, table, tr, blockquote, hr, pre, div";
const CLASSES = ["mdnew", "mdcut", "mdcut-end"];
const DEFINITION = /^ {0,3}\[[^\]\n]+\]:/;   // of a link or footnote: drawn elsewhere, or not at all
const isNotes = (e) => e.classList.contains("footnote");

export function unmarkChanges(groups) {
  for (const e of groups.flat()) {
    e.classList.remove(...CLASSES);
    if (!e.className) e.removeAttribute("class");
  }
}

// Puts one element in the place of another (a picture that isn't found, or is found after all), with its mark.
export function replaceMarked(groups, old, fresh) {
  old.replaceWith(fresh);
  const marks = CLASSES.filter((c) => old.classList.contains(c));
  if (!marks.length) return;
  old.classList.remove(...marks);
  fresh.classList.add(...marks);
  for (const els of groups) if (els.includes(old)) els[els.indexOf(old)] = fresh;
}

// ranges: from changeRanges, for the source. Marks the smallest block of each line, a table by row, and returns the
// elements of each change in the order of the page.
export function markChanges(article, ranges, source) {
  const groups = [], notes = [];   // footnotes are drawn at the end of the page, so they are changes of their own
  if (!ranges.length) return groups;
  const inner = [], starts = new Map();   // line -> the smallest block it is in; line -> the largest block it begins
  const place = new Map();
  for (const e of article.querySelectorAll(BLOCKS)) {
    if (!e.mdLines) continue;
    place.set(e, place.size);
    const [first, end] = e.mdLines;
    for (let n = first; n < end; n++) inner[n] = e;   // parents come first
    if (!starts.has(first)) starts.set(first, e);
  }
  const raw = rawBlocks(article), text = source.split("\n");
  const add = (els, cls) => {
    const body = [];
    for (const e of els) {
      e.classList.add(cls);
      (e.parentNode.closest(".footnote") ? notes : body).push(e);
    }
    if (body.length) groups.push(body);
  };
  let html = null;   // the raw HTML marked last: more changes in it are the same change
  for (const [a, b] of ranges) {
    if (a < 0) {
      const block = [...article.children].reverse().find((e) => !isNotes(e));
      if (block) add([block], "mdcut-end");
      continue;
    }
    if (a === b) {
      if (DEFINITION.test(text[a])) continue;
      if (starts.has(a)) add([starts.get(a)], "mdcut");
      else if (inner[a]) add([inner[a]], "mdnew");   // inside a paragraph or code: that changed
      else if (raw(a, text) !== html) add(raw(a, text).slice(0, 1), "mdcut");
      continue;
    }
    const els = new Set();
    for (let n = a; n < b; n++) {
      if (inner[n]) els.add(inner[n]);
      else {
        const more = raw(n, text);
        if (!more.length || more === html) continue;
        for (const e of more) els.add(e);
        html = more;
      }
    }
    // The line below a table's heading draws nothing: only without a changed row it stands for the table.
    for (const e of els) if (e.tagName === "TR") els.delete(e.closest("table"));
    add([...els], "mdnew");
  }
  notes.sort((x, y) => place.get(x) - place.get(y));
  return [...groups, ...notes.map((e) => [e])].reduce((out, els) => {
    const last = out[out.length - 1];
    if (last && last[last.length - 1] === els[0]) els.forEach((e, i) => { if (i) last.push(e); });   // two changes in one block
    else out.push(els);
    return out;
  }, []);
}

// Raw HTML has no lines of its own: raw(n, text) gives the elements between the blocks around line n. Lines have to
// come in ascending order.
function rawBlocks(article) {
  let kids = null, at = 0, out = [], until = -1;   // out: the elements for the lines before until
  const first = (e) => e.mdLines ? e.mdLines[0] : [...e.querySelectorAll(BLOCKS)].find((x) => x.mdLines)?.mdLines[0];
  return (n, text) => {
    if (!text[n]?.trim() || DEFINITION.test(text[n])) return [];
    kids ||= [...article.children].filter((e) => !isNotes(e)).map((e) => ({ e, own: !!e.mdLines, first: first(e) }));
    for (let i = at + 1; i < kids.length && !(kids[i].first > n); i++) if (kids[i].first <= n) at = i;
    if (n < until) return out;
    out = []; until = Infinity;
    for (let i = at; i < kids.length; i++) {
      const { e, own, first } = kids[i];
      if (first > n) until = first;
      if (!own) out.push(e);   // with Markdown inside, it begins before that
      if (first > n) break;
    }
    return out;
  };
}
