// Keep credentials out of URLs, folder descriptors, recent items and errors.
const markdown = /\.(md|markdown|mdown)$/i;
const part = s => !!s && !/^(\.|\.\.)$|[\\/\x00-\x1f]/.test(s);
const encodePath = path => path.map(encodeURIComponent).join("/");

export function githubTarget(input) {
  const bad = new Error("Enter owner/repo or an HTTPS GitHub repository, tree or Markdown file URL.");
  let value = input.trim().replace(/\/+$/, "");
  if (value.startsWith("https://github.com/")) value = value.slice(19).split(/[?#]/)[0].replace(/\/+$/, "");
  else if (value.split("/").length !== 2) throw bad;
  let parts;
  try { parts = value.split("/").map(decodeURIComponent); } catch { throw bad; }
  const [owner, name, kind, ref, ...path] = parts;
  const repo = name?.replace(/\.git$/, "");
  if (!/^[a-z0-9-]+$/i.test(owner) || !part(repo) || !/^[a-z0-9_.-]+$/i.test(repo)) throw bad;
  if (parts.length > 2 && (!["tree", "blob"].includes(kind) || !ref?.split("/").every(part) ||
      !path.every(part) || (kind === "blob" && !markdown.test(path[path.length - 1])))) throw bad;
  return { repo: owner + "/" + repo, ref, path, blob: kind === "blob" };
}

class GitHubError extends Error {}
class Missing extends GitHubError {}

async function readBytes(response, mb) {
  const limit = mb * 1024 * 1024;
  const reader = response.body.getReader();
  const chunks = [];
  let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.length;
    if (size > limit) {
      await reader.cancel();
      throw new GitHubError(`GitHub response exceeds ${mb} MB.`);
    }
    chunks.push(value);
  }
  return new Uint8Array(await new Blob(chunks).arrayBuffer());
}

export function githubClient(token = "", request = fetch) {
  const cache = new Map(), rawCache = new Map();
  let rawBytes = 0;
  async function get(repo, endpoint, mb = 32, raw = false) {
    const url = "https://api.github.com/repos/" + repo + endpoint;
    if (cache.has(url)) return cache.get(url);
    if (rawCache.has(url)) return rawCache.get(url);
    const headers = { Accept: raw ? "application/vnd.github.raw+json" : "application/vnd.github+json" };
    if (token) headers.Authorization = "Bearer " + token;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 20000);
    try {
      const response = await request(url, { headers, credentials: "omit", redirect: "error", cache: "no-store",
        referrerPolicy: "no-referrer", signal: controller.signal });
      if ([403, 429].includes(response.status))
        throw new GitHubError("GitHub rate limit reached or access denied. Retry later or check your token.");
      if (response.status === 404) throw new Missing("GitHub repository, ref or file unavailable. Check URL and token.");
      if (!response.ok) throw new GitHubError(`GitHub request failed (HTTP ${response.status}).`);
      const bytes = await readBytes(response, mb);
      const value = raw ? bytes : JSON.parse(new TextDecoder().decode(bytes));
      if (raw && !rawCache.has(url)) {
        rawCache.set(url, value);
        rawBytes += value.length;
        while (rawBytes > 32 * 1024 * 1024) {
          const oldest = rawCache.keys().next().value;
          rawBytes -= rawCache.get(oldest).length;
          rawCache.delete(oldest);
        }
      } else if (!raw && !endpoint) cache.set(url, value);
      return value;
    } catch (e) {
      if (e instanceof GitHubError) throw e;
      throw new GitHubError("Could not read the GitHub response. Check connection and token.");
    } finally { clearTimeout(timeout); }
  }

  const trees = new Map();
  return async input => {
    const target = githubTarget(input);
    const { repo } = target;
    let ref = target.ref || (await get(repo, ""))?.default_branch;
    if (typeof ref !== "string" || !ref.split("/").every(part)) throw new GitHubError("Invalid GitHub branch.");
    let tree, data;
    for (;;) {
      tree = "https://github.com/" + repo + "/tree/" + encodeURIComponent(ref);
      if (trees.has(tree)) break;
      try {
        data = await get(repo, "/git/trees/" + encodeURIComponent(ref) + "?recursive=1");
        break;
      } catch (e) {
        // A slash in a branch name is often left unescaped in a GitHub URL.
        if (!(e instanceof Missing) || !target.ref || target.path.length <= Number(target.blob)) throw e;
        ref += "/" + target.path.shift();
      }
    }
    if (!trees.has(tree)) {
      if (data?.truncated) throw new GitHubError("GitHub returned an incomplete tree. This repository is too large.");
      if (!Array.isArray(data?.tree)) throw new GitHubError("Invalid GitHub tree response.");
      const files = new Set(data.tree.filter(e => e?.type === "blob" && e.mode !== "120000" &&
        typeof e.path === "string" && e.path.split("/").every(part)).map(e => e.path));
      const paths = [...files].filter(p => markdown.test(p)).sort();
      const bytes = (path, limit) => {
        if (!path.every(part) || !files.has(path.join("/"))) throw new GitHubError("File not found in this repository.");
        return get(repo, "/contents/" + encodePath(path) + "?ref=" + encodeURIComponent(ref), limit, true);
      };
      trees.set(tree, {
        folder: { tree, name: repo, github: true },
        paths,
        first({ path, blob }) {
          const prefix = path.length ? path.join("/") + "/" : "";
          if (blob) {
            if (!paths.includes(path.join("/"))) throw new GitHubError("Markdown file not found.");
            return path;
          }
          const matches = paths.filter(p => p.startsWith(prefix));
          if (!matches.length) throw new GitHubError("No Markdown files in this folder.");
          const readme = matches.find(p => /^readme\.(md|markdown|mdown)$/i.test(p.slice(prefix.length)));
          return (readme || matches[0]).split("/");
        },
        entries(path) {
          const prefix = path.length ? path.join("/") + "/" : "";
          const rows = new Map();
          for (const p of paths) if (p.startsWith(prefix)) {
            const [name, rest] = p.slice(prefix.length).split("/");
            rows.set(name, { name, dir: !!rest });
          }
          return [...rows.values()].sort((a, b) => b.dir - a.dir || a.name.localeCompare(b.name));
        },
        async read(path) {
          const name = path[path.length - 1];
          if (!markdown.test(name)) throw new GitHubError("Choose a Markdown file.");
          return { name, uri: tree + "/" + encodePath(path), writable: false,
            text: new TextDecoder().decode(await bytes(path, 5)).replace(/\r\n?/g, "\n") };
        },
        async image(path) {
          const ext = path[path.length - 1].split(".").pop().toLowerCase();
          if (!/^(png|gif|jpe?g|webp|bmp|svg)$/.test(ext)) throw new GitHubError("Unsupported image.");
          const mime = "image/" + ({ jpg: "jpeg", svg: "svg+xml" }[ext] || ext);
          const data = await bytes(path, 10);
          let binary = "";
          for (let i = 0; i < data.length; i += 8192) binary += String.fromCharCode(...data.subarray(i, i + 8192));
          return { mime, data: btoa(binary) };
        },
      });
    }
    const result = trees.get(tree);
    return { ...result, first: () => result.first(target) };
  };
}
