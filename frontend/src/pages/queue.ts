import type { RequestSummary } from "../types";

/** Narrow the visible queue without changing the server's status counts or tie order. */
export function visibleRequests(rows: RequestSummary[], region: string, lead: string, latest: boolean) {
  const matches = rows.filter((row) =>
    (!region || row.regions.includes(region)) &&
    (!lead || String(row.account_lead.user_id) === lead)
  );
  return matches.sort((a, b) => {
    // ISO calendar dates sort alphabetically. Undated requests stay last either way.
    if (!a.start_date || !b.start_date) return Number(!a.start_date) - Number(!b.start_date);
    return (latest ? -1 : 1) * a.start_date.localeCompare(b.start_date);
  });
}
