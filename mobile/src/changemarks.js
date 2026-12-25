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

// ranges: from changeRanges, for the source. Marks the smallest block of each line, a table by row, and returns the
// elements of each change in the order of the page.
export function markChanges(article, ranges, source) {
  const groups = [];
  if (!ranges.length) return groups;
  const inner = [], starts = new Map();   // line -> the smallest block it is in; line -> the largest block it begins
  for (const e of article.querySelectorAll(BLOCKS)) {
    if (!e.mdLines) continue;
    const [first, end] = e.mdLines;
    for (let n = first; n < end; n++) inner[n] = e;   // parents come first
    if (!starts.has(first)) starts.set(first, e);
  }
  const raw = rawBlocks(article), text = source.split("\n");
  const add = (els, cls) => {
    for (const e of els) e.classList.add(cls);
    if (els.length) groups.push(els);
  };
  let last = null;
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
      else add(raw(a, text).slice(0, 1), "mdcut");
      continue;
    }
    const els = new Set();
    for (let n = a; n < b; n++) {
      if (inner[n]) els.add(inner[n]);
      else {
        const more = raw(n, text);
        if (more !== last || n === a) for (const e of more) els.add(e);
        last = more;
      }
    }
    // The line below a table's heading draws nothing: only without a changed row it stands for the table.
    for (const e of els) if (e.tagName === "TR") els.delete(e.closest("table"));
    const notes = [...els].filter((e) => e.parentNode.closest(".footnote"));   // at the end of the page: changes of their own
    for (const e of notes) els.delete(e);
    add([...els], "mdnew");
    for (const e of notes) add([e], "mdnew");
  }
  groups.sort((x, y) => x[0] === y[0] ? 0 : x[0].compareDocumentPosition(y[0]) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1);
  return groups.reduce((out, els) => {
    const last = out[out.length - 1];
    if (last && last[last.length - 1] === els[0]) last.push(...els.slice(1));   // two changes in one block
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
