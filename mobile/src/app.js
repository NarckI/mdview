// mdview for Android: the whole UI. One document at a time, preview / edit (side by side on wide screens),
// find and replace, recent files, themes, text size, update notice from GitHub releases.
import { githubClient, githubTarget } from "./github.js";
import { exportHtml, shareName } from "./exporthtml.js";
import DOMPurify from "dompurify";
import katex from "katex";
import { App } from "@capacitor/app";
import { SystemBars, registerPlugin } from "@capacitor/core";
import { bookmarkAt, updateBookmarks, resolveRel, isMarkdownName, isImageName, recentPositions, renderBody, renderParts, parseRelease, newer, plainHref } from "./render.js";
import { findAll, searcher, replacement } from "./find.js";
import { editorHistory, putText } from "./undo.js";
import { noteLink, noteAt, findNote, findRepoNote } from "./notes.js";
import { locateLine } from "./foldersearch.js";
import { folderSearchUi } from "./foldersearch-ui.js";
import { newlineOf, withNewline, editorText, textId, draftBase, changedOnDisk, returnAction, saveQuestion, SAVE_CHOICES } from "./diskcheck.js";
import { MdFile, isNative } from "./files.js";
import { LARGE, PART, buildPieces } from "./pieces.js";
import { commentsUi } from "./comments-ui.js";
import { boxAt, ticksUi } from "./ticks.js";
import { ReadingChanges, readSeen, addSeen, unpackKeys } from "./changes.js";
import { markChanges, unmarkChanges, replaceMarked } from "./changemarks.js";

const VERSION = __VERSION__;
const REPO = "https://github.com/NarckI/mdview";
const LATEST = "https://api.github.com/repos/NarckI/mdview/releases/latest";
const LATEST_KEY = "mdview.latest", INSTALLING = "mdview.installing";
const UPDATE_EVERY = 6 * 3600 * 1000;
const MAX_RECENT = 15;
const READ_AGAIN_MS = 10000;

const $ = (s) => document.querySelector(s);
const el = {
  bar: $("#bar"), name: $("#name"), dirty: $("#dirty"), main: $("#main"),
  welcome: $("#welcome"), editor: $("#editor"), preview: $("#preview"), article: $("#preview article"),
  mode: $("#b-mode"), save: $("#b-save"), find: $("#b-find"), update: $("#b-update"),
  findbar: $("#findbar"), fq: $("#f-q"), fr: $("#f-r"), fcount: $("#f-count"), frow: $("#f-replace-row"),
  fmt: $("#fmt"), drawer: $("#drawer"), scrim: $("#scrim"), recent: $("#recent"), wrecent: $("#w-recent"),
  dialog: $("#dialog"), toast: $("#toast"),
};
// A heading like "Outline" or "Images" gives an id the page itself uses (its styles and code would take the heading
// for a part of the app) or that DOMPurify drops because it hides a property. Those ids get a prefix.
const DOC_ID = "doc:", APP_IDS = new Set(["katex-css", ...Array.from(document.querySelectorAll("[id]"), e => e.id)]);
const form = document.createElement("form");
// The source lines of a block (data-lines="key:first-end", see render.js) become element.mdLines = [first, end] while
// DOMPurify passes by: checking one more attribute on every block and removing it later is slow in a large file.
// Only with the key of this render: raw HTML in a document can have the attribute as well.
let linesKey = "";
DOMPurify.addHook("uponSanitizeAttribute", (node, data) => {
  const v = data.attrValue;
  if (data.attrName === "data-lines") {
    const [key, range] = v.split(":");
    if (key === linesKey) node.mdLines = range.split("-").map(Number);
    node.removeAttribute("data-lines");
    data.forceKeepAttr = true;   // it is gone already, nothing to check
  } else if (data.attrName === "src" && node.nodeName === "INPUT" && doc.folder?.github) {
    data.keepAttr = false;   // a picture button would be loaded
  } else if ((data.attrName === "id" || data.attrName === "name") && (APP_IDS.has(v) || v in document || v in form)) data.attrValue = DOC_ID + v;
});

// ---------- settings ----------
const DEFAULTS = { theme: "auto", textSize: 100, editorSize: 15, wrap: true, showFront: true, markChanges: true, openInEdit: false, checkUpdates: true };
function loadSettings() {
  let s = {};
  try { s = JSON.parse(localStorage.getItem("mdview.settings") || "{}") || {}; } catch { s = {}; }
  const out = { ...DEFAULTS };
  if (["auto", "light", "dark"].includes(s.theme)) out.theme = s.theme;
  if (Number.isFinite(s.textSize)) out.textSize = Math.min(200, Math.max(60, s.textSize));
  if (Number.isFinite(s.editorSize)) out.editorSize = Math.min(28, Math.max(10, s.editorSize));
  for (const k of ["wrap", "showFront", "markChanges", "openInEdit", "checkUpdates"]) if (typeof s[k] === "boolean") out[k] = s[k];
  return out;
}
let settings = loadSettings();
// Full storage must not stop what the user asked for: the change then lasts until the app closes.
function store(key, value) {
  try { put(key, value); } catch { /* storage full */ }
}
// Every write but those of the undo steps, the hashes for change marks and the state of the screen: they make room for
// anything else, in this order.
const SEEN_KEY = "mdview.seen", UNDO_KEY = "mdview.undo", SCREEN_KEY = "mdview.screen";
function put(key, value, spare = [UNDO_KEY, SEEN_KEY, SCREEN_KEY]) {
  for (const other of spare) {
    try { return localStorage.setItem(key, value); }
    catch { localStorage.removeItem(other); }
  }
  localStorage.setItem(key, value);
}
function setSetting(k, v) {
  settings[k] = v;
  store("mdview.settings", JSON.stringify(settings));
  applySettings();
}
function applySettings() {
  const root = document.documentElement;
  if (settings.theme === "auto") root.removeAttribute("data-theme"); else root.setAttribute("data-theme", settings.theme);
  root.style.setProperty("--text-size", settings.textSize + "%");
  root.style.setProperty("--editor-size", settings.editorSize + "px");
  el.editor.wrap = settings.wrap ? "soft" : "off";
  el.editor.classList.toggle("nowrap", !settings.wrap);
  if (isNative) {
    const style = settings.theme === "dark" ? "DARK" : settings.theme === "light" ? "LIGHT" : "DEFAULT";
    SystemBars.setStyle({ style }).catch(() => {});
  }
}

// ---------- document state ----------
// id: a new number for every document shown, so async work can tell it was replaced. base: fingerprint of the file
// version the text started from. warned: fingerprint of a newer version the user was already told about.
// newKey: where a file without a uri keeps its draft. unanswered: an older draft was offered and is still kept.
// shown: like id, but the same after Save As. copyOf: { key, t } of the draft of a file that can't be read any more, when this
// document began as a copy of it: that draft goes when this one is saved or thrown away.
// discarded: the text the user chose to throw away, once another document takes its place.
// place: the reading place in a document without a uri, kept with the session (those of files are in mdview.positions).
// newline, encoding: how the file is written, so saving keeps them (the editor itself only has "\n").
const doc = { newline: "\n", encoding: "", newKey: "", place: null, unanswered: false, discarded: null, copyOf: null, id: 0, shown: 0, folder: null, open: false, uri: null, name: "untitled.md", saved: "", base: "", warned: "", writable: false, mode: "view" };
let renderTimer = 0, draftTimer = 0, renderedText = null;
let building = null;   // a large file whose preview isn't whole yet, see pieces.js

function text() { return el.editor.value; }
function isDirty() { return doc.open && text() !== doc.saved; }

const SESSION = "mdview.session";
let sessionDirty = false;
function rememberSession(dirty = isDirty()) {
  sessionDirty = dirty;
  const { uri, name, folder, mode, newKey, place, unanswered, copyOf } = doc;
  const session = JSON.stringify({ uri, name, folder, mode, dirty, newKey, place, unanswered, copyOf });
  if (!doc.open) return forgetSession();
  rememberScreen();
  try { put(SESSION, session); }
  catch {   // storage full: another document must not come back instead of this one
    localStorage.removeItem(SESSION);
    try { localStorage.setItem(SESSION, session); } catch { /* then none does */ }
  }
}

function forgetSession() { for (const key of [SESSION, SCREEN_KEY, UNDO_KEY]) localStorage.removeItem(key); }

// ---------- Back, the find bar and undo, for a screen made again ----------
// Kept apart from the session and the draft, small, and the first to go: the document never depends on it.
const MAX_BACK = 50, MAX_FIND = 5000, MAX_UNDO = 300000;   // files, characters, characters
const backStep = (step) => step.found ? { found: { query: step.found.query, folder: step.found.folder } } : step;
function rememberScreen() {
  if (!doc.open) return;
  const { q, regex, caseSensitive, landed, cur } = findState, r = el.fr.value;
  const n = (doc.mode === "view" ? findState.marks : findState.matches).length;
  const find = !findState.open || q.length + r.length > MAX_FIND ? null
    : findState.resume || { q, r, regex, caseSensitive, landed, cur, n, replace: !el.frow.hidden };
  try { put(SCREEN_KEY, JSON.stringify({ key: draftKey(), find, back: historyStack.slice(-MAX_BACK).map(backStep) }), [UNDO_KEY]); }
  catch { localStorage.removeItem(SCREEN_KEY); }
}
// key: the document it has to belong to. Anything that isn't as rememberScreen wrote it is left out.
function readScreen(key) {
  const screen = readDraft(SCREEN_KEY), text = (...all) => all.every((s) => typeof s === "string");
  if (screen?.key !== key) return { find: null, back: [] };
  const isFolder = (f) => text(f?.tree, f?.name) && Array.isArray(f.path) && text(...f.path);
  const isStep = (s) => s?.found ? text(s.found.query) && isFolder(s.found.folder) : text(s?.uri) && (!s.folder || isFolder(s.folder));
  const { find, back } = screen;
  return {
    find: text(find?.q, find?.r) && Number.isInteger(find.cur) && Number.isInteger(find.n) ? find : null,
    back: Array.isArray(back) && back.every(isStep) ? back : [],
  };
}
// The steps only fit the very text they left: its fingerprint goes with them, and one of the steps for damaged storage.
function rememberUndo() {
  const steps = edits.pack(MAX_UNDO);
  if (!steps) return localStorage.removeItem(UNDO_KEY);
  try { put(UNDO_KEY, [textId(text()), textId(steps), steps].join("\n"), []); }
  catch { localStorage.removeItem(UNDO_KEY); }
}
function restoreUndo(stored) {
  const [id, check, steps] = (stored || "").split("\n");
  if (steps && textId(steps) === check && textId(text()) === id) edits.unpack(steps);
  rememberUndo();   // Android can make the screen again right away
}

function keepFormat(file) {
  doc.newline = newlineOf(file.text);
  doc.encoding = file.encoding || "";
}

function showDoc(file, { mode, navigating = false, draft } = {}) {
  clearTimeout(draftTimer);
  finishDialog(-1);
  dropDiscarded();
  closeBrowser();
  if (!navigating) historyStack.length = 0;
  images.clear();
  locating = false;
  doc.folder = file.folder || null;
  rememberPlace();
  restoring = null;
  doc.open = true;
  doc.uri = file.uri || null;
  doc.newKey = doc.uri ? "" : file.newKey || freeKey();
  doc.copyOf = file.copyOf || null;
  doc.place = file.place || null;
  doc.unanswered = false;
  doc.name = file.name || "untitled.md";
  doc.id++; doc.shown++;
  doc.saved = editorText(file.text);
  keepFormat(file);
  doc.base = draft ? draftBase(draft, doc.saved) : textId(doc.saved);
  doc.warned = "";
  doc.writable = !!file.writable;
  el.editor.value = draft?.text ?? doc.saved;
  changes.open(doc.folder?.github ? null : doc.uri, doc.saved);
  changeAt = -1;
  edits.reset();
  localStorage.removeItem(UNDO_KEY);
  forgetPage();
  closeFind();
  setMode(mode || (settings.openInEdit || !file.uri ? "edit" : "view"), { keepPlace: false, at: lastPlace()?.line });
  el.preview.scrollTop = 0; el.editor.scrollTop = 0;
  updateTitle();
  comments.open();
  restorePlace();
  if (doc.uri) {
    if (file.persisted !== false) addRecent(doc.uri, doc.name);
    if (!draft && !doc.folder?.github) offerDraft();
  }
  if (!doc.folder) locateDoc();
}

function closeDoc() {
  rememberPlace();
  restoring = null;
  clearTimeout(draftTimer);
  finishDialog(-1);
  dropDiscarded();
  images.clear();
  historyStack.length = 0;
  doc.folder = null;
  locating = false;
  doc.id++; doc.shown++;
  doc.open = false; doc.uri = null; doc.saved = ""; el.editor.value = "";
  edits.reset();
  el.article.innerHTML = ""; forgetPage();
  changes.close(); showChanges();
  closeFind();
  setMode("view", { keepPlace: false });
  updateTitle(); renderRecent();
  comments.open();
}

