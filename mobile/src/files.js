// File access. On Android the native MdFile plugin (android/.../MdFilePlugin.java) uses the Storage Access
// Framework: content:// URIs, persisted read/write permission for recent files. In a browser (testing) a
// web fallback uses a file input and downloads.
import { registerPlugin, Capacitor } from "@capacitor/core";

import { isMarkdownName, isImageName } from "./render.js";

const trees = new Map();
const locations = new Map();

function lookup({ tree, path }) {
  let node = trees.get(tree)?.root;
  for (const name of path) {
    if (typeof name !== "string" || !name || name === "." || name === ".." || name.includes("/"))
      throw new Error("Invalid path");
    node = node instanceof Map && node.get(name);
  }
  if (!node) throw new Error("Not found");
  return node;
}

function download(file) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(file);
  a.download = file.name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}

const web = {
  openFolder() {
    return new Promise((resolve, reject) => {
      const input = document.createElement("input");
      input.type = "file";
      input.webkitdirectory = true;
      input.oncancel = () => reject(new Error("cancelled"));
      input.onchange = () => {
        if (!input.files.length) return input.oncancel();
        const name = input.files[0].webkitRelativePath.split("/")[0];
        const tree = "web:tree:" + name + ":" + Date.now();
        const root = new Map();
        for (const file of input.files) {
          let dir = root;
          for (const part of file.webkitRelativePath.split("/").slice(1, -1)) {
            if (!dir.has(part)) dir.set(part, new Map());
            dir = dir.get(part);
          }
          dir.set(file.name, file);
        }
        trees.set(tree, { name, root });
        resolve({ tree, name });
      };
      input.click();
    });
  },
  async folders() {
    return { folders: Array.from(trees, ([tree, { name }]) => ({ tree, name })) };
  },
  async listFolder(opts) {
    const folder = lookup(opts);
    if (!(folder instanceof Map)) throw new Error("Not found");
    const entries = [];
    for (const [name, node] of folder) {
      const dir = node instanceof Map;
      if (!name.startsWith(".") && (dir || isMarkdownName(name))) entries.push({ name, dir, size: dir ? 0 : node.size });
    }
    entries.sort((a, b) => b.dir - a.dir || a.name.localeCompare(b.name, undefined, { sensitivity: "accent" }));
    return { entries };
  },
  async readPath({ tree, path }) {
    const file = lookup({ tree, path });
    if (!(file instanceof File)) throw new Error("Not found");
    const uri = tree + "/" + path.map(encodeURIComponent).join("/");
    locations.set(uri, { tree, path });
    return { uri, name: file.name, text: await file.text(), writable: false, persisted: true };
  },
  async locate({ uri }) { return locations.get(uri) || {}; },
  async readImage(opts) {
    const file = lookup(opts);
    if (!(file instanceof File) || !isImageName(file.name) || file.size > 10 * 1024 * 1024)
      throw new Error("Unsupported image");
    const ext = file.name.split(".").pop().toLowerCase();
    const mime = "image/" + (ext === "svg" ? "svg+xml" : ext === "jpg" ? "jpeg" : ext);
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve({ data: reader.result.split(",")[1], mime });
      reader.onerror = () => reject(reader.error);
      reader.readAsDataURL(file);
    });
  },
  async release({ uri }) {
    if (trees.delete(uri)) {
      for (const [key, loc] of locations) if (loc.tree === uri) locations.delete(key);
    }
  },
  _pick() {
    return new Promise((resolve, reject) => {
      const inp = document.createElement("input");
      inp.type = "file";
      inp.accept = ".md,.markdown,.mdown,.mkd,.txt,text/markdown,text/plain";
      inp.onchange = async () => {
        const f = inp.files && inp.files[0];
        if (!f) return reject(new Error("cancelled"));
        const uri = "web:" + f.name + ":" + Date.now();
        web._mem[uri] = await f.text();
        resolve({ uri, name: f.name, text: web._mem[uri], writable: false });
      };
      inp.click();
    });
  },
  _mem: {},
  async pick() { return web._pick(); },
  async read({ uri }) {
    if (locations.has(uri)) return web.readPath(locations.get(uri));
    if (!(uri in web._mem)) throw new Error("File not available");
    return { uri, name: uri.split(":")[1], text: web._mem[uri], writable: false };
  },
  async write() { throw new Error("not writable"); },
  async saveAs({ name, text }) {
    name ||= "untitled.md";
    download(new File([text], name, { type: "text/markdown" }));
    const uri = "web:" + name + ":" + Date.now();
    web._mem[uri] = text;
    return { uri, name, writable: false };
  },
  async share({ name, mime, text, asFile }) {
    if (!asFile && navigator.share) return navigator.share({ text });
    const file = new File([text], name, { type: mime });
    const data = { files: [file] };
    if (navigator.share && (!navigator.canShare || navigator.canShare(data))) {
      try { return await navigator.share(data); }
      catch (e) { if (e.name === "AbortError") throw e; }
    }
    download(file);
  },
  async takeCrashNotice() { return { crashed: false }; },
  async print() { return window.print(); },
  async launchFile() { return {}; },
  async openUrl({ url }) { window.open(url, "_blank", "noopener"); },
  async addListener() { return { remove() {} }; },
};

export const isNative = Capacitor.isNativePlatform();
export const MdFile = isNative ? registerPlugin("MdFile") : web;
