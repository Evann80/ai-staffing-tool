import assert from "node:assert/strict";
import test from "node:test";
import { timeline } from "../src/pages/workspace/timeline.ts";

const span = (start, end) => ({ start_date: "2027-03-" + start, end_date: "2027-03-" + end });

test("one-day requests use the full width, including for part-time work", () => {
  const assignment = { ...span(12, 12), fte: 0.125 };
  assert.deepEqual(timeline(assignment, [assignment]), [[{ assignment, left: 0, width: 100 }]]);
});

test("handovers share a row, concurrent assignments stay separate and the API order is preserved", () => {
  const full = span(11, 20);
  const opening = span(11, 16);
  const closing = span(17, 20);
  const original = Object.freeze([closing, opening, full]);
  assert.deepEqual(timeline(full, original), [
    [{ assignment: full, left: 0, width: 100 }],
    [{ assignment: opening, left: 0, width: 60 }, { assignment: closing, left: 60, width: 40 }],
  ]);
});

test("a shared end day overlaps and an uncovered date remains a gap", () => {
  const rows = timeline(span(25, 29), [span(25, 26), span(26, 27), span(28, 29)]);
  assert.equal(rows.length, 2);
  assert.equal(rows[0][1].left, 60);
  assert.equal(rows[0][0].width, 40);
});

test("missing or inverted dates never produce invalid bar widths", () => {
  assert.deepEqual(timeline({ start_date: null, end_date: null }, [span(13, 14)]), []);
  assert.deepEqual(timeline(span(14, 13), [span(13, 14)]), []);
});