function updateTitle() {
  el.name.textContent = doc.open ? doc.name : "mdview";
  const d = isDirty();
  if (d !== sessionDirty) rememberSession(d);
  el.dirty.hidden = !d;
  const repo = !!doc.folder?.github;
  el.save.hidden = !d && !repo;
  el.save.textContent = repo ? "Save As…" : "Save";
  $("#d-repo").hidden = !repo;
  $("#d-repo").textContent = repo ? "Browse " + doc.folder.name : "";
  $("#d-replace").hidden = repo;
  document.body.classList.toggle("has-doc", doc.open);
  el.welcome.hidden = doc.open;
  el.mode.hidden = !doc.open || repo;
  el.find.hidden = !doc.open;
}

// ---------- GitHub ----------
const tokenKey = "mdview.githubToken";
let client;
function repository(input) {
  client ||= githubClient(localStorage.getItem(tokenKey) || "");
  return client(input);
}

async function githubDialog() {
  closeDrawer();
  const saved = !!localStorage.getItem(tokenKey);
  const choice = ask("Open from GitHub", "Optional token stored in localStorage on this device." +
    (saved ? " Leave blank to reuse it." : ""), saved ? ["Cancel", "Forget token", "Open"] : ["Cancel", "Open"]);
  const box = el.dialog.querySelector(".dbody");
  const repo = document.createElement("input"), token = document.createElement("input");
  repo.placeholder = "owner/repo or GitHub URL";
  token.type = "password";
  token.autocomplete = "off";
  token.placeholder = "Personal access token (optional)";
  box.prepend(repo);
  box.append(token);
  repo.focus();
  const answer = await choice;
  const value = token.value.trim();
  token.value = "";
  token.remove();
  repo.remove();
  if (answer < 1) return;
  if (saved && answer === 1) {
    localStorage.removeItem(tokenKey);
    client = null;
    return toast("GitHub token removed");
  }
  try {
    const input = repo.value;
    const target = githubTarget(input);
    if (value) {
      if (!/^[a-zA-Z0-9_-]+$/.test(value)) return toast("Invalid GitHub token format.");
      put(tokenKey, value);
      client = null;
    }
    const previous = doc.uri;
    toast("Opening " + target.repo + "…");
    const tree = await repository(input);
    if (previous !== doc.uri) return;
    await openPath({ ...tree.folder, path: tree.first() });
  } catch (e) { toast(msg(e)); }
}

async function readFolderFile(folder) {
  return folder.github ? (await repository(folder.tree)).read(folder.path) : MdFile.readPath(folder);
}

// ---------- folders and relative links ----------
const browser = $("#browser");
let browsing = null;
const historyStack = [];
const images = new Map();
let locating = false;

function folderRow(list, name, icon, click) {
  const li = document.createElement("li");
  const b = document.createElement("button");
  b.className = "recent-item";
  b.innerHTML = icon + '<span class="rname"></span>';
  b.lastChild.textContent = name;
  b.onclick = click;
  li.append(b);
  list.append(li);
  return li;
}

async function refreshFolders() {
  try {
    const { folders = [] } = await MdFile.folders();
    for (const box of [$("#welcome .folders"), $("#drawer .folders")]) {
      box.hidden = !folders.length;
      const list = box.querySelector("ul");
      list.replaceChildren();
      for (const folder of folders) {
        const li = folderRow(list, folder.name, ICONS.folder, () => browse(folder));
        const x = document.createElement("button");
        x.className = "recent-x";
        x.innerHTML = ICONS.close;
        x.setAttribute("aria-label", "Forget " + folder.name);
        x.onclick = () => forget(folder);
        li.append(x);
      }
    }
  } catch (e) { toast(msg(e)); }
}

async function forget({ tree, name }) {
  if (await ask("Forget folder?", "Release access to " + name + "?", ["Cancel", "Forget"]) !== 1) return;
  try {
    await MdFile.release({ uri: tree });
    saveRecent(recentList().filter(it => !it.uri.startsWith(tree + "/")).map(it =>
      it.folder?.tree === tree ? { ...it, folder: null } : it));
    forgetSeen(tree);
    if (doc.folder?.tree === tree) {
      doc.folder = null;
      historyStack.length = 0;
      rememberSession();
      images.clear();
      render(true);
    }
    refreshFolders();
  } catch (e) { toast(msg(e)); }
}

function closeBrowser() {
  folderSearch.close();
  browsing = null;
  browser.hidden = true;
}

function upFolder() {
  if (browsing.path.length) browse(browsing, browsing.path.slice(0, -1));
  else closeBrowser();
}

function showBrowser(folder) {
  closeDrawer();
  browsing = folder;
  browser.hidden = false;
  browser.querySelector("strong").textContent = [folder.name, ...folder.path].join(" / ");
}

async function browse({ tree, name, github }, path = []) {
  const folder = { tree, name, path, github };
  showBrowser(folder);
  folderSearch.show(folder);
  const list = browser.querySelector("ul");
  list.replaceChildren();
  browser.scrollTop = 0;
  if (path.length) folderRow(list, "Up", ICONS.up, upFolder);
  try {
    const entries = github ? (await repository(tree)).entries(path) : (await MdFile.listFolder({ tree, path })).entries;
    if (browsing !== folder) return;
    for (const entry of entries) {
      const next = [...path, entry.name];
      folderRow(list, entry.name, entry.dir ? ICONS.folder : ICONS.file, () =>
        entry.dir ? browse(folder, next) : openPath({ ...folder, path: next }));
    }
    if (!entries.length) {
      const empty = document.createElement("li");
      empty.className = "muted";
      empty.textContent = "No Markdown files here.";
      list.append(empty);
    }
  } catch (e) { if (browsing === folder) toast(msg(e)); }
}

async function openFolder(attach = false) {
  closeDrawer();
  try {
    return await folderPicked(await MdFile.openFolder({ attach }), attach);
  } catch (e) { if (msg(e) !== "cancelled") toast(msg(e)); }
}
async function folderPicked(folder, attach) {
  refreshFolders();
  if (!attach) return browse(folder);
  if (await locateDoc(folder)) return true;
  toast("That folder doesn't contain this file.");
  await browse(folder);
}

async function locateDoc(picked) {
  const uri = doc.uri;
  if (!uri) return false;
  locating = true;
  try {
    const { tree, path } = await MdFile.locate({ uri, tree: picked?.tree });
    if (!tree || (picked && picked.tree !== tree)) return false;
    const folder = picked || ((await MdFile.folders()).folders || []).find(f => f.tree === tree);
    if (!folder || doc.uri !== uri) return false;
    doc.folder = { ...folder, path };
    rememberSession();
    if (recentList().some(it => it.uri === uri)) addRecent(uri, doc.name);
    if (renderedText !== null) loadImages(el.article);
    return true;
  } catch { return false; }
  finally { if (doc.uri === uri) locating = false; }
}

function jumpTo(fragment) {
  restoring = null;
  wholePage();
  const names = [fragment, DOC_ID + fragment];
  const target = fragment && [...el.article.querySelectorAll("[id], a[name]")]
    .find(e => names.includes(e.id) || names.includes(e.getAttribute("name")));
  if (target) alignPreview(target);
}

async function openPath(folder, href, fragment) {
  let previous = {};
  const panel = browsing;
  try {
    const file = await load(() => {
      previous = { uri: doc.uri, folder: doc.folder };
      return readFolderFile(folder);
    });
    if (!file || panel !== browsing) return;
    if (href) historyStack.push(previous);
    showDoc({ ...file, folder }, href ? { navigating: true, mode: "view" } : {});
    if (fragment) {
      restoring = folder;
      await waitForLayout(() => restoring !== folder);
      if (restoring === folder) jumpTo(fragment);
    }
  } catch (e) {
    if (folder.github && !href && !panel && !browsing && previous.uri === doc.uri)
      await browse(folder, folder.path.slice(0, -1));
    toast(href && !folder.github ? `Can't find ${href} in this folder.` : msg(e));
  }
}

