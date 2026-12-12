import { useEffect, useState } from "react";
import { Link, useOutletContext } from "react-router";
import LoadError from "../layout/LoadError";
import { NavIcon } from "../layout/icons";
import RequestTable from "../layout/RequestTable";
import { useApi } from "../layout/useApi";
import type { QueueCounts, Region, RequestList, RequestSummary } from "../types";

type Props = {
  userId: number;
  today: string;
  manager: boolean;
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

function QuestionBanner({ request }: { request: RequestSummary }) {
  const question = request.pending_question;
  if (!question) return null;
  return (
    <Link
      to={`/requests/${request.request_id}`}
      className="group flex items-center gap-3.5 rounded border border-[#ffdd73] bg-[#fffaea] px-4 py-3.5 hover:border-leave"
    >
      <span className="hidden size-8 shrink-0 place-items-center rounded bg-needs-info-bg text-needs-info sm:grid">
        <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
          <circle cx="8" cy="8" r="6" />
          <path d="M8 5v3.5M8 11h.01" strokeLinecap="round" />
        </svg>
      </span>
      <span className="min-w-0 flex-1 wrap-anywhere">
        <strong className="font-semibold">{request.customer.name} needs your answer.</strong>{" "}
        <span className="text-muted">{question.asked_by} asked “{question.text}”</span>
      </span>
      <span className="font-medium whitespace-nowrap text-action group-hover:text-action-hover">Answer →</span>
    </Link>
  );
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
            className="flex cursor-pointer flex-col gap-0.5 rounded-md border border-line bg-surface px-4 py-3.5 text-left hover:border-input aria-pressed:border-action aria-pressed:bg-action-tint"
          >
            <span className={`text-[13px] font-medium ${color}`}>{label}</span>
            <span className="font-mono text-[26px] font-semibold">{counts[id]}</span>
            {id === "to_approve" && counts.conflicts > 0 && (
              <span className="text-[12px] font-medium text-conflict">{counts.conflicts} with a conflict</span>
            )}
          </button>
        ))}
      </div>
      <div className="mt-1 flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-[15px] font-semibold">
          {selected?.label ?? "All open requests"}{" "}
          <span className="font-normal text-muted">· {counts[queue]}, by start date</span>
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
    <div role="group" aria-label="Filter requests" className="flex flex-wrap gap-1.5">
      {leadFilters.map(({ id, label }) => (
        <button
          key={id}
          type="button"
          aria-pressed={id === queue}
          onClick={() => onSelect(id)}
          className="min-h-[34px] cursor-pointer rounded-[3px] border border-input bg-surface px-3 text-[13px] text-ink-soft hover:border-ink aria-pressed:border-ink aria-pressed:bg-ink aria-pressed:text-white"
        >
          {label} · {counts[id]}
        </button>
      ))}
    </div>
  );
}

export default function RequestsPage({ userId, today, manager }: Props) {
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
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-[24px] font-semibold tracking-[-0.02em]">{manager ? "Requests" : "My requests"}</h1>
          <p className="mt-1 text-muted">
            {manager ? "Everything waiting on you, across all regions." : "Staffing requests for your customers."}
          </p>
        </div>
        {!manager && (
          <Link to="/requests/new" className="inline-flex min-h-10 items-center gap-2 rounded bg-action px-4 font-medium text-white hover:bg-action-hover">
            <NavIcon name="new" /> New request
          </Link>
        )}
      </div>
      {!manager && rows?.map((row) => row.pending_question && <QuestionBanner key={row.request_id} request={row} />)}
      {counts && <Filters counts={counts} queue={queue} onSelect={setQueue} />}
      {list.loading && <p role="status" className="text-muted">Loading requests…</p>}
      {list.error && <LoadError message={list.error} retry={list.retry} />}
      {rows && (rows.length === 0 ? (
        <p role="status" className="rounded-md border border-line bg-surface px-6 py-12 text-center text-muted">
          {queue === "all" ? "No requests yet. Create a new request to get started." : "No requests in this view."}
        </p>
      ) : (
        <RequestTable requests={rows} manager={manager} regions={regions.data ?? []} today={today} />
      ))}
    </div>
  );
}
