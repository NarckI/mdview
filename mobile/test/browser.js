// The real page in a headless Chromium, driven over its debugging port, for ui.test.js. No extra packages.
// openPage() returns null when there is no Chromium/Chrome here (the tests are then skipped).
import { spawn } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { build } from "esbuild";
import { appOptions } from "../build.mjs";

const mobile = new URL("..", import.meta.url).pathname;
const TYPES = { html: "text/html", css: "text/css", js: "text/javascript", woff2: "font/woff2" };

function chromium() {
  const names = ["chromium", "google-chrome", "google-chrome-stable", "chromium-browser"];
  const all = [process.env.CHROME_BIN, ...(process.env.PATH || "").split(":").flatMap((d) => names.map((n) => join(d, n)))];
  return all.find((p) => p && existsSync(p));
}

export async function openPage({ width = 390, height = 800 } = {}) {
  const exe = chromium();
  if (!exe) return null;
  const bundles = {};
  for (const entry of ["app", "findworker"]) {
    const { outputFiles: [bundle] } = await build({ ...appOptions("", entry), absWorkingDir: mobile, write: false, format: "iife", target: ["chrome90"] });
    bundles[`/${entry}.js`] = bundle.contents;
  }
  const requests = [];
  const server = createServer((req, res) => {
    const path = decodeURIComponent(req.url.split("?")[0]);
    requests.push(path);
    const file = path === "/" ? "www/index.html" : path.startsWith("/katex/") ? "node_modules/katex/dist" + path.slice(6)
      : path === "/mermaid/mermaid.min.js" ? "node_modules/mermaid/dist/mermaid.min.js" : "www" + path;
    try {
      const body = bundles[path] ?? readFileSync(join(mobile, file));
      res.writeHead(200, { "content-type": TYPES[file.split(".").pop()] || "application/octet-stream" }).end(body);
    } catch { res.writeHead(404).end(); }
  });
  await new Promise((ok) => server.listen(0, "127.0.0.1", ok));
  const profile = mkdtempSync(join(tmpdir(), "mdview-ui-"));
  const short = mkdtempSync("/tmp/mdview-ui-");   // Chromium makes a socket in TMPDIR and stops if its path is over ~100 characters
  const child = spawn(exe, ["--headless=new", "--no-sandbox", "--disable-gpu", "--no-first-run", "--mute-audio", "--disable-extensions",
    "--disable-component-update", "--disable-background-networking", "--disable-sync", "--renderer-process-limit=1",
    "--remote-debugging-port=0", "--user-data-dir=" + profile, `--window-size=${width},${height}`, "about:blank"], { stdio: "ignore", env: { ...process.env, TMPDIR: short } });
  const kill = () => child.kill("SIGKILL");
  const stop = () => process.exit(1);
  process.once("exit", kill).once("SIGTERM", stop).once("SIGINT", stop);
  let socket, send;
  const cleanup = async () => {
    process.off("exit", kill).off("SIGTERM", stop).off("SIGINT", stop);
    const gone = child.exitCode ?? child.signalCode ?? new Promise((ok) => child.once("exit", ok));
    send?.("Browser.close").catch(() => {});   // so its helper processes end too
    const late = setTimeout(kill, 5000);
    await gone;
    clearTimeout(late);
    socket?.close();
    server.closeAllConnections(); server.close();
    for (const dir of [profile, short]) rmSync(dir, { recursive: true, force: true, maxRetries: 20, retryDelay: 100 });
  };
  try {
    let port;
    for (let i = 0; !port; i++) {
      if (i > 300 || child.exitCode !== null) throw new Error("Chromium did not start");
      await new Promise((ok) => setTimeout(ok, 100));
      try { port = readFileSync(join(profile, "DevToolsActivePort"), "utf8").split("\n")[0]; } catch { /* not yet */ }
    }
    const target = (await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()).find((t) => t.type === "page");
    socket = new WebSocket(target.webSocketDebuggerUrl);
    await new Promise((ok, fail) => { socket.onopen = ok; socket.onerror = fail; });
    let n = 0;
    const waiting = new Map(), errors = [];
    socket.onmessage = ({ data }) => {
      const m = JSON.parse(data);
      if (m.method === "Runtime.exceptionThrown") {
        const d = m.params.exceptionDetails;
        errors.push(d.exception?.description || d.text);
      }
      waiting.get(m.id)?.(m);
      waiting.delete(m.id);
    };
    send = (method, params = {}) => new Promise((ok, fail) => {
      const late = setTimeout(() => fail(new Error("no answer: " + method)), 30000);
      late.unref();
      waiting.set(++n, (m) => clearTimeout(late) || (m.error ? fail(new Error(m.error.message)) : ok(m.result)));
      socket.send(JSON.stringify({ id: n, method, params }));
    });
    // Runs an async function body in the page and returns its value.
    const run = async (fn, ...args) => {
      const r = await send("Runtime.evaluate", { expression: `(${fn})(...${JSON.stringify(args)})`, awaitPromise: true,
        returnByValue: true, userGesture: true });
      if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
      return r.result.value;
    };
    const page = {
      send, run, errors, requests, close: cleanup,
      async load({ keep = false } = {}) {
        // Leave without the "unsaved changes" question.
        await run(() => { if (window.mdviewTest) mdviewTest.doc.open = false; });
        await send("Page.navigate", { url: "about:blank" });
        if (!keep) await send("Storage.clearDataForOrigin", { origin: `http://127.0.0.1:${server.address().port}`, storageTypes: "all" });
        await send("Page.navigate", { url: `http://127.0.0.1:${server.address().port}/` });
        for (let i = 0; i < 200; i++) {
          if (await run(() => document.readyState === "complete" && !!window.mdviewTest).catch(() => false)) break;
          await new Promise((ok) => setTimeout(ok, 50));
        }
        errors.length = requests.length = 0;
        // Helpers for the tests: a fake storage app instead of the web fallback, and short names for the UI.
        await run(() => {
          const t = window.mdviewTest, files = {}, $ = (s) => document.querySelector(s);
          const wait = (ms) => new Promise((ok) => setTimeout(ok, ms));
          const until = async (f, ms = 5000) => { const end = Date.now() + ms; let v; while (!(v = f()) && Date.now() < end) await wait(20); return v; };
          const read = async ({ uri }) => {
            if (!(uri in files)) throw new Error("gone");
            return { uri, name: uri.split("/").pop(), writable: true, persisted: true, text: "", ...files[uri] };
          };
          Object.assign(t.MdFile, { read, openUrl: async ({ url }) => { (window.opened ||= []).push(url); },
            write: async (o) => { (window.writes ||= []).push(o); files[o.uri] = { ...files[o.uri], text: o.text }; },
            release: async () => {} });
          window.T = { ...t, files, $, wait, until,
            open: async (uri, text, more = {}) => { files[uri] = { ...more, text }; t.showDoc(await read({ uri })); },
            type: (text) => { const e = $("#editor"); e.focus(); e.value = text; e.dispatchEvent(new Event("input")); },
            dialog: () => $("#dialog").hidden ? null : $("#dialog h2").textContent,
            press: async (label) => { const b = await until(() => $("#dialog").hidden ? null : [...document.querySelectorAll("#dialog button")].find((x) => x.textContent === label));
              if (!b) throw new Error("no button " + label); b.click(); await wait(30); },
            escape: () => document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })) };
        });
      },
    };
    await send("Runtime.enable");
    await send("Page.enable");
    await page.load();
    return page;
  } catch (e) { await cleanup(); throw e; }
}
