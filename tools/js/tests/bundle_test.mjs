import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);

const { renderGreeting } = require("./fixture_node/render.cjs");
// React puts an empty comment between two pieces of text that sit side by side.
assert.equal(
  renderGreeting("Bazel"),
  '<h1 class="greeting">Hello, <!-- -->Bazel</h1>',
);

for (const file of ["index.html", "page.js", "page.css"]) {
  assert.ok(
    existsSync(join(here, "fixture_page", file)),
    `fixture_page/${file} is missing`,
  );
}
const script = readFileSync(join(here, "fixture_page", "page.js"), "utf8");
assert.ok(
  script.includes("greeting"),
  "the browser bundle does not contain the fixture component",
);

// Bazel has no sandbox on Windows, so esbuild can read each file of the
// output tree there.
if (process.platform !== "win32") {
  const { value } = require("./undeclared_bundle/entry.cjs");
  assert.equal(
    value,
    "declared",
    "the bundle contains a file that is not an input",
  );
}
