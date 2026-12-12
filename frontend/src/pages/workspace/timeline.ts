import type { ProposedAssignment, RequestLine } from "../../types";

type Segment = { assignment: ProposedAssignment; left: number; width: number };
type Dates = Pick<RequestLine, "start_date" | "end_date">;

const dayMs = 86_400_000;

/** Place inclusive calendar intervals on non-overlapping rows. Coverage comes from the API. */
export function timeline(line: Dates, assignments: ProposedAssignment[]) {
  const rows: Segment[][] = [];
  if (!line.start_date || !line.end_date || line.start_date > line.end_date) return rows;
  const start = Date.parse(line.start_date);
  const duration = Date.parse(line.end_date) + dayMs - start;
  const ordered = [...assignments].sort((a, b) =>
    a.start_date.localeCompare(b.start_date) || b.end_date.localeCompare(a.end_date),
  );
  for (const assignment of ordered) {
    const from = Date.parse(assignment.start_date) - start;
    const until = Date.parse(assignment.end_date) + dayMs - start;
    const segment = { assignment, left: 100 * from / duration, width: 100 * (until - from) / duration };
    const free = rows.find((row) => row[row.length - 1].assignment.end_date < assignment.start_date);
    if (free) free.push(segment);
    else rows.push([segment]);
  }
  return rows;
}
