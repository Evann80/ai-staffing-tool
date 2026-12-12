import { useState } from "react";
import { api } from "../../api";
import type { AiMeta, RequestLine, Staffing } from "../../types";

export type Actions = {
  userId: number;
  save: (path: string, body: unknown, message: string) => void;
};

export const card = "rounded-md border border-line bg-surface";
export const heading = "text-[15px] font-semibold";
export const smallHeading = "text-[13px] font-semibold text-muted";
export const link = "cursor-pointer font-medium text-action underline hover:text-action-hover disabled:opacity-50";
const button = "min-h-9 cursor-pointer rounded px-3.5 text-sm font-medium disabled:cursor-not-allowed disabled:opacity-50";
export const primary = button + " bg-action text-white hover:bg-action-hover";
export const secondary = button + " border border-input bg-surface hover:bg-page";
export const table = "w-full text-left [&_th]:px-4 [&_th]:py-2 [&_th]:font-medium [&_td]:px-4 [&_td]:py-3 [&_tr]:border-b [&_tr]:border-line-soft [&_tbody_tr:last-child]:border-0";
export const tableHeader = "font-mono text-[11px] tracking-[0.04em] text-muted uppercase";

export function messageOf(error: unknown) {
  return error instanceof Error ? error.message : "Something went wrong. Please try again.";
}

// A draft can call a model. Only generate one in response to a manager's click.
export function useDraft<T>(userId: number, path: string) {
  const [data, setData] = useState<T>();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function generate() {
    setLoading(true);
    setError("");
    setData(undefined);
    try {
      setData(await api<T>(userId, path, {}));
    } catch (error) {
      setError(messageOf(error));
    } finally {
      setLoading(false);
    }
  }

  return { data, error, loading, generate };
}

export function Failure({ error, retry }: { error: string; retry?: () => void }) {
  return (
    <div role="alert" className="rounded border border-conflict-line bg-conflict-bg p-3 text-[13px] text-conflict">
      {error} {retry && <button className={link} onClick={retry}>Try again</button>}
    </div>
  );
}

export function AiBadge({ ai }: { ai: AiMeta }) {
  const model = ai.model.startsWith("mistral-large") ? "Mistral Large"
    : ai.model.startsWith("mistral-small") ? "Mistral Small" : ai.model;
  return (
    <span title={ai.model} className="inline-flex items-center gap-1.5 rounded-[3px] bg-action-tint px-2 py-1 text-xs font-medium text-action">
      <svg aria-hidden="true" width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6">
        <path d="M8 1.5Q8 8 1.5 8Q8 8 8 14.5Q8 8 14.5 8Q8 8 8 1.5Z" />
      </svg>
      Drafted by {model} · {(ai.latency_ms / 1000).toFixed(1)} s
    </span>
  );
}

export function label(value: string) {
  return value.charAt(0).toUpperCase() + value.slice(1).replaceAll("_", " ");
}

export const levels = ["None", "Working", "Advanced", "Expert"];

export function day(iso: string | null, year = false) {
  if (!iso) return "TBD";
  return new Date(iso.slice(0, 10)).toLocaleDateString("en-GB", {
    day: "numeric", month: "short", year: year ? "numeric" : undefined, timeZone: "UTC",
  });
}

export function period({ start_date, end_date }: Pick<RequestLine, "start_date" | "end_date">, year = false) {
  if (start_date && start_date === end_date) return day(start_date, year);
  const crossesYear = start_date?.slice(0, 4) !== end_date?.slice(0, 4);
  return `${day(start_date, crossesYear)} → ${day(end_date, crossesYear || year)}`;
}

export function volume(line: RequestLine) {
  if (line.start_date && line.start_date === line.end_date && line.fte === 0.125) {
    return `${line.headcount ?? "?"} × 1 hour`;
  }
  return `${line.headcount ?? "?"} × ${line.fte === 1 ? "1.0" : line.fte ?? "?"} FTE`;
}

export function coverage(staffing: Staffing) {
  if (staffing.state === "partially_staffed" && staffing.demand_fte_days != null) {
    return `${staffing.covered_fte_days} of ${staffing.demand_fte_days} FTE-days`;
  }
  if (staffing.seats_total == null) return "Headcount pending";
  return `${staffing.seats_filled} of ${staffing.seats_total} ${staffing.seats_total === 1 ? "seat" : "seats"}`;
}
