// The update button in the real page, with a fake GitHub and a fake UpdatePlugin. Skipped when there is no Chromium.
import test, { after, before } from "node:test";
import assert from "node:assert/strict";
import { openPage } from "./browser.js";

let page;
before(async () => { page = await openPage(); });
after(() => page?.close());
function ui(name, fn, check) {
  test(name, async (t) => {
    if (!page) return t.skip("no Chromium here");
    await page.load();
    await page.run(() => {
      window.U = { calls: [], pill: T.$("#b-update"), toast: () => T.$("#toast").textContent,
        release: (more = {}) => { window.fetch = async () => new Response(JSON.stringify({ tag_name: "v99.1.0", html_url: "page", body: "notes",
          assets: [{ name: "mdview-99.1.0-android.apk", browser_download_url: "apk-url", digest: "sha256:" + "a".repeat(64), ...more }] })); },
        plugin: (download) => Object.assign(T.MdUpdate, {
          addListener: async (_, f) => { U.progress = f; return { remove: () => U.calls.push("unlisten") }; },
          download: async (o) => { U.calls.push(["download", o.url, o.sha256.length]); await download?.(); },
          install: async () => { U.calls.push("install"); } }) };
    });
    check(await page.run(fn));
    assert.deepEqual(page.errors, []);
  });
}

ui("Update downloads inside the app and opens the installer", async () => {
  let done;
  U.release(); U.plugin(() => new Promise((ok) => { done = ok; }));
  await T.checkUpdates(true);
  const title = T.dialog();
  await T.press("Update");
  await T.until(() => done);
  U.progress({ percent: 42 });
  const during = [U.pill.textContent.trim(), U.calls.length];
  U.pill.click(); await T.wait(30);   // no second download
  during.push(T.dialog(), U.toast(), U.calls.length);
  done(); await T.until(() => U.calls.includes("unlisten"));
  return [title, during, U.calls, U.pill.textContent.trim(), window.opened || null];
}, (r) => assert.deepEqual(r, ["mdview 99.1.0 is available", ["⬆ 42%", 1, null, "Downloading the update: 42%", 1],
  [["download", "apk-url", 64], "install", "unlisten"], "⬆ 99.1.0", null]));

ui("unsaved edits are in a draft before the installer opens", async () => {
  U.release(); U.plugin();
  await T.open("content://a/1.md", "old"); T.setMode("edit"); T.type("new text");
  T.MdUpdate.install = async () => { U.draft = JSON.parse(localStorage.getItem("draft:content://a/1.md"))?.text; };
  await T.checkUpdates(true); await T.press("Update");
  await T.until(() => U.draft);
  return U.draft;
}, (r) => assert.equal(r, "new text"));

ui("edits that can't be kept as a draft stop the update until they are saved", async () => {
  U.release(); U.plugin();
  await T.open("content://a/1.md", "old"); T.setMode("edit"); T.type("new text");
  const set = Storage.prototype.setItem;
  Storage.prototype.setItem = function (k, v) { if (k.startsWith("draft:")) throw new Error("full"); return set.call(this, k, v); };
  await T.checkUpdates(true); await T.press("Update");
  await T.until(() => T.dialog() === "Save your changes first");
  await T.press("Cancel"); await T.until(() => U.calls.includes("unlisten"));
  const cancelled = U.calls.includes("install");
  U.pill.click(); await T.press("Update");
  await T.until(() => T.dialog() === "Save your changes first");
  await T.press("Save"); await T.until(() => U.calls.includes("install"));
  Storage.prototype.setItem = set;
  return [cancelled, U.calls.includes("install"), window.writes.map((w) => w.text)];
}, (r) => assert.deepEqual(r, [false, true, ["new text"]]));

test("what was open comes back after the update, and only then", async (t) => {
  if (!page) return t.skip("no Chromium here");
  const restart = async (installing) => {
    await page.load();
    await page.run(async (installing) => {
      T.showDoc({ name: "untitled.md", text: "" }, { mode: "edit" }); T.type("not saved yet"); await T.wait(900);
      T.MdUpdate.addListener = async () => ({ remove() {} }); T.MdUpdate.download = async () => {}; T.MdUpdate.install = async () => { window.asked = true; };
      if (!installing) return;
      window.fetch = async () => new Response(JSON.stringify({ tag_name: "v99.1.0", assets: [{ name: "a.apk", browser_download_url: "u", digest: "sha256:" + "a".repeat(64) }] }));
      await T.checkUpdates(true); await T.press("Update"); await T.until(() => window.asked);
    }, installing);
    await page.load({ keep: true });
    return page.run(async () => { await T.wait(100); return [T.doc.open, T.$("#editor").value, localStorage.getItem("mdview.installing"), JSON.parse(localStorage.getItem("draft:new")).text]; });
  };
  assert.deepEqual(await restart(true), [true, "not saved yet", null, "not saved yet"]);
  assert.deepEqual(await restart(false), [false, "", null, "not saved yet"]);
});

ui("a failed download says why and offers the browser", async () => {
  U.release(); U.plugin(async () => { throw new Error("The download is damaged. Try again."); });
  await T.checkUpdates(true); await T.press("Update");
  await T.until(() => T.dialog() === "Update");
  const text = T.$("#dialog .dbody").textContent;
  await T.press("Download in browser");
  return [text, window.opened, U.calls.includes("install"), U.pill.textContent.trim()];
}, (r) => assert.deepEqual(r, ["The update did not work: The download is damaged. Try again.", ["apk-url"], false, "⬆ 99.1.0"]));

ui("without a checksum the browser downloads it, as before", async () => {
  U.release({ digest: null }); U.plugin();
  await T.checkUpdates(true); await T.press("Download");
  return [window.opened, U.calls];
}, (r) => assert.deepEqual(r, [["apk-url"], []]));

test("a known update is still shown after a restart, until it is installed", async (t) => {
  if (!page) return t.skip("no Chromium here");
  const restart = (version) => page.run(async (version) => {
    localStorage.setItem("mdview.latest", JSON.stringify({ version, notes: "" }));
    localStorage.setItem("mdview.lastCheck", String(Date.now()));
    window.fetch = async () => { throw new Error("offline"); };
    T.maybeCheck();
    return [T.$("#b-update").hidden, T.$("#b-update").textContent.trim(), localStorage.getItem("mdview.latest") === null];
  }, version);
  await page.load();
  assert.match(await page.run(async () => {
    window.fetch = async () => new Response(JSON.stringify({ tag_name: "v99.1.0", assets: [] }));
    await T.checkUpdates(false);
    return localStorage.getItem("mdview.latest");
  }), /"version":"99\.1\.0"/);
  await page.load();
  assert.deepEqual(await restart("99.1.0"), [false, "⬆ 99.1.0", false]);
  await page.load();
  assert.deepEqual((await restart("1.0.0")).filter((x) => typeof x === "boolean"), [true, true]);
});
