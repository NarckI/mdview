// Comments on passages: the "Comment" button, the sheets to write, read and list comments, their marks in the preview
// and where they are kept. app.js calls it with what it needs of the app (see commentsUi there).
//
// The places of comments are always for one version of the text (`at`), which follow() changes. Everything is stored at
// once: the comments of a file under STORE + its address, notes that aren't finished under DRAFTS + its address.
import { MAX_COMMENTS, cleanText, commentsPrompt, followComments, makeComment, nextId, readComments, validComment } from "./comments.js";
import { finder, pickPassage, readArticle } from "./passages.js";
import { frontMatter } from "./render.js";
import { shareName } from "./exporthtml.js";

const STORE = "mdview.comments:", DRAFTS = "mdview.commentDrafts:";
const UNTITLED = /^draft:new(:\d+)?$/;   // the address of a file without one: where its text is kept
const SHARE_CHARS = 200000;              // a longer prompt is shared as a file
const plural = (n, what = "comment") => `${n} ${what}${n === 1 ? "" : "s"}`;
const short = (s, n) => (s.length > n ? s.slice(0, n).replace(/[\ud800-\udbff]$/, "") + "…" : s);

// app: { doc, text, rendered: the text the preview shows, isDirty, put: writes to localStorage or throws, ask, toast, msg, share, goTo(line), closeDrawer,
//        wholePage(): the preview of a large file is built to its end, shown(): the lines [first, end) that are there until then }
export function commentsUi(app) {
  const $ = (s) => document.querySelector(s);
  const { doc, text } = app, root = document.documentElement;
  const el = { button: $("#b-comment"), entry: $("#d-comments"), sheet: $("#notes"), title: $("#n-title"), card: $("#n-card"),
    where: $("#n-where"), quote: $("#n-quote"), note: $("#n-text"), error: $("#n-error"), remove: $("#n-delete"), list: $("#n-list"),
    rows: $("#n-list ul"), none: $("#n-none"), preview: $("#preview"), article: $("#preview article") };
  const canPaint = !!(window.CSS && CSS.highlights && typeof Highlight === "function");
  let key = "", at = null;
  let list = [], kept = new Map(), odd = [];   // the comments; as they are stored, by id; stored entries that can't be used
  let drafts = [];     // notes that aren't finished: { id, note } for a comment, a whole comment with id 0 for a new one
  let card = null;     // the open sheet: { c, was: the stored note, listed: opened from the list }
  let marks = [], marked = [];
  let drawnIn = "";    // the mode of the page the marks were drawn in; "": there are none now
  let adrift = false;  // passages moved since the comments were stored
  const memory = new Map();   // drafts by address, if they could not be stored
  const held = new Map();     // the same for comments after Save As: [comments, entries that can't be used]

  // ---------- storage ----------
  function stored(address) {
    if (held.has(address)) return held.get(address);
    const json = localStorage.getItem(STORE + address), found = readComments(json);
    if (found) return found;
    try { app.put(STORE + address + ":damaged", json); } catch { /* storage full */ }
    return [[], []];
  }
  function storedDrafts(address) {
    if (memory.has(address)) return memory.get(address);
    let rows = [];
    try { rows = JSON.parse(localStorage.getItem(DRAFTS + address) || "[]"); } catch { /* damaged */ }
    if (!Array.isArray(rows)) return [];
    return rows.map((d) => (d && d.id ? typeof d.note === "string" && Number.isSafeInteger(d.id) ? { id: d.id, note: d.note } : null : validComment(d, true))).filter(Boolean);
  }
  // Store the comments as `next`. False: they could not be stored and are still what they were.
  function keep(next) {
    // Edits that aren't saved move the passages of this text only, not of the file.
    const rows = next.map((c) => (app.isDirty() && kept.has(c.id) ? { ...kept.get(c.id), note: c.note } : c));
    try {
      if (rows.length + odd.length) app.put(STORE + key, JSON.stringify([...rows, ...odd]));
      else localStorage.removeItem(STORE + key);
    } catch { return false; }
    held.delete(key);
    kept = new Map(rows.map((c) => [c.id, c]));
    list = next;
    if (!app.isDirty()) adrift = false;
    return true;
  }
  function keepDrafts() {
    const rows = [...drafts], d = card && unfinished();
    if (d) rows.push(d);
    memory.delete(key);
    try {
      if (rows.length) app.put(DRAFTS + key, JSON.stringify(rows)); else localStorage.removeItem(DRAFTS + key);
    } catch { memory.set(key, rows); return false; }
    return true;
  }
  // What is typed in the open sheet and not saved, as a draft, or null.
  function unfinished() {
    const note = el.note.value;
    if (!note.trim() || note.trim() === card.was.trim()) return null;
    return card.c.id ? { id: card.c.id, note } : { ...card.c, note };
  }

  // ---------- the document ----------
  // Another document is shown, or none.
  function open() {
    if (key) { if (card) endCard(true); show(null); }
    key = doc.open ? doc.uri || doc.newKey : "";
    // The comments of a new file go when its text does: it was saved as a file or thrown away.
    for (const k of Object.keys(localStorage)) for (const store of [STORE, DRAFTS]) {
      const address = k.startsWith(store) && k.slice(store.length);
      if (address && UNTITLED.test(address) && localStorage.getItem(address) === null) localStorage.removeItem(k);
    }
    for (const [address, [rows, more]] of held) {   // there may be room by now
      try { app.put(STORE + address, JSON.stringify([...rows, ...more])); held.delete(address); } catch { /* still full */ }
    }
    [list, odd] = key ? stored(key) : [[], []];
    kept = new Map(list.map((c) => [c.id, c]));
    drafts = key ? storedDrafts(key).filter((d) => !d.id || kept.has(d.id)) : [];
    at = null; adrift = false;
    follow();
    paint();
  }
  // The document has another address now (Save As). Its comments go with it; a file it was copied from keeps its own.
  function moved(from = key) {
    const to = doc.uri || doc.newKey;
    if (!from || to === from) return follow();
    const [mine, theirs] = from === key ? [list, drafts] : [stored(from)[0], storedDrafts(from)];
    const [there, more] = stored(to), ids = new Map(), next = [...there];
    for (const c of mine) {
      const same = there.find((x) => x.quote === c.quote && x.source === c.source && x.note === c.note);
      const id = same ? same.id : nextId(next);
      if (!same) next.push({ ...c, id });
      ids.set(c.id, id);
    }
    if (card && card.c.id) card.c = { ...card.c, id: ids.get(card.c.id) };
    drafts = [...(from === key ? [] : drafts), ...theirs.map((d) => (d.id ? { ...d, id: ids.get(d.id) } : d))];
    key = to; at = null; odd = more; kept = new Map();
    list = next;
    follow();
    if (list.length + odd.length) held.set(key, [list, odd]);   // until keep() has stored them
    const done = keep(list) & keepDrafts();
    if (done) {
      if (UNTITLED.test(from)) localStorage.removeItem(STORE + from);
      localStorage.removeItem(DRAFTS + from);
    } else app.ask("Comments not stored", `${full()} The comments of ${doc.name} are kept until you close mdview.`, ["OK"]);
    paint();
  }
  const full = () => "The storage of mdview on this phone is full.";

  // Bring the places up to date with the text.
  function follow() {
    const t = text();
    if (!key) return;
    if (t !== at) move(t);
    // Only if the file has this text. If it fails, they are looked for again the next time.
    if (adrift && !app.isDirty()) keep(list);
  }
  function move(t) {
    at = t;
    const fresh = drafts.filter((d) => !d.id), mine = card && !card.c.id;
    if (list.length || fresh.length || mine) {
      const now = followComments([...list, ...fresh, ...(mine ? [card.c] : [])], t);
      if (mine) card.c = now.pop();
      list = now.slice(0, list.length);
      adrift ||= list.some((c) => JSON.stringify(c) !== JSON.stringify(kept.get(c.id)));
      drafts = [...drafts.filter((d) => d.id), ...now.slice(list.length)];
      if (card && card.c.id) card.c = list.find((c) => c.id === card.c.id) || card.c;
      if (card) el.where.replaceChildren(...where(card.c));
      else if (!el.sheet.hidden) showList();
    }
  }

  // ---------- marks ----------
  function unmark() {
    for (const x of marked) { x.classList.remove("mdnote"); if (!x.className) x.removeAttribute("class"); }
    marks = []; marked = []; drawnIn = "";
    if (canPaint) { CSS.highlights.delete("mdnote"); CSS.highlights.delete("mddraft"); }
  }
  function paint() {
    unmark();
    count();
    // Not on paper and not in shared HTML; and if the text is ahead of the preview, that is drawn again in a moment.
    if (!key || root.classList.contains("printing") || !el.preview.getClientRects().length || app.rendered() !== text()) return;
    drawn.takeRecords(); drawnIn = document.body.dataset.mode;   // nothing up to now needs them drawn again: slow in a large file
    follow();
    const fresh = [...drafts.filter((d) => !d.id), ...(card && !card.c.id ? [card.c] : [])];
    const [first, end] = app.shown() || [0, Infinity], all = [...list, ...fresh].filter((c) => !c.stale && c.line >= first && c.end <= end);
    if (!all.length) return;
    const find = finder(el.article, pieces()), done = [], half = [];
    for (const c of all) {
      const m = find(c);
      if (!m) continue;
      if (m.range && !canPaint) m.els = find({ ...c, of: -1 }).els;
      marks.push({ c, ...m });
      if (m.range && canPaint) (c.id ? done : half).push(m.range);
      else for (const x of m.els) { x.classList.add("mdnote"); marked.push(x); }
    }
    if (!canPaint) return;
    for (const [name, ranges] of [["mdnote", done], ["mddraft", half]]) if (ranges.length) {
      const h = new Highlight();
      for (const r of ranges) h.add(r);
      CSS.highlights.set(name, h);
    }
  }
  function pieces() {
    const t = app.rendered() || "", front = frontMatter(t), [first, end] = app.shown() || [0, Infinity];
    return readArticle(el.article, Math.max(first, front ? front[1] : 0), Math.min(end, t.split("\n").length));
  }
  function count() {
    const n = list.length + drafts.filter((d) => !d.id).length;
    el.entry.textContent = "Comments" + (n ? ` (${n})` : "");
  }

  // ---------- selecting ----------
  let timer = 0, pressed = null, busy = false;
  function selected() {   // the selected part of the document as a range, or null
    const s = getSelection();
    if (!key || !s.rangeCount || s.isCollapsed || !el.preview.getClientRects().length || !el.article.firstChild) return null;
    const r = s.getRangeAt(0).cloneRange();
    if (!r.intersectsNode(el.article)) return null;
    if (!el.article.contains(r.startContainer)) r.setStart(el.article, 0);
    if (!el.article.contains(r.endContainer)) r.setEnd(el.article, el.article.childNodes.length);
    return r.collapsed || !/\S/.test(String(r)) ? null : r;
  }
  function offer() {
    clearTimeout(timer);
    if (!pressed) el.button.hidden = !el.sheet.hidden || !selected();
  }
  document.addEventListener("selectionchange", () => {
    clearTimeout(timer);
    timer = setTimeout(offer, selected() ? 150 : 0);
  });
  // A tap clears the selection before the click arrives: what was selected when the finger came down counts.
  el.button.addEventListener("pointerdown", () => { pressed = selected(); });
  el.button.addEventListener("mousedown", (e) => e.preventDefault());
  for (const name of ["pointerup", "pointercancel"])   // the finger can also leave the button: no click then
    window.addEventListener(name, () => { if (pressed) setTimeout(() => { pressed = null; offer(); }, 300); });
  el.button.addEventListener("click", () => {
    const range = selected() || pressed;
    pressed = null;
    if (range) start(range);
    offer();
  });
  function start(range) {
    if (list.length >= MAX_COMMENTS) return app.toast(tooMany());
    app.wholePage();
    const shown = app.rendered(), found = pickPassage(el.article, range, pieces());
    let c = found && makeComment(found, shown);
    if (!c) return app.toast(found === null ? "There is no text to comment on" : "Can't tell which lines this is. Select some text near it.");
    follow();
    if (shown !== at) [c] = followComments([c], at);   // typed since the preview was drawn
    const open = drafts.find((d) => !d.id && d.quote === c.quote && d.line === c.line);
    edit(open || c);
    getSelection().removeAllRanges();
    el.note.focus();
  }
  const tooMany = () => `This file has ${MAX_COMMENTS} comments, and mdview keeps no more than that per file. Delete some to add this one.`;

  // ---------- one comment ----------
  function where(c) {
    const out = [c.end - c.line > 1 ? `Lines ${c.line + 1}–${c.end}` : `Line ${c.line + 1}`];
    if (c.stale) out.push(" · ", Object.assign(document.createElement("b"), { textContent: "passage changed" }));
    return out;
  }
  // c: a comment, or a new one (id 0), whose note is what was typed so far.
  function edit(c, listed = false) {
    const half = c.id && drafts.find((d) => d.id === c.id);
    drafts = drafts.filter((d) => d !== half && d !== c);
    card = { c, was: c.id ? c.note : "", listed };
    el.where.replaceChildren(...where(c));
    el.quote.textContent = short(c.quote, 400);
    el.note.value = half ? half.note : c.note;
    problem("");
    el.remove.hidden = !c.id;
    show("card", c.id ? half ? "Comment, not saved yet" : "Comment" : "New comment");
    if (!c.id) paint();
  }
  function problem(s) { el.error.textContent = s; el.error.hidden = !s; }
  // Ends the sheet. half: what was typed stays as a draft.
  function endCard(half) {
    clearTimeout(typing);
    const d = half && unfinished();
    if (d) drafts.push(d);
    card = null;
    const done = keepDrafts();
    return d ? done ? "Kept unfinished in ☰ → Comments" : full() + " The unfinished comment is kept until you close mdview." : "";
  }
  function leave(half) {
    const { listed } = card, said = endCard(half);
    if (listed) showList(); else show(null);
    paint();
    if (said) app.toast(said);
  }
  function save() {
    const note = cleanText(el.note.value).trim(), { id } = card.c;
    if (!note) { problem("Write something first."); return el.note.focus(); }
    follow();
    const has = list.some((c) => c.id === id);
    if (!has && list.length >= MAX_COMMENTS) return problem(tooMany());
    if (!keep(has ? list.map((c) => (c.id === id ? { ...c, note } : c)) : [...list, { ...card.c, id: nextId(list), note }])) {
      keepDrafts();
      return problem(`Not saved. ${full()} Copy your text, or make room by deleting other comments.`);
    }
    leave(false);
    app.toast("Comment saved" + (list.length > 1 ? "" : ". ☰ → Comments lists them all."));
  }
  async function remove() {
    const { c } = card;
    if (busy) return;
    busy = true;
    const sure = await app.ask("Delete this comment?", "It can't be brought back.", ["Cancel", "Delete"]) === 1;
    busy = false;
    if (!sure || !card || card.c.id !== c.id) return;
    follow();
    if (!keep(list.filter((x) => x.id !== c.id))) return problem("Could not delete it. " + full());
    leave(false);
  }
  let typing = 0;
  el.note.addEventListener("input", () => { problem(""); clearTimeout(typing); typing = setTimeout(keepDrafts, 300); });
  $("#n-save").onclick = save;
  $("#n-cancel").onclick = () => leave(false);
  el.remove.onclick = remove;

  // ---------- all comments ----------
  function showList() {
    follow();
    const rows = [...list.map((c) => ({ c, half: drafts.find((d) => d.id === c.id) })), ...drafts.filter((d) => !d.id).map((c) => ({ c, half: c }))]
      .sort((x, y) => x.c.line - y.c.line || x.c.end - y.c.end || x.c.id - y.c.id);
    el.rows.replaceChildren(...rows.map(({ c, half }) => {
      const li = document.createElement("li"), b = document.createElement("button");
      const line = (cls, ...parts) => { const s = document.createElement("span"); s.className = cls; s.append(...parts); b.append(s); };
      line("n-where", ...where(c), ...(half ? [" · ", Object.assign(document.createElement("b"), { textContent: "unfinished" })] : []));
      line("n-line", short(c.quote, 160).replace(/\s+/g, " "));
      line("n-says", short((half || c).note, 300));
      b.onclick = () => { reveal(c); edit(c, true); };
      li.append(b);
      return li;
    }));
    el.none.hidden = rows.length > 0;
    for (const id of ["#n-copy", "#n-share"]) $(id).hidden = !list.length;
    $("#n-clear").hidden = !rows.length;
    show("list", "Comments");
  }
  // Scroll to a passage, near the top: the sheet covers the rest.
  function reveal(c) {
    if (c.stale) return;
    app.goTo(c.line);
    const m = marks.find((x) => x.c === c || (c.id && x.c.id === c.id));
    if (!m) return;
    for (let x = m.range ? m.range.startContainer : m.els[0]; x && x !== el.article; x = x.parentNode) if (x.tagName === "DETAILS") x.open = true;
    const box = (m.range || m.els[0])?.getBoundingClientRect(), pane = el.preview.getBoundingClientRect();
    if (box) el.preview.scrollTop += box.top - pane.top - 40;
  }
  const missing = () => (drafts.length ? ", without the unfinished " + (drafts.length > 1 ? "ones" : "one") : "");
  function prompt() {
    follow();
    const { folder } = doc, path = folder && folder.path && folder.path.join("/");
    const name = folder && folder.github ? `${folder.name}: ${path}` : path || doc.name;
    return commentsPrompt(name, list, app.isDirty() && !(folder && folder.github));
  }
  async function copy() {
    try {
      await navigator.clipboard.writeText(prompt());
      app.toast(`${plural(list.length)} copied${missing()}`);
    } catch { app.toast("Could not copy the comments. Try Share… instead."); }
  }
  async function share() {
    const t = prompt();
    try {
      await app.share({ name: shareName(doc.name, "-comments.txt"), mime: "text/plain", text: t, asFile: t.length > SHARE_CHARS });
    } catch (e) { if (e.name !== "AbortError") app.toast(app.msg(e)); }
  }
  async function clear() {
    if (busy) return;
    const n = list.length + drafts.filter((d) => !d.id).length, mine = key;
    busy = true;
    const sure = await app.ask(n > 1 ? `Delete all ${n} comments?` : "Delete the comment?",
      `${doc.name}: ${n > 1 ? "they" : "it"} can't be brought back.`, ["Cancel", "Delete"]) === 1;
    busy = false;
    if (!sure || mine !== key) return;
    if (!keep([])) return app.toast("Could not delete them. " + full());
    drafts = [];
    keepDrafts();
    showList();
    paint();
  }
  el.entry.onclick = () => { app.closeDrawer(); showList(); };
  $("#n-copy").onclick = copy;
  $("#n-share").onclick = share;
  $("#n-clear").onclick = clear;

  // ---------- the sheet ----------
  function show(what, title = "") {
    el.sheet.hidden = !what;
    if (what) $("#toast").classList.remove("show");   // it would cover the text
    el.card.hidden = what !== "card";
    el.list.hidden = what !== "list";
    el.title.textContent = title;
    if (what) el.sheet.querySelector(".nbox").focus({ preventScroll: true });
    else if (el.sheet.contains(document.activeElement)) document.activeElement.blur();   // the keyboard goes
    offer();
  }
  function back() {   // true: there was something to close
    if (el.sheet.hidden) return false;
    if (card) leave(true); else show(null);
    return true;
  }
  $("#n-close").onclick = back;
  el.sheet.addEventListener("click", (e) => { if (e.target === el.sheet) back(); });

  // A tap on a marked passage opens its comment, unless it only ends a selection.
  let had = false;
  document.addEventListener("pointerdown", () => { had = !!selected(); }, true);
  el.article.addEventListener("click", (e) => {
    if (had || selected() || e.defaultPrevented || e.target.closest("a, area, button, input, select, textarea, summary, label, audio, video")) return;
    const over = (b) => e.clientX >= b.left - 2 && e.clientX <= b.right + 2 && e.clientY >= b.top - 2 && e.clientY <= b.bottom + 2;
    let best = null;
    for (const { c, range, els } of marks) {
      const hit = els.some((x) => x.contains(e.target)) || (range && over(range.getBoundingClientRect()) && [...range.getClientRects()].some(over));
      if (hit && (!best || c.quote.length < best.quote.length)) best = c;
    }
    if (best) edit((best.id && list.find((c) => c.id === best.id)) || best);
  });

  // Drawn again, search marks, a diagram that is ready: all of these replace nodes the marks are in.
  const drawn = new MutationObserver(() => { if (!app.shown()) paint(); });   // a large file: once more when all of it is there
  drawn.observe(el.article, { childList: true, subtree: true });
  new MutationObserver(() => { if (document.body.dataset.mode !== drawnIn) paint(); offer(); }).observe(document.body, { attributes: true, attributeFilter: ["data-mode"] });
  let paper = false;
  new MutationObserver(() => {
    if (root.classList.contains("printing") !== paper) { paper = !paper; paint(); }
  }).observe(root, { attributes: true, attributeFilter: ["class"] });
  // While typing the passages are followed in small steps, which finds more of them than one big one.
  let writing = 0;
  $("#editor").addEventListener("input", () => { clearTimeout(writing); if (list.length || drafts.length) writing = setTimeout(follow, 800); });
  const pause = () => { if (card) keepDrafts(); };
  document.addEventListener("visibilitychange", () => { if (document.hidden) pause(); });
  window.addEventListener("pagehide", pause);

  return { open, moved, follow, back, paint, unmark, isOpen: () => !el.sheet.hidden };
}
