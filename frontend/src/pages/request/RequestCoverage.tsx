import { useState } from "react";
import { reviewGaps } from "../workspace/plan";
import { api } from "../../api";
import { skillLabel, staffingLabel } from "../../layout/format";
import type { DraftText, Region, RequestDetail, RequestLine, Staffing } from "../../types";
import { card, dateLabel, errorMessage, textButton } from "./RequestUi";

function period(start: string | null, end: string | null, showYear = true) {
  if (start && start === end) return dateLabel(start, showYear);
  const sameYear = start?.slice(0, 4) === end?.slice(0, 4);
  return [
    start ? dateLabel(start, !sameYear) : "Start missing",
    end ? dateLabel(end, showYear || !sameYear) : "End missing",
  ].join(" – ");
}

function allocation(fte: number | null) {
  return fte === null ? "—" : fte.toLocaleString("en-GB", { minimumFractionDigits: 1, maximumFractionDigits: 3 });
}

export function CoverageBadge({ staffing }: { staffing: Staffing }) {
  const days = staffing.state === "partially_staffed";
  const filled = days ? staffing.covered_fte_days : staffing.seats_filled;
  const total = days ? staffing.demand_fte_days : staffing.seats_total;
  const names = { fully_staffed: "Fully staffed", partially_staffed: "Partially staffed", not_staffed: "Not staffed" };
  return (
    <span className="inline-flex items-center gap-2 text-xs text-ink-soft">
      {total !== null && total > 0 && (
        <span aria-hidden="true" className="flex h-1.5 w-8 shrink-0 overflow-hidden rounded-xs bg-line-soft">
          <span className={staffing.state === "fully_staffed" ? "bg-confirmed" : "bg-leave"}
            style={{ width: `${100 * filled / total}%` }} />
        </span>
      )}
      <span className="font-medium">{names[staffing.state]}</span>
      {(days || total !== null) && <span className="font-mono">· {staffingLabel(staffing)}</span>}
    </span>
  );
}

function Gap({ userId, requestId }: { userId: number; requestId: number }) {
  const [explanation, setExplanation] = useState<DraftText>();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function explain() {
    setLoading(true);
    setError("");
    try {
      setExplanation(await api<DraftText>(userId, `/requests/${requestId}/gap-explanation`, {}));
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setLoading(false);
    }
  }

  return (
    <section className="flex items-start gap-3 rounded-[15px] border border-[#ffdd73] bg-[#fffaea] px-4 py-3.5">
      <span className="text-needs-info" aria-hidden="true">ⓘ</span>
      <div className="flex flex-1 flex-wrap items-center justify-between gap-2">
        {explanation ? (
          <>
            <p>{explanation.text}</p>
            <span className="text-xs text-muted">Coverage calculated from confirmed assignments.</span>
          </>
        ) : (
          <>
            <p>Some work still needs coverage. Only confirmed assignments count.</p>
            <button disabled={loading} onClick={explain} className={textButton}>
              {loading ? "Explaining…" : "Explain gap"}
            </button>
            {error && <p role="alert" className="text-conflict">{error}</p>}
          </>
        )}
      </div>
    </section>
  );
}

function CoverageLine({ request, line, region }: { request: RequestDetail; line: RequestLine; region?: string }) {
  const assignments = line.assignments.filter((item) => item.status !== "released");
  const staged = assignments.some((item) => item.status === "proposed");
  const gaps = line.uncovered.map((gap, index) => (
    <p key={index} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
      <strong className="font-medium">{assignments.length ? "Gap in current bookings" : "Open"}</strong>
      <span className="font-mono text-[13px]">{period(gap.start_date, gap.end_date, false)} · {allocation(gap.fte)} FTE</span>
    </p>
  ));
  const oneHour = line.fte === 0.125 && line.start_date && line.start_date === line.end_date;
  return (
    <section className={`${card} overflow-hidden`}>
      <div className="flex flex-wrap justify-between gap-3 border-b border-line-soft px-4 py-3.5">
        <h2 className="text-lg font-semibold tracking-[-0.02em]">{line.label}</h2>
        <span className="font-mono text-[13px] text-muted">
          {line.headcount ?? "—"} × {oneHour ? "1 hour" : `${allocation(line.fte)} FTE`} · {period(line.start_date, line.end_date)}
          {" · "}{region ?? line.region_code ?? "Region missing"}{line.remote_ok && " (remote OK)"}
        </span>
        <div className="flex w-full flex-wrap gap-1.5">
          {line.skills.map((skill) => (
            <span key={skill.skill_id} className="rounded-md bg-line-soft px-2 py-1 text-xs font-medium text-ink-soft">
              {skillLabel(skill)}
            </span>
          ))}
        </div>
      </div>
      {!assignments.length && !line.uncovered.length && (
        <p className="px-4 py-3 text-[13px] text-muted">No active assignments.</p>
      )}
      <ul className="divide-y divide-line-soft text-sm">
        {assignments.map((item) => (
          <li key={item.assignment_id} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 px-4 py-3">
            <span>
              <strong className="font-semibold">{item.person.full_name}</strong> <span className="text-muted">· {item.person.city}</span>
              {item.status === "proposed"
                ? <span className="ml-2 rounded bg-proposed-bg px-1.5 py-0.5 text-xs text-proposed">Proposed</span>
                : <span className="ml-2 text-xs font-medium text-confirmed">Booked</span>}
            </span>
            <span className="font-mono text-[13px]">{period(item.start_date, item.end_date, false)} · {allocation(item.fte)} FTE</span>
          </li>
        ))}
      </ul>
      {staged && reviewGaps(request, line).map((gap) => (
        <p key={gap.start_date} className="bg-needs-info-bg px-4 py-3 text-sm text-needs-info">
          {gap.fte} FTE still open after confirmation · {period(gap.start_date, gap.end_date)}
        </p>
      ))}
      {gaps.length > 0 && (staged ? (
        <details className="space-y-2 border-t border-line-soft px-4 py-3 text-[13px] text-muted">
          <summary className="cursor-pointer">Open dates before confirmation</summary>
          {gaps}
        </details>
      ) : <div className="space-y-1 bg-needs-info-bg px-4 py-3 text-sm text-needs-info">{gaps}</div>)}
    </section>
  );
}

type Props = { userId: number; request: RequestDetail; regions: Region[] };

export default function RequestCoverage({ userId, request, regions }: Props) {
  const showGap = request.staffing.state === "partially_staffed"
    && request.status !== "cancelled" && request.status !== "needs_info"
    && request.lines.some((line) => line.uncovered.length > 0);

  return (
    <>
      {request.conflicts.length > 0 && (
        <section className="space-y-1 rounded-[15px] border border-conflict-line bg-conflict-bg px-4 py-3.5 text-conflict">
          <h2 className="font-semibold">Staffing conflicts</h2>
          {request.conflicts.map((item, index) => (
            <p key={index}>
              {item.person.full_name} · {period(item.start_date, item.end_date)} · {item.conflicting_request_title}
              {item.conflicting_line_label && item.conflicting_line_label !== item.conflicting_request_title && ` · ${item.conflicting_line_label}`}
            </p>
          ))}
        </section>
      )}
      {showGap && <Gap userId={userId} requestId={request.request_id} />}
      {request.lines.map((line) => (
        <CoverageLine key={line.line_id} request={request} line={line} region={regions.find((r) => r.region_code === line.region_code)?.name} />
      ))}
      {!request.lines.length && <p>No needs on this request.</p>}
    </>
  );
}
