import type { FieldChange, RequestLine } from "../../types";

/** A partially staffed request can still have open needs that require no booking review. */
export function changesBookings(lines: RequestLine[], diff: FieldChange[]) {
  return lines.some((line) =>
    line.assignments.length > 0 && diff.some((change) => change.line_id === line.line_id),
  );
}
