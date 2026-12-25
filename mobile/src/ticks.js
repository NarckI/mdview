// Task boxes that can be ticked in the preview. render.js says which line of the text each box comes from, with the
// random key of that render, so an <input> in a document's own HTML can't pass for one. A tick changes one character.

// What can stand before the box in its line: quotes, list markers, the label of a footnote.
const BOX = /^(?:[\s>]|[*+-](?=\s)|\d{1,9}[.)](?=\s)|\[\^[^\]\s]+\]:)*\[(?=[ xX]\] )/;
// Where the " " or "x" of the box is in this line, -1: it has none.
export const boxIn = (line) => {
  try { return (BOX.exec(line)?.[0].length ?? 0) || -1; }
  catch { return -1; }   // too many markers for the expression
};
// The same for line n of a text.
export function boxAt(text, n) {
  let start = 0;
  for (; n > 0; n--) if (!(start = text.indexOf("\n", start) + 1)) return -1;
  const end = text.indexOf("\n", start), at = boxIn(text.slice(start, end < 0 ? text.length : end));
  return at < 0 ? -1 : start + at;
}

const REACH = 22;   // a finger needs about 44 px, a box has 13
const OWN_TAP = "a, area, button, input, select, textarea, summary, audio, video";
const BELOW = /^(P|UL|OL|DL|DIV|PRE|TABLE|BLOCKQUOTE|HR)$/;

// view: the element with the document. tick(line, on): changes the text and says whether it did.
export function ticksUi({ view, tick }) {
  const places = new WeakMap();   // box -> its line, counted from the block it is in
  let selecting = false;
  const all = () => [...view.querySelectorAll("input")].filter((b) => places.has(b));

  // After each render, once the blocks have their mdLines. on: whether this document can be changed.
  function enable(root, key, on) {
    for (const box of root.querySelectorAll("[data-mdtask]")) {
      const [mine, line] = box.getAttribute("data-mdtask").split(":");
      box.removeAttribute("data-mdtask");
      if (mine !== key || !on) continue;
      let block = box.parentElement;
      while (block && !block.mdLines) block = block.parentElement;
      places.set(box, { block, line: line - (block ? block.mdLines[0] : 0) });
      box.disabled = false;
      box.setAttribute("aria-label", nameOf(box));
    }
  }
  function nameOf(box) {   // the item's own text, without the lists and blocks below it
    let s = "";
    for (let n = box.nextSibling; n && s.length < 300 && !BELOW.test(n.nodeName); n = n.nextSibling) if (n.nodeType !== 8) s += n.textContent;
    return s.replace(/\s+/g, " ").trim().slice(0, 300) || "Task";
  }

  // The box a tap is for: the nearest one in reach, if the tap is on its item or on nothing in particular.
  function tapped({ target, clientX: x, clientY: y }) {
    if (selecting || target.closest(OWN_TAP)) return null;   // the tap only ends a selection
    let found = null, least = Infinity;
    for (const box of all()) {
      const r = box.getBoundingClientRect(), dx = Math.abs(x - (r.left + r.right) / 2), dy = Math.abs(y - (r.top + r.bottom) / 2);
      if (!r.width || dx > REACH || dy > REACH || dx + dy >= least) continue;
      if (target.contains(box) || box.closest("li")?.contains(target)) { found = box; least = dx + dy; }
    }
    return found;
  }
  view.addEventListener("pointerdown", () => { selecting = !getSelection().isCollapsed; }, true);
  view.addEventListener("keydown", () => { selecting = false; }, true);
  view.addEventListener("click", (e) => {
    const direct = places.has(e.target), box = direct ? e.target : tapped(e);
    if (!box) {
      // Other boxes would only seem to be ticked, and a tap on a <label> would go to the first box in it.
      if (e.target.matches("input[type=checkbox]") || places.has(e.target.closest("label")?.control)) e.preventDefault();
      return;
    }
    e.stopPropagation();   // no link or comment around it
    const { block, line } = places.get(box), on = direct ? box.checked : !box.checked;   // the browser has ticked it already
    const done = tick(line + (block ? block.mdLines[0] : 0), on);
    if (!direct) { e.preventDefault(); if (done) box.checked = on; }
    else if (!done) e.preventDefault();   // puts it back
  }, true);

  // On paper and in shared files the boxes look as they always did.
  let focused = null;
  function freeze(on) {
    if (on) focused = places.has(document.activeElement) ? document.activeElement : null;
    for (const box of all()) box.disabled = on;
    if (!on && document.activeElement === document.body) focused?.focus({ preventScroll: true });
  }
  function plain(copy) {   // copy: a clone of the article
    const boxes = view.querySelectorAll("article input");
    copy.querySelectorAll("input").forEach((b, i) => {
      if (places.has(boxes[i])) b.outerHTML = `<input type="checkbox" class="task" disabled${boxes[i].checked ? " checked" : ""}>`;
    });
  }
  return { enable, freeze, plain };
}
