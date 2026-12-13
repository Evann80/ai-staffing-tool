import { Link, useLocation } from "react-router";
import type { Region, RequestSummary, Staffing } from "../types";
import { countLabel, formatDate, openWork, staffingLabel } from "./format";
import { StatusBadge } from "./StatusBadge";

const staffingLabels = {
  not_staffed: "Not staffed",
  partially_staffed: "Partially staffed",
  fully_staffed: "Fully staffed",
};

function StaffingBadge({ staffing, manager = false }: { staffing: Staffing; manager?: boolean }) {
  const { state } = staffing;
  const colour = state === "fully_staffed" ? "text-confirmed" : state === "partially_staffed" ? "text-needs-info" : "text-muted";
  return (
    <span className={colour} title={staffingLabels[state]}>
      <span className="sr-only">{staffingLabels[state]} · </span>
      {staffingLabel(staffing, manager)}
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
  const lines = countLabel(line_count, "need");
  return headcount_total === null ? lines : `${lines} · ${countLabel(headcount_total, "person", "people")}`;
}

function attentionNotice(request: RequestSummary) {
  if (request.conflict_count) {
    return (
      <span className="inline-flex items-center gap-1.5 font-medium text-conflict">
        <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
          <path d="M8 2l6.5 11.5h-13z" strokeLinejoin="round" />
          <path d="M8 6.5v3M8 11.6h.01" strokeLinecap="round" />
        </svg>
        Resolve {countLabel(request.conflict_count, "conflict")}
      </span>
    );
  }
  if (request.pending_question) return <span className="text-needs-info">Awaiting reply</span>;
  if (request.last_event?.type === "question_answered") {
    return <span className="text-ready">{request.status === "needs_info" ? "Check reply · details missing" : "Review reply"}</span>;
  }
  if (request.missing_fields.length) {
    return <span className="text-needs-info">Clarify {request.missing_fields.join(", ").toLowerCase()}</span>;
  }
  if (request.status === "ready_to_staff") return request.headcount_total === 1 ? "Choose person" : "Choose team";
  if (request.status === "proposed") return "Review proposal";
  if (request.status === "needs_info") return "Clarify details";
  return request.open_seat_from ? "Fill gap" : "View team";
}

function Attention({ request }: { request: RequestSummary }) {
  const notice = attentionNotice(request);
  const gap = openWork(request);
  return (
    <span className="space-y-1">
      {notice}
      {gap && (
        <span className={`block text-[13px] ${request.status === "confirmed" ? "text-needs-info" : "text-muted"}`}>{gap}</span>
      )}
    </span>
  );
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
      {request.customer.name} · {request.engagement_type === "delivery" ? "Delivery" : "Pre-sales"} <span className="font-mono text-xs">· #{request.request_id}</span>
    </span>
  );
}

function LastUpdate({ request, today }: { request: RequestSummary; today: string }) {
  const event = request.last_event;
  if (!event) return null;
  return (
    <span className="text-[13px] text-muted">
      {event.type !== "submitted" && <span>{event.summary} · </span>}
      <time dateTime={event.at} title={event.summary} className="font-mono">{activityDate(event.at, today)}</time>
    </span>
  );
}

function OpenRequest({ request, today }: { request: RequestSummary; today: string }) {
  const { search } = useLocation();
  const question = request.pending_question;
  return (
    <Link to={`/requests/${request.request_id}${search}`} className="surface group block p-5 hover:border-action sm:px-6">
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
      ) : request.status === "needs_info" ? (
        <div className="mt-3 flex flex-wrap justify-between gap-2 text-sm text-needs-info sm:ml-14">
          <span>Still needed: {request.missing_fields.join(", ")}</span>
          <span className="font-semibold text-action">Update details →</span>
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
  latest?: boolean;
  toggleStart?: () => void;
  today: string;
};

export default function RequestTable({ requests, manager = false, regions = [], today, latest, toggleStart }: Props) {
  const { search } = useLocation();
  const names = new Map(regions.map((region) => [region.region_code, region.name]));
  const base = manager ? "/queue" : "/requests";

  return (
    <div className="surface overflow-x-auto">
      <table className="request-table">
        <thead>
          <tr>
            <th scope="col" className={manager ? "w-[23%]" : "w-[32%]"}>{manager ? "Request" : "Project"}</th>
            {manager && <th scope="col" className="w-[15%]">Account lead</th>}
            {manager && <th scope="col" className="w-[15%]">Region & need</th>}
            <th scope="col" aria-sort={manager ? (latest ? "descending" : "ascending") : undefined}>
              {manager ? (
                <button type="button" className="hidden items-center gap-1 font-semibold text-action lg:inline-flex"
                  onClick={toggleStart} aria-label={latest ? "Starts · Sort by earliest start" : "Starts · Sort by latest start"}>
                  Starts <span aria-hidden="true">{latest ? "↓" : "↑"}</span>
                </button>
              ) : "Starts"}
            </th>
            <th scope="col" className={manager ? "w-[18%]" : "w-[15%]"}>Status{manager && " & staffing"}</th>
            {manager && <th scope="col" className="w-[17%]">Next step</th>}
            {!manager && <th scope="col">Staffing</th>}
            {!manager && <th scope="col" className="w-[21%]">Last updated</th>}
          </tr>
        </thead>
        <tbody>
          {requests.map((row) => {
            const date = row.start_date;
            return (
              <tr key={row.request_id} className={manager && row.conflict_count ? "bg-[#fff8f7]" : undefined}>
                <th scope="row">
                  <Link
                    to={`${base}/${row.request_id}${search}`}
                    title={row.title}
                    className="font-semibold after:absolute after:inset-0 hover:text-action"
                  >
                    {requestTitle(row)}
                  </Link>
                  <Project request={row} />
                  {!manager && row.line_count > 1 && <span className="text-xs text-muted">{need(row, false)}</span>}
                </th>
                {manager && (
                  <td>
                    <span className="text-muted lg:hidden">Account lead · </span>
                    {row.account_lead.full_name}
                  </td>
                )}
                {manager && (
                  <td>
                    {row.regions.map((code) => names.get(code) ?? code).join(", ") || "Region pending"}
                    <span className="text-[13px] text-muted lg:block"><span className="lg:hidden"> · </span>{need(row, true)}</span>
                  </td>
                )}
                <td className="font-mono text-[13px] whitespace-nowrap">
                  <span className="font-sans text-muted lg:hidden">Starts · </span>
                  {date ? <time dateTime={date}>{formatDate(date)}</time> : <span className="text-needs-info">Missing</span>}
                </td>
                <td>
                  <StatusBadge status={row.status} compact={!manager} />
                  {manager && row.status !== "cancelled" && (
                    <span className="ml-2 text-[13px] lg:mt-1 lg:ml-0 lg:block"><StaffingBadge staffing={row.staffing} manager /></span>
                  )}
                </td>
                {manager && (
                  <td>
                    <span className="flex items-center justify-between gap-2 text-[13px] font-medium text-action">
                      <span><Attention request={row} /></span>
                      <span aria-hidden="true">→</span>
                    </span>
                  </td>
                )}
                {!manager && <td>{row.status === "cancelled" ? "—" : <StaffingBadge staffing={row.staffing} />}</td>}
                {!manager && <td><LastUpdate request={row} today={today} /></td>}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
