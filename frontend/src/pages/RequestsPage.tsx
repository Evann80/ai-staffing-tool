import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { useNavigation } from "../layout/AppLayout";
import { Sunrise } from "../layout/icons";
import LoadError from "../layout/LoadError";
import RequestTable, { hasLeadReply, isPlanChange, LeadRequests } from "../layout/RequestTable";
import { statusLabel } from "../layout/StatusBadge";
import { useApi } from "../layout/useApi";
import type { QueueCounts, QueueTriage, Region, RequestList, User } from "../types";
import { QueueFilter } from "./QueueFilter";
import { triageSummary, updateQueueParam, visibleLeadRequests, visibleRequests } from "./queue";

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
  { id: "to_approve", label: "To review", color: "text-proposed" },
  { id: "needs_info", label: "Needs info", color: "text-needs-info" },
  { id: "to_staff", label: "To staff", color: "text-ready" },
  { id: "open_seats", label: "Open seats", color: "text-needs-info" },
  { id: "confirmed", label: "Confirmed", color: "text-confirmed" },
] as const;

type Queue = Exclude<keyof QueueCounts, "conflicts">;

function overview(counts: QueueCounts, manager: boolean, planChangeCount = 0, decisions = 0, replyCount = 0) {
  if (manager) {
    if (counts.conflicts) {
      return `${counts.conflicts} ${counts.conflicts === 1 ? "request has" : "requests have"} a scheduling conflict. Review conflicts first.`;
    }
    if (planChangeCount > 0) {
      return `${planChangeCount} ${planChangeCount === 1 ? "plan change awaits" : "plan changes await"} your review.`;
    }
    if (replyCount > 0) {
      return `${replyCount} ${replyCount === 1 ? "account lead reply is" : "account lead replies are"} ready to staff.`;
    }
    return "Choose a request to staff a team or confirm bookings.";
  }
  if (!counts.all) return "Describe the team you need to get started.";
  if (decisions) return `Staffing needs your decision on ${decisions} ${decisions === 1 ? "request" : "requests"}.`;
  if (!counts.open) return "You have no open requests.";
  if (counts.needs_info) return `${counts.needs_info} ${counts.needs_info === 1 ? "request needs" : "requests need"} your reply.`;
  return `${counts.open} open ${counts.open === 1 ? "request" : "requests"}. No action needed right now.`;
}

type FiltersProps = {
  counts: QueueCounts;
  queue: Queue;
  onSelect: (queue: Queue) => void;
  planChangeCount?: number;
  replyCount?: number;
};