async function followLink(href) {
  if (!doc.folder) {
    const last = href.split(/[?#]/)[0].split("/").pop();
    if (!isMarkdownName(resolveRel([], last)?.path[0])) return toast("mdview only opens Markdown files.");
    const choice = await ask("Open folder", `Open the folder that contains ${doc.name} to follow links and show images.`,
      ["Cancel", "Open folder"]);
    if (choice !== 1 || !(await openFolder(true))) return;
  }
  if (noteLink(href)) return followNote(href);
  const target = resolveRel(doc.folder.path.slice(0, -1), href);
  if (!target) return toast(`Can't find ${href} in this folder.`);
  if (!isMarkdownName(target.path[target.path.length - 1])) return toast("mdview only opens Markdown files.");
  await openPath({ ...doc.folder, path: target.path }, href, target.fragment);
}

// A [[Note]] link. Like Obsidian, the note is found by name if it isn't next to this file, anywhere in the open
// folder or repository. In a big folder that takes a while: another tap, leaving the document or editing it ends it.
let looking = null;
async function followNote(href) {
  const { folder, id, mode } = doc, { name, fragment } = noteLink(href), title = name.join("/");
  if (looking?.href === href && !looking.stop()) return;   // tapped again: it goes on
  const before = opening, panel = browsing;
  const mine = { href, stop: () => looking !== mine || doc.id !== id || doc.mode !== mode || doc.folder?.tree !== folder.tree ||
    opening !== before || browsing !== panel };
  looking = mine;
  const message = `Looking for ${title}…`, slow = setTimeout(() => { if (!mine.stop()) toast(message, true); }, 700);
  let path, more;
  try {
    const here = resolveRel(folder.path.slice(0, -1), href)?.path;
    if (folder.github) {
      const { paths } = await repository(folder.tree);
      path = here && paths.includes(here.join("/")) ? here : findRepoNote(name, paths);
    } else {
      const list = async (at) => (await MdFile.listFolder({ tree: folder.tree, ...at })).entries;
      if (here && await noteAt(here, list)) path = here;
      else if (!mine.stop()) ({ path, more } = await findNote(name, list, mine));
    }
    if (mine.stop()) return;
    if (!path) toast(`No note called ${title} ${folder.github ? "in this repository" : more ? "in the part of this large folder that was searched" : "was found"}.`);
  } catch (e) {
    if (!mine.stop()) toast(msg(e));
    return;
  } finally {
    clearTimeout(slow);
    if (el.toast.textContent === message) el.toast.classList.remove("show");
    if (looking === mine) looking = null;
  }
  if (!path) return;
  if (path.join("/") === folder.path.join("/")) return jumpTo(fragment);   // stay: loading it again would drop edits
  await openPath({ ...folder, path }, title, fragment);
}

// ---------- searching the text of a folder ----------
const isOpen = (folder, path) => doc.open && doc.folder?.tree === folder.tree && doc.folder.path.join("/") === path.join("/");
const folderSearch = folderSearchUi({
  MdFile, browse, open: openFound,
  own: (folder, path) => (isDirty() && isOpen(folder, path) ? text() : null),
});
// A line that was found, in the preview like a link's target: the editor can't show a mark without the keyboard.
// Back returns to the results (state).
async function openFound(state, path, row) {
  const folder = { ...state.folder, path }, panel = browsing, here = isOpen(folder, path);
  try {
    if (here) {   // stay: loading it again would drop edits
      folderSearch.park(state);
      closeBrowser();
      setMode("view", { keepPlace: false });
    } else {
      const file = await load(() => MdFile.readPath(folder));
      if (!file || panel !== browsing || !folderSearch.shows(state)) return;
      folderSearch.park(state);
      showDoc({ ...file, folder }, { mode: "view" });
    }
  } catch (e) { return toast(`Can't open ${path[path.length - 1]}: ${msg(e)}`); }
  historyStack.push({ found: state });
  rememberScreen();
  const { id } = doc;
  if (here) await checkDisk();   // the newest text, if there are no edits
  if (id === doc.id && !browsing && doc.mode === "view") await landOn(state.query, row);
}
function showResults(state) {
  if (!state.list) {   // from before the screen was made again: only what was searched and where
    browse(state.folder, state.folder.path);
    return folderSearch.again(state.query);
  }
  showBrowser(state.folder);
  folderSearch.restore(state);
}
// Goes to the match and marks it, as the find bar does.
async function landOn(query, row) {
  const now = locateLine(text(), query, row), line = now ? now.line : Math.min(row.line, text().split("\n").length - 1);
  let needle = "";
  if (now) {
    // The find bar knows fewer spellings of a letter than the search: then look for the one that is there.
    const [whole] = findAll(now.match, query).matches;
    needle = whole && whole[1] - whole[0] === now.match.length ? query : now.match;
    Object.assign(findState, { q: needle, cur: -1, regex: false, caseSensitive: false });
    for (const id of ["#f-case", "#f-regex"]) $(id).classList.remove("on");
    el.fq.value = needle;
    showFind(false);
    findState.landed = true;
    findHere(({ n }) => {
      if (n) return showCount(`${n} found`);
      closeFind();
      toast("This match can't be shown in the preview, only in the editor.");   // a link's address, for example
    });
  } else toast(`“${query}” is no longer in ${doc.name}.`);
  const go = () => {
    scrollPreviewToLine(line);
    const i = findState.landed ? matchAt(line, needle) : -1;
    if (i >= 0) goFind(i);
  };
  const place = restoring = { uri: doc.uri };   // instead of the remembered place
  go();
  await waitForLayout(() => restoring !== place || doc.mode !== "view");   // images and diagrams move it
  if (restoring !== place) return;
  restoring = null;
  if (doc.mode === "view") go();
}
// Which of the marks in the preview is the first one of a line of the source, or -1.
function matchAt(line, needle) {
  let block = null;
  for (const e of el.article.querySelectorAll("*")) if (e.mdLines && e.mdLines[0] <= line && line < e.mdLines[1]) block = e;   // the innermost
  if (!block) return -1;
  const inside = [];
  findState.marks.forEach(([m], i) => { if (block.contains(m)) inside.push(i); });
  const before = findAll(text().split("\n").slice(block.mdLines[0], line).join("\n"), needle).matches.length;
  const i = inside[Math.min(before, inside.length - 1)] ?? -1;
  for (let d = findState.marks[i]?.[0].closest("details"); d; d = d.parentElement.closest("details")) d.open = true;
  return i;
}

function loadImages(root) {
  const folder = doc.folder;
  // A picker file can acquire a tree after its first render. Restore only its images,
  // preserving headings, search marks and any in-progress layout or print work.
  for (const button of root.querySelectorAll(".image-placeholder")) {
    if (button.mdImage) replaceMarked(changed, button, button.mdImage);
  }
  for (const img of root.querySelectorAll("img[data-rel-src]")) {
    const src = img.dataset.relSrc;
    const placeholder = () => {
      const b = document.createElement("button");
      b.className = "image-placeholder";
      b.mdImage = img;
      if (img.hasAttribute("data-line")) b.dataset.line = img.dataset.line;
      b.textContent = folder ? "🖼 not found: " + src :
        "🖼 " + (img.alt || src.split("/").pop()) + " — tap to open its folder";
      if (folder?.github) b.disabled = true;
      else b.onclick = e => { e.preventDefault(); e.stopPropagation(); openFolder(true); };
      replaceMarked(changed, img, b);
    };
    const target = folder && resolveRel(folder.path.slice(0, -1), src);
    if (!target || !isImageName(target.path[target.path.length - 1])) { placeholder(); continue; }
    const key = JSON.stringify([folder.tree, target.path]);
    if (!images.has(key)) {
      const request = folder.github ? repository(folder.tree).then(tree => tree.image(target.path))
        : MdFile.readImage({ tree: folder.tree, path: target.path });
      images.set(key, request.then(({ mime, data }) => `data:${mime};base64,${data}`));
    }
    img.mdPending = true;
    images.get(key).then(url => {
      if (!img.isConnected) return;
      img.onerror = placeholder;
      img.src = url;
      img.mdPending = false;
    }, e => { if (folder.github && img.isConnected) toast(msg(e)); placeholder(); });
  }
}

// ---------- rendering ----------
// at: the reader's place, a line. Then a large file is on the page only around it when this returns, and the rest follows.
// Without it all of the document is there.
function render(force, at) {
  const t = text();
  if (!force && t === renderedText) {
    if (at === undefined) wholePage(); else building?.resume();
    return;
  }
  if (at === undefined) wholePage();   // the scroll position counts from the first piece until all of the document is there
  forgetPage();
  renderedText = t;
  linesKey = "k" + Math.random().toString(36).slice(2);
  if (at === undefined || t.length < LARGE || !renderPieces(t, at)) {
    el.article.replaceChildren(safeFragment(renderBody(t, settings.showFront, linesKey)));
    decorate(el.article);
  }
  showChanges();
  // In the editor a search selects its match, and the next key typed would replace it.
  if (findState.open && findState.q && doc.mode === "view") runFind(true);
}
function renderPieces(t, line) {
  try {
    building = buildPieces({
      view: el.preview, article: el.article, line, parts: renderParts(t, settings.showFront, linesKey, PART),
      make(html) {
        const fragment = safeFragment(html);
        decorate(fragment);
        return fragment;
      },
      ready() { building = null; showChanges(); comments.paint(); resumeFind(); },
      failed() {
        const line = previewTopLine();
        forgetPage(); render(true);
        scrollPreviewToLine(line);
      },
    });
  } catch { building = null; }   // renderBody says what is wrong
  return !!building;
}
// All of the document on the page, now. For everything that asks about more than what the reader sees.
function wholePage() { building?.whole(); }
function forgetPage() {
  building?.stop();
  building = renderedText = null;
}
// The document's HTML without what could run or pass for a part of the app.
function safeFragment(html) {
  // Keep relative URLs inert until the folder provider supplies their bytes.
  const fragment = DOMPurify.sanitize(html, {
    RETURN_DOM_FRAGMENT: true, ADD_ATTR: ["data-line", "target"],
    TRUSTED_TYPES_POLICY: null,   // it would only wrap each value for a rule this page doesn't have (its Content-Security-Policy), slowly
    FORBID_TAGS: ["style", "form"], FORBID_ATTR: ["srcset", "data-rel-src"],
    ...(doc.folder?.github ? {
      USE_PROFILES: { html: true },
      FORBID_TAGS: ["style", "form", "audio", "video", "source", "track"],
      FORBID_ATTR: ["srcset", "data-rel-src", "style", "background", "poster", "ping"],
    } : {}),
  });
  if (doc.folder?.github) {   // of all fields only our own task boxes, and those can't be ticked
    for (const x of fragment.querySelectorAll("input")) if (!x.dataset.mdtask?.startsWith(linesKey + ":")) x.remove();
  }
  ticks.enable(fragment, linesKey, !doc.folder?.github);
  // Raw HTML in a document must not look like the app's marks.
  for (const x of fragment.querySelectorAll(".mdnew, .mdcut, .mdcut-end, .mdnote")) x.classList.remove("mdnew", "mdcut", "mdcut-end", "mdnote");
  for (const img of fragment.querySelectorAll("img[src]")) {
    const src = img.getAttribute("src").trim();
    if (/^(?:[a-z][a-z0-9+.-]*:|\/\/)/i.test(src)) {
      if (doc.folder?.github && !/^data:image\//i.test(src)) img.removeAttribute("src");
      continue;
    }
    img.dataset.relSrc = src;
    img.removeAttribute("src");
  }
  return fragment;
}
function decorate(root) {
  renderMath(root);
  loadImages(root);
  renderMermaid(root);
  for (const box of root.querySelectorAll(".wrap-code")) {
    const b = document.createElement("button");
    b.type = "button"; b.className = "btn-copy"; b.setAttribute("aria-label", "Copy code");
    box.appendChild(b);
  }
}

// ---------- ticking task boxes in the preview ----------
const ticks = ticksUi({ view: el.preview, tick });
// An edit like typing: undo, draft and the title follow from the input event. The page already shows the box as it is
// now, so it isn't rendered again.
function tick(line, on) {
  const e = el.editor, t = text(), at = t === renderedText ? boxAt(t, line) : -1;
  if (at < 0 || (t[at] !== " ") !== !on) {
    toast("The text has changed: this box was not ticked. Try again.");
    render();
    return false;
  }
  const { selectionStart, selectionEnd, selectionDirection } = e;
  edits.note(at);
  e.setRangeText(on ? "x" : " ", at, at + 1, "end");
  if (!/\[x\]:/i.test(t)) renderedText = text();   // else "[x]" can be a link
  e.dispatchEvent(new Event("input"));
  e.setSelectionRange(selectionStart, selectionEnd, selectionDirection);
  if (text() !== renderedText) {
    wholePage();   // for the same scroll position
    const top = el.preview.scrollTop;
    render();
    el.preview.scrollTop = top;
  } else if (changed.length) showChanges();   // the marks belong to lines of the new text now
  return true;
}

// ---------- what changed since the file was last read ----------
// changes.js decides what is news, changemarks.js marks it. changed: the elements of each change, in page order.
const changes = new ReadingChanges({
  on: () => settings.markChanges,
  get: (uri) => { const s = readSeen(localStorage.getItem(SEEN_KEY)).find((x) => x.u === uri); return s ? unpackKeys(s.k) : null; },
  put: (uri, keys) => writeSeen((list) => addSeen(list, uri, keys)),
});
const changeBar = $("#changes");
let changed = [], changeAt = -1;
function writeSeen(edit) {
  try { put(SEEN_KEY, JSON.stringify(edit(readSeen(localStorage.getItem(SEEN_KEY)))), [UNDO_KEY]); }
  catch { localStorage.removeItem(SEEN_KEY); }   // full: what was read is the first thing to go after the undo steps
}
function forgetSeen(tree) {
  if (doc.uri?.startsWith(tree + "/")) changes.reset(null);   // the marks on screen go with the next render
  writeSeen((list) => list.filter((s) => !s.u.startsWith(tree + "/")));
}
function showChanges() {
  unmarkChanges(changed);
  let ranges = doc.open && renderedText !== null ? changes.show(renderedText) : [];
  if (building) {   // what is on the page is marked at once, the button waits until all changes can be counted
    const [first, end] = building.lines();
    ranges = ranges.filter(([a, b]) => a >= first && Math.max(a + 1, b) <= end);
  }
  changed = markChanges(el.article, ranges, renderedText);
  if (changeAt >= changed.length) changeAt = -1;
  changeBar.hidden = !changed.length || !!building;
  $("#main").classList.toggle("has-changes", !changeBar.hidden);
  countChanges();
}
function countChanges() {
  const n = changed.length, word = n === 1 ? "change" : "changes", at = changeAt < 0 ? "" : `${changeAt + 1} of `;
  $("#c-count").textContent = at ? at + n : `${n} ${word}`;
  $("#c-next").setAttribute("aria-label", `${at}${n} ${word}, go to the next one`);
}
// To the next change: from the current one while it is in view, else from the view. After the last comes the first.
function nextChange() {
  wholePage();
  const n = changed.length, view = el.preview.getBoundingClientRect();
  if (!n) return;
  restoring = null;
  // Of something in a closed <details>: the place of that. Hidden HTML has none.
  const box = (i) => {
    let e = changed[i][0];
    while (e !== el.article && !e.getClientRects().length) e = e.parentElement;
    return e.getBoundingClientRect();
  };
  let i = changeAt + 1;
  if (changeAt < 0 || box(changeAt).bottom <= view.top || box(changeAt).top >= view.bottom) {
    for (i = 0; i < n && box(i).bottom <= view.top; i++);
  }
  let target;
  for (let tries = 0; tries < n && !target?.getClientRects().length; tries++, i++) {
    changeAt = i % n;
    target = changed[changeAt][0];
    for (let d = target.closest("details"); d; d = d.parentElement.closest("details")) d.open = true;
  }
  if (!target.getClientRects().length) return;
  const r = target.getBoundingClientRect();
  el.preview.scrollTop += r.top - view.top - (r.height > view.height * 0.7 ? 8 : (view.height - r.height) / 2);
  countChanges();
}
$("#c-next").onclick = nextChange;
$("#c-clear").onclick = () => { changes.clear(); showChanges(); };
// In the background the app can be ended at any time.
const countAsRead = () => { if (doc.open) changes.read(); };
document.addEventListener("visibilitychange", () => { if (document.hidden) countAsRead(); });
window.addEventListener("pagehide", countAsRead);

// Math: render.js leaves the TeX in .math-inline / .math-display / .math-block elements (after DOMPurify);
// KaTeX draws them here. Its stylesheet and fonts (www/katex, copied by build.mjs) load with the first formula.
function renderMath(root) {
  const els = root.querySelectorAll(".math-inline, .math-display, .math-block");
  if (!els.length) return;
  if (!document.getElementById("katex-css")) {
    const link = document.createElement("link");
    link.id = "katex-css"; link.rel = "stylesheet"; link.href = "katex/katex.min.css";
    document.head.appendChild(link);
  }
  for (const m of els) {
    const tex = m.mdTex = m.textContent;
    try {
      katex.render(tex, m, { displayMode: !m.classList.contains("math-inline"), throwOnError: false, trust: false,
        strict: "ignore", maxSize: 50, maxExpand: 1000 });
    } catch { m.textContent = tex; m.classList.add("math-error"); }
  }
}
// Mermaid: render.js leaves the source in .mermaid-block (after DOMPurify). The library (www/mermaid, copied by
// build.mjs, ~6 MB) loads with the first diagram. Each diagram is drawn on its own (strict: no scripts or
// clicks), so a broken one keeps its source plus the error. SVGs are kept by theme + source, so re-rendering
// while typing doesn't flash the source.
let mermaidLoad = null, mermaidTheme = null, mermaidN = 0;
const mermaidSvg = new Map();
function loadMermaid() {
  if (!mermaidLoad) {
    mermaidLoad = new Promise((ok, fail) => {
      const s = document.createElement("script");
      s.src = "mermaid/mermaid.min.js";
      s.onload = () => ok(globalThis.mermaid);
      s.onerror = () => { mermaidLoad = null; s.remove(); fail(new Error("mermaid didn't load")); };
      document.head.appendChild(s);
    });
  }
  return mermaidLoad;
}
function isDark() {
  const t = document.documentElement.getAttribute("data-theme");
  return t ? t === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
}
function renderMermaid(root, redo) {
  const els = [...root.querySelectorAll(redo ? ".mermaid-block" : ".mermaid-block:not(.mermaid-done)")];
  if (!els.length) return;
  for (const m of els) if (m.mdSrc == null) m.mdSrc = m.textContent;
  loadMermaid().then((mermaid) => {
    const theme = isDark() ? "dark" : "default";
    if (theme !== mermaidTheme) {
      mermaidTheme = theme;
      mermaid.initialize({ startOnLoad: false, securityLevel: "strict", theme, suppressErrorRendering: true });
    }
    for (const m of els) {
      if (!m.isConnected) continue;
      m.classList.add("mermaid-done");
      const key = theme + "\n" + m.mdSrc;
      if (mermaidSvg.has(key)) {
        m.mdTheme = theme;
        m.innerHTML = mermaidSvg.get(key);
        m.classList.remove("mermaid-error");
        continue;
      }
      mermaid.render("mdmm" + (++mermaidN), m.mdSrc).then(({ svg }) => {
        mermaidSvg.set(key, svg);
        if (mermaidSvg.size > 60) mermaidSvg.delete(mermaidSvg.keys().next().value);
        if (m.isConnected && mermaidTheme + "\n" + m.mdSrc === key) {
          m.mdTheme = theme;
          m.innerHTML = svg;
          m.classList.remove("mermaid-error");
        }
      }, (err) => {
        m.mdTheme = theme; m.textContent = m.mdSrc; m.classList.add("mermaid-error");
        const msg = document.createElement("div"); msg.className = "mermaid-msg";
        msg.textContent = String((err && err.message) || err).split("\n").slice(0, 4).join("\n");
        m.appendChild(msg);
      });
    }
  }, () => {});   // not loaded: the source stays
}
new MutationObserver(() => renderMermaid(el.article, true))
  .observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => renderMermaid(el.article, true));
function scheduleRender() {
  clearTimeout(renderTimer);
  renderTimer = setTimeout(() => render(), text().length > 200000 ? 400 : 120);
}

// ---------- modes and keeping the place ----------
function isWide() { return window.innerWidth >= 840; }
function lineAtCaret() { return text().slice(0, el.editor.selectionStart).split("\n").length - 1; }
function previewTopLine() {
  const blocks = el.article.querySelectorAll("[data-line]");
  const top = el.preview.getBoundingClientRect().top;
  let line = 0;
  for (const b of blocks) {
    if (b.getBoundingClientRect().bottom > top + 4) { line = +b.dataset.line; break; }
    line = +b.dataset.line;
  }
  return line;
}
// Persist the top source block and the fraction already read within it.
let positionTimer, restoring = null;
function positions() {
  try {
    const list = JSON.parse(localStorage.getItem("mdview.positions"));
    if (Array.isArray(list)) return list.filter(p => p && Number.isFinite(p.line) && Number.isFinite(p.offset));
  } catch {}
  return [];
}

const placeOf = (uri) => positions().find(p => p.uri === uri);
const lastPlace = () => doc.uri ? placeOf(doc.uri) : doc.place;   // where the open document was left

function rememberPlace() {
  clearTimeout(positionTimer);
  if (!doc.open || restoring) return;
  let line = 0, offset = 0;
  if (document.body.dataset.mode === "edit") {
    // the reverse of scrollEditorToLine, or the place would go up a line each time
    const { scrollTop, scrollHeight } = el.editor;
    line = scrollTop ? Math.round((scrollTop + 8) / Math.max(1, scrollHeight) * text().split("\n").length) : 0;
  } else if (el.preview.scrollTop || building?.above()) {
    line = previewTopLine();
    const block = el.article.querySelector(`[data-line="${line}"]`);
    if (block) {
      const box = block.getBoundingClientRect();
      offset = (el.preview.getBoundingClientRect().top - box.top) / Math.max(1, box.height);
    }
  }
  if (!doc.uri) {
    doc.place = { line, offset };
    return rememberSession();
  }
  const list = recentPositions(positions(), { uri: doc.uri, line, offset });
  try { put("mdview.positions", JSON.stringify(list)); } catch {}
}

async function waitForLayout(cancelled, redraw = false) {
  const start = Date.now();
  await new Promise(resolve => requestAnimationFrame(resolve));
  while (!cancelled() && Date.now() - start < 4000) {
    const pending = locating || document.fonts.status === "loading" ||
      [...el.article.querySelectorAll("img")].some(i => i.mdPending || !i.complete) ||
      [...el.article.querySelectorAll(".mermaid-block")].some(m =>
        !m.querySelector("svg,.mermaid-msg") || (redraw && m.mdTheme !== "default" && Date.now() - start < 2000));
    if (!pending) break;
    await new Promise(resolve => setTimeout(resolve, 80));
  }
}

async function restorePlace() {
  const place = lastPlace();
  if (!place) return;
  restoring = place;
  await waitForLayout(() => restoring !== place || document.body.dataset.mode === "edit");
  if (restoring !== place) return;
  restoring = null;
  if (doc.mode === "edit") scrollEditorToLine(place.line, true);
  if (document.body.dataset.mode !== "edit") scrollPreviewToLine(place.line, place.offset);
}

function snapshotHtml() {
  render();
  unmarkChanges(changed);
  comments.unmark();
  const copy = el.article.cloneNode(true);
  showChanges();
  comments.paint();
  ticks.plain(copy);
  const originals = el.article.querySelectorAll(".image-placeholder");
  copy.querySelectorAll(".image-placeholder").forEach((button, i) => {
    const img = originals[i].mdImage;
    if (img) button.replaceWith(img.cloneNode(true));
  });
  for (const img of copy.querySelectorAll("img[data-rel-src]")) {
    if (!img.hasAttribute("src")) img.setAttribute("src", img.dataset.relSrc);
    img.removeAttribute("data-rel-src");
  }
  for (const node of copy.querySelectorAll("button.btn-copy, .mermaid-msg, script")) node.remove();
  for (const attr of ["id", "name"]) for (const node of copy.querySelectorAll(`[${attr}^="${DOC_ID}"]`))
    node.setAttribute(attr, node.getAttribute(attr).slice(DOC_ID.length));
  for (const a of copy.querySelectorAll("a[href]")) a.setAttribute("href", plainHref(a.getAttribute("href")));
  for (const mark of copy.querySelectorAll("mark.mdfind")) mark.replaceWith(...mark.childNodes);
  for (const block of copy.querySelectorAll(".mermaid-block")) {
    if (!block.querySelector("svg")) block.classList.remove("mermaid-done");
  }
  // Top-level rules only, excluding the dark theme and print media queries.
  const sheet = $('link[href="style.css"]').sheet;
  const css = Array.from(sheet.cssRules)
    .filter(r => /^(?::root|\.markdown|article blockquote|\.hljs-)/.test(r.selectorText))
    .map(r => r.cssText).join("\n");
  return exportHtml(doc.name, copy.innerHTML, css);
}

async function shareDoc() {
  closeDrawer();
  if (!doc.open) return;
  const choice = await ask("Share…", doc.name, ["Markdown (.md)", "HTML (.html)", "Plain text", "Cancel"]);
  if (choice < 0 || choice > 2) return;
  try {
    const html = choice === 1 ? await onPaper(snapshotHtml) : null;
    if (choice === 1 && !html) return toast("Document changed. Try sharing again.");
    await MdFile.share({
      name: shareName(doc.name, [".md", ".html", ".txt"][choice]),
      mime: ["text/markdown", "text/html", "text/plain"][choice],
      text: html ?? text(),
      asFile: choice !== 2,
    });
  } catch (e) { if (e.name !== "AbortError") toast(msg(e)); }
}

// Draws the document in the light theme, with its images and diagrams, for work. Null: it changed meanwhile.
async function onPaper(work) {
  const root = document.documentElement;
  if (root.classList.contains("printing")) return null;
  const theme = root.getAttribute("data-theme");
  root.classList.add("printing");
  try {
    if (isDark()) {
      root.dataset.theme = "light";
      await Promise.resolve(); // Let the theme observer start redraws before rendering new blocks.
    }
    if (doc.mode === "edit") render();
    wholePage();
    ticks.freeze(true);
    const article = el.article.firstChild;
    const cancelled = () => !doc.open || el.article.firstChild !== article;
    await waitForLayout(cancelled, true);
    return cancelled() ? null : await work();
  } finally {
    ticks.freeze(false);
    root.classList.remove("printing");
    if (theme === null) root.removeAttribute("data-theme");
    else if (root.dataset.theme !== theme) root.dataset.theme = theme;
  }
}

async function printDoc() {
  closeDrawer();
  if (!doc.open || document.documentElement.classList.contains("printing")) return;
  try {
    if (!await onPaper(async () => { await MdFile.print({ name: doc.name }); return true; }))
      toast("Document changed. Try printing again.");
  } catch (e) { toast(msg(e)); }
}

for (const pane of [el.preview, el.editor]) {
  pane.addEventListener("scroll", () => {
    clearTimeout(positionTimer);
    positionTimer = setTimeout(rememberPlace, 250);
  });
  for (const event of ["pointerdown", "wheel", "keydown"]) {
    pane.addEventListener(event, () => { restoring = null; });
  }
}
document.addEventListener("visibilitychange", () => { if (document.hidden) rememberPlace(); });
window.addEventListener("pagehide", rememberPlace);

function renderBookmarks() {
  const add = $("#bookmark"), list = $("#bookmarks");
  list.replaceChildren();
  const uri = doc.uri;
  add.disabled = !uri;
  if (!uri) return;
  const key = "mdview.bookmarks";
  let saved = {};
  try {
    const data = JSON.parse(localStorage.getItem(key));
    if (data && typeof data === "object" && !Array.isArray(data)) saved = data;
  } catch { /* Ignore damaged storage. */ }
  const entries = Array.isArray(saved[uri]) ? saved[uri] : [];
  saved[uri] = entries.filter(m => Number.isSafeInteger(m?.line) && m.line >= 0 && typeof m.label === "string").slice(-100);
  function save(line, mark) {
    try {
      put(key, JSON.stringify(updateBookmarks(saved, uri, line, mark)));
      renderBookmarks();
    } catch (e) { toast(msg(e)); }
  }
  add.onclick = () => {
    wholePage();   // the heading can be far above
    const line = doc.mode === "edit" ? lineAtCaret() : previewTopLine();
    const headings = Array.from(el.article.querySelectorAll("h1,h2,h3,h4,h5,h6"), h => ({
      line: Number(h.closest("[data-line]")?.dataset.line), label: h.textContent.trim(),
    }));
    save(line, bookmarkAt(text(), headings, line));
  };
  for (const mark of [...saved[uri]].sort((a, b) => a.line - b.line)) {
    const li = document.createElement("li");
    const jump = document.createElement("button"), remove = document.createElement("button");
    jump.className = "recent-item";
    const label = document.createElement("span");
    label.className = "rname";
    label.textContent = `${mark.line + 1} · ${mark.label}`;
    jump.append(label);
    jump.onclick = () => {
      restoring = null;
      closeDrawer();
      if (doc.mode === "edit") scrollEditorToLine(mark.line, true);
      if (document.body.dataset.mode !== "edit") scrollPreviewToLine(mark.line);
    };
    remove.className = "recent-x";
    remove.innerHTML = ICONS.close;
    remove.setAttribute("aria-label", "Remove bookmark " + jump.textContent);
    remove.onclick = () => save(mark.line);
    li.append(jump, remove);
    list.append(li);
  }
}

function renderOutline() {
  const list = $("#outline");
  list.replaceChildren();
  if (!doc.open) return;
  render();
  const headings = el.article.querySelectorAll("h1,h2,h3,h4,h5,h6");
  const top = el.preview.getBoundingClientRect().top;
  const passed = Array.from(headings, h => h.getBoundingClientRect().top <= top + 10);   // first: each new button would need a new layout
  let current;
  headings.forEach((h, i) => {
    const button = document.createElement("button");
    button.className = "ditem";
    button.style.paddingLeft = (8 + (+h.tagName[1] - 1) * 14) + "px";
    button.textContent = h.textContent || h.id || "§";
    if (doc.mode === "view" && passed[i]) current = button;
    button.addEventListener("click", () => {
      restoring = null;
      closeDrawer();
      if (doc.mode === "edit") scrollEditorToLine(+(h.closest("[data-line]")?.dataset.line || 0), true);
      alignPreview(h);
    });
    list.appendChild(button);
  });
  if (current) current.setAttribute("aria-current", "location");
  if (!headings.length) list.textContent = "No headings";
}

function alignPreview(block, offset = null) {
  const away = () => {
    const box = block.getBoundingClientRect();
    return box.top - el.preview.getBoundingClientRect().top + (offset === null ? -8 : box.height * offset);
  };
  el.preview.scrollTop += away();
  if (building && Math.abs(away()) > 1) {   // too close to the end of what is there
    wholePage();
    el.preview.scrollTop += away();
  }
}

function scrollPreviewToLine(line, offset = null) {
  if (building) {
    const [first, end] = building.lines();
    if (line < first || line >= end) wholePage();
  }
  let best = null;
  for (const b of el.article.querySelectorAll("[data-line]")) {
    if (+b.dataset.line <= line) best = b; else break;
  }
  if (best && (line || offset)) alignPreview(best, offset);
  else el.preview.scrollTop = 0;
}
function editorLineOffset(line) {
  const t = text();
  let pos = 0;
  for (let i = 0; i < line && pos >= 0; i++) pos = t.indexOf("\n", pos) + 1 || t.length;
  return pos;
}
function scrollEditorToLine(line, moveCaret) {
  const total = Math.max(1, text().split("\n").length);
  el.editor.scrollTop = (line / total) * el.editor.scrollHeight - 8;
  if (moveCaret) { const p = editorLineOffset(line); el.editor.setSelectionRange(p, p); }
}

function setMode(mode, { keepPlace = true, at = 0 } = {}) {
  if (doc.folder?.github) mode = "view";
  const from = doc.mode;
  if (keepPlace && from !== mode && isDirty()) writeDraft();
  let line = null;
  if (keepPlace && from !== mode) line = from === "edit" ? lineAtCaret() : previewTopLine();
  doc.mode = mode;
  rememberSession();
  const split = mode === "edit" && isWide();
  document.body.dataset.mode = split ? "split" : mode;
  el.mode.innerHTML = mode === "edit" ? ICONS.eye : ICONS.edit;
  el.mode.setAttribute("aria-label", mode === "edit" ? "Preview" : "Edit");
  el.fmt.hidden = mode !== "edit";
  if (mode === "view") render(false, line ?? at); else if (split) render();
  if (from !== mode && findState.open) {   // the matches belong to the other pane
    if (mode === "view") el.frow.hidden = true; else clearMarks();
    refreshMatches(true);
  }
  if (line !== null) {
    requestAnimationFrame(() => {
      if (mode === "view") scrollPreviewToLine(line);
      else scrollEditorToLine(line, from === "view");
    });
  }
}

// ---------- recent files and drafts ----------
function recentList() {
  try { const r = JSON.parse(localStorage.getItem("mdview.recent") || "[]"); return Array.isArray(r) ? r.filter(it => typeof it?.uri === "string") : []; }
  catch { return []; }
}
function saveRecent(r) { store("mdview.recent", JSON.stringify(r.slice(0, MAX_RECENT))); renderRecent(); }
function addRecent(uri, name) {
  if (!isNative && uri.startsWith("web:")) return;
  if (doc.folder?.github) name = doc.folder.name + " / " + name;
  const r = recentList().filter(x => x.uri !== uri && (!doc.folder?.github || x.folder?.tree !== doc.folder.tree));
  r.unshift({ uri, name, folder: doc.folder, t: Date.now() });
  const dropped = r.slice(MAX_RECENT);
  saveRecent(r);
  for (const d of dropped) if (!d.folder?.github) MdFile.release({ uri: d.uri }).catch(() => {});
}
function removeRecent(uri) {
  saveRecent(recentList().filter((x) => x.uri !== uri));
  if (!uri.startsWith("https://github.com/")) MdFile.release({ uri }).catch(() => {});
}
function renderRecent() {
  const r = recentList();
  for (const list of [el.recent, el.wrecent]) {
    list.innerHTML = "";
    for (const it of r) {
      const li = document.createElement("li");
      const b = document.createElement("button");
      b.className = "recent-item";
      b.innerHTML = `${ICONS.file}<span class="rname"></span><span class="rtime"></span>`;
      b.querySelector(".rname").textContent = it.name;
      b.querySelector(".rtime").textContent = ago(it.t);
      b.onclick = () => { closeDrawer(); openRecent(it); };
      const x = document.createElement("button");
      x.className = "recent-x"; x.innerHTML = ICONS.close; x.setAttribute("aria-label", "Remove from recent");
      x.onclick = (e) => { e.stopPropagation(); removeRecent(it.uri); };
      li.append(b, x);
      list.appendChild(li);
    }
    list.parentElement.classList.toggle("empty", r.length === 0);
  }
}
function ago(t) {
  const s = (Date.now() - t) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return Math.floor(s / 60) + " min ago";
  if (s < 86400) return Math.floor(s / 3600) + " h ago";
  if (s < 86400 * 30) return Math.floor(s / 86400) + " d ago";
  return new Date(t).toLocaleDateString();
}
function saveDraft() {
  clearTimeout(draftTimer);
  draftTimer = setTimeout(writeDraft, 800);
}
const draftKey = () => doc.uri ? "draft:" + doc.uri : doc.newKey;
// Every new file has its own draft, so a second one (or shared text) can't replace one never answered for.
const newDrafts = () => Object.keys(localStorage).filter(k => /^draft:new(:\d+)?$/.test(k)).sort();
const freeKey = () => newDrafts().length ? "draft:new:" + Date.now() : "draft:new";
function dropDiscarded() {
  if (doc.open && !doc.unanswered && doc.discarded === text()) { localStorage.removeItem(draftKey()); dropOriginal(doc.copyOf); }
  doc.discarded = null;
}
// Only the draft that was copied, not one written since.
function dropOriginal(copyOf) {
  if (copyOf && readDraft(copyOf.key)?.t === copyOf.t) localStorage.removeItem(copyOf.key);
}
// The draft of a file that can't be read any more gets a place where New offers it. The old one stays until the user has
// decided. No room for both: the new document goes on with the old one.
function copyDraft(key, draft) {
  const copyOf = { key, t: draft.t };
  let to = newDrafts().find((k) => { const d = readDraft(k); return d?.copyOf?.key === key && d.text === draft.text; });   // ended just after copying
  if (!to) {
    to = freeKey();
    try { put(to, JSON.stringify({ ...draft, copyOf })); } catch { return { newKey: key }; }
  }
  return { newKey: to, copyOf };
}
let draftFailed = false;   // said once, until a draft can be stored again
function writeDraft() {
  clearTimeout(draftTimer);
  if (doc.unanswered) return;
  const key = draftKey();
  try {
    if (isDirty()) put(key, JSON.stringify({ name: doc.name, text: text(), base: doc.base, t: Date.now(), copyOf: doc.copyOf || undefined }));
    else localStorage.removeItem(key);
    draftFailed = false;
    rememberUndo();   // after the draft
  } catch {
    if (!draftFailed) toast("mdview's storage on this phone is full: unsaved edits are lost if the app closes. Save the file soon.");
    draftFailed = true;
  }
}
function readDraft(key) {
  try { return JSON.parse(localStorage.getItem(key) || "null"); } catch { return null; }
}
async function offerDraft() {
  const { id } = doc, key = "draft:" + doc.uri;
  const d = readDraft(key);
  if (!d || typeof d.text !== "string" || d.text === doc.saved) { localStorage.removeItem(key); return; }
  const base = draftBase(d, doc.saved);
  doc.unanswered = true;
  const ok = await ask("Unsaved changes", `You have changes to ${doc.name} from ${ago(d.t)} that were never saved.` +
    (base === doc.base ? "" : " The file has changed since then. If you restore them, Save asks before replacing the newer version."),
    ["Discard", "Restore"]);
  if (ok < 0 || id !== doc.id) return;   // no answer (asked again at the next edit), or another document is open now
  doc.unanswered = false;
  if (ok === 1) { doc.base = base; el.editor.value = d.text; edits.reset(); renderedText = null; updateTitle(); if (doc.mode !== "edit") render(); }
  else writeDraft();   // removes it, or replaces it with what was typed since
}

// ---------- opening and saving ----------
async function confirmLeave() {
  if (!isDirty()) return true;
  const { shown } = doc;
  doc.discarded = null;   // asked again: the answer before doesn't count any more
  const c = await ask("Save changes?", `${doc.name} has unsaved changes.`, ["Cancel", "Discard", "Save"]);
  if (c === 2) return await save() && shown === doc.shown && !isDirty();   // typed while it was saving: stay
  if (c === 1) { doc.discarded = text(); return true; }   // the draft goes when the document does
  return false;
}
// Reads the file that takes this one's place. Null: the user stays, or something else was opened while it was read.
let opening = 0;
async function load(read) {
  if (!(await confirmLeave())) return null;
  const mine = ++opening, { id } = doc, before = text();
  const file = await read();
  if (mine !== opening || id !== doc.id) return null;
  // Typed while it was read, or something is being asked: what the user said before is out of date.
  if ((text() !== before || !el.dialog.hidden) && !(await confirmLeave())) return null;
  return mine === opening ? file : null;
}
async function openPicker() {
  try {
    const f = await load(() => MdFile.pick({ discarded: doc.discarded === null ? "" : textId(doc.discarded) }));
    if (f && f.uri) showDoc(f);
  } catch (e) {
    if (!/cancel/i.test(String(e && e.message))) toast("Could not open the file: " + msg(e));
  }
}
async function openRecent(it) {
  if (it.folder?.github) return openPath(it.folder);
  if (doc.open && doc.uri === it.uri) return;
  try {
    const file = await load(() => MdFile.read({ uri: it.uri }));
    if (file) showDoc({ ...file, folder: it.folder });
  } catch (e) {
    const c = await ask("Can't open " + it.name, "It may have been moved or deleted, or access was taken away. " + msg(e),
      ["Keep in list", "Remove"]);
    if (c === 1) removeRecent(it.uri);
  }
}
async function newDoc() {
  if (!(await confirmLeave())) return;
  showDoc({ uri: null, name: "untitled.md", text: "" }, { mode: "edit" });
  const { id } = doc;
  for (const key of newDrafts()) {
    const d = readDraft(key);
    if (d && d.text) {
      const c = await ask("Unsaved new file", `Restore the new file you were writing (${ago(d.t)})?`, ["Discard", "Restore"]);
      if (c < 0 || id !== doc.id) return;
      if (c === 1) {
        doc.newKey = key; doc.copyOf = d.copyOf || null; el.editor.value = d.text; edits.reset(); updateTitle(); rememberSession(); comments.open();
        if (document.body.dataset.mode === "split") render();
        break;
      }
    }
    localStorage.removeItem(key);
    dropOriginal(d?.copyOf);
  }
  el.editor.focus();
}
// One save at a time per document: a second tap waits for the first.
let saving = null;
function once(work) {
  if (!doc.open) return Promise.resolve(false);
  if (saving?.id === doc.id) { toast("Still saving…"); return saving.done; }
  const mine = saving = { id: doc.id };
  return mine.done = work().finally(() => { if (saving === mine) saving = null; });
}
const save = () => once(saveDoc);

// Reads the open file again just before it is replaced. A storage app that never answers counts as an error.
async function readAgain(uri) {
  let slow, late;
  try {
    return await Promise.race([MdFile.read({ uri }), new Promise((_, reject) => {
      slow = setTimeout(() => toast("Checking the file…"), 700);
      late = setTimeout(() => reject(new Error("no answer")), READ_AGAIN_MS);
    })]);
  } finally { clearTimeout(slow); clearTimeout(late); }
}

async function saveDoc() {
  const { id, uri } = doc;
  if (uri && doc.writable !== false) {
    let question = null;
    try {
      const file = await readAgain(uri), disk = file.text;
      if (id === doc.id) keepFormat(file);
      if (changedOnDisk(doc.base, disk, text())) question = saveQuestion(doc.name);
    } catch (e) { question = saveQuestion(doc.name, msg(e)); }
    if (id !== doc.id) return false;
    if (question) {
      const c = await ask(...question, SAVE_CHOICES);
      if (id !== doc.id || (c !== 0 && c !== 1)) return false;
      if (c === 1) return await saveAs();
    }
    const t = text();
    try {
      await MdFile.write({ uri, text: withNewline(t, doc.newline), encoding: doc.encoding });
      if (id !== doc.id) { changes.wrote(uri, t); return true; }   // t is saved; the document open now has its own state
      doc.saved = t; doc.base = textId(t); doc.writable = true;
      changes.saved(uri, t);
      writeDraft();   // removes the draft, or keeps what was typed while saving
      comments.follow();
      updateTitle(); toast("Saved");
      return true;
    } catch (e) {
      if (id !== doc.id) return false;
      const c = await ask("Can't save here", `${doc.name} can't be changed in place (${msg(e)}). Save a copy instead?`, ["Cancel", "Save a copy"]);
      if (c !== 1 || id !== doc.id) return false;
    }
  }
  return await saveAs();
}
async function saveAs() {
  const t = text();
  const { id } = doc, old = draftKey();
  if (isDirty()) writeDraft();   // the app can be ended behind the file picker
  try {
    const f = await MdFile.saveAs({ name: doc.name || "untitled.md", text: withNewline(t, doc.newline), key: old, id: textId(t) });
    if (!f || !f.uri) return false;
    if (id === doc.id) nowIn(f, t, old);   // else t is saved; the document open now has its own state
    return true;
  } catch (e) {
    if (!/cancel/i.test(String(e && e.message))) toast("Could not save: " + msg(e));
    return false;
  }
}
// The open document is the file f from now on, which holds the text t.
function nowIn(f, t, old) {
  finishDialog(-1);
  if (!doc.unanswered) localStorage.removeItem(old);
  dropOriginal(doc.copyOf);
  doc.copyOf = null;
  doc.unanswered = false;
  doc.encoding = "";   // copies are UTF-8
  doc.id++; doc.base = textId(t);
  doc.uri = f.uri; doc.name = f.name || doc.name; doc.saved = t; doc.writable = f.writable !== false;
  changes.saved(doc.uri, t);
  if (doc.folder?.github) historyStack.length = 0;
  doc.folder = null;
  rememberSession();
  comments.moved();
  images.clear();
  render(true);
  addRecent(doc.uri, doc.name);
  locateDoc();
  writeDraft();   // what was typed while it was saved
  updateTitle(); toast("Saved as " + doc.name);
}

// Back in the app: show the newer version of a clean document; with unsaved edits only say so (Save asks).
let checking = 0;
async function checkDisk() {
  const { id, uri, base } = doc;
  if (!uri || doc.folder?.github || saving?.id === id || checking === id) return;
  checking = id;
  try {
    const file = await MdFile.read({ uri }), disk = file.text;
    if (id !== doc.id || base !== doc.base || saving?.id === id) return;
    const action = returnAction({ base, disk, mine: text(), dirty: isDirty(), warned: doc.warned });
    if (action === "reload") { keepFormat(file); reloadDoc(disk); }
    else if (action === "warn") {
      doc.warned = textId(disk);
      toast(`Another app changed ${doc.name}. Your unsaved edits are kept.`);
    }
  } catch { /* can't be read now: keep what is shown; Save checks again */ }
  finally { if (checking === id) checking = 0; }
}

async function reloadDoc(disk) {
  if (text() !== editorText(disk)) wholePage();   // for the same scroll position
  const e = el.editor, { scrollTop, selectionStart, selectionEnd } = e, top = el.preview.scrollTop;
  doc.saved = editorText(disk);
  doc.base = textId(disk);
  const same = text() === doc.saved;
  if (same) changes.saved(doc.uri, doc.saved);   // the user typed the same: no news
  else changes.reload(doc.saved);
  if (same) writeDraft();   // nothing unsaved any more; a draft not yet restored stays
  else { e.value = doc.saved; edits.reset(); }
  updateTitle();
  if (same) return;
  if (document.body.dataset.mode !== "edit") render(true);
  refreshMatches();
  e.setSelectionRange(selectionStart, selectionEnd);
  e.scrollTop = scrollTop;
  if (el.drawer.classList.contains("open")) renderOutline();
  toast("Reloaded: another app changed this file");
  if (restoring || document.body.dataset.mode === "edit") return;   // restoring: still going to the remembered place
  el.preview.scrollTop = top;
  const place = restoring = { uri: doc.uri };
  await waitForLayout(() => restoring !== place);   // images and diagrams change the height
  if (restoring !== place) return;
  el.preview.scrollTop = top;
  restoring = null;
}
const openUrl = url => MdFile.openUrl({ url }).catch(e => toast(msg(e)));
function msg(e) { return (e && (e.message || e.errorMessage)) || String(e); }

// ---------- find and replace ----------
// resume: the find bar of the screen before this one, until its search has run.
const findState = { resume: null, open: false, q: "", marks: [], cur: -1, matches: [], regex: false, caseSensitive: false };
const finder = searcher();
const findOptions = (limit) => ({ regex: findState.regex, caseSensitive: findState.caseSensitive, limit });

function showFind(replace) {
  findState.open = true;
  findState.resume = null;
  findState.landed = false;   // opened by a search result: Back then returns to the results at once
  el.findbar.hidden = false;
  el.frow.hidden = !(replace && doc.mode === "edit");
  document.body.classList.add("finding");
}
function openFind(replace) {
  if (!doc.open) return;
  showFind(replace);
  const sel = doc.mode === "edit" ? text().slice(el.editor.selectionStart, el.editor.selectionEnd) : String(getSelection());
  if (sel && !sel.includes("\n") && sel.length < 200) el.fq.value = sel;
  el.fq.focus(); el.fq.select();
  runFind(true);
}
function closeFind() {
  findState.open = findState.landed = false;
  findState.resume = null;
  el.findbar.hidden = true;
  document.body.classList.remove("finding");
  finder.close();
  clearMarks();
  findState.matches = []; findState.cur = -1;
  rememberScreen();
}
// Shows the find bar as it was. In a large file it searches when all of the document is there.
function restoreFind(find) {
  Object.assign(findState, { q: find.q, regex: !!find.regex, caseSensitive: !!find.caseSensitive });
  $("#f-regex").classList.toggle("on", findState.regex);
  $("#f-case").classList.toggle("on", findState.caseSensitive);
  el.fq.value = find.q; el.fr.value = find.r;
  showFind(find.replace);
  findState.landed = !!find.landed;
  findState.resume = find;
  rememberScreen();
  showCount(find.q ? "…" : "");
  if (!building || doc.mode !== "view") resumeFind();
}
// The page and the caret stay: the reader may have moved on since the match was shown.
function resumeFind() {
  const find = findState.resume;
  if (!find) return;
  findHere((res) => {
    findState.resume = null;
    if (res.n && res.n === find.n && find.cur >= 0 && find.cur < res.n) goFind(find.cur, res.more, true);
    else showCount(res.error || (res.n ? `${res.n} found` : findState.q ? "No results" : ""), !!res.error);
    rememberScreen();
  });
}
function clearMarks() {
  const parents = new Set();
  for (const m of el.article.querySelectorAll("mark.mdfind")) {
    const p = m.parentNode;
    while (m.firstChild) p.insertBefore(m.firstChild, m);
    p.removeChild(m); parents.add(p);
  }
  for (const p of parents) p.normalize();
  findState.marks = [];
}
function articleText() {
  wholePage();
  // Search the text of the whole article as one string, so matches may cross inline tags.
  const walker = document.createTreeWalker(el.article, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
  const nodes = [], starts = []; let all = "", end = "\n", n;   // end: its last character (asking the string itself copies it each time)
  while ((n = walker.nextNode())) {
    if (n.nodeType === 1) {
      if (n.classList && n.classList.contains("btn-copy")) continue;
      if (/^(P|DIV|LI|TR|TD|TH|H[1-6]|PRE|BLOCKQUOTE|BR|HR|TABLE|UL|OL)$/.test(n.tagName) && end !== "\n") all += end = "\n";
      continue;
    }
    if (n.parentElement.closest(".image-placeholder")) continue;
    nodes.push(n); starts.push(all.length); all += n.nodeValue;
    end = n.nodeValue.slice(-1) || end;
  }
  return { all, nodes, starts };
}
// Both searches call done({ n, more, error, slow, late }), a slow expression later (see searcher): by then the text or
// the page's nodes may be others.
function findInPreview(done) {
  clearMarks();
  if (!findState.q) { finder.stop(); return done({ n: 0 }); }
  const before = articleText();
  finder.run({ text: before.all, query: findState.q, opts: findOptions(2000) }, (r) => {
    const now = r.late ? articleText() : before;
    if (now.all !== before.all) return findInPreview(done);
    done({ ...r, n: markMatches(r.matches, now) });
  });
}
function findInEditor(done) {
  const t = text();
  findState.matches = [];
  finder.run({ text: t, query: findState.q, opts: findOptions() }, (r) => {
    if (r.late && text() !== t) return findInEditor(done);
    findState.matches = r.matches;
    done({ ...r, n: r.matches.length });
  });
}
const findHere = (done) => doc.mode === "view" ? findInPreview(done) : findInEditor(done);
function markMatches(matches, { nodes, starts }) {
  const pieces = []; let k = 0;
  matches.forEach(([a, b], s) => {
    while (k + 1 < nodes.length && starts[k + 1] <= a) k++;
    for (let i = k; i < nodes.length && starts[i] < b; i++) {
      const f = Math.max(a, starts[i]) - starts[i], t = Math.min(b, starts[i] + nodes[i].nodeValue.length) - starts[i];
      if (t > f) pieces.push([s, i, f, t]);
    }
  });
  const marks = matches.map(() => []);
  for (let p = pieces.length - 1; p >= 0; p--) {
    const [s, i, f, t] = pieces[p];
    const mid = nodes[i].splitText(f); mid.splitText(t - f);
    const mk = document.createElement("mark"); mk.className = "mdfind";
    mid.parentNode.replaceChild(mk, mid); mk.appendChild(mid);
    marks[s].unshift(mk);
  }
  findState.marks = marks.filter((x) => x.length);
  return findState.marks.length;
}
function showCount(s, error = false) {
  el.fcount.textContent = s;
  el.fcount.classList.toggle("err", error);
}
const editorCaret = () => document.activeElement === el.editor && el.editor.selectionStart + "-" + el.editor.selectionEnd;
function runFind(fromStart) {
  findState.resume = null;
  findState.q = el.fq.value;
  findState.cur = -1;
  const caret = editorCaret();
  findHere((res) => {
    if (res.slow) toast("This expression takes too long on this text. Try a simpler one.");
    // The user is in the editor by now: selecting a match there would make the next key replace it.
    const away = res.late && doc.mode === "edit" && editorCaret() && editorCaret() !== caret;
    if (res.error) showCount(res.error, true);
    else if (!res.n) showCount(findState.q ? "No results" : "");
    else if (away) showCount(`${res.n} found`);
    else firstFind(fromStart, res.more);
  });
  if (finder.busy()) showCount("…");
  rememberScreen();
}
function firstFind(fromStart, more) {
  showCount("");
  let c = 0;
  if (doc.mode === "view") {
    const top = el.preview.getBoundingClientRect().top;
    const i = findState.marks.findIndex((m) => m[0].getBoundingClientRect().top >= top);
    c = i >= 0 && fromStart ? i : 0;
  } else {
    const pos = el.editor.selectionStart;
    const i = findState.matches.findIndex(([a]) => a >= pos);
    c = i >= 0 ? i : 0;
  }
  goFind(c, more);
}
// The text changed: the old match positions no longer fit.
function refreshMatches(preview = false) {
  if (!findState.open || !findState.q || (doc.mode === "view" && !preview)) return;
  findState.cur = -1;
  findState.resume = null;
  findHere(({ n, error }) => showCount(error || (n ? `${n} found` : "No results"), !!error));
  if (finder.busy()) showCount("…");
  rememberScreen();
}
function goFind(i, more, stay = false) {
  const n = doc.mode === "view" ? findState.marks.length : findState.matches.length;
  if (!n) return;
  findState.cur = ((i % n) + n) % n;
  showCount(`${findState.cur + 1} of ${n}${more ? "+" : ""}`);
  rememberScreen();
  if (doc.mode === "view") {
    for (const m of el.article.querySelectorAll("mark.cur")) m.classList.remove("cur");
    const ms = findState.marks[findState.cur];
    for (const m of ms) m.classList.add("cur");
    if (stay) return;
    const r = ms[0].getBoundingClientRect(), box = el.preview.getBoundingClientRect();
    if (r.top < box.top + 40 || r.bottom > box.bottom - 40) el.preview.scrollTop += r.top - box.top - box.height / 3;
  } else if (!stay) {
    const [a, b] = findState.matches[findState.cur];
    el.editor.setSelectionRange(a, b);
    const line = text().slice(0, a).split("\n").length - 1;
    scrollEditorToLine(Math.max(0, line - 3), false);
  }
}
function replaceOne() {
  if (doc.mode !== "edit" || findState.cur < 0) return;
  const [a, b] = findState.matches[findState.cur];
  const rep = replacement(text(), findState.q, el.fr.value, findState)(a, b);
  el.editor.focus();
  el.editor.setSelectionRange(a, b);
  insertText(rep);
  el.editor.setSelectionRange(a + rep.length, a + rep.length);
  runFind(false);
}
function replaceAll() {
  if (doc.mode !== "edit" || !findState.matches.length) return;
  const t = text();
  finder.run({ text: t, query: findState.q, opts: findOptions(), rep: el.fr.value, wait: 5000 }, (r) => {   // not only the matches listed
    if (r.error || !r.n || text() !== t) {
      toast(r.slow ? "Replacing takes too long with this expression. Nothing was changed." : "Nothing was replaced.");
      return runFind(false);
    }
    const top = el.editor.scrollTop, caret = Math.min(el.editor.selectionStart, t.length - (r.end - r.first) + r.out.length);
    el.editor.focus();
    el.editor.setSelectionRange(r.first, r.end);
    insertText(r.out, caret);   // one undo step
    el.editor.setSelectionRange(caret, caret);
    el.editor.scrollTop = top;
    runFind(false);
    toast(`Replaced ${r.n}`);
  });
  if (finder.busy()) { findState.matches = []; findState.cur = -1; showCount("…"); }
}

// ---------- editor helpers ----------
const edits = editorHistory(el.editor);
// caret: where it is before and after, if not at the change (for undo).
function insertText(s, caret) {
  edits.note(caret);
  putText(el.editor, s);
}
function wrapSel(before, after = before, placeholder = "") {
  const e = el.editor, a = e.selectionStart, b = e.selectionEnd;
  const sel = text().slice(a, b) || placeholder;
  e.focus();
  insertText(before + sel + after);
  e.setSelectionRange(a + before.length, a + before.length + sel.length);
}
function prefixLines(prefix) {
  const e = el.editor, t = text();
  const a = t.lastIndexOf("\n", e.selectionStart - 1) + 1;
  let b = t.indexOf("\n", e.selectionEnd); if (b < 0) b = t.length;
  const lines = t.slice(a, b).split("\n");
  const all = lines.every((l) => l.startsWith(prefix));
  const out = lines.map((l) => all ? l.slice(prefix.length) : prefix + l).join("\n");
  e.focus(); e.setSelectionRange(a, b); insertText(out);
  e.setSelectionRange(a, a + out.length);
}
const FORMAT = {
  h: () => {},
  bold: () => wrapSel("**", "**", "bold"),
  italic: () => wrapSel("*", "*", "italic"),
  code: () => text().slice(el.editor.selectionStart, el.editor.selectionEnd).includes("\n")
    ? wrapSel("```\n", "\n```", "code") : wrapSel("`", "`", "code"),
  ul: () => prefixLines("- "),
  ol: () => prefixLines("1. "),
  task: () => prefixLines("- [ ] "),
  quote: () => prefixLines("> "),
  link: () => {
    const e = el.editor, a = e.selectionStart, sel = text().slice(a, e.selectionEnd) || "text";
    e.focus(); insertText(`[${sel}](url)`);
    e.setSelectionRange(a + sel.length + 3, a + sel.length + 6);
  },
  undo: edits.undo,
  redo: edits.redo,
  tab: () => { el.editor.focus(); insertText("    "); },
};
FORMAT.h = () => {
  const e = el.editor, t = text();
  const a = t.lastIndexOf("\n", e.selectionStart - 1) + 1;
  let b = t.indexOf("\n", a); if (b < 0) b = t.length;
  const line = t.slice(a, b), m = line.match(/^(#{1,6}) /);
  const next = !m ? "# " + line : m[1].length >= 6 ? line.slice(7) : "#" + line;
  e.focus(); e.setSelectionRange(a, b); insertText(next);
};
// Enter continues lists and quotes (an empty item ends the list).
function onEditorKey(ev) {
  if (ev.key !== "Enter" || ev.shiftKey || ev.isComposing) return;
  const e = el.editor, t = text(), pos = e.selectionStart;
  if (pos !== e.selectionEnd) return;
  const a = t.lastIndexOf("\n", pos - 1) + 1;
  const line = t.slice(a, pos);
  const m = line.match(/^(\s*)([-*+] \[[ xX]\] |[-*+] |(\d+)([.)]) |> )/);
  if (!m) return;
  ev.preventDefault();
  if (line.trim() === m[2].trim()) { e.setSelectionRange(a, pos); insertText(""); insertText("\n"); return; }
  let mark = m[2];
  if (m[3]) mark = `${+m[3] + 1}${m[4]} `;
  else if (/\[[ xX]\]/.test(mark)) mark = mark.replace(/\[[xX]\]/, "[ ]");
  insertText("\n" + m[1] + mark);
}

// ---------- update check ----------
// Downloads and installs a release (UpdatePlugin.java, only in the GitHub APK). In a browser there is none.
const MdUpdate = __PLAY__ ? null : isNative ? registerPlugin("MdUpdate") : {};
let latest = null, updating = "";
function showLatest(rel) {
  latest = rel;
  el.update.hidden = !rel;
  if (rel) el.update.querySelector("span").textContent = updating || rel.version;
}
async function checkUpdates(manual) {
  try {
    const r = await fetch(LATEST, { headers: { Accept: "application/vnd.github+json" }, cache: "no-store" });
    if (!r.ok) throw new Error("GitHub answered " + r.status);
    const rel = parseRelease(await r.json());
    if (rel && newer(rel.version, VERSION)) {
      showLatest(rel);
      store(LATEST_KEY, JSON.stringify(rel));
      if (manual) showUpdate();
    } else if (manual) {
      toast(`mdview ${VERSION} is the latest version`);
    }
    store("mdview.lastCheck", String(Date.now()));
  } catch (e) {
    if (manual) toast("Could not check for updates: " + msg(e));
  }
}
async function showUpdate() {
  if (!latest) return;
  if (updating) return toast(`Downloading the update: ${updating}`);
  const rel = latest, own = !!(rel.download && rel.sha256 && MdUpdate.download);   // else the browser downloads it
  const notes = latest.notes ? latest.notes.slice(0, 1500) : "";
  const c = await ask(`mdview ${latest.version} is available`, `You have ${VERSION}.` + (notes ? "\n\n" + notes : ""),
    latest.download ? ["Later", "Release page", own ? "Update" : "Download"] : ["Later", "Release page"], { pre: true });
  if (c === 2) own ? installUpdate(rel) : openUrl(rel.download);
  else if (c === 1) openUrl(rel.page);
}
async function installUpdate(rel) {
  if (updating) return;
  const progress = (s) => { updating = s; showLatest(latest); };
  let listener;
  progress("…");
  toast(`Downloading mdview ${rel.version}…`);
  try {
    listener = await MdUpdate.addListener("progress", ({ percent }) => { if (percent >= 0) progress(percent + "%"); });
    await MdUpdate.download({ url: rel.download, sha256: rel.sha256 });
    // Android ignores an installer opened by an app in the background.
    while (document.hidden) await new Promise((ok) => document.addEventListener("visibilitychange", ok, { once: true }));
    if (isDirty()) {   // Android stops the app to update it: the draft brings the edits back
      writeDraft();
      if (draftFailed && isDirty()) {
        if (await ask("Save your changes first", `${doc.name} has unsaved changes that would be lost during the update.`, ["Cancel", "Save"]) !== 1
          || !(await save()) || isDirty()) return;
      }
    }
    rememberSession();
    store(INSTALLING, "1");   // still there at the next start: Android stopped the app to update it
    await MdUpdate.install();
  } catch (e) {
    localStorage.removeItem(INSTALLING);
    const problem = "The update did not work: " + msg(e);
    if (!el.dialog.hidden) toast(problem);   // don't take the place of another question
    else if (await ask("Update", problem, ["Close", "Download in browser"]) === 1) openUrl(rel.download);
  } finally {
    listener?.remove();
    progress("");
  }
}
function maybeCheck() {
  if (!settings.checkUpdates) return;
  if (!latest) {   // found before the app was last closed
    try {
      const rel = JSON.parse(localStorage.getItem(LATEST_KEY));
      if (rel && newer(rel.version, VERSION)) showLatest(rel); else localStorage.removeItem(LATEST_KEY);
    } catch { localStorage.removeItem(LATEST_KEY); }
  }
  const last = +localStorage.getItem("mdview.lastCheck") || 0;
  if (Date.now() - last > UPDATE_EVERY || latest) checkUpdates(false);
}

// ---------- drawer, dialogs, toast ----------
function openDrawer() { renderOutline(); renderBookmarks(); renderRecent(); syncSettingsUi(); el.drawer.classList.add("open"); el.scrim.hidden = false; }
function closeDrawer() { el.drawer.classList.remove("open"); el.scrim.hidden = true; }
function syncSettingsUi() {
  for (const b of document.querySelectorAll("[data-theme-set]")) b.classList.toggle("on", b.dataset.themeSet === settings.theme);
  $("#s-size").textContent = settings.textSize + "%";
  $("#s-esize").textContent = settings.editorSize + "px";
  $("#s-front").checked = settings.showFront;
  $("#s-changes").checked = settings.markChanges;
  $("#s-wrap").checked = settings.wrap;
  $("#s-openedit").checked = settings.openInEdit;
  if (!__PLAY__) $("#s-updates").checked = settings.checkUpdates;
}

let dialogResolve = null;
function ask(title, body, buttons, { pre = false } = {}) {
  if (dialogResolve) dialogResolve(-1);
  return new Promise((resolve) => {
    dialogResolve = resolve;
    const box = el.dialog.querySelector(".dbox");
    box.querySelector("h2").textContent = title;
    const p = box.querySelector(".dbody");
    p.textContent = body; p.classList.toggle("pre", pre);
    const row = box.querySelector(".dbuttons");
    row.innerHTML = "";
    buttons.forEach((label, i) => {
      const b = document.createElement("button");
      b.textContent = label;
      if (i === buttons.length - 1) b.className = "primary";
      b.onclick = () => finishDialog(i);
      row.appendChild(b);
    });
    el.dialog.hidden = false;
    row.lastChild.focus();
  });
}
function finishDialog(i) {
  el.dialog.hidden = true;
  const r = dialogResolve; dialogResolve = null;
  if (r) r(i);
}
let toastTimer = 0;
function toast(s, stay = false) {
  el.toast.textContent = s;
  el.toast.classList.add("show");
  clearTimeout(toastTimer);
  if (!stay) toastTimer = setTimeout(() => el.toast.classList.remove("show"), 2600);
}
function about() {
  ask("mdview " + VERSION, "Markdown viewer and editor.\nAlso on Linux, Windows and macOS.\n\nMIT license. " + REPO,
    ["Close", "Report an issue", "Website"], { pre: true }).then((c) => {
    if (c === 2) openUrl(REPO);
    else if (c === 1) openUrl(REPO + "/issues");
  });
}

// ---------- comments on passages ----------
const comments = commentsUi({
  doc, text, isDirty, put, ask, toast, msg, closeDrawer, rendered: () => renderedText, wholePage, shown: () => building?.lines(), share: (o) => MdFile.share(o),
  goTo(line) {
    restoring = null;
    if (doc.mode === "edit") scrollEditorToLine(line, true);
    if (document.body.dataset.mode !== "edit") scrollPreviewToLine(line);
  },
});

// ---------- back button ----------
async function onBack() {
  if (!el.dialog.hidden) return finishDialog(-1);
  if (comments.back()) return;
  if (browsing) return folderSearch.back() || upFolder();
  if (el.drawer.classList.contains("open")) return closeDrawer();
  const results = historyStack[historyStack.length - 1]?.found;
  if (findState.open) {
    const { landed } = findState;
    closeFind();
    if (!landed || !results) return;
  }
  if (doc.open && doc.mode === "edit" && doc.uri) return setMode("view");
  if (doc.open && results) {
    historyStack.pop();
    rememberScreen();
    return showResults(results);
  }
  if (doc.open && historyStack.length) {
    let previous;
    try {
      const file = await load(() => {
        previous = historyStack.pop();
        return previous.folder?.github ? readFolderFile(previous.folder) : MdFile.read({ uri: previous.uri });
      });
      if (file) showDoc({ ...file, folder: previous.folder }, { navigating: true, mode: "view" });
    } catch (e) { toast(msg(e)); }
    return;
  }
  if (doc.open) { if (await confirmLeave()) closeDoc(); return; }
  App.minimizeApp();
}

// ---------- icons ----------
const svg = (d) => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${d}"/></svg>`;
const ICONS = {
  folder: svg("M3 5h7l2 3h9v11H3z"),
  up: svg("M12 20V4m-7 7 7-7 7 7"),
  edit: svg("M4 20h4L19 9l-4-4L4 16v4zM14 6l4 4"),
  eye: svg("M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12zm10 3a3 3 0 1 0 0-6 3 3 0 0 0 0 6z"),
  file: svg("M14 3H6v18h12V7l-4-4zm0 0v4h4M9 13h6M9 17h6"),
  close: svg("M6 6l12 12M18 6L6 18"),
};

// ---------- wiring ----------
function wire() {
  refreshFolders();
  browser.querySelector("button").innerHTML = ICONS.close;
  browser.querySelector("button").onclick = closeBrowser;
  for (const id of ["#w-folder", "#d-folder"]) $(id).onclick = () => openFolder();
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && (browsing || dialogResolve || comments.isOpen() || findState.open || el.drawer.classList.contains("open"))) {
      e.preventDefault();
      onBack();
    }
  });
  $("#b-menu").onclick = openDrawer;
  $("#d-github").onclick = githubDialog;
  $("#d-repo").onclick = () => browse(doc.folder, doc.folder.path.slice(0, -1));
  el.scrim.onclick = closeDrawer;
  el.mode.onclick = () => setMode(doc.mode === "edit" ? "view" : "edit");
  el.save.onclick = () => save();
  el.find.onclick = () => (findState.open ? closeFind() : openFind(false));
  for (const id of ["#w-open", "#d-open"]) $(id).onclick = () => { closeDrawer(); openPicker(); };
  for (const id of ["#w-new", "#d-new"]) $(id).onclick = () => { closeDrawer(); newDoc(); };
  $("#d-share").onclick = shareDoc;
  $("#d-print").onclick = printDoc;
  $("#d-saveas").onclick = () => { closeDrawer(); once(saveAs); };
  $("#d-close").onclick = async () => { closeDrawer(); if (doc.open && await confirmLeave()) closeDoc(); };
  $("#d-replace").onclick = () => { closeDrawer(); if (doc.open) { if (doc.mode !== "edit") setMode("edit"); openFind(true); } };
  $("#d-privacy").onclick = () => { closeDrawer(); openUrl(REPO + "/blob/main/PRIVACY.md"); };
  $("#d-about").onclick = () => { closeDrawer(); about(); };
  for (const b of document.querySelectorAll("[data-theme-set]")) b.onclick = () => { setSetting("theme", b.dataset.themeSet); syncSettingsUi(); };
  $("#s-size-dn").onclick = () => { setSetting("textSize", Math.max(60, settings.textSize - 10)); syncSettingsUi(); };
  $("#s-size-up").onclick = () => { setSetting("textSize", Math.min(200, settings.textSize + 10)); syncSettingsUi(); };
  $("#s-esize-dn").onclick = () => { setSetting("editorSize", Math.max(10, settings.editorSize - 1)); syncSettingsUi(); };
  $("#s-esize-up").onclick = () => { setSetting("editorSize", Math.min(28, settings.editorSize + 1)); syncSettingsUi(); };
  $("#s-front").onchange = e => {
    setSetting("showFront", e.target.checked);
    renderedText = null;
    renderOutline();
  };
  $("#s-changes").onchange = (e) => {
    setSetting("markChanges", e.target.checked);
    if (!settings.markChanges) localStorage.removeItem(SEEN_KEY);   // forget what was read, too
    changes.reset(doc.folder?.github ? null : doc.uri);
    if (doc.open && !isDirty()) changes.saved(changes.uri, doc.saved);   // with edits: from the next save or reload on
    showChanges();
  };
  $("#s-wrap").onchange = (e) => setSetting("wrap", e.target.checked);
  $("#s-openedit").onchange = (e) => setSetting("openInEdit", e.target.checked);

  el.editor.addEventListener("input", () => {
    if (doc.unanswered && el.dialog.hidden) offerDraft();
    if (isDirty() !== sessionDirty) writeDraft(); else saveDraft();
    updateTitle();
    if (document.body.dataset.mode === "split") scheduleRender();
    refreshMatches();
  });
  el.editor.addEventListener("keydown", onEditorKey);
  el.editor.addEventListener("scroll", () => {
    if (document.body.dataset.mode !== "split") return;
    const e = el.editor, ratio = e.scrollTop / Math.max(1, e.scrollHeight - e.clientHeight);
    const line = Math.round(ratio * (text().split("\n").length - 1));
    scrollPreviewToLine(line);
  });
  for (const b of el.fmt.querySelectorAll("[data-fmt]")) {
    b.addEventListener("mousedown", (e) => e.preventDefault());   // keep the keyboard and selection
    b.onclick = () => FORMAT[b.dataset.fmt]();
  }

  el.fq.addEventListener("input", () => { findState.landed = false; runFind(true); });
  el.fq.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); goFind(findState.cur + (e.shiftKey ? -1 : 1)); } });
  el.fr.addEventListener("input", rememberScreen);
  $("#f-next").onclick = () => goFind(findState.cur + 1);
  $("#f-prev").onclick = () => goFind(Math.max(findState.cur, 0) - 1);
  $("#f-close").onclick = closeFind;
  $("#f-case").onclick = (e) => { findState.caseSensitive = !findState.caseSensitive; e.currentTarget.classList.toggle("on", findState.caseSensitive); runFind(true); };
  $("#f-regex").onclick = (e) => { findState.regex = !findState.regex; e.currentTarget.classList.toggle("on", findState.regex); runFind(true); };
  $("#f-one").onclick = replaceOne;
  $("#f-all").onclick = replaceAll;

  // "Select all" and long selections need all of the document. This comes before the selection is made.
  document.addEventListener("selectstart", (e) => { if (!e.target.matches?.("input, textarea")) wholePage(); });

  // Links in the preview: #anchors scroll, web links open in the browser, relative links stay within the tree.
  el.article.addEventListener("click", (e) => {
    const copy = e.target.closest(".btn-copy");
    if (copy) {
      const code = copy.parentNode.querySelector("pre code") || copy.parentNode.querySelector("pre");
      navigator.clipboard.writeText(code.textContent.replace(/\n$/, "")).then(() => {
        copy.classList.add("done"); setTimeout(() => copy.classList.remove("done"), 1500);
      }, () => toast("Could not copy"));
      return;
    }
    const a = e.target.closest("a, area"); if (!a) return;
    const h = (a.getAttribute("href") || "").trim();
    e.preventDefault();
    if (h.startsWith("#")) {
      try { jumpTo(decodeURIComponent(h.slice(1))); } catch { toast("Invalid link"); }
    } else if (/^(https?|mailto|tel):/i.test(h)) {
      openUrl(h);
    } else if (h && !/^(?:[a-z][a-z0-9+.-]*:|[/?])/i.test(h)) {
      followLink(h);
    }
  });

  window.addEventListener("resize", () => {
    if (doc.open) setMode(doc.mode, { keepPlace: false });
  });
  // Keep the editor above the on-screen keyboard (edge-to-edge apps don't resize the page by themselves).
  if (window.visualViewport) {
    const fit = () => document.documentElement.style.setProperty("--vvh", window.visualViewport.height + "px");
    window.visualViewport.addEventListener("resize", fit); fit();
  }
  window.addEventListener("beforeunload", (e) => { if (isDirty()) { writeDraft(); e.preventDefault(); } });

  document.addEventListener("visibilitychange", () => { if (!document.hidden) checkDisk(); });
  if (isNative) {
    App.addListener("backButton", onBack);
    App.addListener("resume", checkDisk);   // also after split screen, where the page was never hidden
    App.addListener("pause", () => { if (isDirty()) writeDraft(); });
    MdFile.addListener("pickerAnswer", pickerAnswer);
    MdFile.addListener("fileOpened", fileOpened);
  }
}

