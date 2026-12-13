import { useApi } from "../layout/useApi";
import { StatusBadge, statusLabel } from "../layout/StatusBadge";
import { useState } from "react";
import { Link, useParams } from "react-router";
import { api } from "../api";
import type { AnswerIn, Region, RequestDetail, RequestStatusChange } from "../types";
import { ConfirmDialog } from "./request/ConfirmDialog";
import { ChangePlan, RequestBody } from "./request/RequestActions";
import RequestActivity from "./request/RequestActivity";
import RequestCoverage, { CoverageBadge } from "./request/RequestCoverage";
import { Breadcrumb, dateLabel, errorMessage, LoadError, money, textButton } from "./request/RequestUi";

type Props = { userId: number; today: string };

export default function RequestDetailPage({ userId }: Props) {
  const { id } = useParams();
  if (!id || !/^\d+$/.test(id)) return <p>Invalid request. <Link className={textButton} to="/requests">My requests</Link></p>;
  return <RequestView key={`${userId}-${id}`} userId={userId} id={id} />;
}

function RequestView({ userId, id }: { userId: number; id: string }) {
  const detail = useApi<RequestDetail>(userId, `/requests/${id}`);
  const regions = useApi<Region[]>(userId, "/regions");
  const [notice, setNotice] = useState("");
  const [cancelling, setCancelling] = useState(false);
  const [planning, setPlanning] = useState(false);
  const [saving, setSaving] = useState<"answers" | "cancel" | null>(null);
  const [error, setError] = useState("");

  function reload() {
    setPlanning(false);
    setError("");
    detail.retry();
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
        setNotice(sent + (saved.status === "ready_to_staff" ? " Staffing can now propose a team." : " More details are still needed."));
      }
      reload();
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setSaving(null);
    }
  }

  if (detail.error) return <LoadError message={detail.error} retry={detail.retry} />;
  if (!detail.data) return <p role="status">Loading request…</p>;
  const request = detail.data;
  const active = request.status !== "cancelled";

  return (
    <div className="request-columns wrap-anywhere">
      <div className="min-w-0 space-y-5">
        <header className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <Breadcrumb name={request.customer.name} />
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="request-title">{request.title}</h1>
              <StatusBadge status={request.status} />
              <CoverageBadge staffing={request.staffing} />
            </div>
            <p className="mt-2 text-sm text-muted">
              {request.customer.name}
              {request.contract && ` · ${request.contract.name} · ${money(request.contract.value_eur)}`}
              {" · "}{request.engagement_type === "pre_sales" ? "Pre-sales" : "Delivery"}
              {" · "}Requested by {request.requested_by.full_name}
            </p>
          </div>
          {(request.status === "confirmed" || request.status === "ready_to_staff") && request.lines.length > 0 && (
            <button className="btn bg-ink text-white enabled:hover:bg-ink-soft"
              disabled={planning || !!saving} onClick={() => { setError(""); setNotice(""); setPlanning(true); }} aria-expanded={planning}>
              <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
                <path d="M2.5 5h9l-2.5-2.5M13.5 11h-9L7 13.5" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
              Change plan
            </button>
          )}
        </header>

        {request.status_history.length > 0 && (
          <ol aria-label="Status" className="flex flex-wrap gap-1 text-xs font-medium">
            {request.status_history.map((step, index) => {
              const current = index === request.status_history.length - 1;
              return (
                <li key={index} aria-current={current ? "step" : undefined}
                  className={`flex-[1_1_120px] border-t-[3px] px-2.5 py-2 ${current && step.status === "confirmed" ? "border-confirmed text-confirmed" : "border-action text-ink-soft"}`}>
                  {statusLabel(step.status)} · <span className="font-mono">{dateLabel(step.at, false)}</span>
                </li>
              );
            })}
          </ol>
        )}

        {notice && !planning && <p role="status" className="rounded-lg bg-confirmed-bg px-4 py-3 text-sm text-confirmed">{notice}</p>}
        {error && <p role="alert" className="text-conflict">{error}</p>}
      </div>
      <RequestBody userId={userId} request={request} regions={regions.data} regionError={regions.error}
        retryRegions={regions.retry} saving={saving} onSend={(body) => save("answers", body)}>
        {planning && <ChangePlan userId={userId} request={request} onDone={reload} onClose={() => setPlanning(false)} />}
        <RequestCoverage userId={userId} request={request} regions={regions.data ?? []} />
        {cancelling && (
          <ConfirmDialog title="Cancel this request?" action="Cancel request"
            detail={`Cancelling “${request.title}” releases all its assignments. This cannot be undone.`}
            onConfirm={() => save("cancel")} onClose={() => setCancelling(false)} />
        )}
        {active && !planning && (
          <button disabled={!!saving} className={`${textButton} self-start text-muted hover:text-conflict`} onClick={() => setCancelling(true)}>
            {saving === "cancel" ? "Cancelling…" : "Cancel request"}
          </button>
        )}
        <RequestActivity userId={userId} request={request} />
      </RequestBody>
    </div>
  );
}
