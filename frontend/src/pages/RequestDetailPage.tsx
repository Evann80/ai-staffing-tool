import { useApi } from "../layout/useApi";
import { useState } from "react";
import { Link, useParams } from "react-router";
import { api } from "../api";
import type { AnswerIn, Region, RequestDetail, RequestStatusChange } from "../types";
import { Answer, ChangePlan } from "./request/RequestActions";
import RequestActivity from "./request/RequestActivity";
import RequestCoverage, { CoverageBadge } from "./request/RequestCoverage";
import { Breadcrumb, dateLabel, errorMessage, LoadError, money, textButton } from "./request/RequestUi";

type Props = { userId: number; today: string };

const statuses = {
  submitted: ["Submitted", "bg-page text-ink-soft"],
  needs_info: ["Needs info", "bg-needs-info-bg text-needs-info"],
  ready_to_staff: ["Ready to staff", "bg-ready-bg text-ready"],
  proposed: ["Proposed", "bg-proposed-bg text-proposed"],
  confirmed: ["Confirmed", "bg-confirmed-bg text-confirmed"],
  cancelled: ["Cancelled", "bg-cancelled-bg text-cancelled"],
};

export default function RequestDetailPage({ userId }: Props) {
  const { id } = useParams();
  if (!id || !/^\d+$/.test(id)) return <p>Invalid request. <Link className={textButton} to="/requests">My requests</Link></p>;
  return <RequestView key={`${userId}-${id}`} userId={userId} id={id} />;
}

function RequestView({ userId, id }: { userId: number; id: string }) {
  const detail = useApi<RequestDetail>(userId, `/requests/${id}`);
  const regions = useApi<Region[]>(userId, "/regions");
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
    if (action === "cancel" && !window.confirm("Cancel this request and release its assignments? This cannot be undone.")) return;
    setSaving(action);
    setError("");
    try {
      await api<RequestStatusChange>(userId, `/requests/${id}/${action}`, answer ?? {});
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
  const [status, colours] = statuses[request.status];
  const active = request.status !== "cancelled";
  const needsAnswer = active && (request.status === "needs_info" || request.pending_question);

  return (
    <div className="flex flex-col gap-5 wrap-anywhere">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <Breadcrumb name={request.customer.name} />
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-2xl leading-[1.45] font-semibold tracking-[-0.02em]">{request.title}</h1>
            <span className={`rounded-[3px] px-[9px] py-[3px] text-xs font-medium ${colours}`}>{status}</span>
            <CoverageBadge staffing={request.staffing} />
          </div>
          <p className="mt-1 text-muted">
            {request.customer.name}
            {request.contract && ` · ${request.contract.name} · ${money(request.contract.value_eur)}`}
            {" · "}{request.engagement_type === "pre_sales" ? "Pre-sales" : "Delivery"}
            {" · "}Requested by {request.requested_by.full_name}
          </p>
        </div>
        {(request.status === "confirmed" || request.status === "ready_to_staff") && request.lines.length > 0 && (
          <button className="inline-flex min-h-10 items-center gap-2 rounded bg-ink px-4 font-medium text-white enabled:cursor-pointer enabled:hover:bg-ink-soft"
            disabled={planning || !!saving} onClick={() => { setError(""); setPlanning(true); }} aria-expanded={planning}>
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
                {statuses[step.status][0]} · {dateLabel(step.at, false)}
              </li>
            );
          })}
        </ol>
      )}

      <div className="flex flex-wrap items-start gap-5">
        <div className="flex min-w-0 flex-[999_1_520px] flex-col gap-4">
          {planning && <ChangePlan userId={userId} request={request} onDone={reload} onClose={() => setPlanning(false)} />}
          {needsAnswer && (
            <div hidden={planning}>
              {regions.error && <LoadError message={regions.error} retry={regions.retry} />}
              {!regions.data && !regions.error && <p role="status">Loading regions…</p>}
              {regions.data && (
                <Answer userId={userId} request={request} regions={regions.data} saving={saving}
                  onSend={(body) => save("answers", body)} />
              )}
            </div>
          )}
          {error && <p role="alert" className="text-conflict">{error}</p>}
          <RequestCoverage userId={userId} request={request} regions={regions.data ?? []} />
          {active && !planning && (
            <button disabled={!!saving} className={`${textButton} self-start text-muted hover:text-conflict`} onClick={() => save("cancel")}>
              {saving === "cancel" ? "Cancelling…" : "Cancel request"}
            </button>
          )}
        </div>
        <RequestActivity userId={userId} request={request} />
      </div>
    </div>
  );
}
