import { useApi } from "../../layout/useApi";
import { StatusBadge } from "../../layout/StatusBadge";
import { useState } from "react";
import { Discussion, isDiscussion } from "../request/Discussion";
import { ContractNotice } from "../request/RequestUi";
import { Link, useLocation } from "react-router";
import type { AiCall, DraftText, Event, FieldChange, RequestDetail } from "../../types";
import {
  type Actions, AiBadge, card, day, Failure, label, link, primary, useDraft,
} from "./common";

function fieldValue(value: string | null) {
  if (value && /^\d{4}-\d{2}-\d{2}$/.test(value)) return day(value, true);
  return value ?? "—";
}

function Diff({ changes }: { changes: FieldChange[] }) {
  return changes.map((change, index) => (
    <p key={index} className="mt-1 text-sm text-muted">
      {change.line_label && `${change.line_label} · `}{change.field.replaceAll("_", " ")}{" "}
      <del className="font-mono">{fieldValue(change.before)}</del> → <strong className="font-mono font-medium text-action">{fieldValue(change.after)}</strong>
    </p>
  ));
}

type HeaderProps = {
  request: RequestDetail;
  today: string;
  change?: Event;
  refresh: () => void;
};

export function RequestHeader({ request, today, change, refresh }: HeaderProps) {
  const { search } = useLocation();
  const { contract } = request;
  const prefix = request.customer.name + ": ";
  const title = request.title.startsWith(prefix) ? request.title.slice(prefix.length) || request.title : request.title;
  const amount = contract?.value_eur.toLocaleString("en-GB", { style: "currency", currency: "EUR", maximumFractionDigits: 0 });
  return (
    <>
      <header>
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-sm text-muted">
          <div>
            <Link to={"/queue" + search} className="hover:text-action">← Staffing requests</Link>
            <span className="mx-2 text-input">/</span>#{request.request_id}
          </div>
          <button className="inline-flex items-center gap-1.5 hover:text-action" onClick={refresh}>
            <svg aria-hidden="true" width="15" height="15" viewBox="0 0 16 16" fill="none" stroke="currentColor"
              strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
              <path d="M14 6a6 6 0 1 0 0 4M14 2v4h-4" />
            </svg>
            Refresh
          </button>
        </div>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <h1 className="request-title">{title}</h1>
          <StatusBadge status={request.status} />
        </div>
        <div className="mt-2 flex flex-wrap items-baseline gap-x-2 gap-y-1 text-sm text-muted">
          <span className="font-semibold text-ink-soft">{request.customer.name}</span>
          <span>· {contract ? "Delivery" : "Pre-sales"}</span>
          {contract && <span>· {contract.name !== title && contract.name + " · "}{amount}</span>}
          <span>· {request.account_lead.full_name}</span>
          <details className="open:basis-full">
            <summary className="w-fit cursor-pointer font-medium text-action hover:underline">Original request</summary>
            <p className="mt-2 text-xs">From {request.requested_by.full_name} on {day(request.created_at, true)}</p>
            <p dir="auto" className="mt-2 whitespace-pre-wrap text-ink-soft">{request.raw_text}</p>
          </details>
        </div>
      </header>
      {request.status !== "cancelled" && <ContractNotice warnings={request.contract_warnings} />}
      {change && (
        <section className="flex gap-3 rounded-[15px] border border-line bg-surface px-[18px] py-4">
          <span aria-hidden="true" className="grid size-8 shrink-0 place-items-center rounded-lg bg-action-tint text-action">⇄</span>
          <div>
            <h2 className="font-semibold">
              Plan changed{change.actor && ` by ${change.actor.full_name}`} · {change.at.slice(0, 10) === today ? "today" : day(change.at, true)} {change.at.slice(11, 16)}
            </h2>
            <Diff changes={change.diff} />
            {change.text ? (
              <details className="mt-2 text-sm">
                <summary className={link}>Read the change request</summary>
                <p className="mt-2 whitespace-pre-line">{change.text}</p>
              </details>
            ) : <p className="mt-1 text-ink-soft">{change.summary}</p>}
          </div>
        </section>
      )}
    </>
  );
}

type PanelProps = Actions & { request: RequestDetail };

