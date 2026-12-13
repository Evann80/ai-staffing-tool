import assert from "node:assert/strict";
import test from "node:test";
import { openWork, staffingLabel } from "../src/layout/format.ts";

const partial = {
  state: "partially_staffed",
  seats_filled: 1,
  seats_total: 2,
  covered_fte_days: 1,
  demand_fte_days: 64,
};
const request = {
  status: "confirmed",
  start_date: "2027-02-22",
  open_seat_from: "2027-03-01",
  staffing: partial,
};

test("one short assignment out of two seats can cover only one day out of 64", () => {
  assert.equal(staffingLabel(partial, true), "1 of 64 FTE-days");
  assert.equal(staffingLabel(partial, false), "1 of 64 FTE-days");
  assert.equal(openWork(request), "63 FTE-days open from 1 Mar 2027");
});

test("fractional days retain the API precision, even without a fully covered seat", () => {
  const staffing = { ...partial, seats_filled: 0, covered_fte_days: 0.1, demand_fte_days: 0.3 };
  assert.equal(staffingLabel(staffing, true), "0.1 of 0.3 FTE-days");
  assert.equal(openWork({ ...request, staffing }), "0.2 FTE-days open from 1 Mar 2027");
  assert.equal(openWork({ ...request, staffing: { ...staffing, demand_fte_days: 0.225 } }), "0.125 FTE-days open from 1 Mar 2027");
});

test("unknown demand keeps a known gap date without inventing a volume", () => {
  const staffing = { ...partial, demand_fte_days: null };
  assert.equal(staffingLabel(staffing, true), "1 FTE-day covered");
  assert.equal(staffingLabel({ ...staffing, covered_fte_days: 0 }, true), "Volume unknown");
  assert.equal(openWork({ ...request, staffing }), "Staffing gap from 1 Mar 2027");
  assert.equal(openWork({ ...request, staffing, open_seat_from: null }), null);
});

test("zero coverage is distinct from zero demand and from full coverage", () => {
  const staffing = { ...partial, state: "not_staffed", seats_filled: 0, covered_fte_days: 0 };
  assert.equal(staffingLabel(staffing, true), "0 of 64 FTE-days");
  assert.equal(openWork({ ...request, staffing }), "64 FTE-days open from 1 Mar 2027");
  assert.equal(openWork({ ...request, staffing: { ...staffing, demand_fte_days: 0 } }), null);
  const full = { ...partial, state: "fully_staffed", seats_filled: 2, covered_fte_days: 64 };
  assert.equal(openWork({ ...request, staffing: full }), null);
  assert.equal(staffingLabel(full, true), "64 of 64 FTE-days");
  assert.equal(staffingLabel(full, false), "2 of 2 seats");
});

test("cancelled requests and missing start days never advertise a gap", () => {
  assert.equal(openWork({ ...request, status: "cancelled" }), null);
  assert.equal(openWork({ ...request, open_seat_from: null }), null);
});
