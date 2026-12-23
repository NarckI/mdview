// Has another app changed the open file? Contents are compared, not times: many storage providers report no
// modified time. Pure: runs in Node tests; app.js does the reading, asking and writing.

// Line endings as the editor's textarea gives them back.
export const editorText = text => String(text ?? "").replace(/\r\n?/g, "\n");

// A short fingerprint of a text (length + 53-bit hash), small enough to keep in a draft.
export function textId(text) {
  const t = editorText(text);
  let a = 0xdeadbeef, b = 0x41c6ce57;
  for (let i = 0; i < t.length; i++) {
    const c = t.charCodeAt(i);
    a = Math.imul(a ^ c, 2654435761);
    b = Math.imul(b ^ c, 1597334677);
  }
  a = Math.imul(a ^ (a >>> 16), 2246822507) ^ Math.imul(b ^ (b >>> 13), 3266489909);
  b = Math.imul(b ^ (b >>> 16), 2246822507) ^ Math.imul(a ^ (a >>> 13), 3266489909);
  return t.length + ":" + (4294967296 * (2097151 & b) + (a >>> 0)).toString(36);
}

// The fingerprint of the file version a draft was written over. Older drafts only kept its length.
export function draftBase(draft, saved) {
  if (typeof draft?.base === "string") return draft.base;
  return draft?.base === saved.length ? textId(saved) : "unknown";
}

// base: fingerprint of the version the edits started from; disk: the file now; mine: the editor.
export const changedOnDisk = (base, disk, mine) => textId(disk) !== base && editorText(disk) !== mine;

// Back in the app: "reload" a clean document, "warn" once per new version about one with edits, or "none".
export function returnAction({ base, disk, mine, dirty, warned }) {
  const id = textId(disk);
  if (id === base) return "none";
  if (!dirty || editorText(disk) === mine) return "reload";
  return id === warned ? "none" : "warn";
}

export const SAVE_CHOICES = ["Save anyway", "Save a copy", "Cancel"];   // the last one is the dialog's default
export function saveQuestion(name, error) {
  return error
    ? [`Can't check ${name}`, `The file could not be read again (${error}), so another app may have changed it. ` +
      "Saving replaces whatever is there now. Your edits stay open if you cancel."]
    : [`${name} changed`, "Another app changed this file since the version you edited. Saving replaces the newer " +
      "version with yours. Your edits stay open if you cancel."];
}
