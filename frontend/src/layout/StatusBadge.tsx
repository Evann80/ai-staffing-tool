import type { RequestSummary } from "../types";

type Status = RequestSummary["status"];

const colours: Record<Status, string> = {
  submitted: "bg-line-soft text-ink-soft",
  needs_info: "bg-needs-info-bg text-needs-info",
  ready_to_staff: "bg-ready-bg text-ready",
  proposed: "bg-proposed-bg text-proposed",
  confirmed: "bg-confirmed-bg text-confirmed",
  cancelled: "bg-cancelled-bg text-cancelled",
};

export function statusLabel(status: Status) {
  return status.charAt(0).toUpperCase() + status.slice(1).replaceAll("_", " ");
}

export function StatusBadge({ status, compact }: { status: Status; compact?: boolean }) {
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full text-[13px] font-medium whitespace-nowrap ${colours[status]} ${compact ? "bg-transparent!" : "px-3 py-1"}`}>
      <span className="size-1.5 rounded-full bg-current" aria-hidden="true" />
      {statusLabel(status)}
    </span>
  );
}
