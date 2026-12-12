import { useEffect, useState } from "react";
import { Link, useOutletContext } from "react-router";
import LoadError from "../layout/LoadError";
import { Sunrise } from "../layout/icons";
import RequestTable, { LeadRequests } from "../layout/RequestTable";
import { useApi } from "../layout/useApi";
import type { QueueCounts, Region, RequestList } from "../types";

type Props = {
  userId: number;
  today: string;
  manager: boolean;
  firstName?: string;
};

const leadFilters = [
  { id: "all", label: "All" },
  { id: "open", label: "Open" },
  { id: "confirmed", label: "Confirmed" },
  { id: "cancelled", label: "Cancelled" },
] as const;

const managerFilters = [
  { id: "needs_info", label: "Needs info", color: "text-needs-info" },
  { id: "to_staff", label: "To staff", color: "text-ready" },
  { id: "to_approve", label: "To approve", color: "text-proposed" },
  { id: "open_seats", label: "Open seats", color: "text-needs-info" },
  { id: "confirmed", label: "Confirmed", color: "text-confirmed" },
] as const;

type Queue = Exclude<keyof QueueCounts, "conflicts">;

function overview(counts: QueueCounts, manager: boolean) {
  if (manager) {
    return counts.conflicts
      ? `${counts.conflicts} ${counts.conflicts === 1 ? "request has" : "requests have"} a staffing conflict. Review before confirming.`
      : "Find teams and review proposed assignments across all regions.";
  }
  if (!counts.all) return "Describe the team you need to get started.";
  if (!counts.open) return "You have no open requests.";
  if (counts.needs_info) return `${counts.needs_info} ${counts.needs_info === 1 ? "request needs" : "requests need"} more information.`;
  return counts.open === 1
    ? "One request is with the staffing team. No replies needed."
    : `${counts.open} requests are with the staffing team. No replies needed.`;
}

type FiltersProps = {
  counts: QueueCounts;
  queue: Queue;
  onSelect: (queue: Queue) => void;
};

function ManagerFilters({ counts, queue, onSelect }: FiltersProps) {
  const selected = managerFilters.find((filter) => filter.id === queue);
  return (
    <>
      <div role="group" aria-label="Staffing queues" className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
        {managerFilters.map(({ id, label, color }) => (
          <button
            key={id}
            type="button"
            aria-pressed={id === queue}
            onClick={() => onSelect(id === queue ? "open" : id)}
            className="surface flex flex-col gap-1 px-5 py-4 text-left hover:border-action aria-pressed:border-action aria-pressed:bg-action-tint"
          >
            <span className={`text-[13px] font-medium ${color}`}>{label}</span>
            <span className="font-mono text-2xl font-medium">{counts[id]}</span>
            {id === "to_approve" && counts.conflicts > 0 && (
              <span className="text-[12px] font-medium text-conflict">{counts.conflicts} with a conflict</span>
            )}
          </button>
        ))}
      </div>
      <div className="mt-1 flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="section-title">
          {selected?.label ?? "All open requests"}{" "}
          <span className="text-sm font-normal text-muted">· {counts[queue]}, by start date</span>
        </h2>
        {selected && (
          <button type="button" className="cursor-pointer text-[13px] font-medium text-action hover:text-action-hover" onClick={() => onSelect("open")}>
            All open requests
          </button>
        )}
      </div>
    </>
  );
}

function LeadFilters({ counts, queue, onSelect }: FiltersProps) {
  return (
    <div role="group" aria-label="Filter requests" className="flex flex-wrap gap-x-6 border-b border-line">
      {leadFilters.map(({ id, label }) => (
        <button
          key={id}
          type="button"
          aria-pressed={id === queue}
          onClick={() => onSelect(id)}
          className="filter"
        >
          {label} <span className="font-mono text-xs">{counts[id]}</span>
        </button>
      ))}
    </div>
  );
}

export default function RequestsPage({ userId, today, manager, firstName }: Props) {
  const [queue, setQueue] = useState<Queue>(manager ? "open" : "all");
  const list = useApi<RequestList>(userId, `/requests?queue=${queue}`);
  const regions = useApi<Region[]>(userId, manager ? "/regions" : null);
  const setOpenCount = useOutletContext<((count: number) => void) | null>();
  const counts = (list.data ?? list.previous)?.counts;
  const rows = list.loading || list.error ? undefined : list.data?.requests;
  const Filters = manager ? ManagerFilters : LeadFilters;

  useEffect(() => {
    if (manager && counts) setOpenCount?.(counts.open);
  }, [manager, counts, setOpenCount]);

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-5 sm:mt-2">
        <div className="flex items-center gap-4">
          {!manager && <Sunrise />}
          <div>
            <h1 className="page-title">{manager ? "Staffing requests" : `Hi, ${firstName}.`}</h1>
            {counts && <p className="mt-2 text-base text-muted">{overview(counts, manager)}</p>}
          </div>
        </div>
        {!manager && (
          <Link to="/requests/new" className="btn btn-primary px-5 py-3">
            <svg width="17" height="17" viewBox="0 0 18 18" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
              <path d="M9 2v14M2 9h14" />
            </svg>
            New request
          </Link>
        )}
      </div>
      {counts && <Filters counts={counts} queue={queue} onSelect={setQueue} />}
      {list.loading && <p role="status" className="text-muted">Loading requests…</p>}
      {list.error && <LoadError message={list.error} retry={list.retry} />}
      {rows && (rows.length === 0 ? (
        <p role="status" className="surface px-6 py-12 text-center text-muted">
          {queue === "all" ? "No requests yet. Create a new request to get started." : "No requests in this view."}
        </p>
      ) : manager ? (
        <RequestTable requests={rows} manager={manager} regions={regions.data ?? []} today={today} />
      ) : <LeadRequests requests={rows} today={today} />)}
    </div>
  );
}
