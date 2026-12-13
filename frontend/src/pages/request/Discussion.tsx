import type { Event, RequestDetail } from "../../types";
import { changeLabel, changeValue, dateLabel } from "./RequestUi";

export function isDiscussion(event: Event) {
  return event.type === "question_asked" || event.type === "question_answered";
}

function Message({ event }: { event: Event }) {
  const time = new Date(event.at).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: "UTC" });
  return (
    <div className={event.type === "question_asked" ? "border-l-2 border-brand pl-3" : "border-l-2 border-input pl-3 sm:ml-5"}>
      <div className="flex flex-wrap items-baseline gap-x-3">
        <strong className="font-semibold">{event.actor?.full_name ?? "Staffstral"}</strong>
        <time dateTime={event.at} className="text-xs text-muted">{dateLabel(event.at)} · {time} UTC</time>
      </div>
      {event.text && <p dir="auto" className="mt-1 whitespace-pre-wrap">{event.text}</p>}
      {event.diff.map((edit, index) => (
        <p key={index} className="mt-1 text-[13px] text-muted">
          {changeLabel(edit)} · {edit.field === "skills" ? "Skills updated" :
            <>{changeValue(edit.before)} → {changeValue(edit.after)}</>}
        </p>
      ))}
    </div>
  );
}

/** Both roles read the same chronological history, including updates without a note. */
export function Discussion({ request }: { request: RequestDetail }) {
  const messages = request.events.filter(isDiscussion);
  if (!messages.length) return null;
  const last = messages[messages.length - 1];
  const recent = request.status === "needs_info" ? 2 : 0;
  const older = messages.slice(0, Math.max(0, messages.length - recent));
  return (
    <section aria-label="Discussion" className="space-y-3 text-sm text-ink">
      {older.length > 0 && (
        <details className="space-y-3">
          <summary className="cursor-pointer font-medium text-action">
            {recent ? "Earlier messages" : "Discussion"} ({older.length})
            {!recent && last.actor && <span className="font-normal text-muted"> · Last update from {last.actor.full_name}</span>}
          </summary>
          {older.map((event) => <Message key={event.event_id} event={event} />)}
        </details>
      )}
      {messages.slice(older.length).map((event) => <Message key={event.event_id} event={event} />)}
    </section>
  );
}

export function MissingDetails({ request }: { request: RequestDetail }) {
  const incomplete = request.lines.filter((line) => line.missing_fields.length);
  if (!incomplete.length || request.status === "cancelled") return null;
  return (
    <div className="space-y-1 rounded-lg bg-needs-info-bg px-4 py-3 text-sm text-needs-info">
      {incomplete.map((line) => (
        <p key={line.line_id}>
          <strong className="font-semibold">{line.label}</strong> · Still needed: {line.missing_fields.join(", ")}
        </p>
      ))}
    </div>
  );
}
