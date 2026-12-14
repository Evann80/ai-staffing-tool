import { useApi } from "../../layout/useApi";
import { useState } from "react";
import type { AiCall, RequestDetail } from "../../types";
import { isDiscussion } from "./Discussion";
import { card, changeLabel, changeValue, dateLabel, LoadError, textButton } from "./RequestUi";

function timestamp(iso: string) {
  const time = new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: "UTC" });
  return <time dateTime={iso} title={`${dateLabel(iso)} · ${time} UTC`}>{dateLabel(iso, false)} · {time}</time>;
}

function AiHistory({ userId, requestId }: { userId: number; requestId: number }) {
  const calls = useApi<AiCall[]>(userId, `/requests/${requestId}/ai-calls`);
  if (calls.error) return <LoadError message={calls.error} retry={calls.retry} />;
  if (!calls.data) return <p role="status">Loading model calls…</p>;
  return (
    <div className="mt-3 space-y-3 text-xs text-muted">
      {!calls.data.length && <p>No model calls recorded.</p>}
      {calls.data.map((call) => (
        <div key={call.ai_call_id} className="space-y-1">
          <p className="font-medium text-ink">
            {call.purpose.replaceAll("_", " ")} · {call.succeeded ? "Succeeded" : "Failed"}
          </p>
          <p>{timestamp(call.created_at)} · {call.latency_ms} ms</p>
          <p className="font-mono">{call.model}</p>
          <p>{call.input_tokens} tokens in · {call.output_tokens} out · {call.tool_calls} tool calls</p>
        </div>
      ))}
      <button className={textButton} onClick={calls.retry}>Refresh</button>
    </div>
  );
}

export default function RequestActivity({ request, userId }: { request: RequestDetail; userId: number }) {
  const [showCalls, setShowCalls] = useState(false);
  const events = request.events.filter((event) => !isDiscussion(event)).sort((a, b) => Date.parse(b.at) - Date.parse(a.at) || b.event_id - a.event_id);
  return (
    <div className="min-w-0 space-y-4 wrap-anywhere">
      <section className={`${card} flex flex-col gap-3.5 p-[18px]`}>
        <h2 className="text-lg font-semibold tracking-[-0.02em]">Activity</h2>
        {!events.length && <p className="text-muted">No activity recorded yet.</p>}
        {events.map((event) => (
          <div className="space-y-0.5" key={event.event_id}>
            <div className="text-xs text-muted">{timestamp(event.at)}</div>
            <p className="font-medium">{event.summary}</p>
            {event.text && event.type !== "submitted" && event.type !== "plan_changed" && (
              <p className="whitespace-pre-wrap">“{event.text}”</p>
            )}
            {event.diff.map((item, index) => (
              <p className="text-xs text-muted" key={index}>
                {changeLabel(item)} · {changeValue(item.before)} → {changeValue(item.after)}
              </p>
            ))}
          </div>
        ))}
        <details className="text-[13px] text-muted">
          <summary className="cursor-pointer">Original text</summary>
          <p className="mt-1.5 whitespace-pre-wrap">{request.raw_text}</p>
        </details>
      </section>
      <details className={`${card} p-[18px]`} onToggle={(e) => setShowCalls(e.currentTarget.open)}>
        <summary className="cursor-pointer font-medium">What the AI did</summary>
        {showCalls && <AiHistory userId={userId} requestId={request.request_id} />}
      </details>
    </div>
  );
}