async function fileOpened(f) {
  arrived++;
  if (f && (typeof f.text === "string" || f.error) && await confirmLeave()) openIncoming(f);
}
// A file from "Open with" / "Share" (text shared without a file opens as a new, unsaved document).
function openIncoming(f) {
  if (!f) return;
  if (f.error) toast("Could not open the file: " + f.error);
  else if (typeof f.text === "string") {
    if (f.uri) showDoc(f);
    else {
      showDoc({ ...f, text: "" }, { mode: f.text ? "view" : "edit", draft: f });
      if (f.text) writeDraft();
    }
  }
}

// Opens what was open before the page or the whole screen was made anew. False: it can't be, and the user was told.
async function restoreSession() {
  const session = readDraft(SESSION);
  if (!session) return true;
  const { uri, name, folder, mode, dirty, newKey = "draft:new", place, unanswered, copyOf } = session;
  const { find, back } = readScreen(uri ? "draft:" + uri : newKey), undo = localStorage.getItem(UNDO_KEY);
  if (folder?.github) return true; // Reconnect only on explicit user action.
  const draft = dirty && !unanswered && readDraft(uri ? "draft:" + uri : newKey);   // one that was never answered for is offered again
  const { id } = doc, mine = ++opening;
  let file = { name, text: "", newKey: uri ? "" : newKey, copyOf, place: uri ? placeOf(uri) : place };
  if (uri) {
    let failed = false;
    try {
      file = await MdFile.read({ uri });
      file.folder = folder;
      file.persisted = recentList().some(item => item.uri === uri);
    } catch { failed = true; }   // a temporary URI grant may have expired: a draft then opens as a new file
    if (id !== doc.id || mine !== opening) return true;   // something else was opened while it was read
    if (failed && !draft) {
      forgetSession();
      toast(`Can't open ${name} again: it was moved or deleted, or access to it has ended.`);
      return false;
    }
  }
  if (uri && !file.uri) Object.assign(file, copyDraft("draft:" + uri, draft));   // before the session names it
  historyStack.splice(0, Infinity, ...back);
  showDoc(file, { mode, draft, navigating: true });
  cameBack = { id: doc.id, key: uri ? "draft:" + uri : newKey, textId: textId(text()) };
  restoreUndo(undo);
  if (find) restoreFind(find);
  if (!file.uri && draft) writeDraft();
  if (uri && !file.uri) comments.moved(uri);
  return true;
}

