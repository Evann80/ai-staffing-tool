import { useApi } from "../../layout/useApi";
import { StatusBadge } from "../../layout/StatusBadge";
import { useState } from "react";
import { Link, useLocation } from "react-router";
import type { AiCall, DraftText, Event, FieldChange, RequestDetail } from "../../types";
import {
  type Actions, AiBadge, card, coverage, day, Failure, label, link, period,
  primary, smallHeading, useDraft, volume,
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
  const { staffing, contract } = request;
  const amount = contract?.value_eur.toLocaleString("en-GB", { style: "currency", currency: "EUR", maximumFractionDigits: 0 });
  return (
    <>
      <header>
        <div className="mb-4 flex flex-wrap justify-between gap-2 text-sm text-muted">
          <Link to={"/queue" + search} className="hover:text-action">← Requests</Link>
          <button className="hover:text-action hover:underline" onClick={refresh}>Refresh request</button>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2.5">
          <span className="font-semibold text-action">{request.customer.name} · {contract ? "Delivery" : "Pre-sales"}</span>
          <div className="flex flex-wrap items-center gap-3">
            <StatusBadge status={request.status} />
            <span className="text-[13px] text-muted">
              {label(staffing.state)} · <span className="font-mono">{coverage(staffing)}</span>
            </span>
          </div>
        </div>
        <h1 className="request-title mt-1.5">{request.title}</h1>
        <p className="mt-2 text-sm text-muted">
          Requested by {request.requested_by.full_name} on <span className="font-mono">{day(request.created_at, true)}</span>
          {request.account_lead.user_id !== request.requested_by.user_id && ` · Account lead: ${request.account_lead.full_name}`}
          {contract && <> · {contract.name} · <span className="font-mono">{amount}</span></>}
        </p>
      </header>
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
      <button className={link} onClick={() => { setEditing(true); setText(undefined); void draft.generate(); }}>
        Ask account lead
      </button>
    );
  }
  return (
    <div className="mt-1 space-y-2 border-t border-line-soft pt-3">
      {draft.loading && <p role="status">Drafting question…</p>}
      {draft.error && <Failure error={draft.error} />}
      {draft.data?.ai && <AiBadge ai={draft.data.ai} />}
      <label className="block text-[13px] font-medium">
        Question for {request.account_lead.full_name}
        <textarea
          maxLength={4000} rows={5} value={question} onChange={(event) => setText(event.target.value)}
          disabled={draft.loading} placeholder="Write your question…"
          className="field mt-2 w-full py-3"
        />
      </label>
      <button
        disabled={draft.loading || !question.trim()}
        className={primary + " mr-4"}
        onClick={() => save(path + "/questions", { text: question.trim() }, "Question sent to the account lead.")}
      >
        Send question
      </button>
      <button className={link + " text-[13px]"} disabled={draft.loading} onClick={() => setEditing(false)}>Cancel</button>
    </div>
  );
}

type LinesProps = PanelProps & { selected: number; select: (lineId: number) => void };

export function RequestPanel({ selected, select, ...props }: LinesProps) {
  const { lines, status, pending_question } = props.request;
  const incomplete = lines.filter((line) => line.missing_fields.length);
  const canAsk = status === "ready_to_staff" || status === "needs_info";
  if (!canAsk && !pending_question && !incomplete.length && lines.length === 1) return null;

  return (
    <div className="space-y-4">
      {(canAsk || pending_question || incomplete.length > 0) && (
        <div className={incomplete.length || pending_question ? "space-y-2 rounded-xl bg-needs-info-bg p-4 text-sm text-needs-info" : "text-sm"}>
          {incomplete.length > 0 && <h2 className="font-semibold">Missing information</h2>}
          {incomplete.map((line) => (
            <p key={line.line_id}>{line.label} · {line.missing_fields.join(", ").replaceAll("_", " ")}</p>
          ))}
          {pending_question && (
            <div>
              <p className="font-semibold">Awaiting an answer · {day(pending_question.asked_at)}</p>
              <p className="mt-1 whitespace-pre-line">{pending_question.text}</p>
            </div>
          )}
          {canAsk && <Question {...props} />}
        </div>
      )}
      {lines.length > 1 && (
        <div role="group" aria-label="Staffing needs" className="flex flex-wrap gap-x-6 border-b border-line">
          {lines.map((line) => (
            <button key={line.line_id} aria-pressed={selected === line.line_id} onClick={() => select(line.line_id)}
              className="filter flex-col items-start gap-1 text-left whitespace-normal" title={volume(line) + " · " + period(line, true)}>
              <span>{line.label}</span>
              <span className="text-xs font-normal text-muted">
                {coverage(line.staffing)}
                {line.assignments.some((a) => a.status === "proposed") && <span className="text-proposed"> · Proposed</span>}
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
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
    <section className={card + " space-y-3 p-5 text-sm"}>
      <h2 className={smallHeading}>Activity</h2>
      {!events.length && <p className="text-muted">No activity recorded yet.</p>}
      {events.map((event) => (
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
        <summary className="cursor-pointer font-medium">Original text</summary>
        <p className="mt-2 whitespace-pre-line text-muted">{request.raw_text}</p>
      </details>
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
    </section>
  );
}
