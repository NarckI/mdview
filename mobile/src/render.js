// Markdown -> HTML, matching the desktop app: GitHub-style heading ids, fenced code with colours only when
// a language is named (no guessing), tables, Obsidian [[#Heading|label]] links. Pure: runs in Node tests.
import MarkdownIt from "markdown-it";
import hljs from "highlight.js/lib/common";

export function ghSlug(text) {
  return String(text)
    .replace(/<[^>]+>/g, "")
    .trim()
    .toLowerCase()
    .replace(/[^\p{L}\p{N}_\- ]/gu, "")
    .replace(/ /g, "-");
}

export function wikilinksToAnchors(text) {
  return text.replace(/\[\[#([^\]|]+)(?:\|([^\]]*))?\]\]/g,
    (_, target, label) => `[${label || target}](#${ghSlug(target)})`);
}

function escapeHtml(s) {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

const md = new MarkdownIt({
  html: true,
  linkify: false,
  typographer: false,
  highlight(code, lang) {
    const name = (lang || "").trim().split(/\s+/)[0].toLowerCase();
    if (name && hljs.getLanguage(name)) {
      try {
        return `<pre class="hl"><code class="language-${escapeHtml(name)}">` +
          hljs.highlight(code, { language: name, ignoreIllegals: true }).value + "</code></pre>";
      } catch { /* fall through to plain */ }
    }
    return "";   // markdown-it escapes it and wraps it in <pre><code>
  },
});

// data-line on every block (source line, 0-based) so edit <-> preview can keep the same place.
md.core.ruler.push("data_line", (state) => {
  for (const t of state.tokens) {
    if (t.map && t.nesting === 1 && t.level === 0) t.attrSet("data-line", String(t.map[0]));
    if (t.map && t.type === "fence" && t.level === 0) t.attrSet("data-line", String(t.map[0]));
  }
});
const fence = md.renderer.rules.fence;
md.renderer.rules.fence = (tokens, idx, opts, env, self) => {
  const line = tokens[idx].attrGet("data-line");
  const html = fence(tokens, idx, opts, env, self);
  return `<div class="wrap-code"${line !== null ? ` data-line="${line}"` : ""}>${html.replace(/ data-line="\d+"/, "")}</div>\n`;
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

// GitHub task lists: "- [ ] x" / "- [x] x" become (read-only) checkboxes.
md.core.ruler.push("task_lists", (state) => {
  const toks = state.tokens;
  for (let i = 2; i < toks.length; i++) {
    const inline = toks[i];
    if (inline.type !== "inline" || toks[i - 1].type !== "paragraph_open" || toks[i - 2].type !== "list_item_open") continue;
    const first = inline.children && inline.children[0];
    const m = first && first.type === "text" && first.content.match(/^\[([ xX])\] /);
    if (!m) continue;
    first.content = first.content.slice(4);
    const box = new state.Token("html_inline", "", 0);
    box.content = `<input type="checkbox" class="task" disabled${m[1] === " " ? "" : " checked"}> `;
    inline.children.unshift(box);
    toks[i - 2].attrJoin("class", "task-item");
  }
});

export function renderBody(text) {
  return md.render(wikilinksToAnchors(text));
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
  return { version, page: data.html_url || "https://github.com/NarckI/mdview/releases",
    notes: String(data.body || "").trim(), download: apk ? apk.browser_download_url : null };
}

// Plain-text search used by the editor's find/replace. Returns [[start, end], ...].
export function findAll(text, query, { regex = false, caseSensitive = false, limit = 5000 } = {}) {
  if (!query) return { matches: [] };
  let re;
  try {
    re = new RegExp(regex ? query : query.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), caseSensitive ? "gu" : "giu");
  } catch (e) {
    return { matches: [], error: "Invalid regular expression" };
  }
  const matches = [];
  let m;
  while ((m = re.exec(text))) {
    if (m[0].length === 0) { re.lastIndex++; continue; }
    matches.push([m.index, m.index + m[0].length]);
    if (matches.length >= limit) return { matches, more: true, re };
  }
  return { matches, re };
}
