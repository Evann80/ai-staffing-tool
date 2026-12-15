import { useState } from "react";
import { api } from "../../api";
import { skillLabel, staffingLabel } from "../../layout/format";
import { Avatar } from "../../layout/icons";
import type { DraftText, Region, RequestDetail, RequestLine, Staffing } from "../../types";
import { ConcessionDecision } from "./Concession";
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
        <span aria-hidden="true" className="flex h-1.5 w-8 shrink-0 overflow-hidden rounded-full bg-subtle">
          <span className={staffing.state === "fully_staffed" ? "bg-confirmed" : "bg-leave"}
            style={{ width: `${Math.min(100, (100 * filled) / total)}%` }} />
        </span>
      )}
      <span className="font-medium">{names[staffing.state]}</span>
      {(days || total !== null) && <span className="font-mono text-muted">· {staffingLabel(staffing)}</span>}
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
    <section className="flex items-start gap-3 rounded-xl border border-[#f2dc8c] bg-[#fffaeb] px-4 py-3 text-xs sm:text-sm">
      <span className="text-needs-info" aria-hidden="true">ⓘ</span>
      <div className="flex flex-1 flex-wrap items-center justify-between gap-2">
        {explanation ? (
          <>
            <p className="text-ink-soft">{explanation.text}</p>
            <span className="text-xs text-muted">Calculated from confirmed bookings.</span>
          </>
        ) : (
          <>
            <p className="text-needs-info">Some work still needs coverage. Only confirmed bookings count.</p>
            <button type="button" disabled={loading} onClick={explain} className={textButton + " text-xs"}>
              {loading ? "Explaining…" : "Explain gap"}
            </button>
            {error && <p role="alert" className="text-conflict">{error}</p>}
          </>
        )}
      </div>
    </section>
  );
}

type LineProps = { line: RequestLine; region?: string; userId: number; onChanged: () => void };

function CoverageLine({ line, region, userId, onChanged }: LineProps) {
  const confirmed = line.assignments.filter((item) => item.status === "confirmed");
  const proposed = line.assignments.filter((item) => item.status === "proposed");
  // Show confirmed bookings primarily; clearly separate any in-review draft changes.
  const shown = confirmed.length ? confirmed : proposed;
  // Bookings that no longer fit a revised need are also waiting for staffing.
  const pendingReview = proposed.length > 0 || line.outdated_bookings;
  const oneHour = line.fte === 0.125 && line.start_date && line.start_date === line.end_date;

  return (
    <section className={`${card} overflow-hidden`}>
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line-soft px-5 py-3.5">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-[15px] font-semibold tracking-tight">{line.label}</h2>
            {pendingReview ? (
              <span className="rounded-full bg-proposed-bg px-2.5 py-0.5 text-xs font-semibold text-proposed">
                {confirmed.length ? "Update in staffing review" : "In staffing review"}
              </span>
            ) : confirmed.length > 0 ? (
              <span className="rounded-full bg-confirmed-bg px-2.5 py-0.5 text-xs font-semibold text-confirmed">Booked</span>
            ) : (
              <span className="rounded-full bg-subtle px-2.5 py-0.5 text-xs font-semibold text-muted">Open</span>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
            <span className="font-mono">
              {line.headcount ?? "—"} × {oneHour ? "1 hour" : `${allocation(line.fte)} FTE`} · {period(line.start_date, line.end_date)} · {region ?? line.region_code ?? "Region missing"}
              {line.remote_ok ? " · Remote OK" : " · On site"}
            </span>
          </div>
          {line.skills.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {line.skills.map((skill) => (
                <span key={skill.skill_id} className="rounded-md bg-subtle px-2 py-0.5 text-[11px] font-medium text-ink-soft">
                  {skillLabel(skill)}
                </span>
              ))}
            </div>
          )}
        </div>
      </div>

      {line.concession && (
        <ConcessionDecision userId={userId} concession={line.concession} line={line} onChanged={onChanged} />
      )}

      {!shown.length && !line.uncovered.length ? (
        <p className="px-5 py-3.5 text-xs text-muted">No active bookings yet.</p>
      ) : (
        <div className="divide-y divide-line-soft">
          {shown.map((item) => (
            <div key={item.assignment_id} className="flex flex-wrap items-center justify-between gap-2 px-5 py-3 text-sm">
              <div className="flex items-center gap-2.5">
                <Avatar name={item.person.full_name} tone={item.status === "proposed" ? "lilac" : "blue"} />
                <div>
                  <div className="font-semibold">{item.person.full_name}</div>
                  <div className="text-xs text-muted">{item.person.city}</div>
                </div>
              </div>
              <div className="flex items-center gap-2.5">
                <span className={`text-xs font-medium ${item.status === "confirmed" ? "text-confirmed" : "text-proposed"}`}>
                  {item.status === "confirmed" ? "Booked" : "In draft"}
                </span>
                <span className="font-mono text-xs text-ink-soft">
                  {period(item.start_date, item.end_date, false)} · {allocation(item.fte)} FTE
                </span>
              </div>
            </div>
          ))}
          {line.uncovered.map((gap, index) => (
            <div key={index} className="flex flex-wrap items-center justify-between gap-2 bg-[#fffaeb] px-5 py-2.5 text-xs text-needs-info">
              <span className="font-semibold">Open gap</span>
              <span className="font-mono">{period(gap.start_date, gap.end_date, false)} · {allocation(gap.fte)} FTE</span>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

type Props = { userId: number; request: RequestDetail; regions: Region[]; onChanged: () => void };

export default function RequestCoverage({ userId, request, regions, onChanged }: Props) {
  const showGap = request.staffing.state === "partially_staffed"
    && request.status !== "cancelled" && request.status !== "needs_info"
    && request.lines.some((line) => line.uncovered.length > 0);

  return (
    <div className="space-y-4">
      {request.conflicts.length > 0 && (
        <section className="space-y-1 rounded-xl border border-conflict-line bg-conflict-bg px-4 py-3 text-xs text-conflict sm:text-sm">
          <h2 className="font-semibold">Scheduling conflicts under staffing review</h2>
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
        <CoverageLine key={line.line_id} line={line} userId={userId} onChanged={onChanged}
          region={regions.find((r) => r.region_code === line.region_code)?.name} />
      ))}
      {!request.lines.length && <p className="text-sm text-muted">No needs on this request.</p>}
    </div>
  );
}
