import { useEffect } from "react";
import { useApi } from "../../layout/useApi";
import { Avatar } from "../../layout/icons";
import type { Conflict, ConflictFixDraft, LineAssignment, RequestDetail, RequestLine } from "../../types";
import {
  type Actions, coverage, Failure, label, link, period, primary, secondary, volume,
} from "./common";
import { hasProposal, plannedPeople, reviewGaps, reviewRows } from "./plan";
import { Person } from "./Person";

type Props = Actions & {
  request: RequestDetail;
  choose: (lineId: number) => void;
  seeCandidates: (lineId: number, conflict: Conflict) => void;
};

const fixIssues = {
  unavailable: "No single replacement covers these dates. Compare candidates below or retry when availability changes.",
  stale: "Availability changed. Search again to check who can cover these dates.",
  failed: "The replacement search was interrupted. Try again.",
};

type FixPreview = ConflictFixDraft | "generating" | keyof typeof fixIssues | null;

function SuggestedFix({ userId, request, save }: Actions & { request: RequestDetail }) {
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
              onClick={() => save(`/proposals/${data.proposal_id}/apply`, {}, "Fix added to the proposal. Review the revised team before booking.")}
            >
              Add fix to proposal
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

function Dates({ items }: { items: LineAssignment[] }) {
  return items.map((item) => (
    <p key={item.assignment_id} className="font-mono text-[13px]">
      {period(item, true)} · <span className="whitespace-nowrap">{item.fte} FTE</span>
    </p>
  ));
}

function ReviewNeed({ line, userId, request, choose, seeCandidates }: Omit<Props, "save"> & { line: RequestLine }) {
  const rows = reviewRows(line);
  const staged = hasProposal(line);
  const gaps = reviewGaps(request, line);
  const revising = request.status === "proposed";
  const who = line.headcount === 1 && plannedPeople(line).names.length <= 1 ? "person" : "team";
  const label = staged ? "Proposed" : !rows.length ? "Open" : revising ? "Unchanged"
    : gaps.length ? "Partially booked" : "Booked";
  const tone = staged ? "text-proposed" : rows.length ? "text-confirmed" : "text-needs-info";
  return (
    <section className="surface overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
        <div>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <h3 className="text-base font-semibold">{line.label}</h3>
            <span className={`text-[13px] font-medium ${tone}`}>{label}</span>
          </div>
          <p className="mt-1 text-[13px] text-muted">{volume(line)} · {period(line, true)}</p>
        </div>
        {request.status !== "cancelled" && (
          <button className={link} onClick={() => choose(line.line_id)}>
            {rows.length ? "Change" : "Choose"} {who}<span className="sr-only"> for {line.label}</span> →
          </button>
        )}
      </div>
      {rows.map(({ person, current, proposed }) => {
        const conflicts = request.conflicts.filter((c) =>
          [...current, ...proposed].some((item) => item.assignment_id === c.assignment_id));
        return (
          <div key={person.person_id} className={`flex flex-wrap items-center justify-between gap-x-5 gap-y-2 border-t border-line-soft px-5 py-3 ${conflicts.length ? "bg-conflict-bg" : ""}`}>
            <div className="flex items-center gap-2.5">
              <Avatar name={person.full_name} tone={conflicts.length ? "peach" : "blue"} />
              <div>
                <div className="text-sm font-semibold"><Person person={person} userId={userId} range={line} /></div>
                <p className="text-xs text-muted">{person.city}</p>
              </div>
            </div>
            <div className="sm:text-right">
              {staged && current.length > 0 && (
                <div className="mb-1 flex flex-wrap items-center gap-2 text-xs text-muted sm:justify-end">
                  Booked now <div><Dates items={current} /></div>
                </div>
              )}
              {staged && !proposed.length ? <span className="text-sm text-conflict">Removed on confirmation</span> : (
                <div className="flex flex-wrap items-center gap-2 text-xs sm:justify-end">
                  {staged && current.length > 0 && <span className="text-proposed">After</span>}
                  <div><Dates items={staged ? proposed : current} /></div>
                </div>
              )}
            </div>
            {conflicts.map((conflict, index) => (
              <div key={index} className="flex w-full flex-wrap justify-between gap-2 text-[13px]">
                <ConflictReason conflict={conflict} />
                <button className={link} onClick={() => seeCandidates(line.line_id, conflict)}>See other candidates</button>
              </div>
            ))}
          </div>
        );
      })}
      {gaps.length > 0 && (
        <div className="space-y-1 bg-needs-info-bg px-5 py-3 text-[13px] text-needs-info">
          {gaps.map((gap) => (
            <p key={gap.start_date}>
              <strong className="font-semibold">{gap.fte} FTE {request.confirmation_coverage ? "still open after confirmation" : "open"}</strong>
              {" · "}{period(gap, true)}
            </p>
          ))}
        </div>
      )}
    </section>
  );
}

function Confirm({ request, save }: Pick<Props, "request" | "save">) {
  const { staffing, confirmation_coverage: projection } = request;
  const blocked = request.conflicts.length > 0;
  const partial = !!projection?.remaining_fte_days;
  const outsideContract = request.contract_warnings.length > 0;
  return (
    <section className="surface flex flex-wrap items-center justify-between gap-4 p-5">
      {outsideContract && (
        <p className="w-full text-[13px] font-medium text-needs-info">
          Some work falls <a className="underline underline-offset-2" href="#contract-notice">outside the contract period</a>.
          Confirming staffing won’t change the contract.
        </p>
      )}
      <div id="confirmation-coverage" className="space-y-1.5 text-sm">
        {projection && (
          <>
            <p className="font-semibold">
              After confirmation · {projection.covered_fte_days} of {staffing.demand_fte_days} FTE-days
            </p>
            <p className="text-muted">
              {staffing.covered_fte_days} booked now · {partial
                ? <span className="font-medium text-needs-info">{projection.remaining_fte_days} FTE-days will stay open</span>
                : <span className="font-medium text-confirmed">Full coverage</span>}
            </p>
          </>
        )}
        {!blocked && !projection && <p>Choose a team before confirming this plan.</p>}
        {blocked && <p className="font-medium text-conflict">Resolve conflicts before confirming.</p>}
      </div>
      <button className={primary + " max-sm:w-full"}
        aria-describedby={outsideContract ? "confirmation-coverage contract-notice" : "confirmation-coverage"}
        disabled={blocked || request.event_id === null || !projection}
        onClick={() => save(
          `/requests/${request.request_id}/confirm`, { event_id: request.event_id },
          partial ? "Staffing confirmed. The remaining work is listed in Open seats." : "Staffing confirmed. All needs are covered.",
        )}>
        {partial ? "Confirm partial staffing" : "Confirm staffing"}
      </button>
    </section>
  );
}

export function Assignments({ request, userId, save, ...actions }: Props) {
  const reviewing = request.status === "proposed";
  if (request.status === "cancelled") return <p>This request has been cancelled.</p>;
  return (
    <div className="space-y-4">
      {request.conflicts.length > 0 && <SuggestedFix userId={userId} request={request} save={save} />}
      <div>
        <h2 className="section-title">{reviewing ? "Review & confirm" : "Booked team"}</h2>
        <p className="mt-1 text-sm text-muted">
          {reviewing ? "Confirming books all proposed assignments together. They replace previous bookings for the same need."
            : `${coverage(request.staffing)} covered. Choose a need to change its team.`}
        </p>
      </div>
      {request.lines.map((line) => (
        <ReviewNeed key={line.line_id} request={request} userId={userId} line={line} {...actions} />
      ))}
      {reviewing && <Confirm request={request} save={save} />}
    </div>
  );
}
