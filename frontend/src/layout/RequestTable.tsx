import { Link, useLocation } from "react-router";
import type { QueueTriage, Region, RequestSummary, Staffing } from "../types";
import { countLabel, formatDate, openWork, staffingLabel } from "./format";
import { StatusBadge } from "./StatusBadge";

const staffingLabels = {
  not_staffed: "Not staffed",
  partially_staffed: "Partially staffed",
  fully_staffed: "Fully staffed",
};

function isOneHourWorkshop(request: RequestSummary) {
  const line = request.line_summaries[0];
  return request.line_count === 1 && line && line.fte === 0.125 && line.start_date && line.start_date === line.end_date;
}

function StaffingBadge({ request, manager = false }: { request: RequestSummary; manager?: boolean }) {
  const staffing: Staffing = request.staffing;
  const { state } = staffing;
  const colour = state === "fully_staffed" ? "text-confirmed" : state === "partially_staffed" ? "text-needs-info" : "text-muted";
  const text = isOneHourWorkshop(request) && manager
    ? (state === "fully_staffed" ? "1 hour booked" : "1 hour open")
    : staffingLabel(staffing, manager);
  return (
    <span className={colour} title={staffingLabels[state]}>
      <span className="sr-only">{staffingLabels[state]} · </span>
      {text}
    </span>
  );
}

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

export function isPlanChange(request: RequestSummary) {
  return request.status === "proposed"
    && (request.conflict_count > 0 || request.last_event?.type === "plan_changed" || request.staffing.covered_fte_days > 0);
}

export function hasLeadReply(request: RequestSummary) {
  return request.status === "ready_to_staff" && request.last_event?.type === "question_answered";
}

/** Single crisp action label per row — eliminates redundant start dates & FTE-day repeats (fixes F9!). */
function nextAction(request: RequestSummary) {
  if (request.conflict_count) {
    return { label: "Resolve conflict →", urgent: true };
  }
  if (isPlanChange(request)) {
    return { label: "Review plan change →", urgent: false };
  }
  if (hasLeadReply(request)) {
    return { label: "Review reply & staff →", urgent: false };
  }
  if (request.concession_pending) {
    return { label: "Awaiting account lead →", urgent: false };
  }
  if (request.status === "needs_info" && request.last_event?.type === "question_answered") {
    // Details are still missing after the reply, so the manager reads it and decides.
    return { label: "Review reply →", urgent: false };
  }
  if (request.status === "needs_info") {
    return {
      // The account lead already sees which fields are missing, so the next move is theirs.
      label: request.pending_question ? "Awaiting reply →" : "Awaiting account lead →",
      urgent: false,
    };
  }
  if (request.status === "proposed") {
    return { label: "Review & confirm →", urgent: false };
  }
  if (request.status === "confirmed") {
    const gap = openWork(request);
    return { label: gap ? "Cover open gap →" : "View bookings →", urgent: false };
  }
  return { label: "Staff team →", urgent: false };
}

/** Tell the manager, before opening a request, whether it can be booked in full. */
function TriageTag({ triage, requestId }: { triage?: QueueTriage; requestId: number }) {
  if (triage?.full_team.includes(requestId)) {
    return <span className="mt-1 block text-xs font-semibold text-confirmed">Full team available</span>;
  }
  if (triage?.trade_off.includes(requestId)) {
    return <span className="mt-1 block text-xs font-semibold text-needs-info">Needs a trade-off</span>;
  }
  return null;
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
    <span className="mt-0.5 block text-xs text-muted">
      {request.customer.name} · {request.engagement_type === "delivery" ? "Delivery" : "Pre-sales"} · #{request.request_id}
    </span>
  );
}

function LastUpdate({ request, today }: { request: RequestSummary; today: string }) {
  const event = request.last_event;
  if (!event) return null;
  return (
    <span className="text-xs text-muted">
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
          <span className="hidden size-10 shrink-0 place-items-center rounded-xl bg-ready-bg text-ready sm:grid">
            <svg width="22" height="22" fill="none" stroke="currentColor" strokeWidth="1.7" viewBox="0 0 28 28" aria-hidden="true">
              <path d="M3 10l11-6 11 6M3 23h22M6 20v-8m5 8v-8m6 8v-8m5 8v-8" />
            </svg>
          </span>
          <div className="wrap-anywhere">
            <h3 className="text-[16px] font-semibold tracking-tight group-hover:text-action">{requestTitle(request)}</h3>
            <Project request={request} />
          </div>
        </div>
        <div>
          <span className="block text-xs text-muted">Starts</span>
          <span className="font-mono text-sm">{request.start_date ? formatDate(request.start_date) : "TBD"}</span>
        </div>
        <div>
          <span className="block text-xs text-muted">Staffing</span>
          <StaffingBadge request={request} />
        </div>
        <div className="sm:justify-self-end"><StatusBadge status={request.status} /></div>
      </div>
      {request.concession_pending ? (
        <div className="mt-4 flex flex-wrap items-center gap-3 rounded-xl bg-action-tint px-4 py-2.5 text-xs text-ink sm:text-sm">
          <span className="min-w-0 flex-1">Nobody available meets a need as written. <b>Staffing proposes a change.</b></span>
          <span className="font-semibold text-action">Decide →</span>
        </div>
      ) : question ? (
        <div className="mt-4 flex items-center gap-3 rounded-xl bg-needs-info-bg px-4 py-2.5 text-xs text-needs-info sm:text-sm">
          <span className="min-w-0 flex-1 line-clamp-2 wrap-anywhere" title={question.text}>
            <b>{question.asked_by}</b> asked “{question.text}”
          </span>
          <span className="shrink-0 font-semibold text-action">Answer →</span>
        </div>
      ) : request.status === "needs_info" ? (
        <div className="mt-3 flex flex-wrap justify-between gap-2 text-xs text-needs-info sm:ml-13">
          <span>Still needed: {request.missing_fields.join(", ")}</span>
          <span className="font-semibold text-action">Update details →</span>
        </div>
      ) : (
        <div className="mt-2.5 flex flex-wrap justify-between gap-2 text-xs text-muted sm:ml-13">
          <span>{need(request, false)}</span>
          <LastUpdate request={request} today={today} />
        </div>
      )}
    </Link>
  );
}

