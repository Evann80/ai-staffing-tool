import { Link } from "react-router";
import type { Region, RequestSummary, Staffing } from "../types";
import { countLabel, formatDate } from "./format";
import { StatusBadge } from "./StatusBadge";

const staffingLabels = {
  not_staffed: "Not staffed",
  partially_staffed: "Partially staffed",
  fully_staffed: "Fully staffed",
};

function StaffingBadge({ staffing }: { staffing: Staffing }) {
  const { state, seats_filled, seats_total, covered_fte_days, demand_fte_days } = staffing;
  let detail = seats_total === null ? "seats unknown" : `${seats_filled} of ${countLabel(seats_total, "seat")}`;
  // A partial assignment can cover many days without filling a whole seat.
  if (state === "partially_staffed" && seats_filled === 0) {
    detail = demand_fte_days === null
      ? `${covered_fte_days} FTE days covered`
      : `${covered_fte_days} of ${demand_fte_days} FTE-days`;
  }

  const colour = state === "fully_staffed" ? "text-confirmed" : state === "partially_staffed" ? "text-needs-info" : "text-muted";
  return (
    <span className={colour} title={staffingLabels[state]}>
      <span className="sr-only">{staffingLabels[state]} · </span>
      {detail}
    </span>
  );
}

/** Seeded titles often repeat the customer shown just below the link. */
function requestTitle(request: RequestSummary) {
  const prefix = request.customer.name + ": ";
  if (!request.title.startsWith(prefix)) return request.title;
  return request.title.slice(prefix.length).trim() || request.title;
}

function need(request: RequestSummary, manager: boolean) {
  const { line_count, line_summaries, headcount_total } = request;
  const line = line_summaries[0];
  if (manager && line_count === 1 && line && line.headcount !== null && line.fte !== null) {
    if (line.fte === 0.125 && line.start_date && line.start_date === line.end_date) {
      return `${countLabel(line.headcount, "person", "people")} · 1 hour`;
    }
    const fte = line.fte.toLocaleString("en-GB", { minimumFractionDigits: 1 });
    return `${line.headcount} × ${fte} FTE`;
  }
  const lines = countLabel(line_count, "line");
  return headcount_total === null ? lines : `${lines} · ${countLabel(headcount_total, "person", "people")}`;
}

function Attention({ request }: { request: RequestSummary }) {
  if (request.conflict_count) {
    return (
      <span className="inline-flex items-center gap-1.5 font-medium text-conflict">
        <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
          <path d="M8 2l6.5 11.5h-13z" strokeLinejoin="round" />
          <path d="M8 6.5v3M8 11.6h.01" strokeLinecap="round" />
        </svg>
        {countLabel(request.conflict_count, "conflict")}
      </span>
    );
  }
  if (request.missing_fields.length) {
    return <span className="text-needs-info">{request.missing_fields.join(", ")}</span>;
  }
  if (request.status === "confirmed" && request.open_seat_from) {
    return <span className="text-needs-info">Staffing gap from {formatDate(request.open_seat_from, false)}</span>;
  }
  return <span className="text-muted">—</span>;
}

function activityDate(at: string, today: string) {
  const day = at.slice(0, 10);
  const daysAgo = (Date.parse(today) - Date.parse(day)) / 86_400_000;
  if (daysAgo === 0) return "today";
  if (daysAgo === 1) return "yesterday";
  if (daysAgo > 1 && daysAgo < 7) return `${daysAgo} days ago`;
  return formatDate(day, day.slice(0, 4) !== today.slice(0, 4));
}

function Project({ request }: { request: RequestSummary }) {
  return (
    <span className="mt-0.5 block text-[13px] text-muted">
      {request.customer.name} · {request.engagement_type === "delivery" ? "Delivery" : "Pre-sales"}
    </span>
  );
}

function LastUpdate({ request, today }: { request: RequestSummary; today: string }) {
  const event = request.last_event;
  if (!event) return null;
  return (
    <span className="text-[13px] text-muted">
      {event.type !== "submitted" && <span>{event.summary} · </span>}
      <time dateTime={event.at} title={event.summary}>{activityDate(event.at, today)}</time>
    </span>
  );
}

