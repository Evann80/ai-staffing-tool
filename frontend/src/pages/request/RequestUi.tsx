import { Link } from "react-router";
import type { AiMeta, FieldChange } from "../../types";

export const card = "rounded-md border border-line bg-surface";
export const primary = "inline-flex min-h-[38px] cursor-pointer items-center justify-center gap-2 rounded bg-action px-3.5 font-medium text-white hover:bg-action-hover disabled:cursor-default disabled:opacity-50";
export const secondary = "inline-flex min-h-[38px] cursor-pointer items-center justify-center gap-2 rounded border border-input bg-surface px-3.5 font-medium hover:bg-page disabled:cursor-default disabled:opacity-50";
export const textButton = "cursor-pointer text-[13px] font-medium text-action hover:text-action-hover disabled:opacity-50";
export const label = "flex flex-col gap-1.5 text-[13px] font-medium text-ink-soft";
export const input = "min-h-[38px] min-w-0 rounded border border-input bg-surface px-2.5 text-ink disabled:text-muted";
export const tableHeading = "border-b border-line-soft text-left font-mono text-[11px] tracking-[0.04em] text-muted uppercase [&_th]:px-4 [&_th]:py-[9px] [&_th]:font-medium";

export function money(value: number) {
  return value.toLocaleString("en-IE", { style: "currency", currency: "EUR", maximumFractionDigits: 0 });
}

export function dateLabel(iso: string, year = true) {
  // A calendar day has no time zone. Keep it on the same day for every viewer.
  return new Date(iso).toLocaleDateString("en-GB", {
    day: "numeric", month: "short", year: year ? "numeric" : undefined, timeZone: "UTC",
  });
}

export function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : "Something went wrong. Please try again.";
}

export function LoadError({ message, retry }: { message: string; retry: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-3 text-conflict">
      {message}
      <button type="button" className={textButton} onClick={retry}>Try again</button>
    </div>
  );
}

export function Breadcrumb({ name }: { name: string }) {
  return (
    <div className="mb-1.5 text-[13px] text-muted">
      <Link to="/requests" className="hover:text-action">My requests</Link> / {name}
    </div>
  );
}

export function Spark({ size = 16 }: { size?: number }) {
  return (
    <svg aria-hidden="true" width={size} height={size} viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round" className="shrink-0 text-action">
      <path d="M8 1.8l1.5 4.2 4.2 1.5-4.2 1.5L8 13.2 6.5 9 2.3 7.5 6.5 6z" />
    </svg>
  );
}

export function AiBadge({ ai }: { ai: AiMeta }) {
  let name = ai.model;
  if (name.startsWith("mistral-small")) name = "Mistral Small";
  if (name.startsWith("mistral-large")) name = "Mistral Large";
  return (
    <span title={ai.model} className="inline-flex items-center gap-1.5 rounded-[3px] bg-action-tint px-[9px] py-[3px] text-xs font-medium text-action">
      <Spark size={12} /> Drafted by {name} · {(ai.latency_ms / 1000).toFixed(1)} s
    </span>
  );
}

export function changeLabel(change: FieldChange) {
  const labels: Record<string, string> = { fte: "FTE", remote_ok: "remote allowed", headcount: "people" };
  const name = labels[change.field] ?? change.field.replaceAll("_", " ");
  return change.line_label ? `${change.line_label} · ${name}` : name;
}

export function changeValue(value: string | null) {
  if (value === null) return "—";
  if (value === "true") return "Yes";
  if (value === "false") return "No";
  return /^\d{4}-\d{2}-\d{2}$/.test(value) ? dateLabel(value) : value;
}