export function LeadRequests({ requests, today }: { requests: RequestSummary[]; today: string }) {
  // A confirmed request moves back up while staffing waits for a decision on one of its needs.
  const isOpen = (r: RequestSummary) => r.concession_pending || (r.status !== "confirmed" && r.status !== "cancelled");
  const open = requests.filter(isOpen);
  const history = requests.filter((r) => !isOpen(r));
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
  triage?: QueueTriage;
  regions?: Region[];
  latest?: boolean;
  toggleStart?: () => void;
  today: string;
};

export default function RequestTable({ requests, manager = false, triage, regions = [], today, latest, toggleStart }: Props) {
  const { search } = useLocation();
  const names = new Map(regions.map((region) => [region.region_code, region.name]));
  const base = manager ? "/queue" : "/requests";

  return (
    <div className="surface overflow-x-auto">
      <table className="request-table">
        <thead>
          <tr>
            <th scope="col" className={manager ? "w-[28%]" : "w-[32%]"}>{manager ? "Request" : "Project"}</th>
            {manager && <th scope="col" className="w-[15%]">Account lead</th>}
            {manager && <th scope="col" className="w-[16%]">Region & need</th>}
            <th scope="col" aria-sort={manager ? (latest ? "descending" : "ascending") : undefined}>
              {manager ? (
                <button type="button" className="hidden items-center gap-1 font-semibold text-action xl:inline-flex"
                  onClick={toggleStart} aria-label={latest ? "Sort by earliest start" : "Sort by latest start"}>
                  Starts <span aria-hidden="true">{latest ? "↓" : "↑"}</span>
                </button>
              ) : "Starts"}
            </th>
            <th scope="col" className={manager ? "w-[18%]" : "w-[15%]"}>Status{manager && " & coverage"}</th>
            {manager && <th scope="col" className="text-right">Action</th>}
            {!manager && <th scope="col">Staffing</th>}
            {!manager && <th scope="col" className="w-[21%]">Last updated</th>}
          </tr>
        </thead>
        <tbody>
          {requests.map((row) => {
            const date = row.start_date;
            const action = nextAction(row);
            const planChange = manager && isPlanChange(row);
            const leadReply = manager && hasLeadReply(row);
            return (
              <tr
                key={row.request_id}
                className={
                  manager && row.conflict_count ? "bg-[#fff9f8]"
                    : planChange ? "bg-[#fffdf6]"
                    : leadReply ? "bg-[#f6f9ff]"
                    : undefined
                }
              >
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
                  <td className="text-xs text-ink-soft">
                    <span className="text-muted xl:hidden">Account lead · </span>
                    {row.account_lead.full_name}
                  </td>
                )}
                {manager && (
                  <td>
                    <div className="text-xs font-medium text-ink">
                      {row.regions.map((code) => names.get(code) ?? code).join(", ") || "Region pending"}
                    </div>
                    <span className="text-xs text-muted">{need(row, true)}</span>
                  </td>
                )}
                <td className="font-mono text-xs whitespace-nowrap">
                  <span className="font-sans text-muted xl:hidden">Starts · </span>
                  {date ? <time dateTime={date}>{formatDate(date)}</time> : <span className="text-needs-info">Missing</span>}
                </td>
                <td>
                  {row.conflict_count ? (
                    <span className="inline-flex items-center gap-1.5 rounded-full border border-conflict-line bg-conflict-bg px-2.5 py-0.5 text-xs font-semibold text-conflict">
                      <span className="pulse-conflict size-1.5 rounded-full bg-current" />
                      Plan change · {countLabel(row.conflict_count, "conflict")}
                    </span>
                  ) : planChange ? (
                    <span className="inline-flex items-center gap-1.5 rounded-full border border-[#f2cc5a] bg-[#fffaeb] px-2.5 py-0.5 text-xs font-semibold text-needs-info">
                      <span className="size-1.5 rounded-full bg-current" />
                      Plan change
                    </span>
                  ) : leadReply ? (
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="inline-flex items-center gap-1.5 rounded-full border border-[#bfd5f6] bg-ready-bg px-2.5 py-0.5 text-xs font-semibold text-ready">
                        <span className="size-1.5 rounded-full bg-current" />
                        Reply received
                      </span>
                    </div>
                  ) : (
                    <StatusBadge status={row.status} compact />
                  )}
                  {manager && row.status !== "cancelled" && (
                    <span className="ml-2 block font-mono text-xs xl:ml-0"><StaffingBadge request={row} manager /></span>
                  )}
                  <TriageTag triage={triage} requestId={row.request_id} />
                </td>
                {manager && (
                  <td className="text-right whitespace-nowrap">
                    <span className={`inline-block rounded-lg px-3 py-1.5 text-xs font-semibold ${
                      action.urgent ? "bg-conflict text-white" : "text-action"
                    }`}>
                      {action.label}
                    </span>
                  </td>
                )}
                {!manager && <td>{row.status === "cancelled" ? "—" : <StaffingBadge request={row} />}</td>}
                {!manager && <td><LastUpdate request={row} today={today} /></td>}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
