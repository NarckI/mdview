import test from "node:test";
import assert from "node:assert/strict";
import { build } from "esbuild";
import { appOptions } from "../build.mjs";

test("only the GitHub bundle includes the release check and download dialog", async () => {
  for (const store of ["", "play"]) {
    const result = await build({ ...appOptions(store), minify: true, write: false });
    const js = result.outputFiles[0].text;
    for (const marker of ["api.github.com/repos/NarckI/mdview/releases/latest", "Could not check for updates", "Release page", "MdUpdate", "mdview.latest", "mdview.installing"]) {
      assert.equal(js.includes(marker), store !== "play", marker);
    }
  }
});