function Question({ request, userId, save }: PanelProps) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState<string>();
  const path = `/requests/${request.request_id}`;
  const draft = useDraft<DraftText>(userId, path + "/question-draft");

  const question = text ?? draft.data?.text ?? "";
  if (!editing) {
    return (
      <button className={request.status === "needs_info" && !request.pending_question ? "btn btn-primary w-full" : "btn btn-secondary w-full text-action"} onClick={() => { setEditing(true); setText(undefined); void draft.generate(); }}>
        {request.pending_question ? "Send a follow-up" : "Ask a question"}
      </button>
    );
  }
  return (
    <div className="space-y-2">
      {draft.loading && <p role="status">Drafting question…</p>}
      {draft.error && <Failure error={draft.error} />}
      {draft.data?.ai && <AiBadge ai={draft.data.ai} />}
      <label className="block text-[13px] font-medium">
        Question for {request.account_lead.full_name}
        <textarea
          dir="auto" maxLength={4000} rows={4} value={question} onChange={(event) => setText(event.target.value)}
          disabled={draft.loading} placeholder="Write your question…"
          className="field mt-2 w-full resize-none rounded-xl py-2.5"
        />
      </label>
      <button
        disabled={draft.loading || !question.trim()}
        className={primary + " mr-4"}
        onClick={() => save(path + "/questions", { text: question.trim() }, `Question sent to ${request.account_lead.full_name}.`)}
      >
        Send question
      </button>
      <button className={link + " text-[13px]"} disabled={draft.loading} onClick={() => setEditing(false)}>Cancel</button>
    </div>
  );
}

export function WorkspaceDiscussion(props: PanelProps) {
  const { status } = props.request;
  const canAsk = status === "ready_to_staff" || status === "needs_info";
  return (
    <Discussion request={props.request} viewer="staffing_manager">
      {canAsk && <Question {...props} />}
    </Discussion>
  );
}

function Audit({ userId, requestId }: { userId: number; requestId: number }) {
  const { data, error, retry: refresh } = useApi<AiCall[]>(userId, `/requests/${requestId}/ai-calls`);
  if (error) return <Failure error={error} retry={refresh} />;
  if (!data) return <p role="status">Loading calls…</p>;
  return (
    <>
      {!data.length && <p>No AI calls recorded.</p>}
      {data.map((call) => (
        <p key={call.ai_call_id} className="mt-2 text-xs text-muted">
          {day(call.created_at)} · {label(call.purpose)} · {call.succeeded ? "Succeeded" : "Failed"}<br />
          {call.model} · {call.latency_ms} ms<br />
          {call.input_tokens} tokens in · {call.output_tokens} out · {call.tool_calls} tool calls
        </p>
      ))}
      <button className={link + " mt-2"} onClick={refresh}>Refresh calls</button>
    </>
  );
}

export function Activity({ request, events, userId }: { request: RequestDetail; events: Event[]; userId: number }) {
  const [auditOpen, setAuditOpen] = useState(false);
  return (
    <details className={card + " space-y-3 px-5 py-4 text-sm"}>
      <summary className="cursor-pointer font-semibold text-ink-soft">Activity & AI calls</summary>
      {!events.length && <p className="text-muted">No activity recorded yet.</p>}
      {events.filter((event) => !isDiscussion(event)).map((event) => (
        <div key={event.event_id}>
          <span className="font-mono text-[13px] text-muted" title={event.at}>{day(event.at)} · </span>
          {event.summary}
          {event.text && <p className="mt-1 whitespace-pre-line text-muted">{event.text}</p>}
          {event.diff.length > 0 && (
            <details>
              <summary className="cursor-pointer text-muted">Changes ({event.diff.length})</summary>
              <Diff changes={event.diff} />
            </details>
          )}
        </div>
      ))}
      <details>
        <summary className="cursor-pointer font-medium">Status history</summary>
        {request.status_history.map((step, index) => (
          <p key={index} className="mt-1 text-muted">{day(step.at, true)} · {label(step.status)}</p>
        ))}
        {!request.status_history.length && <p>No status changes recorded.</p>}
      </details>
      <details onToggle={(event) => setAuditOpen(event.currentTarget.open)}>
        <summary className="cursor-pointer font-medium">What the AI did</summary>
        {auditOpen && <Audit userId={userId} requestId={request.request_id} />}
      </details>
    </details>
  );
}
