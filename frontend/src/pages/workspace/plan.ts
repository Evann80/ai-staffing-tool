import type { RequestDetail, RequestLine } from "../../types";

export type Step = number | "review";

export function hasProposal(line: RequestLine) {
  return line.assignments.some((a) => a.status === "proposed");
}

/** A handover can give the same person several periods. Show each person once. */
export function plannedPeople(line: RequestLine) {
  const proposed = hasProposal(line);
  const team = line.assignments.filter((a) => a.status === (proposed ? "proposed" : "confirmed"));
  const names = new Map(team.map(({ person }) => [person.person_id, person.full_name]));
  return { proposed, names: [...names.values()] };
}

/** After a write, use the refreshed request. A proposal only replaces its own need. */
export function planStep(request: RequestDetail, choice?: Step | "next"): Step {
  const { lines, status, conflicts } = request;
  if (status === "cancelled") return "review";
  if (typeof choice === "number" && lines.some((line) => line.line_id === choice)) return choice;
  if (status === "confirmed" || (status === "proposed" && (choice !== "next" || conflicts.length))) {
    return "review";
  }
  const open = lines.find((line) => !hasProposal(line) && line.staffing.state === "not_staffed");
  if (status === "proposed") return open?.line_id ?? "review";
  const complete = lines.find((line) => !line.missing_fields.length);
  return complete?.line_id ?? lines[0]?.line_id ?? "review";
}

/** Never present gaps in current bookings as the result of a pending replacement. */
export function reviewGaps(request: RequestDetail, line: RequestLine) {
  if (request.confirmation_coverage) {
    return request.confirmation_coverage.gaps.filter((gap) => gap.line_id === line.line_id);
  }
  return hasProposal(line) ? [] : line.uncovered;
}

/** Keep previous bookings visible when a replacement removes someone from the team. */
export function reviewRows(line: RequestLine) {
  const active = line.assignments.filter((a) => a.status !== "released");
  const people = new Map(active.map(({ person }) => [person.person_id, person]));
  return [...people.values()].map((person) => {
    const assignments = active.filter((a) => a.person.person_id === person.person_id);
    const current = assignments.filter((a) => a.status === "confirmed");
    const proposed = assignments.filter((a) => a.status === "proposed");
    return { person, current, proposed };
  });
}
