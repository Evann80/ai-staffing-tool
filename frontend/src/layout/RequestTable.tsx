import { Link } from "react-router";
import type { Region, RequestSummary, Staffing } from "../types";
import { countLabel, formatDate } from "./format";

const statuses = {
  submitted: ["Submitted", "bg-line-soft text-ink-soft"],
  needs_info: ["Needs info", "bg-needs-info-bg text-needs-info"],
  ready_to_staff: ["Ready to staff", "bg-ready-bg text-ready"],
  proposed: ["Proposed", "bg-proposed-bg text-proposed"],
  confirmed: ["Confirmed", "bg-confirmed-bg text-confirmed"],
  cancelled: ["Cancelled", "bg-cancelled-bg text-cancelled"],
};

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
      : `${covered_fte_days} of ${demand_fte_days} days`;
  }

  return (
    <span className="inline-flex items-center gap-2 text-[12px] whitespace-nowrap text-ink-soft">
      <span aria-hidden="true" className="h-1.5 w-8 overflow-hidden rounded-[2px] bg-line-soft">
        {state === "fully_staffed" && <span className="block h-full bg-confirmed" />}
        {state === "partially_staffed" && demand_fte_days !== null && demand_fte_days > 0 && (
          <span className="block h-full bg-leave" style={{ width: `${100 * covered_fte_days / demand_fte_days}%` }} />
        )}
      </span>
      <span>
        <span className="font-medium">{staffingLabels[state]}</span> · <span className="font-mono">{detail}</span>
        {state === "partially_staffed" && seats_filled === 0 && <span className="sr-only"> weighted by FTE</span>}
      </span>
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
  return <span className="text-muted">None</span>;
}

function activityDate(at: string, today: string) {
  const day = at.slice(0, 10);
  const daysAgo = (Date.parse(today) - Date.parse(day)) / 86_400_000;
  if (daysAgo === 0) return "today";
  if (daysAgo === 1) return "yesterday";
  if (daysAgo > 1 && daysAgo < 7) return `${daysAgo} days ago`;
  return formatDate(day, day.slice(0, 4) !== today.slice(0, 4));
}

type Props = {
  requests: RequestSummary[];
  manager: boolean;
  regions: Region[];
  today: string;
};

export default function RequestTable({ requests, manager, regions, today }: Props) {
  const names = new Map(regions.map((region) => [region.region_code, region.name]));
  const base = manager ? "/queue" : "/requests";

  return (
    <div className="overflow-x-auto rounded-md border border-line bg-surface">
      <table className={`request-table w-full ${manager ? "min-w-[1100px]" : "min-w-[1000px]"}`}>
        <thead>
          <tr>
            <th scope="col" className={manager ? "w-[22%]" : "w-[26%]"}>Request</th>
            {manager && <th scope="col" className="w-[11%]">Regions</th>}
            <th scope="col" className="w-[13%]">Need</th>
            <th scope="col" className={manager ? "w-[10%]" : "w-[11%]"}>Starts</th>
            {manager && <th scope="col" className="w-[14%]">Needs attention</th>}
            <th scope="col" className="w-[12%]">Status</th>
            <th scope="col" className={manager ? "w-[18%]" : "w-[17%]"}>Staffing</th>
            {!manager && <th scope="col" className="w-[21%]">Last activity</th>}
          </tr>
        </thead>
        <tbody>
          {requests.map((row) => {
            const [label, color] = statuses[row.status];
            const event = row.last_event;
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
                  <div className="text-[13px] text-muted">
                    {row.customer.name} · {row.engagement_type === "delivery" ? "Delivery" : "Pre-sales"}
                  </div>
                </th>
                {manager && <td>{row.regions.map((code) => names.get(code) ?? code).join(", ") || "—"}</td>}
                <td className="text-ink-soft">{need(row, manager)}</td>
                <td className={manager ? "font-mono text-[13px]" : "font-mono text-[13px] whitespace-nowrap"}>
                  {row.start_date ? formatDate(row.start_date) : <span className="text-needs-info">Missing</span>}
                </td>
                {manager && <td><Attention request={row} /></td>}
                <td>
                  <span className={`inline-block rounded-[3px] px-[9px] py-[3px] text-[12px] font-medium whitespace-nowrap ${color}`}>
                    {label}
                  </span>
                </td>
                <td>{row.status === "cancelled" ? "—" : <StaffingBadge staffing={row.staffing} />}</td>
                {!manager && (
                  <td className="text-ink-soft">
                    {event ? (
                      <>
                        {event.summary} · <time className="text-muted" dateTime={event.at} title={event.at}>{activityDate(event.at, today)}</time>
                      </>
                    ) : "—"}
                  </td>
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
