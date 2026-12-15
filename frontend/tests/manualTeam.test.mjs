import assert from "node:assert/strict";
import test from "node:test";
import {
  buildManualStagePayload,
  removeManualPerson,
  stageButtonLabel,
  toggleManualPerson,
  visibleManualMembers,
  warningBadgeClass,
  warningBadgeLabel,
} from "../src/pages/workspace/manualTeam.ts";

test("toggleManualPerson adds and removes while preserving selection order", () => {
  assert.deepEqual(toggleManualPerson([], 12), [12]);
  assert.deepEqual(toggleManualPerson([12, 4], 9), [12, 4, 9]);
  assert.deepEqual(toggleManualPerson([12, 4, 9], 4), [12, 9]);
});

test("removeManualPerson is idempotent across repeated clicks", () => {
  const once = removeManualPerson([12, 4, 9], 4);
  const twice = removeManualPerson(once, 4);
  assert.deepEqual(once, [12, 9]);
  assert.deepEqual(twice, [12, 9]);
});

test("visibleManualMembers hides removed people and rejects previews from another line", () => {
  const preview = {
    line_id: 86,
    event_id: 10,
    members: [
      { person: { person_id: 1 }, skill_matches: [], assignments: [], covered_fte_days: 10, warnings: [] },
      { person: { person_id: 2 }, skill_matches: [], assignments: [], covered_fte_days: 10, warnings: [] },
    ],
    assignments: [],
    coverage_pct: 50,
    covered_fte_days: 20,
    demand_fte_days: 40,
    short_days: 20,
    uncovered: [],
    replaces: [],
    enables_remote: false,
    warnings: [],
    can_stage: true,
  };

  assert.deepEqual(
    visibleManualMembers(preview, 86, [1]).map((m) => m.person.person_id),
    [1],
  );
  assert.deepEqual(visibleManualMembers(preview, 99, [1, 2]), []);
  assert.deepEqual(visibleManualMembers(null, 86, [1]), []);
});

test("stageButtonLabel announces replacement and remote enablement explicitly", () => {
  assert.equal(stageButtonLabel(null), "Stage manual team");
  assert.equal(stageButtonLabel({ replaces: [], enables_remote: false }), "Stage manual team");
  assert.equal(stageButtonLabel({ replaces: ["Bastien"], enables_remote: false }), "Replace team");
  assert.equal(stageButtonLabel({ replaces: [], enables_remote: true }), "Stage & enable remote");
  assert.equal(
    stageButtonLabel({ replaces: ["Bastien"], enables_remote: true }),
    "Replace & enable remote",
  );
});

test("warningBadgeLabel and warningBadgeClass format all warning kinds", () => {
  assert.equal(warningBadgeLabel("skill_gap"), "Skill gap");
  assert.equal(warningBadgeLabel("remote"), "Remote");
  assert.equal(warningBadgeLabel("partial"), "Partial");
  assert.equal(warningBadgeLabel("no_capacity"), "No capacity");
  assert.equal(warningBadgeLabel("redundant"), "Redundant");

  assert.match(warningBadgeClass("no_capacity"), /text-conflict/);
  assert.match(warningBadgeClass("skill_gap"), /text-conflict/);
  assert.match(warningBadgeClass("partial"), /text-needs-info/);
  assert.match(warningBadgeClass("redundant"), /text-muted/);
});

test("buildManualStagePayload sends exact server preview slots and remote consent", () => {
  const preview = {
    line_id: 86,
    event_id: 42,
    members: [],
    assignments: [
      { person_id: 7, full_name: "Lukas Weber", start_date: "2027-03-01", end_date: "2027-03-19", fte: 1 },
    ],
    coverage_pct: 50,
    covered_fte_days: 15,
    demand_fte_days: 30,
    short_days: 15,
    uncovered: [],
    replaces: [],
    enables_remote: true,
    warnings: [],
    can_stage: true,
  };

  assert.deepEqual(buildManualStagePayload(preview), {
    event_id: 42,
    include_remote: true,
    assignments: [
      { person_id: 7, start_date: "2027-03-01", end_date: "2027-03-19", fte: 1 },
    ],
  });
});
