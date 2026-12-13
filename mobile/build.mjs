// Bundles src/app.js into www/app.js. The version comes from the desktop app (VERSION in ../src/mdview),
// so phone and desktop releases always share one number.
import { build } from "esbuild";
import { readFileSync } from "node:fs";

export function readVersion() {
  const src = readFileSync(new URL("../src/mdview", import.meta.url), "utf8");
  const m = src.match(/^VERSION = "([^"]+)"/m);
  if (!m) throw new Error("VERSION not found in src/mdview");
  return m[1];
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const version = readVersion();
  await build({
    entryPoints: ["src/app.js"],
    bundle: true,
    minify: !process.argv.includes("--dev"),
    sourcemap: process.argv.includes("--dev"),
    format: "iife",
    target: ["chrome90"],
    outfile: "www/app.js",
    define: { __VERSION__: JSON.stringify(version) },
    logLevel: "info",
  });
  console.log(`built www/app.js (mdview ${version})`);
}
