import { useEffect } from "react";
import { useApi } from "../../layout/useApi";
import { Avatar } from "../../layout/icons";
import type { Conflict, ConflictFixDraft, LineAssignment, RequestDetail } from "../../types";
import {
  type Actions, card, Failure, heading, label, link, period,
  primary, secondary, table, tableHeader,
} from "./common";
import { Person } from "./Person";

type Props = Actions & {
  request: RequestDetail;
  seeCandidates: (lineId: number, conflict: Conflict) => void;
};

const fixIssues = {
  unavailable: "No single replacement covers these dates. Compare candidates below or retry when availability changes.",
  stale: "Availability changed. Search again to check who can cover these dates.",
  failed: "The replacement search was interrupted. Try again.",
};

type FixPreview = ConflictFixDraft | "generating" | keyof typeof fixIssues | null;

function SuggestedFix({ userId, request, save }: Omit<Props, "seeCandidates">) {
  const path = `/requests/${request.request_id}/conflict-fix`;
  const { data: preview, error, loading, retry } = useApi<FixPreview>(userId, path);
  useEffect(() => {
    if (preview !== "generating") return;
    const timer = window.setTimeout(retry, 1000);
    return () => window.clearTimeout(timer);
  }, [preview, retry]);

  // A second manager may have resolved the first conflict between the two reads.
  const conflict = request.conflicts[0];
  const draft = typeof preview === "object" ? preview : null;
  const gap = draft?.changes.find((change) => change.action === "end");
  const data = gap && gap.assignment_id === conflict.assignment_id &&
    gap.start_date === conflict.start_date && gap.end_date === conflict.end_date ? draft : null;
  const issue = typeof preview === "string" && preview !== "generating" ? fixIssues[preview] : null;
  const reason = conflict.conflicting_request_title === "Time off" && conflict.conflicting_request_id == null
    ? "is on leave" : conflict.conflicting_request_id == null ? "is unavailable" : "is double-booked";
  const replacement = data?.changes.find((change) => change.action === "add");

  return (
    <section className="space-y-4 rounded-[15px] border border-conflict-line bg-conflict-bg p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold tracking-[-0.02em] text-conflict">
            {conflict.person.full_name} {reason} · <span className="font-mono text-base">{period(conflict, true)}</span>
          </h2>
          <p className="mt-1 text-sm">
            Cover these dates before confirming the revised plan.
            {request.conflicts.length > 1 && ` ${request.conflicts.length - 1} more to review below.`}
          </p>
        </div>
        {(loading || preview === "generating") && <span role="status">Checking replacements…</span>}
        {(issue || preview === null) && (
          <button className={primary} onClick={() => save(path, {}, "Replacement found. Review the suggested fix.")}>
            {issue ? "Retry search" : "Suggest a fix"}
          </button>
        )}
      </div>
      {error && <Failure error={error} retry={retry} />}
      {issue && <p role="status" className="text-sm">{issue}</p>}
      {draft && !data && <p role="status">The conflict changed. Refresh the request to review it.</p>}
      {data && (
        <div className="surface space-y-3 p-4">
          {replacement && <h3 className="font-semibold">{replacement.person.full_name} can cover {period(replacement, true)}</h3>}
          <ul className="space-y-1.5 text-sm">
            {data.changes.map((change, index) => (
              <li key={index}>
                {label(change.action)} <Person userId={userId} person={change.person} range={change} /> · {change.person.city}
                {" · "}<span className="font-mono">{period(change, true)} · {change.fte} FTE</span>
              </li>
            ))}
          </ul>
          <p className="text-ink-soft">{data.rationale}</p>
          <div className="flex flex-wrap items-center gap-3">
            <button
              className={primary}
              onClick={() => save(`/proposals/${data.proposal_id}/apply`, {}, "Fix proposed. Review the assignments before confirming.")}
            >
              Propose this fix
            </button>
            <button
              className={secondary}
              onClick={() => save(`/proposals/${data.proposal_id}/reject`, {}, "Fix dismissed. Assignments are unchanged.")}
            >
              Dismiss
            </button>
          </div>
        </div>
      )}
    </section>
  );
}

function ConflictReason({ conflict }: { conflict: Conflict }) {
  const { conflicting_request_id, conflicting_request_title, conflicting_line_label } = conflict;
  return (
    <span className="text-conflict">
      {conflicting_request_id == null ? "Unavailable" : "Double-booked"}
      {conflicting_request_title && ` · ${conflicting_request_title}`}
      {conflicting_line_label && conflicting_line_label !== conflicting_request_title && ` · ${conflicting_line_label}`}
      {" · "}{period(conflict, true)}
    </span>
  );
}

