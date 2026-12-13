import { useState } from "react";
import { api } from "../../api";
import type { DraftText, Region, RequestDetail, RequestLine, Staffing } from "../../types";
import { AiBadge, card, dateLabel, errorMessage, Spark, tableHeading, textButton } from "./RequestUi";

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
  // Partial work can cover many days without filling a single seat end to end.
  const days = staffing.state === "partially_staffed" && (!staffing.seats_filled || !staffing.seats_total);
  const filled = days ? staffing.covered_fte_days : staffing.seats_filled;
  const total = days ? staffing.demand_fte_days : staffing.seats_total;
  const names = { fully_staffed: "Fully staffed", partially_staffed: "Partially staffed", not_staffed: "Not staffed" };
  return (
    <span className="inline-flex items-center gap-2 text-xs text-ink-soft">
      <span aria-hidden="true" className="flex h-1.5 w-8 shrink-0 overflow-hidden rounded-xs bg-line-soft">
        <span className={staffing.state === "fully_staffed" ? "bg-confirmed" : "bg-leave"}
          style={{ width: total ? `${100 * filled / total}%` : 0 }} />
      </span>
      <span className="font-medium">{names[staffing.state]}</span>
      {total !== null && <span className="font-mono">· {filled} of {total} {days ? "FTE days" : total === 1 ? "seat" : "seats"}</span>}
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
            {explanation.ai && <AiBadge ai={explanation.ai} />}
            <span className="text-xs text-muted">Coverage calculated from confirmed assignments.</span>
          </>
        ) : (
          <>
            <p>Some work still needs coverage. Only confirmed assignments count.</p>
            <button disabled={loading} onClick={explain} className={`${textButton} inline-flex items-center gap-1.5`}>
              <Spark size={14} /> {loading ? "Explaining…" : "Explain gap"}
            </button>
            {error && <p role="alert" className="text-conflict">{error}</p>}
          </>
        )}
      </div>
    </section>
  );
}

function CoverageLine({ line, region }: { line: RequestLine; region?: string }) {
  const assignments = line.assignments.filter((item) => item.status !== "released");
  const oneHour = line.fte === 0.125 && line.start_date && line.start_date === line.end_date;
  return (
    <section className={`${card} overflow-hidden`}>
      <div className="flex flex-wrap justify-between gap-3 border-b border-line-soft px-4 py-3.5">
        <h2 className="text-lg font-semibold tracking-[-0.02em]">{line.label}</h2>
        <span className="font-mono text-[13px] text-muted">
          {line.headcount ?? "—"} × {oneHour ? "1 hour" : `${allocation(line.fte)} FTE`} · {period(line.start_date, line.end_date)}
          {" · "}{region ?? line.region_code ?? "Region missing"}{line.remote_ok && " (remote OK)"}
          {line.skills.map((skill) => <span key={skill.skill_id}> · {skill.name}{!skill.required && " (nice to have)"}</span>)}
        </span>
      </div>
      {!assignments.length && !line.uncovered.length ? (
        <p className="px-4 py-3 text-[13px] text-muted">No active assignments.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[480px] text-left">
            <thead className={tableHeading}>
              <tr><th className="w-[44%]">Person</th><th>Period</th><th className="text-right">FTE</th></tr>
            </thead>
            <tbody className="divide-y divide-line-soft [&_td]:px-4 [&_td]:py-2.5 [&_td]:font-mono [&_th]:px-4 [&_th]:py-2.5 [&_th]:font-medium">
              {assignments.map((item) => (
                <tr key={item.assignment_id}>
                  <th scope="row">
                    {item.person.full_name} <span className="font-normal text-muted">· {item.person.city}</span>
                    {item.status === "proposed" && <span className="ml-2 rounded-sm bg-proposed-bg px-1.5 py-0.5 text-xs text-proposed">Proposed</span>}
                  </th>
                  <td>{period(item.start_date, item.end_date, false)}</td>
                  <td className="text-right">{allocation(item.fte)}</td>
                </tr>
              ))}
              {line.uncovered.map((gap, index) => (
                <tr key={index} className="bg-[#fffaea]">
                  <th scope="row" className="text-needs-info">ⓘ Not covered</th>
                  <td>{period(gap.start_date, gap.end_date, false)}</td>
                  <td className="text-right">{allocation(gap.fte)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

type Props = { userId: number; request: RequestDetail; regions: Region[] };

export default function RequestCoverage({ userId, request, regions }: Props) {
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
      {request.status !== "cancelled" && request.status !== "needs_info" && request.lines.some((line) => line.uncovered.length > 0) && (
        <Gap userId={userId} requestId={request.request_id} />
      )}
      {request.lines.map((line) => (
        <CoverageLine key={line.line_id} line={line} region={regions.find((r) => r.region_code === line.region_code)?.name} />
      ))}
      {!request.lines.length && <p>No needs on this request.</p>}
    </>
  );
}
