import assert from "node:assert/strict";
import test from "node:test";
import { scheduleDifference, selectedTeam, teamsWithPerson } from "../src/pages/workspace/comparison.ts";

const first = { person_id: 15, start_date: "2027-03-01", end_date: "2027-03-09", fte: 0.6 };
const second = { ...first, person_id: 4, start_date: "2027-03-10", end_date: "2027-03-19" };
const selected = { key: "A", assignments: [first, second] };
const other = { key: "B", assignments: [second, first] };

test("the same roster highlights the actual handover start, independent of recommendation order", () => {
  const one = { ...first, full_name: "Karim", end_date: "2027-04-09" };
  const two = { ...second, full_name: "Inès", start_date: "2027-04-12", end_date: "2027-04-30" };
  const a = { key: "A", assignments: [one, two] };
  const c = { key: "C", assignments: [
    { ...two, start_date: "2027-03-22" }, { ...one, end_date: "2027-03-19" },
  ] };
  const b = { key: "B", assignments: [{ ...one, person_id: 38 }, two] };
  const options = [c, b, a];
  assert.deepEqual(scheduleDifference(options), {
    name: "Inès", field: "start_date", keys: ["A", "C"], values: ["2027-04-12", "2027-03-22"],
  });
  assert.equal(options[0], c);
  assert.equal(scheduleDifference([a, b]), null);
});

test("the comparison distinguishes rates, end dates and split periods", () => {
  const changed = (edits) => ({ ...other, assignments: [second, { ...first, ...edits }] });
  assert.equal(scheduleDifference([selected, changed({ fte: 0.4 })]).field, "fte");
  assert.equal(scheduleDifference([selected, changed({ end_date: "2027-03-08" })]).field, "end_date");
  assert.equal(scheduleDifference([selected, other]), null);
  const split = { ...other, assignments: [first, second, { ...first, start_date: "2027-03-21", end_date: "2027-03-22" }] };
  assert.equal(scheduleDifference([split, selected]), null);
});

test("a person lookup keeps the original teams and all periods for the selected id", () => {
  const unrelated = { key: "C", assignments: [second] };
  const last = { ...second, person_id: first.person_id };
  const split = { key: "D", assignments: [first, second, last] };
  const found = teamsWithPerson([selected, unrelated, split], first.person_id);
  assert.deepEqual(found, [{ team: selected, slots: [first] }, { team: split, slots: [first, last] }]);
  assert.equal(found[1].team, split);
  assert.deepEqual(teamsWithPerson([other], 42), []);
});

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
