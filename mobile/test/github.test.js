import test from "node:test";
import assert from "node:assert/strict";
import { githubClient, githubTarget } from "../src/github.js";
import { resolveRel } from "../src/render.js";

const root = "https://api.github.com/repos/demo/book";
const entries = ["docs/README.md", "docs/A B.md", "README.md", "img.png", "ignore.txt", "../escape.md"];
const tree = JSON.stringify({ tree: [...entries.map(path => ({ path, type: "blob" })),
  { path: "symlink.md", type: "blob", mode: "120000" }, { path: "sub", type: "commit" }] });

test("GitHub accepts only repo names and GitHub tree or blob URLs", () => {
  assert.deepEqual(githubTarget("demo/book"), githubTarget("https://github.com/demo/book.git/"));
  assert.deepEqual(githubTarget("https://github.com/demo/book/blob/release%2Fone/docs/A%20B.md?raw=1#part"),
    { repo: "demo/book", ref: "release/one", path: ["docs", "A B.md"], blob: true });
  for (const input of ["demo/..", "http://github.com/demo/book", "https://github.com.evil/demo/book",
    "https://github.com/demo/book/tree/%2e%2e", "https://github.com/demo/book/blob/main/x.txt",
    "demo/book?token=test", "https://github.com/demo/book/tree/main/%2Fetc"]) assert.throws(() => githubTarget(input));
});

test("GitHub browser filters tree, reads README, resolves Markdown and images and caches API responses", async () => {
  const calls = [];
  const api = githubClient("fake_secret", async (url, options) => {
    calls.push({ url, options });
    const data = new Map([["", '{"default_branch":"main"}'], ["/git/trees/main?recursive=1", tree],
      ["/contents/docs/A%20B.md?ref=main", "Example\r\n"], ["/contents/img.png?ref=main", "abc"]]);
    return new Response(data.get(url.slice(root.length)));
  });
  const repo = await api("demo/book");
  assert.deepEqual(repo.first(), ["README.md"]);
  assert.deepEqual(repo.entries([]), [{ name: "docs", dir: true }, { name: "README.md", dir: false }]);
  assert.deepEqual((await api(repo.folder.tree + "/docs")).first(), ["docs", "README.md"]);
  const file = await api("https://github.com/demo/book/blob/main/docs/A%20B.md");
  for (let i = 0; i < 2; i++) {
    assert.equal((await repo.read(file.first())).text, "Example\n");
    assert.equal((await repo.read(file.first())).writable, false);
    assert.deepEqual(await repo.image(resolveRel(["docs"], "../img.png").path), { mime: "image/png", data: "YWJj" });
  }
  for (const link of ["../../x.md", "../%2e%2e/x.md", "//other/x.md", "file:///x.md"]) {
    assert.equal(resolveRel(["docs"], link), null);
  }
  for (const path of [["..", "escape.md"], ["symlink.md"], ["docs/A B.md"], ["ignore.txt"]])
    await assert.rejects(repo.read(path));
  assert.equal(calls.length, 4);
  for (const { url, options } of calls) {
    assert.ok(url.startsWith(root));
    assert.ok(!url.includes("fake_secret"));
    assert.equal(options.headers.Authorization, "Bearer fake_secret");
    assert.equal(options.redirect, "error");
    assert.equal(options.credentials, "omit");
  }
  assert.ok(!JSON.stringify(repo.folder).includes("fake_secret"));
});

test("GitHub resolves a slash in a branch name", async () => {
  const api = githubClient("", async url => url.includes("feat%2Fdocs") ?
    new Response(tree) : new Response(null, { status: 404 }));
  const repo = await api("https://github.com/demo/book/blob/feat/docs/README.md");
  assert.deepEqual(repo.first(), ["README.md"]);
});

test("GitHub hides exception details and reports rate limits and truncated trees", async () => {
  for (const status of [403, 429, 404, 500]) {
    const api = githubClient("", async () => new Response("fake_secret", { status }));
    await assert.rejects(api("demo/book"), e => !e.message.includes("fake_secret") &&
      ([403, 429].includes(status) ? /rate limit/.test(e.message) : /GitHub/.test(e.message)));
  }
  const api = githubClient("fake_secret", async () => { throw Error("fake_secret"); });
  await assert.rejects(api("demo/book"), e => !e.message.includes("fake_secret"));
  await assert.rejects(githubClient("", async () => new Response('{"truncated":true}'))(
    "https://github.com/demo/book/tree/main"), /incomplete/);
});

test("GitHub caps raw files and images while reading", async () => {
  const api = githubClient("", async url => new Response(url.includes("/git/trees/") ? tree : new Uint8Array(10485761)));
  const repo = await api("https://github.com/demo/book/tree/main");
  await assert.rejects(repo.read(["README.md"]), /5 MB/);
  await assert.rejects(repo.image(["img.png"]), /10 MB/);
});
