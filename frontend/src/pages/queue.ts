import type { QueueTriage, RequestSummary } from "../types";

const MULTI_KEYS = new Set(["region", "lead", "customer", "status"]);

/** Single choices replace a parameter. Repeated filter keys represent a set. */
export function updateQueueParam(params: URLSearchParams, key: string, value: string) {
  if (!value) params.delete(key);
  else if (MULTI_KEYS.has(key)) {
    if (params.has(key, value)) params.delete(key, value);
    else params.append(key, value);
  } else params.set(key, value);
}

/** Narrow the visible manager queue without changing the server's status counts or tie order. */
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

/** Narrow an Account Lead's request list by customer, status, and search query. */
export function visibleLeadRequests(
  rows: RequestSummary[],
  customers: ReadonlySet<string>,
  statuses: ReadonlySet<string>,
  query = "",
) {
  const q = query.trim().toLowerCase();
  return rows.filter((row) =>
    (!customers.size || customers.has(String(row.customer.customer_id))) &&
    (!statuses.size || statuses.has(row.status)) &&
    (!q || row.title.toLowerCase().includes(q)
      || row.customer.name.toLowerCase().includes(q)
      || String(row.request_id).includes(q.replace(/^#/, "")))
  );
}

/** Say where the manager's time should go. Empty groups are left out. */
export function triageSummary({ full_team, trade_off, awaiting_lead }: QueueTriage) {
  const parts = [
    full_team.length && `${full_team.length} ${full_team.length === 1 ? "has" : "have"} a full team available`,
    trade_off.length && `${trade_off.length} ${trade_off.length === 1 ? "needs" : "need"} a trade-off`,
    awaiting_lead.length && `${awaiting_lead.length} ${awaiting_lead.length === 1 ? "is" : "are"} waiting for the account lead`,
  ].filter(Boolean);
  return parts.length ? `${parts.join(" · ")}.` : "";
}
