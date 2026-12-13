import assert from "node:assert/strict";
import test from "node:test";
import { formatDate } from "../src/layout/format.ts";
import { calendarPage, monthLabel, moveCursor, validDay } from "../src/pages/calendar.ts";

test("the triggers and calendar headings use English calendar dates", () => {
  assert.equal(formatDate("2026-12-11"), "11 Dec 2026");
  assert.equal(monthLabel("2026-12-01"), "December 2026");
  assert.equal(calendarPage("day", "2026-12-11").title, "December 2026");
});

test("value month offers twelve first-of-month dates for the API", () => {
  const page = calendarPage("month", "2026-12-01");
  assert.equal(page.title, "2026");
  assert.equal(page.cells.length, 12);
  assert.deepEqual(page.cells[0], { iso: "2026-01-01", label: "January" });
  assert.deepEqual(page.cells.at(-1), { iso: "2026-12-01", label: "December" });
  assert.ok(page.cells.every(({ iso }) => iso.endsWith("-01")));
  assert.ok(page.cells.every(({ iso, label }) => monthLabel(iso) === `${label} 2026`));
});

test("day grids start on Monday and include leap days only in leap years", () => {
  const leap = calendarPage("day", "2028-02-11");
  assert.equal(leap.firstColumn, 2);
  assert.deepEqual(leap.cells.at(-1), { iso: "2028-02-29", label: "29" });
  const sunday = calendarPage("day", "2026-02-17");
  assert.equal(sunday.firstColumn, 7);
  assert.equal(sunday.cells.length, 28);
  assert.equal(calendarPage("day", "2027-02-01").firstColumn, 1);
});

test("typed calendar days reject truncated values, rollover and invalid months", () => {
  for (const value of ["", "0000-01-01", "2027-02-29", "2028-04-31", "2027-03", "2027-13-01"]) {
    assert.equal(validDay(value), false);
  }
  assert.equal(validDay("2028-02-29"), true);
  assert.equal(validDay("2027-05-01"), true);
});

test("day navigation crosses weeks and years and clamps at month end", () => {
  assert.equal(moveCursor("day", "2026-12-31", "ArrowRight"), "2027-01-01");
  assert.equal(moveCursor("day", "2026-03-26", "ArrowDown"), "2026-04-02");
  assert.equal(moveCursor("day", "2026-01-31", "PageDown"), "2026-02-28");
  assert.equal(moveCursor("day", "2028-03-31", "PageUp"), "2028-02-29");
  assert.equal(moveCursor("day", "2026-12-31", "Tab"), null);
});

test("month navigation moves by cell, row or year", () => {
  assert.equal(moveCursor("month", "2027-01-01", "ArrowLeft"), "2026-12-01");
  assert.equal(moveCursor("month", "2027-01-01", "ArrowUp"), "2026-10-01");
  assert.equal(moveCursor("month", "2026-12-01", "PageDown"), "2027-12-01");
  assert.equal(moveCursor("month", "2026-12-01", "PageUp"), "2025-12-01");
});
