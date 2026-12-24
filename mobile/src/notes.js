// Finding the file an Obsidian [[Note]] link means, like the desktop's find_note. Pure: runs in Node tests; app.js
// lists the folders.
import { isMarkdownName } from "./render.js";

// Compares names without case, in any script ("STRASSE" is "straße").
const fold = (s) => s.toUpperCase().toLowerCase();
const before = (a, b) => (a < b ? -1 : a > b ? 1 : 0);

// {name, fragment} of the address wikiHref made: the name to look for (["folder", "Note.md"]) and the heading.
// Null for any other address.
export function noteLink(href) {
  const m = /^([^?#]+)\?wiki(?:#(.*))?$/.exec(href);
  if (!m) return null;
  const name = [];
  try {
    for (const part of m[1].split("/").map(decodeURIComponent)) {
      if (part === "..") name.pop();
      else if (part && part !== ".") name.push(part);
    }
    return name.length ? { name, fragment: decodeURIComponent(m[2] || "") } : null;
  } catch { return null; }
}

// The note nearest to the root of the tree with that name (and parent folders, if the link gives any). list(folder)
// gives {name, dir} entries; folder is {path, id}, with the id its own entry had. One folder at a time, so that other
// work gets its turn. stop() ends the search. {path}, or {more: true} when it gave up in a very large tree.
export async function findNote(name, list, { stop = () => false, files = 20000, folders = 2000 } = {}) {
  const parts = name.map(fold), last = parts[parts.length - 1];
  let level = [{ path: [] }];
  while (level.length && last) {
    const found = [], below = [];
    let more = false;
    for (const folder of level) {
      let entries;
      try { entries = await list(folder); }
      catch (e) {
        if (!folder.path.length) throw e;   // the whole tree is out of reach
        continue;
      }
      if (stop()) return {};
      folders--;
      files -= entries.length;
      for (const entry of entries) {
        const path = [...folder.path, entry.name];
        if (entry.name.startsWith(".") || entry.name === "node_modules") continue;
        if (entry.dir) below.push({ path, id: entry.id });
        else if (fold(entry.name) === last && path.slice(-parts.length).map(fold).join("/") === parts.join("/")) found.push(path);
      }
      if ((more = files <= 0 || folders <= 0)) break;
    }
    if (found.length) return { path: found.sort((a, b) => before(a.join("/"), b.join("/")))[0] };
    if (more) return { more };
    level = below;
  }
  return {};
}

// The same in a repository, where all paths are known: the one in the fewest folders.
export function findRepoNote(name, paths) {
  const end = "/" + name.map(fold).join("/");
  const depth = (p) => p.split("/").length;
  const found = paths.filter((p) => ("/" + fold(p)).endsWith(end)).sort((a, b) => depth(a) - depth(b) || before(a, b));
  return found.length && name.length ? found[0].split("/") : null;
}

// Whether the note is where the link points. A folder that isn't there has no note.
export async function noteAt(path, list) {
  const name = path[path.length - 1];
  if (!name || !isMarkdownName(name)) return false;
  try { return (await list({ path: path.slice(0, -1) })).some((e) => !e.dir && e.name === name); } catch { return false; }
}
