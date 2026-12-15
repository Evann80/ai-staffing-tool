import assert from "node:assert/strict";
import test from "node:test";
import { teamsWithPerson } from "../src/pages/workspace/comparison.ts";
import { matchesConfirmed, mergeContiguous, needState, resolveStep } from "../src/pages/workspace/plan.ts";

test("merges contiguous assignments for the same person across a weekend", () => {
  const ines = { person_id: 7, full_name: "Inès Marchetti", city: "Paris" };
  const merged = mergeContiguous([
    { assignment_id: 1, person: ines, start_date: "2027-04-12", end_date: "2027-04-23", fte: 1, status: "proposed" },
    { assignment_id: 2, person: ines, start_date: "2027-04-26", end_date: "2027-05-14", fte: 1, status: "proposed" },
  ]);
  assert.equal(merged.length, 1);
  assert.equal(merged[0].start_date, "2027-04-12");
  assert.equal(merged[0].end_date, "2027-05-14");
  assert.deepEqual(merged[0].assignment_ids, [1, 2]);
});

test("uses a single priority-ordered state per need across tabs and summary", () => {
  const line = {
    line_id: 10,
    label: "Delivery",
    missing_fields: [],
    staffing: { state: "fully_staffed", seats_filled: 2, seats_total: 2, covered_fte_days: 88, demand_fte_days: 88 },
    assignments: [
      { assignment_id: 99, person: { person_id: 1, full_name: "Karim", city: "Paris" }, start_date: "2027-03-15", end_date: "2027-04-23", fte: 1, status: "proposed" },
    ],
    uncovered: [],
  };
  const request = {
    status: "proposed",
    lines: [line],
    conflicts: [{ assignment_id: 99, person: line.assignments[0].person, start_date: "2027-04-12", end_date: "2027-04-23", conflicting_request_id: null, conflicting_request_title: "Time off", conflicting_line_label: "" }],
    confirmation_coverage: null,
  };
  assert.equal(needState(request, line).key, "conflict");
  assert.equal(resolveStep(request), 10);
});

test("shows that an open need waits for the account lead while a change to it is undecided", () => {
  const line = {
    line_id: 11,
    label: "Delivery",
    missing_fields: [],
    staffing: { state: "not_staffed", seats_filled: 0, seats_total: 1, covered_fte_days: 0, demand_fte_days: 20 },
    assignments: [],
    uncovered: [],
    concession: { status: "pending" },
  };
  const request = { status: "ready_to_staff", lines: [line], conflicts: [], confirmation_coverage: null };
  assert.equal(needState(request, line).key, "awaiting_lead");
  line.concession.status = "declined";
  assert.equal(needState(request, line).key, "open");
});

test("flags a need whose bookings no longer fit until a draft replaces them", () => {
  const ines = { person_id: 7, full_name: "Inès Marchetti", city: "Paris" };
  const booked = { assignment_id: 1, person: ines, start_date: "2027-03-22", end_date: "2027-03-26", fte: 1, status: "confirmed" };
  const kept = {
    line_id: 20,
    label: "Scoping",
    missing_fields: [],
    staffing: { state: "not_staffed", seats_filled: 0, seats_total: 1, covered_fte_days: 0, demand_fte_days: 5 },
    assignments: [],
    uncovered: [],
    outdated_bookings: false,
  };
  const line = { ...kept, line_id: 21, label: "Delivery", assignments: [booked], outdated_bookings: true };
  const request = { status: "proposed", lines: [kept, line], conflicts: [], confirmation_coverage: null };
  assert.equal(needState(request, line).key, "outdated");
  assert.equal(resolveStep(request), 21);
  line.assignments.push({ ...booked, assignment_id: 2, start_date: "2027-03-15", end_date: "2027-03-19", status: "proposed" });
  assert.equal(needState(request, line).key, "draft");
});

test("finds all team options containing a searched person", () => {
  const options = [
    { key: "A", title: "A", rationale: "", coverage_pct: 100, short_days: 0, assignments: [{ person_id: 2, full_name: "Karim", start_date: "2027-03-01", end_date: "2027-04-09", fte: 1 }] },
    { key: "B", title: "B", rationale: "", coverage_pct: 91, short_days: 7.5, assignments: [{ person_id: 5, full_name: "Hélène", start_date: "2027-03-01", end_date: "2027-03-19", fte: 0.5 }] },
  ];
  const matches = teamsWithPerson(options, 2);
  assert.deepEqual(matches.map((m) => m.team.key), ["A"]);
});

test("identifies a team option that matches currently confirmed bookings", () => {
  const option = {
    key: "A",
    title: "Team A",
    rationale: "",
    coverage_pct: 100,
    short_days: 0,
    assignments: [{ person_id: 2, full_name: "Karim", start_date: "2027-03-01", end_date: "2027-04-09", fte: 1 }],
  };
  const confirmedLine = {
    assignments: [
      { assignment_id: 1, person: { person_id: 2, full_name: "Karim", city: "Paris" }, start_date: "2027-03-01", end_date: "2027-04-09", fte: 1, status: "confirmed" },
    ],
  };
  assert.equal(matchesConfirmed(confirmedLine, option), true);
  // Once a draft overrides the line, it is no longer shown as the active booked team.
  const overriddenLine = {
    assignments: [
      ...confirmedLine.assignments,
      { assignment_id: 2, person: { person_id: 5, full_name: "Hélène", city: "Paris" }, start_date: "2027-03-01", end_date: "2027-04-09", fte: 1, status: "proposed" },
    ],
  };
  assert.equal(matchesConfirmed(overriddenLine, option), false);
});
