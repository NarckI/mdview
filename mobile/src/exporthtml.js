// Preserve the extension even for long names (Android limits each path component to 255 bytes).
export function shareName(name, extension) {
  const stem = (name || "").replace(/[\\/\p{Cc}]/gu, "_").trim()
    .replace(/\.(md|markdown|mdown|mkd|txt|html?)$/i, "").trim();
  let base = "", bytes = 0;
  const encoder = new TextEncoder();
  for (const c of stem) {
    bytes += encoder.encode(c).length;
    if (bytes > 250 || base.length + c.length + extension.length > 100) break;
    base += c;
  }
  return (base || "untitled") + extension;
}

// article is a snapshot of the sanitized preview. CSS comes from the app's light and content rules.
export function exportHtml(title, article, css) {
  const escaped = title.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
  return `<!doctype html>
<html><head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'none'; style-src 'unsafe-inline'; img-src 'self' data: https: http:; base-uri 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${escaped}</title>
<style>
body { background:var(--bg); color:var(--fg); font-family:system-ui,sans-serif; padding:16px; --mono:ui-monospace,monospace; }
${css}
/* Use KaTeX's native MathML without requiring a separate font bundle. */
.katex-mathml + .katex-html { display:none; }
.katex-display { display:block; text-align:center; margin:1em 0; }
</style>
</head><body><article class="markdown">${article}</article></body></html>\n`;
}