// The answer of the file picker when Android made the screen again behind it: the page that asked is gone. method and
// options: what it called (MdFilePlugin.java gives them back). What was open is brought back first.
let arrived = 0;       // how many files other apps have sent: those are newer than what was picked before
let cameBack = null;   // the document of the screen before this one: { id, key: its draft's, textId }
let launched;
const launching = new Promise((ok) => { launched = ok; });
async function pickerAnswer({ method, options = {}, error, ...file }) {
  const before = arrived;
  await launching;
  try {
    if (error) return toast((method === "saveAs" ? "Could not save: " : method === "pick" ? "Could not open the file: " : "") + error);
    if (method === "openFolder") return await folderPicked(file, options.attach && doc.open);
    if (method === "saveAs") return await savedBefore(file, options);
    if (method !== "pick" || arrived !== before) return;
    if (el.dialog.hidden && doc.id === cameBack?.id && isDirty() && textId(text()) === options.discarded) doc.discarded = text();   // the user said so before picking
    else if (!await load(async () => file)) return;
    if (arrived === before) showDoc(file);
  } catch (e) { toast(msg(e)); }
}
// file: what was saved, a document with the draft `key` and the text `id` (its fingerprint). Another document must not
// take its place, nor lose anything.
async function savedBefore(file, { key, id }) {
  const now = doc.id, mine = doc.open && now === cameBack?.id && key === cameBack.key, same = mine && cameBack.textId === id;
  if (textId(readDraft(key)?.text) === id) localStorage.removeItem(key);
  if (same && textId(text()) === id) return nowIn(file, text(), draftKey());
  toast("Saved as " + file.name);
  if (doc.open && !mine) return;
  const read = await MdFile.read({ uri: file.uri }).catch(() => null);
  if (!read || now !== doc.id || textId(read.text) !== id) return;
  if (same) nowIn(file, editorText(read.text), draftKey());   // the user has typed since
  else if (!isDirty()) showDoc(read);   // the edits did not come back, but they are in the file
}

