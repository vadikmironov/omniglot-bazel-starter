import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join, sep } from "node:path";
import { fileURLToPath } from "node:url";

const app = join(dirname(fileURLToPath(import.meta.url)), "fixture_dir");

const files = readdirSync(app, { recursive: true })
  .filter((file) => statSync(join(app, file)).isFile())
  .map((file) => file.split(sep).join("/"))
  .sort();
assert.deepEqual(files, ["main.cjs", "package.json", "page/index.html"]);

assert.deepEqual(JSON.parse(readFileSync(join(app, "package.json"), "utf8")), {
  main: "main.cjs",
  name: "fixture",
  version: "0.0.0",
});