function OpenRequest({ request, today }: { request: RequestSummary; today: string }) {
  const question = request.pending_question;
  return (
    <Link to={`/requests/${request.request_id}`} className="surface group block p-5 hover:border-action sm:px-6">
      <div className="grid items-center gap-4 sm:grid-cols-[1fr_auto] lg:grid-cols-[minmax(0,2.4fr)_1fr_1fr_150px]">
        <div className="flex items-center gap-3">
          <span className="hidden size-11 shrink-0 place-items-center rounded-xl bg-ready-bg text-ready sm:grid">
            <svg width="26" height="26" fill="none" stroke="currentColor" strokeWidth="1.7" viewBox="0 0 28 28" aria-hidden="true">
              <path d="M3 10l11-6 11 6M3 23h22M6 20v-8m5 8v-8m6 8v-8m5 8v-8" />
            </svg>
          </span>
          <div className="wrap-anywhere">
            <h3 className="text-[17px] font-semibold tracking-tight group-hover:text-action">{requestTitle(request)}</h3>
            <Project request={request} />
          </div>
        </div>
        <div>
          <span className="block text-[13px] text-muted">Starts</span>
          <span className="font-mono text-sm">{request.start_date ? formatDate(request.start_date) : "TBD"}</span>
        </div>
        <div>
          <span className="block text-[13px] text-muted">Staffing</span>
          <StaffingBadge staffing={request.staffing} />
        </div>
        <div className="sm:justify-self-end"><StatusBadge status={request.status} /></div>
      </div>
      {question ? (
        <div className="mt-4 flex flex-wrap items-center gap-3 rounded-lg bg-needs-info-bg px-4 py-3 text-sm text-needs-info">
          <span className="min-w-0 flex-1 wrap-anywhere"><b>{question.asked_by}</b> asked “{question.text}”</span>
          <span className="font-semibold text-action">Answer →</span>
        </div>
      ) : (
        <div className="mt-2 flex flex-wrap justify-between gap-2 text-[13px] text-muted sm:ml-14">
          <span>{need(request, false)}</span>
          <LastUpdate request={request} today={today} />
        </div>
      )}
    </Link>
  );
}

export function LeadRequests({ requests, today }: { requests: RequestSummary[]; today: string }) {
  const open = requests.filter((r) => r.status !== "confirmed" && r.status !== "cancelled");
  const history = requests.filter((r) => r.status === "confirmed" || r.status === "cancelled");
  return (
    <>
      {open.length > 0 && (
        <section className="space-y-3">
          <h2 className="section-title">In progress</h2>
          {open.map((request) => <OpenRequest key={request.request_id} request={request} today={today} />)}
        </section>
      )}
      {history.length > 0 && (
        <section className="space-y-3">
          <h2 className="section-title">{history.every((r) => r.status === "confirmed") ? "Confirmed requests" : "Request history"}</h2>
          <RequestTable requests={history} today={today} />
        </section>
      )}
    </>
  );
}

type Props = {
  requests: RequestSummary[];
  manager?: boolean;
  regions?: Region[];
  today: string;
};

export default function RequestTable({ requests, manager = false, regions = [], today }: Props) {
  const names = new Map(regions.map((region) => [region.region_code, region.name]));
  const base = manager ? "/queue" : "/requests";

  return (
    <div className="surface overflow-x-auto">
      <table className={`request-table ${manager ? "min-w-[1100px]" : "min-w-[780px]"}`}>
        <thead>
          <tr>
            <th scope="col" className={manager ? "w-[21%]" : "w-[32%]"}>{manager ? "Request" : "Project"}</th>
            {manager && <th scope="col" className="w-[11%]">Regions</th>}
            {manager && <th scope="col" className="w-[14%]">Need</th>}
            <th scope="col">Starts</th>
            {manager && <th scope="col" className="w-[14%]">Needs attention</th>}
            <th scope="col" className="w-[12%]">Status</th>
            <th scope="col">Staffing</th>
            {!manager && <th scope="col" className="w-[21%]">Last updated</th>}
          </tr>
        </thead>
        <tbody>
          {requests.map((row) => {
            return (
              <tr key={row.request_id} className={manager && row.conflict_count ? "bg-[#fff8f7]" : undefined}>
                <th scope="row">
                  <Link
                    to={`${base}/${row.request_id}`}
                    title={row.title}
                    className="font-semibold after:absolute after:inset-0 hover:text-action"
                  >
                    {requestTitle(row)}
                  </Link>
                  <Project request={row} />
                  {!manager && row.line_count > 1 && <span className="text-xs text-muted">{need(row, false)}</span>}
                </th>
                {manager && <td>{row.regions.map((code) => names.get(code) ?? code).join(", ") || "—"}</td>}
                {manager && <td className="text-ink-soft">{need(row, true)}</td>}
                <td className="font-mono text-[13px] whitespace-nowrap">
                  {row.start_date ? formatDate(row.start_date) : <span className="text-needs-info">Missing</span>}
                </td>
                {manager && <td><Attention request={row} /></td>}
                <td><StatusBadge status={row.status} compact /></td>
                <td>{row.status === "cancelled" ? "—" : <StaffingBadge staffing={row.staffing} />}</td>
                {!manager && <td><LastUpdate request={row} today={today} /></td>}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
