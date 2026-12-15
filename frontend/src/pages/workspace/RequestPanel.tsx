import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router";
import { StatusBadge } from "../../layout/StatusBadge";
import { useApi } from "../../layout/useApi";
import type { AiCall, DraftText, Event, FieldChange, RequestDetail } from "../../types";
import { Discussion, isDiscussion } from "../request/Discussion";
import { ContractNotice } from "../request/RequestUi";
import { type Actions, AiBadge, card, day, Failure, label, link, primary, useDraft } from "./common";

function fieldValue(value: string | null) {
  if (value && /^\d{4}-\d{2}-\d{2}$/.test(value)) return day(value, true);
  return value ?? "—";
}

function Diff({ changes }: { changes: FieldChange[] }) {
  return changes.map((change, index) => (
    <p key={index} className="mt-1 text-xs text-muted">
      {change.line_label && `${change.line_label} · `}{change.field.replaceAll("_", " ")}{" "}
      <del className="font-mono">{fieldValue(change.before)}</del> → <strong className="font-mono font-medium text-action">{fieldValue(change.after)}</strong>
    </p>
  ));
}

type HeaderProps = {
  request: RequestDetail;
  refresh: () => void;
  planChange?: boolean;
};

export function RequestHeader({ request, refresh, planChange = false }: HeaderProps) {
  const { search } = useLocation();
  const { contract } = request;
  const prefix = request.customer.name + ": ";
  const title = request.title.startsWith(prefix) ? request.title.slice(prefix.length) || request.title : request.title;
  const amount = contract?.value_eur.toLocaleString("en-GB", { style: "currency", currency: "EUR", maximumFractionDigits: 0 });
  const contractRange = contract?.start_date && contract?.end_date
    ? ` (${day(contract.start_date, true)} – ${day(contract.end_date, true)})`
    : "";

  return (
    <div className="space-y-3">
      <header>
        <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
          <div>
            <Link to={"/queue" + search} className="hover:text-action">← Staffing requests</Link>
            <span className="mx-1.5 text-input">/</span>#{request.request_id}
          </div>
          <button type="button" className="inline-flex items-center gap-1.5 hover:text-action" onClick={refresh}>
            <svg aria-hidden="true" width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor"
              strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
              <path d="M14 6a6 6 0 1 0 0 4M14 2v4h-4" />
            </svg>
            Refresh
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
          <h1 className="request-title">{title}</h1>
          {request.conflicts.length > 0 ? (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-conflict-line bg-conflict-bg px-2.5 py-0.5 text-xs font-semibold text-conflict">
              <span className="pulse-conflict size-1.5 rounded-full bg-current" />
              Plan change · {request.conflicts.length} {request.conflicts.length === 1 ? "conflict" : "conflicts"}
            </span>
          ) : planChange ? (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-[#f2cc5a] bg-[#fffaeb] px-2.5 py-0.5 text-xs font-semibold text-needs-info">
              <span className="size-1.5 rounded-full bg-current" />
              Plan change
            </span>
          ) : (
            <StatusBadge status={request.status} />
          )}
        </div>

        <div className="mt-1.5 flex flex-wrap items-baseline gap-x-2 gap-y-1 text-xs text-muted sm:text-[13px]">
          <span className="font-semibold text-ink-soft">{request.customer.name}</span>
          <span>· {contract ? "Delivery" : "Pre-sales"}</span>
          {contract && <span>· {amount}{contractRange}</span>}
          <span>· {request.account_lead.full_name}</span>
          <details className="open:basis-full">
            <summary className="w-fit cursor-pointer font-semibold text-action hover:underline">Original request</summary>
            <div className="mt-2 rounded-xl border border-line bg-surface p-3 text-xs">
              <p className="text-muted">From {request.requested_by.full_name} on {day(request.created_at, true)}</p>
              <p dir="auto" className="mt-1.5 whitespace-pre-wrap text-ink-soft">{request.raw_text}</p>
            </div>
          </details>
        </div>
      </header>
      {request.status !== "cancelled" && <ContractNotice warnings={request.contract_warnings} />}
    </div>
  );
}

export type PrefillNote = { id: number; text: string };
type PanelProps = Actions & { request: RequestDetail; embedded?: boolean; prefillNote?: PrefillNote };

function Question({ request, userId, save, prefillNote }: PanelProps) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState<string>();
  const lastPrefill = useRef(0);
  const latestAskedId = request.events.filter((e) => e.type === "question_asked").at(-1)?.event_id ?? 0;
  const lastAskedRef = useRef(latestAskedId);
  const path = `/requests/${request.request_id}`;
  const draft = useDraft<DraftText>(userId, path + "/question-draft");

  useEffect(() => {
    if (latestAskedId !== lastAskedRef.current) {
      lastAskedRef.current = latestAskedId;
      setText(undefined);
      setEditing(false);
    }
  }, [latestAskedId]);

  useEffect(() => {
    if (!prefillNote || prefillNote.id === lastPrefill.current) return;
    lastPrefill.current = prefillNote.id;
    setEditing(true);
    setText(prefillNote.text);
  }, [prefillNote]);

  const question = text ?? draft.data?.text ?? "";
  if (!editing) {
    return (
      <button
        type="button"
        className={request.status === "needs_info" && !request.pending_question ? "btn btn-primary w-full text-xs" : "btn btn-secondary w-full text-xs text-action"}
        onClick={() => { setEditing(true); setText(undefined); void draft.generate(); }}
      >
        {request.pending_question ? "Send a follow-up" : "Ask a question"}
      </button>
    );
  }
  return (
    <div className="space-y-2">
      {draft.loading && <p role="status" className="text-xs text-muted">Drafting question…</p>}
      {draft.error && <Failure error={draft.error} />}
      {draft.data?.ai && <AiBadge ai={draft.data.ai} />}
      <label className="block text-xs font-medium text-ink-soft">
        Question for {request.account_lead.full_name}
        <textarea
          dir="auto"
          maxLength={4000}
          rows={Math.min(12, Math.max(5, question.split("\n").reduce((sum, l) => sum + Math.max(1, Math.ceil(l.length / 38)), 0)))}
          value={question}
          onChange={(event) => setText(event.target.value)}
          disabled={draft.loading}
          placeholder="Write your question…"
          className="field mt-1.5 w-full resize-y py-2.5 text-xs leading-relaxed"
        />
      </label>
      {request.status === "proposed" && (
        <p className="rounded-lg bg-needs-info-bg px-2.5 py-1.5 text-[11px] text-needs-info">
          Sending a question clears your unconfirmed draft and returns this request to {request.account_lead.full_name}.
        </p>
      )}
      <div className="flex items-center gap-3">
        <button
          type="button"
          disabled={draft.loading || !question.trim()}
          className={primary + " min-h-0 px-3.5 py-1.5 text-xs"}
          onClick={() => save(path + "/questions", { text: question.trim() }, `Question sent to ${request.account_lead.full_name}.`)}
        >
          Send question
        </button>
        <button type="button" className={link + " text-xs"} disabled={draft.loading} onClick={() => setEditing(false)}>Cancel</button>
      </div>
    </div>
  );
}

