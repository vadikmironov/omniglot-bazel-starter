import assert from "node:assert/strict";
import { test } from "node:test";

import { getHelloWorldString } from "../src/hello_world_lib.ts";

test("default level returns hello world", () => {
  assert.equal(getHelloWorldString(), "Hello, World!");
  assert.equal(getHelloWorldString(0), "Hello, World!");
  assert.equal(getHelloWorldString(3), "Hello, World!");
  assert.equal(getHelloWorldString(100), "Hello, World!");
});

test("specific level returns its string", () => {
  assert.equal(getHelloWorldString(1), "Hello, Star!");
  assert.equal(getHelloWorldString(2), "Hello, Superstar!");
});
