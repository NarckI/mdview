// The search box of the folder browser and the list of what was found. foldersearch.js does the searching; app.js opens
// a result (openFound) and brings the list back when the user returns from it (showResults).
import { FolderSearch } from "./foldersearch.js";

const TYPED_MS = 400;   // after the last letter: every search asks the storage app for files
const FEW = 3;          // lines shown of a file at first

function make(tag, className, text) {
  const e = document.createElement(tag);
  e.className = className;
  if (text !== undefined) e.textContent = text;   // names and lines come from files: never as HTML
  return e;
}

// app: { MdFile, browse(folder, path), own(folder, path): its text if it has unsaved edits, open(state, path, line) }
export function folderSearchUi(app) {
  const $ = (s) => document.querySelector(s);
  const browser = $("#browser"), entries = $("#browser ul"), box = $("#fs-box"), input = $("#fs-q"), found = $("#fs-found"),
    note = $("#fs-status");
  let folder = null, listed = null;   // the folder shown, and the one whose files are in `entries`
  // The search on screen: { query, folder, job, list: its rows, rest: files with "more lines" }. Results the user can come
  // back to are such an object too, kept in historyStack.
  let now = null;
  let timer = 0, frame = 0;

  function drop() {
    clearTimeout(timer);
    now?.job.stop();
    now = null;
  }
  function display(results) {
    found.hidden = note.hidden = !results;
    entries.hidden = results;
  }
  function put(list) { found.replaceChildren(list); }
  function say(text, busy = false) {
    note.setAttribute("aria-busy", busy);   // a screen reader waits for the end
    note.textContent = text;
  }

  // Another folder is shown.
  function show(at) {
    drop();
    folder = listed = at;
    input.value = "";
    box.hidden = !!at.github;   // it would download every file
    display(false);
  }
  function close() { drop(); input.value = ""; found.replaceChildren(); }
  // Back to the files of the folder.
  function leave() {
    close();
    if (listed === folder) { display(false); browser.scrollTop = 0; }
    else app.browse(folder, folder.path);
  }
  function back() {
    if (found.hidden && !input.value) return false;
    leave();
    return true;
  }

  // Without the space phone keyboards put after a word.
  const wanted = () => input.value.trim();
  function typed(delay) {
    const query = wanted();
    if (!input.value) return leave();
    if (delay && now?.query === query) return;
    drop();
    timer = setTimeout(() => begin(query), query.length < 2 ? 0 : delay);
  }
  function begin(query) {
    const at = folder, { tree } = at;
    const list = make("ul", "");
    display(true);
    put(list);
    browser.scrollTop = 0;
    if (query.length < 2) return say("Type at least 2 characters");
    const job = new FolderSearch(query, {
      path: at.path,
      list: async (o) => (await app.MdFile.listFolder({ tree, ...o })).entries,
      read: async (o) => (await app.MdFile.readPath({ tree, ...o })).text,
      own: (path) => app.own(at, path),
    });
    const state = now = { query, folder: at, job, list };
    job.run(() => { if (now === state) draw(); });
    say(job.status(), true);
  }

  // Shows what was found since the last time: a little at a time, and only as far as the user has scrolled, because
  // thousands of rows make every change slow on a phone.
  function draw() {
    frame ||= requestAnimationFrame(() => {
      frame = 0;
      if (!now) return;
      const { job, list } = now;
      say(job.status(), !job.done);
      if (!job.found.length || browser.scrollHeight - browser.scrollTop > 4 * browser.clientHeight) return;
      list.append(...job.found.splice(0, 20).map((item) => fileRow(now, item)));
      draw();
    });
  }
  function fileRow(state, { path, count, lines, more }) {
    const li = make("li", ""), head = make("button", "fs-file"), dir = path.slice(state.folder.path.length, -1).join("/");
    head.append(make("span", "fs-name", path[path.length - 1]), make("span", "fs-count", count.toLocaleString("en")));
    head.lastChild.setAttribute("aria-label", count === 1 ? "1 match" : count + " matches");
    if (dir) head.append(make("span", "fs-dir", dir));
    head.onclick = () => open(state, head, path, lines[0]);
    li.append(head);
    const add = (rows) => {
      for (const row of rows) {
        const b = make("button", "fs-line"), text = make("span", "fs-text");
        row.parts.forEach((s, i) => { if (s) text.append(i % 2 ? make("mark", "", s) : s); });
        b.append(make("span", "fs-n", row.line + 1), text);
        b.onclick = () => open(state, b, path, row);
        li.append(b);
      }
    };
    const shown = lines.length > FEW + 1 ? FEW : lines.length;
    const last = () => { if (more) li.append(make("p", "fs-note", `Only the first ${lines.length} lines are listed.`)); };
    add(lines.slice(0, shown));
    if (shown === lines.length) last();
    else {
      const all = make("button", "fs-more", `${lines.length - shown}${more ? "+" : ""} more lines`);
      all.onclick = () => {
        const next = all.previousSibling;
        all.remove();
        add(lines.slice(shown));
        last();
        next.nextSibling.focus({ preventScroll: true });
      };
      li.append(all);
    }
    return li;
  }
  async function open(state, button, path, row) {
    if (now !== state) return;
    state.job.hold();   // the file comes first
    state.from = button;
    try { await app.open(state, path, row); }
    finally { if (now === state) state.job.go(); }
  }

  // Takes the results off the screen, for restore().
  function park(state) {
    state.top = state.from.getBoundingClientRect().top;
    if (now === state) now = null;
  }
  // Where the user left them. The browser is open at their folder again.
  function restore(state) {
    drop();
    now = state;
    folder = state.folder;
    input.value = state.query;
    box.hidden = false;
    display(true);
    put(state.list);
    const { from } = state;
    for (const b of state.list.querySelectorAll(".fs-last")) b.classList.remove("fs-last");
    from.classList.add("fs-last");
    browser.scrollTop += from.getBoundingClientRect().top - state.top;
    from.focus({ preventScroll: true });
    state.job.go();
    draw();
  }

  browser.addEventListener("scroll", () => { if (now?.job.found.length) draw(); });
  input.addEventListener("input", () => typed(TYPED_MS));
  input.addEventListener("keydown", (e) => {
    if (e.key !== "Enter" || e.isComposing) return;
    e.preventDefault();
    input.blur();   // the keyboard covers the results
    if (!now || now.query !== wanted() || now.job.failed) typed(0);
  });
  // The same search from the start, when only its words are known. The browser is open at its folder.
  function again(query) {
    input.value = query;
    begin(query);
  }
  return { show, close, back, park, restore, again, shows: (state) => now === state };
}
