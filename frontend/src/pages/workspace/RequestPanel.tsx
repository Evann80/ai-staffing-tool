import { useApi } from "../../layout/useApi";
import { useState } from "react";
import { Link } from "react-router";
import type { AiCall, DraftText, Event, FieldChange, RequestDetail } from "../../types";
import {
  type Actions, AiBadge, card, coverage, day, Failure, label, link, period,
  primary, secondary, smallHeading, useDraft, volume,
} from "./common";

const badges = {
  submitted: "bg-line-soft text-ink-soft",
  needs_info: "bg-needs-info-bg text-needs-info",
  ready_to_staff: "bg-ready-bg text-ready",
  proposed: "bg-proposed-bg text-proposed",
  confirmed: "bg-confirmed-bg text-confirmed",
  cancelled: "bg-cancelled-bg text-cancelled",
};

function fieldValue(value: string | null) {
  if (value && /^\d{4}-\d{2}-\d{2}$/.test(value)) return day(value, true);
  return value ?? "—";
}

function Diff({ changes }: { changes: FieldChange[] }) {
  return changes.map((change, index) => (
    <p key={index} className="mt-2 font-mono text-[13px] text-muted">
      {change.line_label && `${change.line_label} · `}{change.field.replaceAll("_", " ")}{" "}
      <del>{fieldValue(change.before)}</del> → <strong className="font-medium text-action">{fieldValue(change.after)}</strong>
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
  const { staffing, contract } = request;
  const amount = contract?.value_eur.toLocaleString("en-GB", { style: "currency", currency: "EUR", maximumFractionDigits: 0 });
  return (
    <>
      <header>
        <div className="flex flex-wrap justify-between gap-2 text-[13px] text-muted">
          <span><Link to="/queue" className="hover:text-action">Requests</Link> / {request.customer.name}</span>
          <button className="cursor-pointer hover:text-action hover:underline" onClick={refresh}>Refresh request</button>
        </div>
        <div className="mt-1.5 flex flex-wrap items-center gap-2.5">
          <h1 className="text-2xl font-semibold tracking-[-0.02em]">{request.title}</h1>
          <span className={badges[request.status] + " rounded-[3px] px-[9px] py-[3px] text-xs font-medium"}>
            {label(request.status)}
          </span>
          <span className="inline-flex items-center gap-2 text-xs text-ink-soft">
            <progress
              aria-label="Confirmed coverage"
              className="h-1.5 w-8 appearance-none overflow-hidden rounded-xs bg-line-soft [&::-webkit-progress-bar]:bg-line-soft [&::-webkit-progress-value]:bg-brand [&::-moz-progress-bar]:bg-brand"
              value={staffing.covered_fte_days} max={staffing.demand_fte_days || 1}
            />
            <span>{label(staffing.state)} · <span className="font-mono">{coverage(staffing)}</span></span>
          </span>
        </div>
        <p className="mt-1 text-muted">
          {request.customer.name} · {contract ? <span title={contract.name}>Contract {amount}</span> : "Pre-sales"}
          {" · "}Requested by {request.requested_by.full_name} on {day(request.created_at)}
        </p>
      </header>
      {change && (
        <section className="flex gap-3 rounded-md border border-[#ffdd73] bg-[#fffaea] px-[18px] py-4">
          <span aria-hidden="true" className="grid size-8 shrink-0 place-items-center rounded bg-needs-info-bg text-needs-info">⇄</span>
          <div>
            <h2 className="font-semibold">
              Plan changed{change.actor && ` by ${change.actor.full_name}`} · {change.at.slice(0, 10) === today ? "today" : day(change.at, true)} {change.at.slice(11, 16)}
            </h2>
            <p className="mt-1 text-ink-soft">{change.text || change.summary}</p>
            <Diff changes={change.diff} />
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
      <button className={secondary + " mt-1.5"} onClick={() => { setEditing(true); setText(undefined); void draft.generate(); }}>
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
        Question for {request.requested_by.full_name}
        <textarea
          maxLength={4000} rows={5} value={question} onChange={(event) => setText(event.target.value)}
          disabled={draft.loading} placeholder="Write your question…"
          className="mt-1 w-full rounded border border-input bg-white p-2 text-sm font-normal"
        />
      </label>
      <button
        disabled={draft.loading || !question.trim()}
        className={primary + " w-full"}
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
  const section = card + " flex flex-col gap-2 p-3.5";
  const completeLabel = status === "ready_to_staff" ? "Ready to staff" : "Request details";

  return (
    <div className="flex flex-col gap-3.5">
      <section className={section}>
        <h2 className={smallHeading + " mb-1"}>Lines</h2>
        {lines.map((line) => (
          <button
            key={line.line_id}
            aria-pressed={selected === line.line_id}
            onClick={() => select(line.line_id)}
            className="flex cursor-pointer flex-col gap-0.5 rounded border border-line p-3 text-left hover:border-action aria-pressed:border-action aria-pressed:bg-[#fff7f3] aria-pressed:ring-1 aria-pressed:ring-inset aria-pressed:ring-action"
          >
            <span className="font-semibold">{line.label}</span>
            <span className="font-mono text-[13px] text-muted">
              {volume(line)} · <span className="inline-block">{period(line)}</span>
            </span>
            <span className="text-xs text-muted">{coverage(line.staffing)}{line.staffing.seats_total != null && " covered"}</span>
            {line.assignments.some((a) => a.status === "proposed") && <span className="text-xs text-proposed">Proposed</span>}
          </button>
        ))}
      </section>
      <section className={section}>
        <h2 className={smallHeading + " mb-1"}>{incomplete.length ? "Missing information" : completeLabel}</h2>
        {incomplete.length ? incomplete.map((line) => (
          <p key={line.line_id} className="text-[13px] text-needs-info">
            <strong>{line.label}</strong> · {line.missing_fields.join(", ")}
          </p>
        )) : ["People and FTE", "Start and end dates", "Region", "Skills from the list"].map((item) => (
          <div key={item} className="flex items-center gap-2">
            <span aria-hidden="true" className="font-semibold text-confirmed">✓</span>{item}
          </div>
        ))}
        {pending_question && (
          <div className="rounded bg-needs-info-bg p-2 text-[13px] text-needs-info">
            <p className="font-semibold">Awaiting an answer · {day(pending_question.asked_at)}</p>
            <p className="mt-1 whitespace-pre-line">{pending_question.text}</p>
          </div>
        )}
        {(status === "ready_to_staff" || status === "needs_info") && <Question {...props} />}
      </section>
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
    <section className={card + " space-y-2.5 p-3.5 text-[13px]"}>
      <h2 className={smallHeading}>Activity</h2>
      {!events.length && <p className="text-muted">No activity recorded yet.</p>}
      {events.map((event) => (
        <div key={event.event_id}>
          <span className="text-muted" title={event.at}>{day(event.at)} · </span>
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
