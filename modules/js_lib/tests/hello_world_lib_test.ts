import assert from "node:assert/strict";
import { test } from "node:test";

import { greeting } from "../src/hello_world_lib.ts";

test("greeting has the name", () => {
  assert.equal(greeting("Bazel"), "Hello, Bazel!");
});
