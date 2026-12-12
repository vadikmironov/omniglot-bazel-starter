import assert from "node:assert/strict";

// rules_js sets process.execPath to its wrapper script, which is in the
// runfiles with each toolchain. This variable has the path of Node.js itself.
const nodeBinary = process.env.JS_BINARY__NODE_BINARY ?? "";
const { node } = process.versions;
console.log(`Node.js ${node} at ${nodeBinary}`);

assert.match(node, /^\d+\.\d+\.\d+$/, "unexpected Node.js version string");
// Without a runfiles tree (the default on Windows), the path is in the
// directory of the external repositories.
assert.ok(
  nodeBinary.includes(".runfiles") || nodeBinary.includes("/external/"),
  `Node.js does not come from the Bazel toolchain: ${nodeBinary}`,
);
