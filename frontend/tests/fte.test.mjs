import assert from "node:assert/strict";
import test from "node:test";
import { fteInputRange } from "../src/pages/request/fte.ts";

test("FTE arrows start at one tenth and can reach full time", () => {
  for (const value of [null, 0.1, 0.4, 0.9, 1]) {
    assert.deepEqual(fteInputRange(value), { min: 0.1, max: 1, step: 0.1 });
  }
});

test("an hour and other manual allocations stay valid between arrow steps", () => {
  assert.deepEqual(fteInputRange(0.125), { min: 0.025, max: 1, step: 0.1 });
  assert.deepEqual(fteInputRange(0.225), fteInputRange(0.125));
  assert.equal(fteInputRange(0.001).min, 0.001);
  assert.ok(fteInputRange(0).min > 0);
});
