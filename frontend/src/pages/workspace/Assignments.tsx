import type { Conflict, ConflictFixDraft, LineAssignment, RequestDetail } from "../../types";
import {
  type Actions, AiBadge, card, Failure, heading, label, link, period,
  primary, secondary, table, tableHeader, useDraft,
} from "./common";
import { Person } from "./Person";

type Props = Actions & {
  request: RequestDetail;
  seeCandidates: (lineId: number, conflict: Conflict) => void;
};

function SuggestedFix({ userId, request, save }: Omit<Props, "seeCandidates">) {
  const { data, error, loading, generate } = useDraft<ConflictFixDraft>(
    userId, `/requests/${request.request_id}/conflict-fix`,
  );

  return (
    <section className="space-y-3 rounded-md border border-[#ffdccf] bg-surface p-[18px]">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className={heading}>Suggested fix</h2>
        {data?.ai && <AiBadge ai={data.ai} />}
        <button className={data ? link : primary} disabled={loading} onClick={generate}>
          {loading ? "Checking replacements…" : data ? "Refresh fix" : "Suggest a fix"}
        </button>
      </div>
      {error && <Failure error={error} />}
      {data && (
        <>
          <ul className="space-y-1.5 font-mono">
            {data.changes.map((change, index) => (
              <li key={index}>
                {label(change.action)} <Person userId={userId} person={change.person} /> · {change.person.city}
                {" · "}{period(change, true)} · {change.fte} FTE
              </li>
            ))}
          </ul>
          {!data.changes.length && <p>No fix available. Review candidates for the affected dates.</p>}
          <p className="text-ink-soft">{data.rationale}</p>
          <div className="flex flex-wrap items-center gap-3">
            <button
              className={primary}
              disabled={!data.changes.length}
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
        </>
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

export function Assignments({ request, userId, save, seeCandidates }: Props) {
  const rows = assignmentRows(request);
  const proposed = request.status === "proposed";
  const blocked = request.conflicts.length > 0;
  if (!rows.length && !proposed && !blocked) return null;

  return (
    <>
      <section className={card + " overflow-hidden"}>
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line-soft px-4 py-3.5">
          <h2 className={heading}>Assignments across all lines</h2>
          {proposed && (
            <button
              className={primary}
              disabled={blocked}
              onClick={() => save(`/requests/${request.request_id}/confirm`, {}, "Staffing confirmed.")}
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
                  <th className="w-1/4">Person · line</th>
                  <th className="w-[30%]">Confirmed</th>
                  <th>Proposed</th>
                </tr>
              </thead>
              <tbody>
                {rows.map(({ line, person, items, conflicts }) => (
                  <tr key={`${line.line_id}-${person.person_id}`} className={conflicts.length ? "bg-conflict-bg" : ""}>
                    <td>
                      <div className="font-semibold"><Person person={person} userId={userId} /></div>
                      <p className="text-[13px] text-muted">{person.city} · {line.label}</p>
                    </td>
                    <td><Dates items={items.filter((item) => item.status === "confirmed")} /></td>
                    <td>
                      <Dates items={items.filter((item) => item.status === "proposed")} />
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
      {blocked && request.status !== "cancelled" && <SuggestedFix userId={userId} request={request} save={save} />}
    </>
  );
}
