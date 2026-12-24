// The Java that decodes and encodes files (TextFormat.java has no Android classes). Needs a JDK 11+ (CI has one).
import test from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { homedir, tmpdir } from "node:os";
import { join } from "node:path";

const source = new URL("../android/app/src/main/java/io/github/narcki/mdview/TextFormat.java", import.meta.url).pathname;
const bins = [process.env.JAVA_HOME && process.env.JAVA_HOME + "/bin", ...(process.env.PATH || "").split(":"),
  homedir() + "/.local/share/android-dev/jdk-21.0.13.1+2/bin"];
const bin = bins.find((d) => d && existsSync(join(d, "javac")));

const HARNESS = `package io.github.narcki.mdview;
import java.util.HexFormat;
class Harness {
  public static void main(String[] args) throws Exception {
    for (String a : args) {
      String[] p = a.split("\\\\|", -1);
      String out;
      try {
        if (p[0].equals("decode")) {
          TextFormat f = TextFormat.decode(HexFormat.of().parseHex(p[1]));
          out = f.encoding + "|" + HexFormat.of().formatHex(f.text.getBytes("UTF-16BE"))
            + "|" + HexFormat.of().formatHex(TextFormat.encode(f.text, f.encoding));
        } else out = HexFormat.of().formatHex(TextFormat.encode(new String(HexFormat.of().parseHex(p[1]), "UTF-16BE"), p[2]));
      } catch (java.nio.charset.CharacterCodingException e) { out = "cannot"; }
      System.out.println(out);
    }
  }
}`;

test("files keep their encoding, byte for byte", { skip: !bin && "no JDK here" }, () => {
  const dir = mkdtempSync(join(tmpdir(), "mdview-java-"));
  try {
    writeFileSync(join(dir, "Harness.java"), HARNESS);
    execFileSync(join(bin, "javac"), ["-d", dir, source, join(dir, "Harness.java")]);
    const java = (...args) => execFileSync(join(bin, "java"), ["-Xmx64m", "-cp", dir, "io.github.narcki.mdview.Harness", ...args],
      { encoding: "utf8" }).trim().split("\n");
    const utf16 = (s) => Buffer.from(s, "utf16le").swap16().toString("hex");
    const files = [
      ["UTF-8", Buffer.from("café 🌙\r\n"), "café 🌙\r\n"],
      ["UTF-8", Buffer.alloc(0), ""],
      ["UTF-8-BOM", Buffer.from("\ufeffcafé"), "café"],
      ["windows-1252", Buffer.from([0x63, 0x61, 0x66, 0xe9, 0x20, 0x80]), "café €"],
      ["ISO-8859-1", Buffer.from([0xe9, 0x81, 0x00]), "é\u0081\0"],
      ["UTF-16LE", Buffer.from("\ufeffhé", "utf16le"), "hé"],
      ["UTF-16BE", Buffer.from("\ufeffhé", "utf16le").swap16(), "hé"],
      ["ISO-8859-1", Buffer.from([0xff, 0xfe, 0x41]), "ÿþA"],   // half a character
    ];
    const out = java(...files.map(([, bytes]) => "decode|" + bytes.toString("hex")));
    files.forEach(([encoding, bytes, text], i) => assert.equal(out[i], `${encoding}|${utf16(text)}|${bytes.toString("hex")}`));
    const enc = java(`encode|${utf16("漢")}|windows-1252`, `encode|${utf16("漢")}|`, `encode|${utf16("é")}|windows-1252`);
    assert.deepEqual(enc, ["cannot", Buffer.from("漢").toString("hex"), "e9"]);
  } finally { rmSync(dir, { recursive: true, force: true }); }
});
