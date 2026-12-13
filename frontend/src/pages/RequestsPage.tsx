import { useEffect } from "react";
import { useNavigation } from "../layout/AppLayout";
import { Link, useSearchParams } from "react-router";
import LoadError from "../layout/LoadError";
import { Sunrise } from "../layout/icons";
import RequestTable, { LeadRequests } from "../layout/RequestTable";
import { useApi } from "../layout/useApi";
import { QueueFilter } from "./QueueFilter";
import { updateQueueParam, visibleRequests } from "./queue";
import type { QueueCounts, Region, RequestList, User } from "../types";

type Props = {
  userId: number;
  today: string;
  manager: boolean;
  firstName?: string;
  leads?: User[];
};

const leadFilters = [
  { id: "all", label: "All" },
  { id: "open", label: "Open" },
  { id: "confirmed", label: "Confirmed" },
  { id: "cancelled", label: "Cancelled" },
] as const;

const managerFilters = [
  { id: "open", label: "In progress", color: "text-ink" },
  { id: "needs_info", label: "Needs info", color: "text-needs-info" },
  { id: "to_staff", label: "To staff", color: "text-ready" },
  { id: "to_approve", label: "To review", color: "text-proposed" },
  { id: "open_seats", label: "Open seats", color: "text-needs-info" },
  { id: "confirmed", label: "Confirmed", color: "text-confirmed" },
] as const;

type Queue = Exclude<keyof QueueCounts, "conflicts">;

function overview(counts: QueueCounts, manager: boolean) {
  if (manager) {
    return counts.conflicts
      ? `${counts.conflicts} ${counts.conflicts === 1 ? "request has" : "requests have"} a staffing conflict. Review before confirming.`
      : "Choose a request to staff a team or review a proposal.";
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
  return (
    <div role="group" aria-label="Staffing queues" className="grid grid-cols-3 gap-2 sm:grid-cols-6 sm:gap-3">
      {managerFilters.map(({ id, label, color }) => (
        <button key={id} type="button" aria-pressed={id === queue} onClick={() => onSelect(id)}
          className="surface flex flex-col items-start gap-1 px-2.5 py-3 text-left hover:border-action/60 aria-pressed:border-action aria-pressed:bg-action-tint aria-pressed:ring-1 aria-pressed:ring-action sm:px-3 lg:px-4">
          <span className={`text-[13px] font-medium ${color}`}>{label}</span>
          <span className="font-mono text-2xl font-medium">{counts[id]}</span>
          {id === "to_approve" && counts.conflicts > 0 && (
            <span className="text-xs font-medium text-conflict">{counts.conflicts} with a conflict</span>
          )}
        </button>
      ))}
    </div>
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

export default function RequestsPage({ userId, today, manager, firstName, leads = [] }: Props) {
  const [params, setParams] = useSearchParams();
  const defaultQueue = manager ? "open" : "all";
  const filters = manager ? managerFilters : leadFilters;
  const selected = filters.find((filter) => filter.id === params.get("queue"));
  const queue = selected?.id ?? defaultQueue;
  const latest = params.get("sort") === "latest";
  const selectedRegions = new Set(params.getAll("region").filter(Boolean));
  const selectedLeads = new Set(params.getAll("lead").filter(Boolean));

  function update(key: string, value: string) {
    // A previous selection may already be in the address bar while React is rendering.
    const next = new URLSearchParams(window.location.search);
    updateQueueParam(next, key, value);
    setParams(next, { replace: true });
  }

  const list = useApi<RequestList>(userId, `/requests?queue=${queue}`);
  const regions = useApi<Region[]>(userId, manager ? "/regions" : null);
  const { setOpenCount } = useNavigation();
  const query = params.get("q") ?? "";
  const counts = (list.data ?? list.previous)?.counts;
  const rows = list.loading || list.error ? undefined : list.data?.requests;
  const visible = manager && rows ? visibleRequests(rows, selectedRegions, selectedLeads, latest, query) : rows;
  const refined = manager && !!(selectedRegions.size || selectedLeads.size || query.trim());
  const toggleStart = () => update("sort", latest ? "" : "latest");
  const Filters = manager ? ManagerFilters : LeadFilters;

  useEffect(() => {
    if (manager && counts) setOpenCount(counts.open);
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
      {counts && <Filters counts={counts} queue={queue} onSelect={(id) => update("queue", id === defaultQueue ? "" : id)} />}
      {manager && counts && (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <h2 className="section-title">
              {queue === "open_seats" ? "Confirmed with gaps" : selected?.label ?? "In progress"}{" "}
              <span role="status" className="text-sm font-normal text-muted">
                · {refined && visible ? `${visible.length} of ` : ""}{counts[queue]}
              </span>
            </h2>
            {params.size > 0 && (
              <button type="button" className="text-action-link" onClick={() => setParams({}, { replace: true })}>
                Reset view
              </button>
            )}
          </div>
          <div role="group" aria-label="Refine requests" className="grid w-full grid-cols-2 gap-2 sm:flex sm:flex-wrap lg:w-auto">
            <label className="field col-span-2 flex items-center gap-2 bg-surface! text-muted focus-within:ring-2 focus-within:ring-action sm:min-w-48 sm:flex-1">
              <svg aria-hidden="true" width="17" height="17" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round">
                <circle cx="8" cy="8" r="5.8" /><path d="m12.5 12.5 5.2 5.2" />
              </svg>
              <input type="search" aria-label="Search this queue by request, customer or lead" placeholder="Search this queue…"
                className="min-w-0 flex-1 text-ink focus-visible:outline-none" value={query} onChange={(e) => update("q", e.target.value)} />
            </label>
            <QueueFilter kind="region" values={selectedRegions} onToggle={(value) => update("region", value)}
              options={(regions.data ?? []).map(({ region_code, name }) => ({ value: region_code, code: region_code, label: name }))} />
            <QueueFilter kind="lead" values={selectedLeads} onToggle={(value) => update("lead", value)}
              options={leads.map(({ user_id, full_name }) => ({ value: String(user_id), label: full_name }))
                .sort((a, b) => a.label.localeCompare(b.label))} />
            <button type="button" className="col-span-2 text-action-link xl:hidden" onClick={toggleStart}>
              Starts {latest ? "↓ Latest first" : "↑ Earliest first"}
            </button>
          </div>
        </div>
      )}
      {regions.error && <LoadError message={regions.error} retry={regions.retry} />}
      {list.loading && <p role="status" className="text-muted">Loading requests…</p>}
      {list.error && <LoadError message={list.error} retry={list.retry} />}
      {visible && (visible.length === 0 ? (
        <div role="status" className="surface px-6 py-12 text-center text-muted">
          {refined ? (
            <>
              <p>No requests match these filters in this queue.</p>
              <button type="button" className="text-action-link mt-2"
                onClick={() => setParams(selected ? { queue } : {}, { replace: true })}>Clear filters</button>
            </>
          ) : queue === "all" ? "No requests yet. Create a new request to get started." : "No requests in this view."}
        </div>
      ) : manager ? (
        <>
          <RequestTable requests={visible} manager regions={regions.data ?? []} today={today} latest={latest} toggleStart={toggleStart} />
          {queue === "open" && !!counts?.open_seats && (
            <button type="button" className="text-action-link self-start" onClick={() => update("queue", "open_seats")}>
              View confirmed requests with open seats →
            </button>
          )}
        </>
      ) : <LeadRequests requests={visible} today={today} />)}
    </div>
  );
}
