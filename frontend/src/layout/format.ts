import type { LineSkill, RequestSummary, Staffing } from "../types";

export const levels = ["None", "Working", "Advanced", "Expert"];

export function skillLabel(skill: Pick<LineSkill, "name" | "min_level" | "required">) {
  const level = levels[skill.min_level] ?? `Level ${skill.min_level}`;
  return `${skill.name} · ${level}${skill.required ? "" : " (preferred)"}`;
}

/** Use the calendar date from the API, independent of the browser's time zone. */
export function formatDate(iso: string, withYear = true) {
  return new Date(iso).toLocaleDateString("en-GB", {
    timeZone: "UTC",
    day: "numeric",
    month: "short",
    year: withYear ? "numeric" : undefined,
  });
}

export function countLabel(count: number, singular: string, plural = singular + "s") {
  return `${count} ${count === 1 ? singular : plural}`;
}

/** A fully covered short assignment may account for very little of the request. */
export function staffingLabel(staffing: Staffing, manager = false) {
  const { covered_fte_days: covered, demand_fte_days: demand, seats_filled, seats_total } = staffing;
  if (manager || staffing.state === "partially_staffed") {
    if (demand === null) return covered ? `${countLabel(covered, "FTE-day")} covered` : "Volume unknown";
    return `${covered} of ${countLabel(demand, "FTE-day")}`;
  }
  return seats_total === null ? "seats unknown" : `${seats_filled} of ${countLabel(seats_total, "seat")}`;
}

export function openWork(request: RequestSummary) {
  const { covered_fte_days, demand_fte_days } = request.staffing;
  if (request.status === "cancelled" || !request.open_seat_from) return null;
  const firstDay = formatDate(request.open_seat_from);
  if (demand_fte_days === null) return `Staffing gap from ${firstDay}`;
  // Match the API's three decimals after subtracting fractional allocations.
  const remaining = Number((demand_fte_days - covered_fte_days).toFixed(3));
  if (remaining <= 0) return null;
  return `${countLabel(remaining, "FTE-day")} open from ${firstDay}`;
}
