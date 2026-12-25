import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

/** The names in the central directory of a zip file without a comment. */
function namesIn(zip) {
  const names = [];
  let at = zip.readUInt32LE(zip.length - 6);
  for (let left = zip.readUInt16LE(zip.length - 12); left > 0; left -= 1) {
    const end = at + 46 + zip.readUInt16LE(at + 28);
    names.push(zip.toString("utf8", at + 46, end));
    at = end + zip.readUInt16LE(at + 30) + zip.readUInt16LE(at + 32);
  }
  return names;
}

const names = namesIn(readFileSync(process.argv[2]));

const [program, resources] = {
  darwin: [
    "fixture.app/Contents/MacOS/fixture",
    "fixture.app/Contents/Resources",
  ],
  linux: ["fixture/fixture", "fixture/resources"],
  win32: ["fixture/fixture.exe", "fixture/resources"],
}[process.platform];

assert.ok(names.includes(program), `no ${program}`);
assert.ok(!names.includes(`${resources}/default_app.asar`));
assert.deepEqual(
  names
    .filter((name) => name.startsWith(`${resources}/app/`))
    .filter((name) => !name.endsWith("/"))
    .map((name) => name.slice(`${resources}/app/`.length))
    .sort(),
  ["main.cjs", "package.json", "page/index.html"],
);