function ManagerFilters({ counts, queue, onSelect, planChangeCount = 0, replyCount = 0 }: FiltersProps) {
  return (
    <div role="group" aria-label="Staffing queues" className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-6">
      {managerFilters.map(({ id, label, color }) => {
        const alert = id === "to_approve" && counts.conflicts > 0;
        const planAlert = id === "to_approve" && !alert && planChangeCount > 0;
        const replyAlert = id === "to_staff" && replyCount > 0;
        return (
          <button
            key={id}
            type="button"
            aria-pressed={id === queue}
            onClick={() => onSelect(id)}
            className={`surface flex flex-col items-start gap-1 px-3.5 py-3 text-left transition hover:border-action/60 aria-pressed:border-action aria-pressed:bg-action-tint aria-pressed:ring-1 aria-pressed:ring-action ${
              alert ? "border-conflict-line bg-[#fff9f8]" : planAlert ? "border-[#f2cc5a] bg-[#fffdf6]" : replyAlert ? "border-[#bfd5f6] bg-[#f6f9ff]" : ""
            }`}
          >
            <span className={`text-xs font-semibold ${alert ? "text-conflict" : planAlert ? "text-needs-info" : color}`}>{label}</span>
            <span className="font-mono text-2xl font-medium">{counts[id]}</span>
            {alert && (
              <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-conflict">
                <span className="pulse-conflict size-1.5 rounded-full bg-current" />
                {counts.conflicts} conflict{counts.conflicts > 1 ? "s" : ""}
              </span>
            )}
            {planAlert && (
              <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-needs-info">
                <span className="size-1.5 rounded-full bg-current" />
                {planChangeCount} plan change{planChangeCount > 1 ? "s" : ""}
              </span>
            )}
            {replyAlert && (
              <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-ready">
                <span className="size-1.5 rounded-full bg-current" />
                {replyCount} new {replyCount === 1 ? "reply" : "replies"}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}

function LeadFilters({ counts, queue, onSelect }: FiltersProps) {
  const trackRef = useRef<HTMLDivElement>(null);
  const itemsRef = useRef<Map<string, HTMLButtonElement>>(new Map());
  const readyRef = useRef(false);
  const [bar, setBar] = useState({ left: 0, width: 0, ready: false });

  const measure = useCallback(() => {
    const active = itemsRef.current.get(queue);
    if (!active) return;
    setBar({ left: active.offsetLeft, width: active.offsetWidth, ready: readyRef.current });
    readyRef.current = true;
  }, [queue]);

  useLayoutEffect(() => {
    measure();
  }, [measure, counts]);

  useEffect(() => {
    const el = trackRef.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => measure());
    observer.observe(el);
    return () => observer.disconnect();
  }, [measure]);

  return (
    <div ref={trackRef} role="group" aria-label="Filter requests" className="relative flex flex-wrap gap-x-6 border-b border-line">
      {leadFilters.map(({ id, label }) => (
        <button
          key={id}
          ref={(node) => {
            if (node) itemsRef.current.set(id, node);
            else itemsRef.current.delete(id);
          }}
          type="button"
          aria-pressed={id === queue}
          onClick={() => onSelect(id)}
          className="filter"
        >
          {label} <span className="font-mono text-xs">{counts[id]}</span>
        </button>
      ))}
      <span
        aria-hidden="true"
        className="st-tab-indicator bg-action"
        style={{
          width: bar.width,
          transform: `translateX(${bar.left}px)`,
          opacity: bar.width > 0 ? 1 : 0,
          transition: bar.ready ? undefined : "none",
        }}
      />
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
  const selectedCustomers = new Set(params.getAll("customer").filter(Boolean));
  const selectedStatuses = new Set(params.getAll("status").filter(Boolean));

  function update(key: string, value: string) {
    const next = new URLSearchParams(window.location.search);
    updateQueueParam(next, key, value);
    setParams(next, { replace: true });
  }

  const list = useApi<RequestList>(userId, `/requests?queue=${queue}`);
  const regions = useApi<Region[]>(userId, manager ? "/regions" : null);
  // Runs the solver on every line still to staff, so the queue does not wait for it.
  const triage = useApi<QueueTriage>(userId, manager ? "/queue/triage" : null).data;
  const { setOpenCount } = useNavigation();
  const query = params.get("q") ?? "";
  const counts = (list.data ?? list.previous)?.counts;
  const rows = list.error ? undefined : (list.data ?? list.previous)?.requests;
  const baseVisible = rows
    ? (manager
      ? visibleRequests(rows, selectedRegions, selectedLeads, latest, query)
      : visibleLeadRequests(rows, selectedCustomers, selectedStatuses, query))
    : rows;
  // Surface conflicts first, then plan changes awaiting review, then newly replied requests.
  const priority = (r: (typeof rows extends (infer T)[] | undefined ? T : never)) =>
    r.conflict_count > 0 ? 3 : isPlanChange(r) ? 2 : hasLeadReply(r) ? 1 : 0;
  const visible = manager && baseVisible
    ? [...baseVisible].sort((a, b) => priority(b) - priority(a))
    : baseVisible;
  const planChangeCount = manager && rows ? rows.filter((r) => isPlanChange(r)).length : 0;
  const replyCount = manager && rows ? rows.filter((r) => hasLeadReply(r)).length : 0;
  // Changes to a need that staffing put to this account lead and that are still undecided.
  const decisions = !manager && rows ? rows.filter((r) => r.concession_pending).length : 0;
  const leadCustomers = !manager && rows
    ? [...new Map(rows.map((r) => [String(r.customer.customer_id), r.customer.name])).entries()]
      .map(([value, label]) => ({ value, label }))
      .sort((a, b) => a.label.localeCompare(b.label))
    : [];
  const leadStatuses = !manager && rows
    ? [...new Set(rows.map((r) => r.status))].map((s) => ({ value: s, label: statusLabel(s) }))
    : [];
  const refined = manager
    ? !!(selectedRegions.size || selectedLeads.size || query.trim())
    : !!(selectedCustomers.size || selectedStatuses.size || query.trim());
  const toggleStart = () => update("sort", latest ? "" : "latest");
  const Filters = manager ? ManagerFilters : LeadFilters;

  useEffect(() => {
    if (manager && counts) setOpenCount(counts.open);
  }, [manager, counts, setOpenCount]);

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-4">
          {!manager && <Sunrise />}
          <div>
            <h1 className="page-title">{manager ? "Staffing requests" : `Hi, ${firstName}.`}</h1>
            {counts && <p className="mt-1.5 text-sm text-muted">{overview(counts, manager, planChangeCount, decisions, replyCount)}</p>}
            {manager && <p className="mt-0.5 min-h-5 text-sm font-medium text-ink-soft">{triage && triageSummary(triage)}</p>}
          </div>
        </div>
        {!manager && (
          <Link to="/requests/new" className="btn btn-primary px-5 py-2.5">
            <svg width="16" height="16" viewBox="0 0 18 18" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
              <path d="M9 2v14M2 9h14" />
            </svg>
            New request
          </Link>
        )}
      </div>

      {counts && <Filters counts={counts} queue={queue} planChangeCount={planChangeCount} replyCount={replyCount} onSelect={(id) => update("queue", id === defaultQueue ? "" : id)} />}

      {!manager && counts && counts.all > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div role="group" aria-label="Refine my requests" className="grid w-full grid-cols-2 gap-2 sm:flex sm:flex-wrap lg:w-auto">
            <div className="field col-span-2 flex items-center gap-2 text-muted sm:min-w-56 sm:flex-1">
              <svg aria-hidden="true" width="15" height="15" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round">
                <circle cx="8.5" cy="8.5" r="5.5" /><path d="m13 13 4.5 4.5" />
              </svg>
              <input
                type="search"
                aria-label="Search my requests by title, customer or ID"
                placeholder="Search title, customer, #…"
                className="min-w-0 flex-1 bg-transparent text-ink focus-visible:outline-none"
                value={query}
                onChange={(e) => update("q", e.target.value)}
              />
              {query && (
                <button type="button" aria-label="Clear search" className="text-xs text-muted hover:text-ink" onClick={() => update("q", "")}>✕</button>
              )}
            </div>
            {leadCustomers.length > 1 && (
              <QueueFilter kind="customer" values={selectedCustomers} onToggle={(value) => update("customer", value)} options={leadCustomers} />
            )}
            {(queue === "all" || queue === "open") && leadStatuses.length > 1 && (
              <QueueFilter kind="status" values={selectedStatuses} onToggle={(value) => update("status", value)} options={leadStatuses} />
            )}
          </div>
          {refined && visible && (
            <div className="flex items-center gap-3 text-xs text-muted">
              <span role="status">Showing {visible.length} of {counts[queue]}</span>
              <button
                type="button"
                className="text-action-link text-xs"
                onClick={() => setParams(selected ? { queue } : {}, { replace: true })}
              >
                Clear filters
              </button>
            </div>
          )}
        </div>
      )}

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
              <button type="button" className="text-action-link text-xs" onClick={() => setParams({}, { replace: true })}>
                Reset filters
              </button>
            )}
          </div>
          <div role="group" aria-label="Refine requests" className="grid w-full grid-cols-2 gap-2 sm:flex sm:flex-wrap lg:w-auto">
            <div className="field col-span-2 flex items-center gap-2 text-muted sm:min-w-52 sm:flex-1">
              <svg aria-hidden="true" width="15" height="15" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round">
                <circle cx="8.5" cy="8.5" r="5.5" /><path d="m13 13 4.5 4.5" />
              </svg>
              <input
                type="search"
                aria-label="Search this queue by request, customer or owner"
                placeholder="Search title, customer, #…"
                className="min-w-0 flex-1 bg-transparent text-ink focus-visible:outline-none"
                value={query}
                onChange={(e) => update("q", e.target.value)}
              />
              {query && (
                <button type="button" aria-label="Clear search" className="text-xs text-muted hover:text-ink" onClick={() => update("q", "")}>✕</button>
              )}
            </div>
            <QueueFilter kind="region" values={selectedRegions} onToggle={(value) => update("region", value)}
              options={(regions.data ?? []).map(({ region_code, name }) => ({ value: region_code, code: region_code, label: name }))} />
            <QueueFilter kind="lead" values={selectedLeads} onToggle={(value) => update("lead", value)}
              options={leads.map(({ user_id, full_name }) => ({ value: String(user_id), label: full_name }))
                .sort((a, b) => a.label.localeCompare(b.label))} />
            <button type="button" className="col-span-2 text-action-link text-xs lg:hidden" onClick={toggleStart}>
              Starts {latest ? "↓ Latest first" : "↑ Earliest first"}
            </button>
          </div>
        </div>
      )}

      {regions.error && <LoadError message={regions.error} retry={regions.retry} />}
      {list.loading && !visible && <p role="status" className="text-sm text-muted">Loading requests…</p>}
      {list.error && <LoadError message={list.error} retry={list.retry} />}

      {visible && (
        <div className={`flex flex-col gap-5 transition-opacity duration-150 ${list.loading ? "opacity-60" : "opacity-100"}`}>
          {visible.length === 0 ? (
            <div role="status" className="surface px-6 py-12 text-center text-sm text-muted">
              {refined ? (
                <>
                  <p>No requests match these filters in this queue.</p>
                  <button type="button" className="text-action-link mt-2 text-xs"
                    onClick={() => setParams(selected ? { queue } : {}, { replace: true })}>Clear filters</button>
                </>
              ) : queue === "all" ? "No requests yet. Create a new request to get started." : "No requests in this view."}
            </div>
          ) : manager ? (
            <>
              <RequestTable requests={visible} manager triage={triage} regions={regions.data ?? []} today={today} latest={latest} toggleStart={toggleStart} />
              {queue === "open" && !!counts?.open_seats && (
                <button type="button" className="text-action-link self-start text-xs" onClick={() => update("queue", "open_seats")}>
                  View confirmed requests with open seats →
                </button>
              )}
            </>
          ) : <LeadRequests requests={visible} today={today} />}
        </div>
      )}
    </div>
  );
}
