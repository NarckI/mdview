// Bundles src/app.js into www/app.js. The version comes from the desktop app (VERSION in ../src/mdview),
// so phone and desktop releases always share one number.
import { build } from "esbuild";
import { readFileSync, mkdirSync, copyFileSync, readdirSync, writeFileSync } from "node:fs";

export function readVersion() {
  const src = readFileSync(new URL("../src/mdview", import.meta.url), "utf8");
  const m = src.match(/^VERSION = "([^"]+)"/m);
  if (!m) throw new Error("VERSION not found in src/mdview");
  return m[1];
}

export function appOptions(store = process.env.MDVIEW_STORE, entry = "app") {
  return {
    entryPoints: [`src/${entry}.js`],
    bundle: true,
    define: { __VERSION__: JSON.stringify(readVersion()), __PLAY__: JSON.stringify(store === "play") },
  };
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const version = readVersion();
  for (const entry of ["app", "findworker"]) await build({   // the search worker must be a file of its own
    ...appOptions(undefined, entry),
    minify: !process.argv.includes("--dev"),
    sourcemap: process.argv.includes("--dev"),
    format: "iife",
    target: ["chrome90"],
    outfile: `www/${entry}.js`,
    logLevel: "info",
  });
  // KaTeX's stylesheet and fonts (woff2 only: the WebView reads it) for app.js renderMath
  const kd = new URL("node_modules/katex/dist/", import.meta.url), out = new URL("www/katex/", import.meta.url);
  mkdirSync(new URL("fonts/", out), { recursive: true });
  const css = readFileSync(new URL("katex.min.css", kd), "utf8")
    .replace(/,url\(fonts\/[^)]*\) format\("(?:woff|truetype)"\)/g, "");
  writeFileSync(new URL("katex.min.css", out), css);
  for (const f of readdirSync(new URL("fonts/", kd))) {
    if (f.endsWith(".woff2")) copyFileSync(new URL("fonts/" + f, kd), new URL("fonts/" + f, out));
  }
  // mermaid for app.js renderMermaid: a separate file, loaded only when a document has a diagram
  mkdirSync(new URL("www/mermaid/", import.meta.url), { recursive: true });
  copyFileSync(new URL("node_modules/mermaid/dist/mermaid.min.js", import.meta.url), new URL("www/mermaid/mermaid.min.js", import.meta.url));
  console.log(`built www/app.js (mdview ${version})`);
}
