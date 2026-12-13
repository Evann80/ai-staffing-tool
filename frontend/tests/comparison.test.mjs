import assert from "node:assert/strict";
import test from "node:test";
import { selectedTeam } from "../src/pages/workspace/comparison.ts";

const first = { person_id: 15, start_date: "2027-03-01", end_date: "2027-03-09", fte: 0.6 };
const second = { ...first, person_id: 4, start_date: "2027-03-10", end_date: "2027-03-19" };
const selected = { key: "A", assignments: [first, second] };
const other = { key: "B", assignments: [second, first] };

test("a new recommendation preserves the reviewed schedule and uses the latest details", () => {
  const refreshed = { key: "A", assignments: [second, first], rationale: "Updated" };
  assert.equal(selectedTeam(selected, [other, refreshed]), refreshed);
});

test("a missing or reused option key requires another selection", () => {
  assert.equal(selectedTeam(selected, [other]), undefined);
  assert.equal(selectedTeam(selected, [{ key: "A", assignments: [first] }]), undefined);
  for (const change of [{ person_id: 1 }, { start_date: "2027-03-02" }, { end_date: "2027-03-08" }, { fte: 1 }]) {
    const changed = { key: "A", assignments: [{ ...first, ...change }, second] };
    assert.equal(selectedTeam(selected, [changed]), undefined);
  }
});
