import { Link, useLocation } from "react-router";
import type { AiMeta, FieldChange } from "../../types";

export const card = "surface";
export const primary = "btn btn-primary";
export const secondary = "btn btn-secondary";
export const textButton = "text-action-link";
export const label = "flex flex-col gap-1.5 text-sm font-medium text-ink-soft";
export const input = "field";
export const tableHeading = "border-b border-line-soft text-left text-[13px] text-muted [&_th]:px-4 [&_th]:py-3 [&_th]:font-medium";

export function money(value: number) {
  return value.toLocaleString("en-IE", {
    style: "currency", currency: "EUR", maximumFractionDigits: Number.isInteger(value) ? 0 : 2,
  });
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
  const { search } = useLocation();
  return (
    <div className="mb-4 text-sm text-muted">
      <Link to={"/requests" + search} className="hover:text-action">← My requests</Link> / {name}
    </div>
  );
}

export function Spark({ size = 16 }: { size?: number }) {
  return (
    <svg aria-hidden="true" width={size} height={size} viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round" className="shrink-0">
      <path d="M8 1.8l1.5 4.2 4.2 1.5-4.2 1.5L8 13.2 6.5 9 2.3 7.5 6.5 6z" />
    </svg>
  );
}

export function AiBadge({ ai }: { ai: AiMeta }) {
  let name = ai.model;
  if (name.startsWith("mistral-small")) name = "Mistral Small";
  if (name.startsWith("mistral-medium")) name = "Mistral Medium";
  if (name.startsWith("mistral-large")) name = "Mistral Large";
  return (
    <span title={ai.model} className="inline-flex items-center gap-1.5 font-mono text-[13px] font-medium text-action">
      <Spark size={12} /> Drafted by {name} · {(ai.latency_ms / 1000).toFixed(1)} s
    </span>
  );
}

export function ContractNotice({ warnings = [] }: { warnings?: string[] }) {
  if (!warnings.length) return null;
  return (
    <section id="contract-notice" role="status" className="rounded-xl border border-[#f2cc5a] bg-[#fffaeb] px-4 py-3 text-xs text-needs-info sm:text-[13px]">
      <h2 className="font-semibold">Outside the contract period</h2>
      {warnings.map((warning) => <p key={warning} className="mt-1">{warning}</p>)}
    </section>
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
