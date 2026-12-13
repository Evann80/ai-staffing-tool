import type { RequestSummary } from "../types";

/** Single choices replace a parameter. Repeated region and lead keys represent a set. */
export function updateQueueParam(params: URLSearchParams, key: string, value: string) {
  if (!value) params.delete(key);
  else if (key === "region" || key === "lead") {
    if (params.has(key, value)) params.delete(key, value);
    else params.append(key, value);
  } else params.set(key, value);
}

function searchable(text: string) {
  return text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
}

/** Narrow the visible queue without changing the server's status counts or tie order. */
export function visibleRequests(
  rows: RequestSummary[], regions: ReadonlySet<string>, leads: ReadonlySet<string>, latest: boolean, query = "",
) {
  const words = searchable(query).trim().split(/\s+/).filter(Boolean);
  const matches = rows.filter((row) =>
    (!regions.size || row.regions.some((region) => regions.has(region))) &&
    (!leads.size || leads.has(String(row.account_lead.user_id))) &&
    words.every((word) => searchable(`#${row.request_id} ${row.title} ${row.customer.name} ${row.account_lead.full_name}`).includes(word))
  );
  return matches.sort((a, b) => {
    // ISO calendar dates sort alphabetically. Undated requests stay last either way.
    if (!a.start_date || !b.start_date) return Number(!a.start_date) - Number(!b.start_date);
    return (latest ? -1 : 1) * a.start_date.localeCompare(b.start_date);
  });
}