// Keep a person's original dates next to their proposal, separately for each line.
function assignmentRows(request: RequestDetail) {
  return request.lines.flatMap((line) => {
    const people = new Map<number, LineAssignment[]>();
    for (const item of line.assignments) {
      if (item.status === "released") continue;
      const id = item.person.person_id;
      const items = people.get(id) ?? [];
      items.push(item);
      people.set(id, items);
    }
    return [...people.values()].map((items) => ({
      line,
      person: items[0].person,
      items,
      conflicts: request.conflicts.filter((c) => items.some((item) => item.assignment_id === c.assignment_id)),
    }));
  });
}

function Dates({ items }: { items: LineAssignment[] }) {
  if (!items.length) return <span className="text-muted">—</span>;
  return items.map((item) => (
    <p key={item.assignment_id} className="font-mono text-[13px]">
      {period(item, true)} · <span className="whitespace-nowrap">{item.fte} FTE</span>
    </p>
  ));
}

function ConfirmationCoverage({ request }: { request: RequestDetail }) {
  const { staffing, confirmation_coverage: projection } = request;
  if (!projection) return null;

  return (
    <p id="confirmation-coverage" className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-[13px]">
      <span className="text-muted">
        Now <span className="font-mono">{staffing.covered_fte_days} / {staffing.demand_fte_days} FTE-days</span>
      </span>
      <span className="font-medium">
        After confirmation <span className="font-mono">{projection.covered_fte_days} / {staffing.demand_fte_days} FTE-days</span>
      </span>
      {projection.remaining_fte_days > 0
        ? <span className="rounded-md bg-needs-info-bg px-2 py-1 font-medium text-needs-info">
            {projection.remaining_fte_days} FTE-days still open
          </span>
        : <span className="rounded-md bg-confirmed-bg px-2 py-1 font-medium text-confirmed">Fully covered</span>}
    </p>
  );
}

export function Assignments({ request, userId, save, seeCandidates }: Props) {
  const rows = assignmentRows(request);
  const proposed = request.status === "proposed";
  const blocked = request.conflicts.length > 0;
  if (!rows.length && !proposed && !blocked) return null;

  return (
    <>
      {blocked && request.status !== "cancelled" && <SuggestedFix userId={userId} request={request} save={save} />}
      <section className={card + " overflow-hidden"}>
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line-soft px-4 py-3.5">
          <div>
            <h2 className={heading}>Review assignments</h2>
            <ConfirmationCoverage request={request} />
          </div>
          {proposed && (
            <button
              className={primary}
              aria-describedby={request.confirmation_coverage ? "confirmation-coverage" : undefined}
              disabled={blocked || request.event_id === null}
              onClick={() => save(
                `/requests/${request.request_id}/confirm`, { event_id: request.event_id }, "Staffing confirmed.",
              )}
            >
              Confirm staffing
            </button>
          )}
        </div>
        {rows.length > 0 && (
          <div className="overflow-x-auto">
            <table className={table + " min-w-[700px]"}>
              <thead className={tableHeader}>
                <tr>
                  <th className="w-[32%]">Person · line</th>
                  <th className="w-[30%]">Confirmed</th>
                  <th>Proposed</th>
                </tr>
              </thead>
              <tbody>
                {rows.map(({ line, person, items, conflicts }) => (
                  <tr key={`${line.line_id}-${person.person_id}`} className={conflicts.length ? "bg-conflict-bg" : ""}>
                    <td>
                      <div className="flex items-center gap-3">
                        <Avatar name={person.full_name} tone={conflicts.length ? "peach" : "blue"} />
                        <div>
                          <div className="font-semibold"><Person person={person} userId={userId} range={line} /></div>
                          <p className="text-[13px] text-muted">{person.city} · {line.label}</p>
                        </div>
                      </div>
                    </td>
                    <td><Dates items={items.filter((item) => item.status === "confirmed")} /></td>
                    <td>
                      {proposed && !line.assignments.some((item) => item.status === "proposed")
                        ? <span className="text-sm text-muted">Unchanged</span>
                        : <Dates items={items.filter((item) => item.status === "proposed")} />}
                      {conflicts.map((conflict, index) => (
                        <div key={index} className="mt-1 text-[13px]">
                          <ConflictReason conflict={conflict} />
                          <div>
                            <button className={link} onClick={() => seeCandidates(line.line_id, conflict)}>
                              See other candidates
                            </button>
                          </div>
                        </div>
                      ))}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {blocked && (
          <div className="border-t border-conflict-line bg-conflict-bg px-4 py-3 text-[13px] text-conflict">
            {request.conflicts.filter((c) => !rows.some((row) => row.conflicts.includes(c))).map((conflict, index) => (
              <p key={index}>{conflict.person.full_name} · <ConflictReason conflict={conflict} /></p>
            ))}
            Resolve conflicts before confirming. Use a fix for the affected dates or replace a full line below.
          </div>
        )}
        {proposed && !blocked && (
          <p className="border-t border-line-soft px-4 py-3 text-[13px] text-muted">
            Confirmation applies to all proposed assignments. Only confirmed work counts toward coverage.
          </p>
        )}
      </section>
    </>
  );
}
