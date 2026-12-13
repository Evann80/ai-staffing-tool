import type { RequestDetail, RequestLine } from "../../types";
import { coverage, volume } from "./common";
import { hasProposal, plannedPeople, reviewGaps, type Step } from "./plan";

type Props = {
  request: RequestDetail;
  step: Step;
  select: (step: Step) => void;
};

function needState(request: RequestDetail, line: RequestLine, conflict: boolean) {
  if (conflict) return <span className="text-conflict">Conflict</span>;
  if (line.missing_fields.length) return <span className="text-needs-info">Needs info</span>;
  if (hasProposal(line)) return reviewGaps(request, line).length
    ? <span className="text-needs-info">Partial proposal</span>
    : <span className="text-proposed">Proposed</span>;
  if (line.staffing.state === "fully_staffed") return <span className="text-confirmed">Booked</span>;
  if (line.staffing.state === "partially_staffed") return <span className="text-needs-info">Partial</span>;
  return <span className="text-muted">Open</span>;
}

export function StaffingPlan({ request, step, select }: Props) {
  const { status, lines, conflicts } = request;
  if (status === "cancelled") return null;
  const reviewing = step === "review";
  const proposed = status === "proposed";
  const confirmed = status === "confirmed";
  const preview = status === "needs_info";
  const summary = confirmed ? "Booked team" : "Review proposal";
  return (
    <nav id="staffing-plan" aria-label="Staffing plan" className="surface min-w-0 scroll-mt-5 p-2.5 lg:p-3.5">
      <div className="flex items-center justify-between gap-2 px-1.5 pb-2 lg:pt-1 lg:pb-3">
        <h2 className="text-base font-semibold tracking-tight">Staffing plan</h2>
        <span className="text-[13px] text-muted">{lines.length} {lines.length === 1 ? "need" : "needs"}</span>
      </div>
      <ol className="grid gap-1 min-[600px]:max-lg:grid-cols-2">
        {lines.map((line, index) => {
          const { names } = plannedPeople(line);
          const conflict = conflicts.some((c) => line.assignments.some((a) => a.assignment_id === c.assignment_id));
          return (
            <li key={line.line_id}>
              <button onClick={() => select(line.line_id)} aria-current={step === line.line_id ? "step" : undefined}
                className="group flex h-full w-full items-start gap-2.5 rounded-[10px] border border-transparent px-2.5 py-2 text-left hover:bg-page lg:py-3 aria-[current=step]:border-[#f5b294] aria-[current=step]:bg-action-tint">
                <span className="grid size-6 shrink-0 place-items-center rounded-full bg-line-soft font-mono text-xs font-medium text-ink-soft group-aria-[current=step]:bg-action group-aria-[current=step]:text-white">
                  {index + 1}
                </span>
                <span className="min-w-0 flex-1 max-lg:flex max-lg:flex-wrap max-lg:items-baseline max-lg:justify-between max-lg:gap-x-2">
                  <span className="block pt-0.5 text-sm font-semibold group-aria-[current=step]:text-action">{line.label}</span>
                  <span className="block text-[13px] font-medium lg:mt-1">
                    {needState(request, line, conflict)}
                    <span className="hidden font-normal text-muted lg:inline"> · {volume(line)}</span>
                  </span>
                  {names.length > 0 && <span className="mt-1 hidden text-xs text-muted lg:block">{names.join(", ")}</span>}
                </span>
                <span className="pt-0.5 text-muted group-aria-[current=step]:text-action" aria-hidden="true">{step === line.line_id ? "●" : "→"}</span>
              </button>
            </li>
          );
        })}
      </ol>
      <div className="mt-2 border-t border-line-soft pt-2 lg:pt-3">
        {proposed || confirmed ? (
          reviewing ? (
            <p aria-current="step" className="rounded-lg bg-action-tint px-3 py-2.5 text-sm font-semibold text-action">
              {confirmed ? "Booking summary" : "Review & confirm"}
            </p>
          ) : (
            <button className="btn btn-secondary w-full text-action" onClick={() => select("review")}>{summary} →</button>
          )
        ) : (
          <p className="px-1.5 pb-1 text-[13px] leading-relaxed text-muted">
            {preview ? "Resolve missing details to start a proposal." :
              lines.length === 1 ? "Review the proposal before booking anyone." : "Choose people, then review and confirm."}
          </p>
        )}
        {(proposed || confirmed) && (
          <p className="px-1.5 pt-2 text-[13px] text-muted">
            {request.staffing.state === "not_staffed" ? "No bookings until you confirm." : `Booked now · ${coverage(request.staffing)}`}
          </p>
        )}
      </div>
    </nav>
  );
}
