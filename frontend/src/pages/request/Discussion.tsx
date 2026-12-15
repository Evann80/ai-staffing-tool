import type { ReactNode } from "react";
import { Avatar } from "../../layout/icons";
import type { Event, RequestDetail } from "../../types";
import { changeLabel, changeValue, dateLabel } from "./RequestUi";

export function isDiscussion(event: Event) {
  return event.type === "question_asked" || event.type === "question_answered" || event.type === "answer_pending";
}

type Viewer = "account_lead" | "staffing_manager";

function Message({ event, viewer }: { event: Event; viewer: Viewer }) {
  const author = event.actor?.full_name ?? "Staffstral";
  const mine = event.actor?.role === viewer;
  const time = new Date(event.at).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: "UTC" });
  return (
    <div className={`flex items-end gap-2 ${mine ? "justify-end pl-7" : "pr-3"}`}>
      {!mine && <Avatar name={author} tone={event.actor?.role === "account_lead" ? "peach" : "lilac"} small />}
      <div className="min-w-0">
        <div className={`mb-1 flex flex-wrap items-baseline gap-x-2 px-1 text-xs ${mine ? "justify-end" : ""}`}>
          <strong className="font-semibold text-ink-soft">{author}</strong>
          <time dateTime={event.at} title={`${dateLabel(event.at)} · ${time} UTC`} className="text-muted">{time}</time>
        </div>
        <div className={`w-fit max-w-full rounded-2xl px-3.5 py-2.5 leading-relaxed ${mine
          ? "ml-auto rounded-br-sm bg-[#ffeadb] text-[#502c1d]"
          : "rounded-bl-sm bg-[#f2f0ea] text-ink"}`}>
          {event.text && <p dir="auto" className="whitespace-pre-wrap">{event.text}</p>}
          {event.diff.length > 0 && (
            <div className={`space-y-1 text-xs ${event.text ? "mt-2 border-t border-current/10 pt-2" : ""}`}>
              {event.diff.map((edit, index) => (
                <p key={index}>
                  {changeLabel(edit)} · {edit.field === "skills" ? "Skills updated" :
                    <>{edit.before !== null && <>{changeValue(edit.before)} → </>}<b className="font-semibold">{changeValue(edit.after)}</b></>}
                </p>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

type Props = { request: RequestDetail; viewer: Viewer; children?: ReactNode };

export function Discussion({ request, viewer, children }: Props) {
  const messages = request.events.filter(isDiscussion);
  const manager = viewer === "staffing_manager";
  const pending = request.status === "needs_info" && request.pending_question;
  const waiting = manager ? `Awaiting reply from ${request.account_lead.full_name}` : "Your reply is needed";
  const received = manager && messages.at(-1)?.type === "question_answered";

  return (
    <aside aria-label="Discussion" className="surface discussion">
      <div className="flex shrink-0 items-center gap-3 border-b border-line-soft px-4 py-3.5">
        <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-action-tint text-action">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor"
            strokeWidth="1.7" strokeLinejoin="round" strokeLinecap="round" aria-hidden="true">
            <path d="M20.5 11.5c0 4.6-3.8 8-8.5 8-1.6 0-3-.3-4.2-.9L3 20l1.5-4.4a7.4 7.4 0 0 1-1-4.1c0-4.6 3.8-8 8.5-8s8.5 3.4 8.5 8Z" />
            <path d="M8 10h8m-8 3.5h5" />
          </svg>
        </span>
        <div>
          <h2 className="text-base font-semibold tracking-tight">Discussion</h2>
          {pending ? <p className="text-xs text-needs-info">{waiting}</p>
            : received && request.status === "needs_info" && <p className="text-xs text-confirmed">Reply received</p>}
        </div>
      </div>
      {messages.length ? (
        // Keep the latest message in view as the composer opens. Reading order stays chronological.
        <div role="region" aria-label="Messages" tabIndex={0} className="flex min-h-24 flex-col-reverse overflow-y-auto p-4 focus-visible:-outline-offset-2 max-lg:max-h-80">
          <ol className="shrink-0 space-y-4">
            {messages.map((event, index) => (
              <li key={event.event_id}>
                {event.at.slice(0, 10) !== messages[index - 1]?.at.slice(0, 10) && (
                  <div className="mb-3 text-center text-xs text-muted">{dateLabel(event.at)} · UTC</div>
                )}
                <Message event={event} viewer={viewer} />
              </li>
            ))}
          </ol>
        </div>
      ) : (
        <p className="px-5 py-5 text-sm leading-relaxed text-muted">
          {manager && children ? `Ask ${request.account_lead.full_name} about this request. Replies will appear here.`
            : "No messages on this request yet."}
        </p>
      )}
      {children && <div className="shrink-0 space-y-2 border-t border-line-soft p-4">{children}</div>}
    </aside>
  );
}

export function MissingDetails({ request, children }: { request: RequestDetail; children?: ReactNode }) {
  const incomplete = request.lines.filter((line) => line.missing_fields.length);
  if (!incomplete.length || request.status === "cancelled") return null;
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#f2dc8c] bg-[#fffaeb] px-4 py-3 text-xs text-needs-info sm:text-sm">
      <div className="space-y-1">
        {incomplete.map((line) => (
          <p key={line.line_id}>
            <strong className="font-semibold">{line.label}</strong> · Still needed: {line.missing_fields.join(", ")}
          </p>
        ))}
      </div>
      {children}
    </div>
  );
}
