import assert from "node:assert/strict";
import test from "node:test";
import { visibleRequests } from "../src/pages/queue.ts";

const pilot = { account_lead: { user_id: 3 }, regions: ["FR", "UKI"], start_date: "2027-03-01" };
const demo = { account_lead: { user_id: 4 }, regions: ["FR"], start_date: "2027-02-01" };
const pending = { ...pilot, start_date: null, regions: [] };
const rows = Object.freeze([pending, pilot, demo]);

test("filters intersect across regions and current owners, including multi-region needs", () => {
  assert.deepEqual(visibleRequests(rows, "UKI", "3", false), [pilot]);
  assert.deepEqual(visibleRequests(rows, "FR", "", false), [demo, pilot]);
  assert.deepEqual(visibleRequests(rows, "UKI", "4", false), []);
  assert.deepEqual(visibleRequests(rows, "", "3", false), [pilot, pending]);
});

test("unknown starts stay last in both directions and ties retain API order", () => {
  const tie = { ...pilot, regions: ["NA"] };
  assert.deepEqual(visibleRequests(rows, "", "", false), [demo, pilot, pending]);
  assert.deepEqual(visibleRequests([...rows, tie], "", "", true), [pilot, tie, demo, pending]);
});
