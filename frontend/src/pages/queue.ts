import type { RequestSummary } from "../types";

/** Single choices replace a parameter. Repeated region and lead keys represent a set. */
export function updateQueueParam(params: URLSearchParams, key: string, value: string) {
  if (!value) params.delete(key);
  else if (key === "region" || key === "lead") {
    if (params.has(key, value)) params.delete(key, value);
    else params.append(key, value);
  } else params.set(key, value);
}

/** Narrow the visible queue without changing the server's status counts or tie order. */
export function visibleRequests(
  rows: RequestSummary[],
  regions: ReadonlySet<string>,
  leads: ReadonlySet<string>,
  latest: boolean,
  query = "",
) {
  const q = query.trim().toLowerCase();
  const matches = rows.filter((row) =>
    (!regions.size || row.regions.some((region) => regions.has(region))) &&
    (!leads.size || leads.has(String(row.account_lead.user_id))) &&
    (!q || row.title.toLowerCase().includes(q)
      || row.customer.name.toLowerCase().includes(q)
      || row.account_lead.full_name.toLowerCase().includes(q)
      || String(row.request_id).includes(q.replace(/^#/, "")))
  );
  return matches.sort((a, b) => {
    // ISO calendar dates sort alphabetically. Undated requests stay last either way.
    if (!a.start_date || !b.start_date) return Number(!a.start_date) - Number(!b.start_date);
    return (latest ? -1 : 1) * a.start_date.localeCompare(b.start_date);
  });
}
