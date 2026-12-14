import assert from "node:assert/strict";
import test from "node:test";
import { changesBookings } from "../src/pages/request/planChange.ts";
import { plannedPeople, planStep, reviewGaps, reviewRows } from "../src/pages/workspace/plan.ts";

function booking(person_id, status) {
  return { person: { person_id, full_name: `Person ${person_id}` }, status };
}

function need(line_id, state, ...assignments) {
  return { line_id, staffing: { state }, assignments, missing_fields: [] };
}

const delivery = need(1, "not_staffed", booking(7, "proposed"));
const scoping = need(2, "not_staffed");
const booked = need(3, "fully_staffed", booking(4, "confirmed"));
const proposal = { status: "proposed", lines: [delivery, booked, scoping], conflicts: [] };

test("plan review only pauses edits when a changed need has bookings", () => {
  const lines = [booked, scoping];
  const open = { line_id: scoping.line_id, field: "end_date" };
  const staffed = { line_id: booked.line_id, field: "start_date" };
  assert.equal(changesBookings(lines, [open]), false);
  assert.equal(changesBookings(lines, [staffed]), true);
  assert.equal(changesBookings(lines, [open, staffed]), true);
});

test("adding a team advances past saved choices and bookings, then opens review", () => {
  assert.equal(planStep(proposal, "next"), 2);
  assert.equal(planStep({ ...proposal, lines: [delivery, booked] }, "next"), "review");
  const partial = need(4, "partially_staffed", booking(4, "confirmed"));
  assert.equal(planStep({ ...proposal, lines: [delivery, partial] }, "next"), "review");
  assert.equal(planStep({ ...proposal, lines: [partial, delivery, scoping] }, "next"), 2);
});

test("reopening a proposal, a conflict or a confirmed plan shows the review", () => {
  assert.equal(planStep(proposal), "review");
  assert.equal(planStep({ ...proposal, conflicts: [{}] }, "next"), "review");
  assert.equal(planStep({ ...proposal, status: "confirmed" }), "review");
  assert.equal(planStep(proposal, 1), 1);
  assert.equal(planStep({ ...proposal, status: "cancelled" }, 1), "review");
});

test("clarification still opens the first complete preview and stale selections are ignored", () => {
  const incomplete = { ...scoping, missing_fields: ["Allocation"] };
  const request = { ...proposal, status: "needs_info", lines: [incomplete, booked] };
  assert.equal(planStep(request), 3);
  assert.equal(planStep(request, 2), 2);
  assert.equal(planStep(request, 99), 3);
  assert.equal(planStep({ ...request, lines: [incomplete] }), 2);
});

test("a replacement shows only the proposed people and counts a split schedule once", () => {
  const replacement = need(1, "fully_staffed", booking(1, "confirmed"), booking(2, "proposed"), booking(2, "proposed"));
  assert.deepEqual(plannedPeople(replacement), { proposed: true, names: ["Person 2"] });
  assert.deepEqual(plannedPeople(booked), { proposed: false, names: ["Person 4"] });
  assert.deepEqual(plannedPeople(scoping), { proposed: false, names: [] });
});

test("review shows projected gaps for this need alone, without mixing them with current gaps", () => {
  const part = { line_id: 1, start_date: "2027-03-01", end_date: "2027-03-19", fte: 0.5 };
  const full = { ...part, fte: 1 };
  const review = { ...proposal, confirmation_coverage: { gaps: [part, { ...part, line_id: 2 }] } };
  const staged = { ...delivery, uncovered: [full] };
  assert.deepEqual(reviewGaps(review, staged), [part]);
  assert.deepEqual(reviewGaps({ ...proposal, confirmation_coverage: null }, staged), []);
  assert.deepEqual(reviewGaps({ ...proposal, status: "confirmed" }, { ...booked, uncovered: [full] }), [full]);
});

test("review keeps removed people and split periods, ignoring released history", () => {
  const rows = reviewRows(need(1, "fully_staffed",
    booking(1, "released"), booking(2, "confirmed"), booking(3, "proposed"),
    booking(4, "confirmed"), booking(4, "proposed"), booking(4, "proposed")));
  assert.deepEqual(rows.map(({ person, current, proposed }) =>
    [person.person_id, current.length, proposed.length]), [[2, 1, 0], [3, 0, 1], [4, 1, 2]]);
});
