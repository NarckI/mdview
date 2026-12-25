// Markdown -> HTML, matching the desktop app: GitHub-style heading ids, fenced code with colours only when
// a language is named (no guessing), tables, Obsidian [[Note]] and [[#Heading|label]] links. Pure: runs in Node tests.
import MarkdownIt from "markdown-it";
import hljs from "highlight.js/lib/common";
import { boxIn } from "./ticks.js";

export function ghSlug(text) {
  return String(text)
    .replace(/<[^>]+>/g, "")
    .trim()
    .toLowerCase()
    .replace(/[^\p{L}\p{N}_\- ]/gu, "")
    .replace(/ /g, "-");
}

function escapeHtml(s) {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

const md = new MarkdownIt({
  html: true,
  linkify: true,   // bare links need a scheme (fuzzyLink off below), so README.md stays text
  typographer: false,
  highlight(code, lang) {
    if (lang && hljs.getLanguage(lang)) {   // see fenceLang
      try {
        return `<pre class="hl"><code class="language-${escapeHtml(lang)}">` +
          hljs.highlight(code, { language: lang, ignoreIllegals: true }).value + "</code></pre>";
      } catch { /* fall through to plain */ }
    }
    return "";   // markdown-it escapes it and wraps it in <pre><code>
  },
});

md.linkify.set({ fuzzyLink: false, fuzzyEmail: false });

// The "|" of a [[#Heading|label]] doesn't split a table cell, as on the desktop: the table rule (the first one) sees a
// character there that markdown-it never leaves in a text.
const table = md.block.ruler.getRules("")[0];
md.block.ruler.at("table", (state, startLine, endLine, silent) => {
  const { src, tokens } = state, first = tokens.length;
  state.cells ??= src.replace(/\[\[#[^\[\]]*\]\]/g, (link) => link.replace(/(?<!\\)\|/g, "\0"));
  state.src = state.cells;
  const found = table(state, startLine, endLine, silent);
  state.src = src;
  for (let i = first; i < tokens.length; i++) tokens[i].content = tokens[i].content.replaceAll("\0", "|");
  return found;
}, { alt: ["paragraph", "reference"] });

// markdown-it leaves out what is nested deeper than maxNesting (a list in a list counts 2). Here it is shown as text.
const DEEPEST = 100;
md.set({ maxNesting: DEEPEST + 10 });
const sourceNote = (why) => `<p class="math-error">${why} Shown as text:</p>\n`;
md.block.ruler.before("table", "too_deep", (state, startLine, endLine, silent) => {
  if (silent || state.level < DEEPEST) return false;
  let end = startLine + 1;
  while (end < endLine && (state.isEmpty(end) || state.sCount[end] >= state.blkIndent)) end++;
  const t = state.push("too_deep", "pre", 0);
  t.content = state.getLines(startLine, end, state.blkIndent, false);
  t.map = [startLine, state.line = end];
  return true;
});
md.renderer.rules.too_deep = (toks, i, opts, env, self) =>
  sourceNote("Nested too deeply.") + `<pre${self.renderAttrs(toks[i])}>${escapeHtml(toks[i].content)}</pre>\n`;

// Footnotes, like the desktop (Python-Markdown "footnotes"): "[^label]: text" (indented paragraphs continue it)
// renders nothing in place; "[^label]" becomes a number linking to a list at the end. Ids fn:label / fnref:label.
md.block.ruler.before("reference", "footnote_def", (state, startLine, endLine, silent) => {
  if (state.sCount[startLine] - state.blkIndent >= 4) return false;
  const start = state.bMarks[startLine] + state.tShift[startLine];
  const m = state.src.slice(start, state.eMarks[startLine]).match(/^\[\^([^\]\s]+)\]:[ \t]?(.*)$/);
  if (!m) return false;
  if (silent) return true;
  const lines = [m[2]];
  const raw = (l) => state.src.slice(state.bMarks[l], state.eMarks[l]).replace(/^(?: {1,4}|\t)/, "");
  let l = startLine + 1;
  for (;;) {
    while (l < endLine && !state.isEmpty(l)) lines.push(raw(l++));
    let j = l;
    while (j < endLine && state.isEmpty(j)) j++;
    if (j >= endLine || state.sCount[j] - state.blkIndent < 4) break;
    while (l < j) { lines.push(""); l++; }
  }
  const notes = state.env.footnotes || (state.env.footnotes = Object.create(null));   // no "constructor" key
  if (!(m[1] in notes)) {
    notes[m[1]] = lines.join("\n");
    (state.env.fnLines ||= Object.create(null))[m[1]] = [startLine, l];
  }
  state.line = l;
  return true;
}, { alt: ["paragraph", "reference"] });
md.inline.ruler.before("link", "footnote_ref", (state, silent) => {
  if (state.src.charCodeAt(state.pos) !== 0x5b || state.src.charCodeAt(state.pos + 1) !== 0x5e) return false;
  const notes = state.env.footnotes, m = notes && state.src.slice(state.pos).match(/^\[\^([^\]\s]+)\]/);
  if (!m || !(m[1] in notes)) return false;
  if (!silent) {
    const order = state.env.fnOrder || (state.env.fnOrder = []);
    let n = order.indexOf(m[1]);
    const first = n < 0;
    if (first) n = order.push(m[1]) - 1;
    state.push("footnote_ref", "", 0).meta = { label: m[1], n: n + 1, first };
  }
  state.pos += m[0].length;
  return true;
});
md.renderer.rules.footnote_ref = (toks, i) => {
  const { label, n, first } = toks[i].meta;
  return `<sup${first ? ` id="${escapeHtml("fnref:" + label)}"` : ""}>` +
    `<a class="footnote-ref" href="#fn:${encodeURIComponent(label)}">${n}</a></sup>`;
};
function footnoteList(env) {
  const order = env.fnOrder || [];
  if (!order.length) return "";
  const items = order.map((label) => {
    const inner = md.render(env.footnotes[label], { footnotes: Object.create(null), tasks: env.lines && [env.lines, env.fnLines[label][0]] }).replace(/ data-line="\d+"/g, "");
    const back = ` <a class="footnote-backref" href="#fnref:${encodeURIComponent(label)}">&#8617;</a>`;
    const html = /<\/p>\s*$/.test(inner) ? inner.replace(/<\/p>\s*$/, back + "</p>\n") : inner + back;
    const lines = env.lines ? ` data-lines="${env.lines}:${env.fnLines[label].join("-")}"` : "";
    return `<li id="${escapeHtml("fn:" + label)}"${lines}>${html}</li>\n`;
  });
  return `<div class="footnote">\n<hr>\n<ol>\n${items.join("")}</ol>\n</div>\n`;
}
function renderMd(src, lines) {
  const env = { lines, tasks: lines && [lines, 0] };
  const html = md.render(src, env);
  return html + footnoteList(env);
}
// The HTML of renderBody in parts, for the preview of a large file (pieces.js): a part ends between two blocks of the
// document, after about `size` characters of the text. first, end: its lines; html(): together exactly that HTML, each
// made when it is asked for; raw: there is HTML in it that the document wrote, which may leave an element open.
export function renderParts(text, showFront, lines, size) {
  const [front, src] = splitFront(text, showFront, lines), env = { lines, tasks: lines && [lines, 0] };
  const tokens = md.parse(src, env), parts = [];
  let from = 0, first = 0, raw = false, line = 0, at = 0, start = 0;   // the part being filled; line begins at src[at]
  const end = (to, last) => {
    const a = from, before = parts.length ? "" : front;
    parts.push({ first, end: last, raw, html: () => before + md.renderer.render(tokens.slice(a, to), md.options, env) });
    [from, first, raw, start] = [to, last, false, at];
  };
  tokens.forEach((t, i) => {
    if (t.map && t.level === 0 && t.nesting >= 0) {
      for (; line < t.map[0]; line++) at = src.indexOf("\n", at) + 1;
      if (at - start >= size && i > from) end(i, line);
    }
    raw ||= t.type === "html_block" || !!t.children?.some((x) => x.type === "html_inline" && !x.content.startsWith('<input type="checkbox" class="task"'));
  });
  end(tokens.length, Infinity);
  const last = parts[parts.length - 1], html = last.html;
  last.html = () => html() + footnoteList(env);
  return parts;
}

// [[Note]], [[folder/Note#Heading]], [[Note|label]], like the desktop's WikiLink (same expression). Not ![[embeds]],
// [[1]](url), [[1]][ref], x[[i]] or shell tests ([[ -f x ]]). In a table markdown-it has already made "\|" a "|".
const WIKI = /(?<![!\[\p{L}\p{N}_\\])\[\[(?![\s#])([^\[\]|\n\\]+)(?:\\?\|([^\[\]\n]*))?\]\](?!\(|\]|\[(?!\[))/uy;
const WIKI_FILE = /\.(md|markdown|txt|html?|pdf|png|jpe?g|gif|svg|webp)$/i;
// [address, label] of a [[target|label]], or null if it isn't a link. "?wiki" tells the tap that the note may be in
// another folder (see followNote in app.js).
export function wikiHref(target, label) {
  const hash = target.indexOf("#");
  let name = (hash < 0 ? target : target.slice(0, hash)).trim().replace(/^\/+/, "");
  // [[^1]] is a footnote, [[1]] and [[1, 3-5]] citations; [[2026-12-24]] is a daily note
  if (!name || "^:".includes(name[0]) || (/^[\p{Nd}\s,;–-]+$/u.test(name) && !/^\p{Nd}{4}-\p{Nd}\p{Nd}-\p{Nd}\p{Nd}$/u.test(name))) return null;
  if (!WIKI_FILE.test(name)) name += ".md";
  let href;
  try {
    href = encodeURIComponent(name).replace(/%2F/g, "/").replace(/[!'()*]/g, (c) => "%" + c.charCodeAt(0).toString(16).toUpperCase());
  } catch { return null; }   // half an emoji
  if (/\.(md|markdown)$/i.test(name)) href += "?wiki";
  const heading = hash < 0 ? "" : target.slice(hash + 1);
  if (heading.trim()) href += "#" + ghSlug(heading.split("#").pop());
  return [href, (label || "").trim() || target.trim().replace(/#/g, " > ")];
}
// Shared files have ordinary links: "?wiki" means nothing outside the app.
export const plainHref = (href) => href.replace(/^(?!\/\/)([^":?#]*)\?wiki(?=#|$)/, "$1");
// Whether a code span starts inside src[start, end) and ends after it: code goes before links.
function codeCrosses(src, start, end) {
  for (let i = src.indexOf("`", start); i >= 0 && i < end; i = src.indexOf("`", i)) {
    let n = 1;
    while (src[i + n] === "`") n++;
    const rest = src.slice(i + n, end + 1000);   // far enough: a paragraph can hold hundreds of links
    const close = new RegExp("(?<!`)`{" + n + "}(?!`)").exec(rest);
    if (close && i + n + close.index >= end) return true;
    i += n + (close ? close.index + n : 0);
  }
  return false;
}
// [[#Heading]], [[#Heading|label]]: a link within the file, like the desktop's AnchorLink. The label is Markdown.
function anchorLink(state) {
  const { src, pos, posMax } = state, start = pos + 3;
  if (src[pos - 1] === "!" || src[pos - 1] === "\\") return false;
  let end = start, bar = -1;
  while (end < posMax && src[end] !== "]") {
    if (src[end] === "[") return false;
    if (src[end] === "|" && bar < 0) bar = end;
    if (src[end] === "`" || src[end] === "$") {   // code and formulas go before links, whatever is in them
      state.pos = end;
      state.md.inline.skipToken(state);
      end = state.pos;
    } else end++;
  }
  state.pos = pos;
  const target = src.slice(start, bar < 0 ? end : bar).replace(/\\+$/, "");
  if (!target || src[end + 1] !== "]" || end + 2 > posMax) return false;
  state.push("link_open", "a", 1).attrs = [["href", state.md.normalizeLink("#" + ghSlug(target))]];
  const label = bar >= 0 && bar + 1 < end;
  state.pos = label ? bar + 1 : start;
  state.posMax = label ? end : start + target.length;
  state.linkLevel++;
  state.md.inline.tokenize(state);
  state.linkLevel--;
  state.push("link_close", "a", -1);
  state.pos = end + 2;
  state.posMax = posMax;
  return true;
}
md.inline.ruler.before("link", "wiki", (state, silent) => {
  const { src, pos } = state;
  // silent: markdown-it looks for the end of a link's label, and "[see [[Note]] now](url)" is one link.
  if (silent || state.linkLevel > 0 || src[pos] !== "[" || src[pos + 1] !== "[") return false;
  if (src[pos + 2] === "#") return anchorLink(state);
  WIKI.lastIndex = pos;
  const m = WIKI.exec(src);
  if (!m || pos + m[0].length > state.posMax || codeCrosses(src, pos, pos + m[0].length)) return false;
  const refs = state.env.references, link = wikiHref(m[1], m[2]);
  if (!link || (refs && md.utils.normalizeReference(m[1]) in refs)) return false;   // [ref]: address
  state.push("link_open", "a", 1).attrs = [["href", link[0]]];
  for (const [all, , code] of link[1].matchAll(/(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)|`+|[^`]+/g)) {
    const part = state.push(code ? "code_inline" : "text", code ? "code" : "", 0);   // like the desktop: only code is formatted
    part.content = code ?? all;
  }
  state.push("link_close", "a", -1);
  state.pos += m[0].length;
  return true;
});

// ~~strikethrough~~ is on in markdown-it by default.

// Math, GitHub rules as on the desktop (math_extract): $$...$$ (display), $...$ and $`...`$ (inline). Output is
// <span class="math-inline|math-display">tex</span>, which app.js renders with KaTeX. $...$ needs no space just
// inside the dollars, no letter or digit right after, and closes on the same line, so "$5 and $10" stays text.
// Code spans come first in markdown-it, and its escape rule turns \$ into a plain $.
const isAlnum = (c) => !!c && /[\p{L}\p{N}]/u.test(c);
md.inline.ruler.before("escape", "math", (state, silent) => {
  const s = state.src, i = state.pos, max = state.posMax;
  if (s[i] !== "$") return false;
  let kind = "inline", tex, end;
  if (s[i + 1] === "$") {
    const close = s.indexOf("$$", i + 2);
    if (close < 0 || close > max - 2 || !s.slice(i + 2, close).trim()) return false;
    kind = "display"; tex = s.slice(i + 2, close).trim(); end = close + 2;
  } else if (s[i + 1] === "`") {
    const m = /^\$(`+)([\s\S]+?)(?<!`)\1\$/.exec(s.slice(i, max));
    if (!m) return false;
    tex = m[2].trim(); end = i + m[0].length;
  } else {
    if (isAlnum(s[i - 1]) || i + 1 >= max || /\s/.test(s[i + 1])) return false;
    // Whether a later $ can close doesn't depend on where the formula starts, so one failed search covers them all.
    if (i >= state.mathFrom && i < state.mathNone) return false;
    let j = i + 1;
    const eol = s.indexOf("\n", i);
    for (;;) {
      const last = j;
      j = s.indexOf("$", j);
      if (j < 0 || (eol >= 0 && j > eol)) { state.mathFrom = i; state.mathNone = last; return false; }
      if (j >= max) return false;
      if (s[j - 1] === "\\") { j++; continue; }
      if (/\s/.test(s[j - 1]) || isAlnum(s[j + 1]) || s[j + 1] === "$") {
        if (/\d/.test(s[j + 1] || "")) { state.mathFrom = i; state.mathNone = j; return false; }   // "$5 and $10"
        j++; continue;
      }
      break;
    }
    tex = s.slice(i + 1, j); end = j + 1;
  }
  if (!silent) {
    const t = state.push("math_" + kind, "", 0);
    t.content = tex;
  }
  state.pos = end;
  return true;
});
// The page never finishes laying out some formulas nested about 140 deep, so those stay TeX (in red, like a wrong one).
function mathClass(tex, kind) {
  let depth = 0;
  for (const [mark] of tex.matchAll(/\\(?:begin|end)\b|\\[^]|[{}]/g)) {
    if (mark === "{" || mark === "\\begin") { if (++depth > 100) return "math-error"; }
    else if (mark === "}" || mark === "\\end") depth--;
  }
  return "math-" + kind;
}
for (const kind of ["inline", "display"]) {
  md.renderer.rules["math_" + kind] = (toks, i) => `<span class="${mathClass(toks[i].content, kind)}">${escapeHtml(toks[i].content)}</span>`;
}
const alertIcons = { note: "ⓘ", tip: "💡", important: "❕", warning: "⚠", caution: "⛔" };

// Split the first paragraph before inline parsing so the marker can't become a reference link.
md.core.ruler.before("inline", "alerts", (state) => {
  const tokens = state.tokens;
  for (let i = 0; i < tokens.length; i++) {
    const quote = tokens[i], para = tokens[i + 1], body = tokens[i + 2];
    if (quote.type !== "blockquote_open" || para?.type !== "paragraph_open" || para.map[0] !== quote.map[0]) continue;
    const match = /^\[!(note|tip|important|warning|caution)\][ \t]*(?:\n|$)/i.exec(body.content);
    if (!match) continue;
    const kind = match[1].toLowerCase();
    quote.attrSet("class", "markdown-alert markdown-alert-" + kind);
    const title = new state.Token("alert_title", "p", 0);
    title.content = alertIcons[kind] + " " + kind[0].toUpperCase() + kind.slice(1);
    title.level = para.level;
    body.content = body.content.slice(match[0].length);
    tokens.splice(i + 1, body.content ? 0 : 3, title);
  }
});
md.renderer.rules.alert_title = (tokens, i) => `<p class="markdown-alert-title">${tokens[i].content}</p>\n`;


// data-line on every block (source line, 0-based) so edit <-> preview can keep the same place.
md.core.ruler.push("data_line", (state) => {
  for (const t of state.tokens) {
    if (t.map && t.nesting === 1 && t.level === 0) t.attrSet("data-line", String(t.map[0]));
    if (t.map && t.type === "fence" && t.level === 0) t.attrSet("data-line", String(t.map[0]));
  }
});
// data-lines="key:first-end" on every block that has an element, nested ones too (list items, table rows, footnotes):
// its source lines, 0-based, end not included, without blank lines at the end. Only if the caller gives a key, which it
// checks: raw HTML in a document can contain the attribute as well (see render in app.js).
md.core.ruler.push("data_lines", (state) => {
  const { lines } = state.env;
  if (!lines) return;
  const src = state.src.split("\n");
  for (const t of state.tokens) {
    if (!t.map || t.nesting < 0 || t.type === "inline") continue;
    let [first, end] = t.map;
    while (end > first + 1 && !(src[end - 1] || "").trim()) end--;
    t.attrSet("data-lines", `${lines}:${first}-${end}`);
  }
});
// The language of a fence, like the desktop: of "js title=...", "rust,ignore", "js{1,3}" and "{.python ...}" only the name.
const fenceLang = (info) => info.trim().match(/^(?:\{ *(?=\.))?\.?([\p{L}\p{N}_#.+-]*)/u)[1].toLowerCase();
const fence = md.renderer.rules.fence;
md.renderer.rules.fence = (tokens, idx, opts, env, self) => {
  const line = tokens[idx].attrGet("data-line"), lines = tokens[idx].attrGet("data-lines");
  const at = (line !== null ? ` data-line="${line}"` : "") + (lines !== null ? ` data-lines="${lines}"` : "");
  const lang = tokens[idx].info = fenceLang(tokens[idx].info);
  if (lang === "math" || lang === "mermaid") {   // a display formula / a diagram (see app.js renderMath, renderMermaid)
    const cls = lang === "math" ? mathClass(tokens[idx].content, "block") : "mermaid-block";
    return `<div class="${cls}"${at}>${escapeHtml(tokens[idx].content.replace(/\n$/, ""))}</div>\n`;
  }
  const html = fence(tokens, idx, opts, env, self);
  return `<div class="wrap-code"${at}>${html.replace(/ data-line="\d+"/, "").replace(/ data-lines="[^"]*"/, "")}</div>\n`;
};

// GitHub heading ids (duplicates get -1, -2, ...).
md.core.ruler.push("heading_ids", (state) => {
  const seen = new Map();
  const toks = state.tokens;
  for (let i = 0; i < toks.length; i++) {
    if (toks[i].type !== "heading_open") continue;
    const inline = toks[i + 1];
    const text = inline && inline.children ? inline.children.map((c) => (c.type === "code_inline" || c.type === "text") ? c.content : "").join("") : "";
    let slug = ghSlug(text);
    const n = seen.get(slug) || 0;
    seen.set(slug, n + 1);
    if (n) slug = `${slug}-${n}`;
    toks[i].attrSet("id", slug);
  }
});

// GitHub task lists: "- [ ] x" / "- [x] x" become checkboxes. With env.tasks = [key, first line] a box whose line is
// known says so in data-mdtask="key:line", like data-lines above; ticks.js lets the user tick those.
md.core.ruler.push("task_lists", (state) => {
  const toks = state.tokens, [key, start] = state.env.tasks || [], src = key && state.src.split("\n");
  for (let i = 2; i < toks.length; i++) {
    const inline = toks[i];
    if (inline.type !== "inline" || toks[i - 1].type !== "paragraph_open" || toks[i - 2].type !== "list_item_open") continue;
    const first = inline.children && inline.children[0];
    const m = first && first.type === "text" && first.content.match(/^\[([ xX])\] /);
    if (!m) continue;
    first.content = first.content.slice(4);
    const box = new state.Token("html_inline", "", 0), line = inline.map[0];
    const place = key && boxIn(src[line]) >= 0 ? ` data-mdtask="${key}:${start + line}"` : "";
    box.content = `<input type="checkbox" class="task"${place} disabled${m[1] === " " ? "" : " checked"}> `;
    inline.children.unshift(box);
    toks[i - 2].attrJoin("class", "task-item");
  }
});

// YAML front matter at the very start ("---", "key: value" lines, "---" or "..."), like the desktop's
// front_matter(): [rows, lines it takes] or null. A value keeps its indented / "- item" lines.
const FRONT_KEY = /^[\p{L}\p{N}_"'][^:\n]*:(?:[ \t]|$)/u;   // like Python's \w, any script
function dedent(s) {
  const ls = s.split("\n");
  const ind = Math.min(...ls.filter((l) => l.trim()).map((l) => l.match(/^[ \t]*/)[0].length));
  return Number.isFinite(ind) ? ls.map((l) => l.slice(ind)).join("\n") : s;
}
export function frontMatter(text) {
  if (!text.startsWith("---")) return null;
  const lines = text.split("\n", 400);
  if (lines[0].trimEnd() !== "---") return null;
  let end = -1;
  for (let j = 1; j < lines.length; j++) if (["---", "..."].includes(lines[j].trimEnd())) { end = j; break; }
  if (end < 0) return null;
  const body = lines.slice(1, end).map((x) => x.replace(/\r$/, ""));
  const first = body.find((x) => x.trim() && !x.trimStart().startsWith("#"));
  if (!first || " \t-".includes(first[0]) || !FRONT_KEY.test(first)) return null;
  const rows = [];
  for (const x of body) {
    if (x && !" \t-#".includes(x[0]) && FRONT_KEY.test(x)) {
      const k = x.indexOf(":");
      rows.push([x.slice(0, k).trim().replace(/^["']+|["']+$/g, ""), x.slice(k + 1).trim()]);
    } else if (rows.length && !x.startsWith("#")) rows[rows.length - 1][1] += "\n" + x;
  }
  for (const r of rows) {
    const nl = r[1].indexOf("\n");
    const head = nl < 0 ? r[1] : r[1].slice(0, nl);
    const more = nl < 0 ? "" : dedent(r[1].slice(nl + 1)).replace(/^\n+|\n+$/g, "");
    const kind = head.replace(/[+-]+$/, "");
    let v = kind === ">" ? more.split(/\s+/).filter(Boolean).join(" ")
      : kind === "|" ? more : (head + "\n" + more).replace(/^\n+|\n+$/g, "");
    if (v.length > 1 && v[0] === v[v.length - 1] && "\"'".includes(v[0]) && !v.includes("\n")) v = v.slice(1, -1);
    r[1] = v;
  }
  return [rows, end + 1];
}

export function renderBody(text, showFront = true, lines = "") {
  try { return renderText(text, showFront, lines); }
  catch (e) {   // never a blank page
    return sourceNote("The preview failed: " + escapeHtml(String(e?.message || e)) + ".") + `<pre data-line="0">${escapeHtml(text)}</pre>\n`;
  }
}
function renderText(text, showFront, lines) {
  const [front, src] = splitFront(text, showFront, lines);
  return front + renderMd(src, lines);
}
function splitFront(text, showFront, lines) {   // the table of the front matter, the text below it
  const fm = frontMatter(text);
  if (!fm) return ["", text];
  const [rows, n] = fm;
  const cells = rows.map(([k, v]) => `<tr><th>${escapeHtml(k)}</th><td>${escapeHtml(v)}</td></tr>`).join("");
  const rest = text.split("\n").slice(n).join("\n");
  // blank lines in place of the front matter keep data-line equal to the source line
  return [showFront ? `<table class="front-matter" data-line="0"${lines ? ` data-lines="${lines}:0-${n}"` : ""}><tbody>${cells}</tbody></table>\n` : "",
    "\n".repeat(n) + rest];
}

// Version helpers for the update check (same rules as the desktop's version_tuple).
export function versionTuple(v) {
  const m = String(v || "").replace(/^[vV]/, "").match(/^(\d+)\.(\d+)(?:\.(\d+))?$/);
  return m ? [+m[1], +m[2], +(m[3] || 0)] : null;
}
export function newer(a, b) {
  const x = versionTuple(a), y = versionTuple(b);
  if (!x || !y) return false;
  for (let i = 0; i < 3; i++) if (x[i] !== y[i]) return x[i] > y[i];
  return false;
}
export function parseRelease(data) {
  if (!data || typeof data !== "object" || data.draft || data.prerelease) return null;
  const version = String(data.tag_name || "").replace(/^[vV]/, "");
  if (!versionTuple(version)) return null;
  const apk = (data.assets || []).find((a) => a && /\.apk$/i.test(String(a.name || "")) && a.browser_download_url);
  const digest = /^sha256:([0-9a-f]{64})$/i.exec(apk?.digest || "");
  return { version, page: data.html_url || "https://github.com/NarckI/mdview/releases",
    notes: String(data.body || "").trim(), download: apk ? apk.browser_download_url : null,
    sha256: digest ? digest[1].toLowerCase() : null };
}

export { findAll, replacer } from "./find.js";

export function recentPositions(records, place) {
  return [place, ...records.filter(p => p.uri !== place.uri)].slice(0, 200);
}

export const isMarkdownName = name => /\.(md|markdown|mdown|mkd|txt)$/i.test(name);
export const isImageName = name => /\.(png|jpe?g|gif|webp|svg|bmp)$/i.test(name);

export function resolveRel(dirSegs, href) {
  if (!href || /^(?:[a-z][a-z0-9+.-]*:|[/?#])/i.test(href)) return null;
  const hash = href.indexOf("#");
  const raw = (hash < 0 ? href : href.slice(0, hash)).split("?")[0];
  const path = [...dirSegs];
  try {
    for (const part of raw.split("/")) {
      const name = decodeURIComponent(part);
      if (!name || name.includes("/")) return null;
      if (name === "..") {
        if (!path.length) return null;
        path.pop();
      } else if (name !== ".") path.push(name);
    }
    return { path, fragment: hash < 0 ? "" : decodeURIComponent(href.slice(hash + 1)) };
  } catch { return null; }
}

export function bookmarkAt(source, headings, line) {
  const heading = headings.filter(h => h.line <= line && h.label).pop();
  const label = heading?.label || source.split("\n")[line]?.trim().slice(0, 40) || `Line ${line + 1}`;
  return { line, label };
}

export function updateBookmarks(saved, uri, line, mark) {
  const entries = (saved[uri] || []).filter(m => m.line !== line);
  if (mark) entries.push(mark);
  return { ...saved, [uri]: entries.slice(-100) };
}