const updated = !__PLAY__ && localStorage.getItem(INSTALLING);   // read before "resume" can remove it
if (!__PLAY__ && updated) localStorage.removeItem(INSTALLING);
// recreated: Android made the screen anew (another font size, or it was closed in the background to free memory).
async function launch({ crashed, recreated }, incoming) {
  let told = false;
  if (typeof incoming?.text === "string") { arrived++; openIncoming(incoming); }
  else if (crashed || recreated || updated) told = !await restoreSession();
  else forgetSession();
  if (incoming?.error) openIncoming(incoming);
  else if (crashed && !told) toast("The page stopped unexpectedly and was reloaded.");
}

async function start() {
  el.mode.innerHTML = ICONS.edit;
  applySettings();
  if (__PLAY__) {
    el.update.remove();
    $("#s-updates").closest("label").remove();
    $("#d-updates").remove();
  } else {
    el.update.onclick = showUpdate;
    if (isNative) App.addListener("resume", () => localStorage.removeItem(INSTALLING));   // back without updating
    $("#d-updates").onclick = () => { closeDrawer(); checkUpdates(true); };
    $("#s-updates").onchange = (e) => { setSetting("checkUpdates", e.target.checked); if (e.target.checked) checkUpdates(false); };
    document.addEventListener("visibilitychange", () => { if (!document.hidden) maybeCheck(); });
    setTimeout(maybeCheck, 3000);
    setInterval(() => { if (!document.hidden) maybeCheck(); }, UPDATE_EVERY);
  }
  wire();
  renderRecent();
  updateTitle();
  $("#about-ver").textContent = VERSION;
  try {
    const notice = await MdFile.takeCrashNotice(), incoming = await MdFile.launchFile();
    if (incoming?.answer) pickerAnswer(incoming.answer);
    await launch(notice, incoming);
  } catch (e) { toast("Could not open the file: " + msg(e)); }
  finally { launched(); }
}

// Test hooks (used by test/ui.html in a desktop browser).
window.mdviewTest = {
  shareDoc, snapshotHtml,
  simulateCrashRestart: incoming => launch({ crashed: true }, incoming),
  MdFile, confirmLeave, checkDisk, onBack, fileOpened, pickerAnswer,
  ...(__PLAY__ ? {} : { MdUpdate, checkUpdates, maybeCheck }),
  building: () => !!building, wholePage,
  showDoc, setMode, doc, render, nextChange, openFind, runFind, goFind, findState, save, settings: () => settings,
};
start();
