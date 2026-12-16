// File access. On Android the native MdFile plugin (android/.../MdFilePlugin.java) uses the Storage Access
// Framework: content:// URIs, persisted read/write permission for recent files. In a browser (testing) a
// web fallback uses a file input and downloads.
import { registerPlugin, Capacitor } from "@capacitor/core";

const web = {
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
    if (!(uri in web._mem)) throw new Error("File not available");
    return { uri, name: uri.split(":")[1], text: web._mem[uri], writable: false };
  },
  async write() { throw new Error("not writable"); },
  async saveAs({ name, text }) {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([text], { type: "text/markdown" }));
    a.download = name || "untitled.md";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    const uri = "web:" + a.download + ":" + Date.now();
    web._mem[uri] = text;
    return { uri, name: a.download, writable: false };
  },
  async print() { return window.print(); },
  async launchFile() { return {}; },
  async openUrl({ url }) { window.open(url, "_blank", "noopener"); },
  async addListener() { return { remove() {} }; },
  async release() {},
};

export const isNative = Capacitor.isNativePlatform();
export const MdFile = isNative ? registerPlugin("MdFile") : web;
