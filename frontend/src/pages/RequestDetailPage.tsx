import { useRef, useState } from "react";
import { Link, useLocation, useParams } from "react-router";
import { api } from "../api";
import { ConfirmDialog } from "../layout/Controls";
import { StatusBadge } from "../layout/StatusBadge";
import { useApi } from "../layout/useApi";
import type { AnswerIn, Region, RequestDetail, RequestStatusChange } from "../types";
import { ChangePlan, RequestBody } from "./request/RequestActions";
import RequestActivity from "./request/RequestActivity";
import RequestCoverage, { CoverageBadge } from "./request/RequestCoverage";
import { Breadcrumb, ContractNotice, dateLabel, errorMessage, LoadError, money, secondary, textButton } from "./request/RequestUi";

type Props = { userId: number; today: string };

export default function RequestDetailPage({ userId }: Props) {
  const { id } = useParams();
  if (!id || !/^\d+$/.test(id)) return <p>Invalid request. <Link className={textButton} to="/requests">My requests</Link></p>;
  return <RequestView key={`${userId}-${id}`} userId={userId} id={id} />;
}

function LifecycleStepper({ request }: { request: RequestDetail }) {
  if (request.status === "cancelled") return null;
  const infoComplete = request.status !== "needs_info" && request.status !== "submitted";
  const inReview = request.status === "ready_to_staff" || request.status === "proposed";
  const booked = request.status === "confirmed";
  const pct = request.staffing.demand_fte_days
    ? Math.round((request.staffing.covered_fte_days / request.staffing.demand_fte_days) * 100)
    : 0;

  const steps = [
    { label: "Submitted", sub: dateLabel(request.created_at, false), done: true, current: false },
    {
      label: "Details complete",
      sub: infoComplete ? "Ready" : "Action needed",
      done: infoComplete,
      current: request.status === "needs_info",
    },
    {
      label: request.status === "proposed" ? "Staffing review" : "Staffing match",
      sub: request.conflicts.length ? "Resolving conflict" : inReview ? "With Sofia" : booked ? "Reviewed" : "Next",
      done: booked,
      current: inReview,
    },
    {
      label: "Team booked",
      sub: booked ? `${pct}% covered` : request.staffing.covered_fte_days > 0 ? "Current bookings held" : "Pending",
      done: booked,
      current: false,
    },
  ];

  return (
    <div className="surface px-4 py-3">
      <div className="grid grid-cols-2 gap-3 text-xs sm:grid-cols-4">
        {steps.map((step, idx) => (
          <div key={step.label} className="flex items-center gap-2 min-w-0">
            <span className={`grid size-5 shrink-0 place-items-center rounded-full text-[10px] font-bold ${
              step.current ? "bg-proposed text-white" : step.done ? "bg-confirmed text-white" : "bg-subtle text-muted"
            }`}>
              {step.done ? "✓" : idx + 1}
            </span>
            <div className="min-w-0">
              <div className={`truncate font-semibold ${step.current ? "text-proposed" : "text-ink"}`}>{step.label}</div>
              <div className="truncate text-[11px] text-muted">{step.sub}</div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function StaffingNote({ request }: { request: RequestDetail }) {
  const { status, conflicts, staffing, pending_question } = request;
  if (status === "cancelled" || pending_question || (status === "confirmed" && staffing.state === "fully_staffed")) return null;
  let next = "Your request is in the staffing queue. No further action is needed from you.";
  if (status === "needs_info") next = "Complete the missing details below so Staffing can select a team.";
  if (status === "proposed") {
    const remaining = request.confirmation_coverage?.remaining_fte_days;
    next = conflicts.length ? "Staffing is resolving a scheduling conflict before confirming the revised plan. Current bookings stay in place."
      : remaining === 0 ? "A full team is staged and awaiting final confirmation by Staffing."
      : remaining ? `A draft schedule is under staffing review (${remaining} FTE-days would remain open).`
      : "The updated plan is under staffing review. Current bookings remain active until confirmation.";
  }
  if (status === "confirmed") next = "Some work is still open. See the uncovered dates below.";
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-surface px-4 py-3 text-xs text-ink-soft sm:text-sm">
      <p>{next}</p>
      {(status === "ready_to_staff" || status === "proposed") && (
        <Link to={`/queue/${request.request_id}`} className="text-action-link text-xs whitespace-nowrap">
          Continue as Sofia · Staffing Manager →
        </Link>
      )}
    </div>
  );
}

function RequestView({ userId, id }: { userId: number; id: string }) {
  const detail = useApi<RequestDetail>(userId, `/requests/${id}`);
  const regions = useApi<Region[]>(userId, "/regions");
  const submitted: RequestStatusChange | null = useLocation().state;
  const [notice, setNotice] = useState("");
  const [cancelling, setCancelling] = useState(false);
  const [planning, setPlanning] = useState(false);
  const restoreFocus = useRef(false);
  const [saving, setSaving] = useState<"answers" | "cancel" | null>(null);
  const [error, setError] = useState("");

  function reload() {
    setPlanning(false);
    setError("");
    detail.retry();
  }

  function closePlan() {
    restoreFocus.current = true;
    setPlanning(false);
  }

  function focusAfterClose(button: HTMLButtonElement | null) {
    if (!button || !restoreFocus.current) return;
    restoreFocus.current = false;
    button.focus();
  }

  async function save(action: "answers" | "cancel", answer?: AnswerIn) {
    if (saving || planning) return;
    setNotice("");
    setSaving(action);
    setError("");
    try {
      const saved = await api<RequestStatusChange>(userId, `/requests/${id}/${action}`, answer ?? {});
      if (answer) {
        const sent = answer.lines.length ? (answer.note ? "Details saved and reply sent." : "Details saved.") : "Reply sent.";
        setNotice(sent + (saved.status === "needs_info" ? " More details are still needed." : ""));
      }
      reload();
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setSaving(null);
    }
  }

  if (detail.error) return <LoadError message={detail.error} retry={detail.retry} />;
  if (!detail.data) return <p role="status" className="text-muted">Loading request…</p>;
  const request = detail.data;
  const active = request.status !== "cancelled";
  const receipt = submitted?.request_id === request.request_id && request.events.at(-1)?.type === "submitted"
    ? submitted.warning : null;

  const contractRange = request.contract?.start_date && request.contract?.end_date
    ? ` (${dateLabel(request.contract.start_date)} – ${dateLabel(request.contract.end_date)})`
    : "";

  return (
    <div className="request-columns wrap-anywhere">
      <div className="min-w-0 space-y-4">
        <header className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <Breadcrumb name={`${request.customer.name} / #${id}`} />
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="request-title">{request.title}</h1>
              <StatusBadge status={request.status} />
              <CoverageBadge staffing={request.staffing} />
            </div>
            <p className="mt-1.5 text-xs text-muted sm:text-sm">
              <strong className="font-semibold text-ink-soft">{request.customer.name}</strong>
              {request.contract && ` · ${request.contract.name}${contractRange} · ${money(request.contract.value_eur)}`}
              {" · "}{request.engagement_type === "pre_sales" ? "Pre-sales" : "Delivery"}
            </p>
          </div>
          {!planning && (request.status === "confirmed" || request.status === "ready_to_staff") && request.lines.length > 0 && (
            <button type="button" ref={focusAfterClose} className={request.status === "confirmed" ? "btn btn-dark" : secondary}
              disabled={!!saving} onClick={() => { setError(""); setNotice(""); setPlanning(true); }}>
              <svg width="15" height="15" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
                <path d="M2.5 5h9l-2.5-2.5M13.5 11h-9L7 13.5" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
              Change plan
            </button>
          )}
        </header>

        <LifecycleStepper request={request} />

        {!planning && active && (receipt
          ? <p role="alert" className="rounded-xl border border-[#f2dc8c] bg-[#fffaeb] px-4 py-3 text-xs text-needs-info sm:text-sm">{receipt}</p>
          : <ContractNotice warnings={request.contract_warnings} />)}

        {!planning && <StaffingNote request={request} />}
        {notice && !planning && <p role="status" className="rounded-xl bg-confirmed-bg px-4 py-3 text-sm text-confirmed">{notice}</p>}
        {error && <p role="alert" className="text-sm text-conflict">{error}</p>}
      </div>

      <RequestBody
        userId={userId}
        request={request}
        regions={regions.data}
        regionError={regions.error}
        retryRegions={regions.retry}
        saving={saving}
        onSend={(body) => save("answers", body)}
        sidebarExtra={active && (
          <div className="rounded-xl border border-[#f4ccb4] bg-action-tint p-4 text-xs">
            <div className="font-semibold text-action">Demo handoff</div>
            <p className="mt-1 text-ink-soft">Open request #{request.request_id} directly in Sofia’s Staffing workspace.</p>
            <Link to={`/queue/${request.request_id}`} className="btn btn-secondary mt-2.5 w-full text-xs text-action">
              Open as Sofia · Staffing Manager →
            </Link>
          </div>
        )}
      >
        {planning && <ChangePlan userId={userId} request={request} onDone={reload} onClose={closePlan} />}
        <RequestCoverage userId={userId} request={request} regions={regions.data ?? []} />
        {cancelling && (
          <ConfirmDialog title="Cancel this request?" action="Cancel request" destructive
            detail={`Cancelling “${request.title}” releases all its assignments. This cannot be undone.`}
            onConfirm={() => save("cancel")} onClose={() => setCancelling(false)} />
        )}
        {active && !planning && (
          <button type="button" disabled={!!saving} className={`${textButton} self-start text-xs text-muted hover:text-conflict`} onClick={() => setCancelling(true)}>
            {saving === "cancel" ? "Cancelling…" : "Cancel request"}
          </button>
        )}
        <RequestActivity userId={userId} request={request} />
      </RequestBody>
    </div>
  );
}