export function WorkspaceDiscussion(props: PanelProps) {
  const { status, lines } = props.request;
  const hasConfirmed = lines.some((l) => l.assignments.some((a) => a.status === "confirmed"));
  const canAsk = status === "ready_to_staff" || status === "needs_info" || (status === "proposed" && !hasConfirmed);
  return (
    <div className={props.embedded ? "[&_.discussion]:static [&_.discussion]:max-h-none [&_.discussion]:border-0 [&_.discussion]:shadow-none" : ""}>
      <Discussion request={props.request} viewer="staffing_manager">
        {canAsk && <Question {...props} />}
      </Discussion>
    </div>
  );
}

function Audit({ userId, requestId }: { userId: number; requestId: number }) {
  const { data, error, retry: refresh } = useApi<AiCall[]>(userId, `/requests/${requestId}/ai-calls`);
  if (error) return <Failure error={error} retry={refresh} />;
  if (!data) return <p role="status" className="text-xs text-muted">Loading calls…</p>;
  return (
    <>
      {!data.length && <p className="text-xs text-muted">No AI calls recorded.</p>}
      {data.map((call) => (
        <p key={call.ai_call_id} className="mt-2 font-mono text-[11px] text-muted">
          {day(call.created_at)} · {label(call.purpose)} · {call.succeeded ? "Succeeded" : "Failed"}<br />
          {call.model} · {call.latency_ms} ms · {call.input_tokens} in / {call.output_tokens} out
        </p>
      ))}
      <button type="button" className={link + " mt-2 text-xs"} onClick={refresh}>Refresh calls</button>
    </>
  );
}

export function Activity({ request, events, userId }: { request: RequestDetail; events: Event[]; userId: number }) {
  const [auditOpen, setAuditOpen] = useState(false);
  return (
    <details className={card + " space-y-3 px-5 py-3.5 text-xs"}>
      <summary className="cursor-pointer font-semibold text-ink-soft">Activity & AI audit ({events.length})</summary>
      {!events.length && <p className="text-muted">No activity recorded yet.</p>}
      {events.filter((event) => !isDiscussion(event)).map((event) => (
        <div key={event.event_id} className="border-t border-line-soft pt-2">
          <span className="font-mono text-[11px] text-muted" title={event.at}>{day(event.at)} · </span>
          <span className="text-ink-soft">{event.summary}</span>
          {event.text && event.type !== "plan_changed" && event.type !== "submitted" && (
            <p className="mt-1 whitespace-pre-line text-muted">{event.text}</p>
          )}
          {event.diff.length > 0 && (
            <details className="mt-1">
              <summary className="cursor-pointer text-muted">Changes ({event.diff.length})</summary>
              <Diff changes={event.diff} />
            </details>
          )}
        </div>
      ))}
      <details className="border-t border-line-soft pt-2">
        <summary className="cursor-pointer font-medium">Status history</summary>
        {request.status_history.map((step, index) => (
          <p key={index} className="mt-1 font-mono text-[11px] text-muted">{day(step.at, true)} · {label(step.status)}</p>
        ))}
      </details>
      <details className="border-t border-line-soft pt-2" onToggle={(event) => setAuditOpen(event.currentTarget.open)}>
        <summary className="cursor-pointer font-medium">What the AI did</summary>
        {auditOpen && <Audit userId={userId} requestId={request.request_id} />}
      </details>
    </details>
  );
}
