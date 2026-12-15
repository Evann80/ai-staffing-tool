import assert from "node:assert/strict";
import test from "node:test";
import { triageSummary, updateQueueParam, visibleRequests } from "../src/pages/queue.ts";

const pilot = { account_lead: { user_id: 3 }, regions: ["FR", "UKI"], start_date: "2027-03-01" };
const demo = { account_lead: { user_id: 4 }, regions: ["FR"], start_date: "2027-02-01" };
const pending = { ...pilot, start_date: null, regions: [] };
const rows = Object.freeze([pending, pilot, demo]);

function filter(list, regions, leads, latest = false) {
  return visibleRequests(list, new Set(regions), new Set(leads), latest);
}

test("filters intersect across regions and current owners, including multi-region needs", () => {
  assert.deepEqual(filter(rows, ["UKI"], ["3"]), [pilot]);
  assert.deepEqual(filter(rows, ["FR"], []), [demo, pilot]);
  assert.deepEqual(filter(rows, ["UKI"], ["4"]), []);
  assert.deepEqual(filter(rows, [], ["3"]), [pilot, pending]);
});

test("any selected region and any selected lead match without repeating requests", () => {
  const otherRegion = { ...demo, regions: ["NA"] };
  const otherLead = { ...pilot, account_lead: { user_id: 5 } };
  const all = [...rows, otherRegion, otherLead];
  assert.deepEqual(filter(all, ["FR", "UKI"], ["3", "4"]), [demo, pilot]);
  assert.deepEqual(filter(all, ["FR", "UKI"], ["3", "4"], true), [pilot, demo]);
  assert.deepEqual(filter(all, [], ["3", "4"]), [demo, otherRegion, pilot, pending]);
});

test("repeated parameters toggle independently and clearing a group preserves the view", () => {
  const params = new URLSearchParams("queue=confirmed&region=FR&lead=3&sort=latest");
  updateQueueParam(params, "region", "UKI");
  updateQueueParam(params, "lead", "4");
  assert.deepEqual(params.getAll("region"), ["FR", "UKI"]);
  assert.deepEqual(params.getAll("lead"), ["3", "4"]);
  updateQueueParam(params, "region", "FR");
  updateQueueParam(params, "lead", "");
  assert.equal(params.toString(), "queue=confirmed&sort=latest&region=UKI");
  updateQueueParam(params, "region", "UKI");
  updateQueueParam(params, "queue", "needs_info");
  assert.equal(params.toString(), "queue=needs_info&sort=latest");
});

test("unknown starts stay last in both directions and ties retain API order", () => {
  const tie = { ...pilot, regions: ["NA"] };
  assert.deepEqual(filter(rows, [], []), [demo, pilot, pending]);
  assert.deepEqual(filter([...rows, tie], [], [], true), [pilot, tie, demo, pending]);
});

test("the triage sentence agrees in number and leaves out empty groups", () => {
  assert.equal(
    triageSummary({ full_team: [91, 92, 101], trade_off: [86, 96], awaiting_lead: [102] }),
    "3 have a full team available · 2 need a trade-off · 1 is waiting for the account lead.",
  );
  assert.equal(triageSummary({ full_team: [91], trade_off: [], awaiting_lead: [] }), "1 has a full team available.");
  assert.equal(triageSummary({ full_team: [], trade_off: [], awaiting_lead: [] }), "");
});
