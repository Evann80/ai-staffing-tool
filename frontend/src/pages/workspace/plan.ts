import type { LineAssignment, RequestDetail, RequestLine, StaffingOption } from "../../types";

export type WorkspaceStep = number;

export type NeedState = {
  key: "conflict" | "needs_info" | "awaiting_lead" | "outdated" | "draft" | "partial_draft" | "booked" | "partial" | "open";
  label: string;
  tone: string;
  bg: string;
};

export type MergedAssignment = {
  person: LineAssignment["person"];
  start_date: string;
  end_date: string;
  fte: number;
  status: LineAssignment["status"];
  assignment_ids: number[];
};

const dayMs = 86_400_000;

export function hasDraft(line: RequestLine) {
  return line.assignments.some((item) => item.status === "proposed");
}

/** A change of plan left bookings that no longer fit the need, and no draft replaces them yet. */
export function awaitsRelease(line: RequestLine) {
  return line.outdated_bookings && !hasDraft(line);
}

export function reviewGaps(request: RequestDetail, line: RequestLine) {
  if (request.confirmation_coverage) {
    return (request.confirmation_coverage.gaps ?? []).filter((gap) => gap.line_id === line.line_id);
  }
  return line.uncovered;
}

export function lineHasConflict(request: RequestDetail, line: RequestLine) {
  return request.conflicts.some((c) => line.assignments.some((a) => a.assignment_id === c.assignment_id));
}

/** Single shared state function across top need tabs, main workspace, and sticky booking summary. */
export function needState(request: RequestDetail, line: RequestLine): NeedState {
  if (lineHasConflict(request, line)) {
    return { key: "conflict", label: "Conflict", tone: "text-conflict", bg: "bg-conflict-bg" };
  }
  if (line.missing_fields.length) {
    return { key: "needs_info", label: "Needs info", tone: "text-needs-info", bg: "bg-needs-info-bg" };
  }
  // A change to the need is with the account lead: the manager has nothing to select yet.
  if (line.concession?.status === "pending") {
    return { key: "awaiting_lead", label: "Awaiting lead", tone: "text-action", bg: "bg-action-tint" };
  }
  if (awaitsRelease(line)) {
    return { key: "outdated", label: "Outdated", tone: "text-needs-info", bg: "bg-needs-info-bg" };
  }
  if (hasDraft(line)) {
    return reviewGaps(request, line).length
      ? { key: "partial_draft", label: "Partial draft", tone: "text-needs-info", bg: "bg-needs-info-bg" }
      : { key: "draft", label: "In draft", tone: "text-proposed", bg: "bg-proposed-bg" };
  }
  if (line.staffing.state === "fully_staffed") {
    return { key: "booked", label: "Booked", tone: "text-confirmed", bg: "bg-confirmed-bg" };
  }
  if (line.staffing.state === "partially_staffed") {
    return { key: "partial", label: "Partial", tone: "text-needs-info", bg: "bg-needs-info-bg" };
  }
  return { key: "open", label: "Open", tone: "text-muted", bg: "bg-subtle" };
}

/** Merge contiguous assignments of the same person & FTE separated by at most a weekend (<= 3 calendar days). */
export function mergeContiguous(items: LineAssignment[]): MergedAssignment[] {
  const ordered = [...items].sort((a, b) => a.start_date.localeCompare(b.start_date) || a.assignment_id - b.assignment_id);
  const merged: MergedAssignment[] = [];
  for (const item of ordered) {
    const prev = merged[merged.length - 1];
    const gapDays = prev
      ? (Date.parse(item.start_date) - Date.parse(prev.end_date)) / dayMs
      : Infinity;
    if (
      prev
      && prev.person.person_id === item.person.person_id
      && prev.status === item.status
      && prev.fte === item.fte
      && gapDays >= 0
      && gapDays <= 3
    ) {
      if (item.end_date > prev.end_date) prev.end_date = item.end_date;
      prev.assignment_ids.push(item.assignment_id);
    } else {
      merged.push({
        person: item.person,
        start_date: item.start_date,
        end_date: item.end_date,
        fte: item.fte,
        status: item.status,
        assignment_ids: [item.assignment_id],
      });
    }
  }
  return merged;
}

export function plannedAssignments(line: RequestLine) {
  const proposed = line.assignments.filter((a) => a.status === "proposed");
  const active = proposed.length ? proposed : line.assignments.filter((a) => a.status === "confirmed");
  return {
    draft: proposed.length > 0,
    merged: mergeContiguous(active),
    names: [...new Set(active.map((a) => a.person.full_name))],
  };
}

/** Choose the most natural starting need when opening a request in Sofia's workspace. */
export function resolveStep(request: RequestDetail, chosen?: WorkspaceStep): WorkspaceStep | null {
  if (typeof chosen === "number" && request.lines.some((l) => l.line_id === chosen)) {
    return chosen;
  }
  const conflictLine = request.lines.find((l) => lineHasConflict(request, l));
  if (conflictLine) return conflictLine.line_id;
  const outdatedLine = request.lines.find(awaitsRelease);
  if (outdatedLine) return outdatedLine.line_id;
  if (request.status === "proposed" && request.staffing.covered_fte_days > 0) {
    const revisedLine = request.lines.find((l) => hasDraft(l));
    if (revisedLine) return revisedLine.line_id;
  }
  const openLine = request.lines.find((l) => !hasDraft(l) && l.staffing.state !== "fully_staffed");
  return openLine?.line_id ?? request.lines[0]?.line_id ?? null;
}

export function nextOpenLine(request: RequestDetail, currentLineId: number): RequestLine | undefined {
  return request.lines.find(
    (l) => l.line_id !== currentLineId && !hasDraft(l) && l.staffing.state !== "fully_staffed" && !l.missing_fields.length,
  );
}

function matchesAssignments(assignments: LineAssignment[], option: StaffingOption) {
  if (assignments.length !== option.assignments.length || !assignments.length) return false;
  const sig = (a: { person_id: number; start_date: string; end_date: string; fte: number }) =>
    `${a.person_id}:${a.start_date}:${a.end_date}:${a.fte}`;
  const left = assignments.map((a) => sig({ person_id: a.person.person_id, start_date: a.start_date, end_date: a.end_date, fte: a.fte })).sort();
  const right = option.assignments.map(sig).sort();
  return left.every((val, i) => val === right[i]);
}

/** Check if a saved StaffingOption matches the currently staged draft on a line. */
export function matchesDraft(line: RequestLine, option: StaffingOption) {
  return matchesAssignments(line.assignments.filter((a) => a.status === "proposed"), option);
}

/** Check if a saved StaffingOption matches the currently confirmed bookings on a line (with no overriding draft). */
export function matchesConfirmed(line: RequestLine, option: StaffingOption) {
  if (hasDraft(line)) return false;
  return matchesAssignments(line.assignments.filter((a) => a.status === "confirmed"), option);
}

/** Build 4 evenly spaced date tick labels for an aligned Gantt axis. */
export function axisTicks(startIso: string | null, endIso: string | null) {
  if (!startIso || !endIso || startIso >= endIso) return [];
  const start = Date.parse(startIso);
  const end = Date.parse(endIso);
  const fmt = (ms: number) => new Date(ms).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
  return [
    fmt(start),
    fmt(start + (end - start) / 3),
    fmt(start + (2 * (end - start)) / 3),
    fmt(end),
  ];
}
