import { useEffect, useState } from "react";
import { Collapse, ToggleSwitch } from "../../layout/Controls";
import { levels } from "../../layout/format";
import { Avatar } from "../../layout/icons";
import { useApi } from "../../layout/useApi";
import type { CandidateList, Conflict, ConflictFixDraft, Event, FieldChange, RequestDetail, RequestLine } from "../../types";
import { type Actions, AiBadge, day, Failure, period, primary, secondary, volume } from "./common";
import { Person } from "./Person";
import { awaitsRelease, axisTicks, hasDraft, mergeContiguous, needState } from "./plan";

type Props = Actions & {
  request: RequestDetail;
  line: RequestLine;
  today: string;
  change?: Event;
  selectLine: (lineId: number) => void;
  replacingTeam: boolean;
  onToggleReplace: () => void;
};

const fixIssues = {
  unavailable: "No single replacement covers these dates. Use “Replace manually” or replace the full team.",
  stale: "Availability changed. Retry search to check who can cover these dates.",
  failed: "The replacement search was interrupted. Try again.",
};

type FixPreview = ConflictFixDraft | "generating" | keyof typeof fixIssues | null;

const PALETTE = [
  { bg: "#eef4fc", border: "#c4d9f8", accent: "#2f66c4" },
  { bg: "#fef5ea", border: "#f5d4a6", accent: "#c76b12" },
  { bg: "#ebf7f2", border: "#b7e1cf", accent: "#187958" },
  { bg: "#f6f0fc", border: "#d7bff0", accent: "#7e4fb3" },
];

function fieldValue(value: string | null) {
  if (value && /^\d{4}-\d{2}-\d{2}$/.test(value)) return day(value, true);
  return value ?? "—";
}

function spanPercent(line: RequestLine, startIso: string, endIso: string) {
  if (!line.start_date || !line.end_date || line.start_date >= line.end_date) return { left: 0, width: 100 };
  const dayMs = 86_400_000;
  const origin = Date.parse(line.start_date);
  const total = Date.parse(line.end_date) + dayMs - origin;
  const from = Math.max(0, Date.parse(startIso) - origin);
  const until = Math.min(total, Date.parse(endIso) + dayMs - origin);
  return { left: (100 * from) / total, width: Math.max(4, (100 * (until - from)) / total) };
}

function ConflictInlineResolver({
  userId, request, line, conflict, save,
}: Actions & { request: RequestDetail; line: RequestLine; conflict: Conflict }) {
  const path = `/requests/${request.request_id}/conflict-fix`;
  const { data: preview, error, loading, retry } = useApi<FixPreview>(userId, path);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [includeRemote, setIncludeRemote] = useState(false);
  const remote = includeRemote && !line.remote_ok;

  useEffect(() => {
    if (preview !== "generating") return;
    const timer = window.setTimeout(retry, 1000);
    return () => window.clearTimeout(timer);
  }, [preview, retry]);

  const candPath = pickerOpen
    ? `/lines/${line.line_id}/candidates?include_remote=${remote}&start=${conflict.start_date}&end=${conflict.end_date}`
    : null;
  const candidates = useApi<CandidateList>(userId, candPath);

  const draft = typeof preview === "object" ? preview : null;
  const gap = draft?.changes.find((c) => c.action === "end");
  const data = gap && gap.assignment_id === conflict.assignment_id
    && gap.start_date === conflict.start_date && gap.end_date === conflict.end_date ? draft : null;
  const replacement = data?.changes.find((c) => c.action === "add");
  const issue = typeof preview === "string" && preview !== "generating" ? fixIssues[preview] : null;

  // Exclude people already assigned to another proposed seat overlapping the conflict window
  const busyIds = new Set(
    line.assignments
      .filter((a) => a.status === "proposed" && a.start_date <= conflict.end_date && a.end_date >= conflict.start_date)
      .map((a) => a.person.person_id),
  );
  const eligible = (candidates.data?.candidates ?? []).filter(
    (c) => !busyIds.has(c.person.person_id) && c.free_days >= c.total_days && c.total_days > 0,
  );

  return (
    <div className="space-y-3 rounded-xl border border-conflict-line bg-surface p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          {data && replacement ? (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <span className="rounded-md bg-confirmed-bg px-2 py-0.5 font-mono text-[10px] font-bold uppercase tracking-wider text-confirmed">
                  Recommended fix
                </span>
                <span className="text-sm font-semibold">
                  {replacement.person.full_name} can cover {period(replacement, true)}
                </span>
                {data.ai && <AiBadge ai={data.ai} />}
              </div>
              <ul className="list-disc space-y-0.5 pl-4 text-xs text-ink-soft">
                <li>
                  <strong>Remove {conflict.person.full_name}</strong> on{" "}
                  <span className="font-mono">{period(conflict, true)}</span> (keeps non-conflicting days).
                </li>
                <li>
                  <strong>Assign {replacement.person.full_name}</strong> for{" "}
                  <span className="font-mono">{period(replacement, true)} · {replacement.fte} FTE</span>.
                </li>
              </ul>
              <p className="text-xs text-muted">{data.rationale}</p>
              {data.evidence && data.evidence.length > 0 && (
                <div className="mt-1.5 rounded-lg border border-line-soft bg-page px-3 py-2 text-xs text-ink-soft">
                  {data.evidence.map((ev, i) => (
                    <p key={i} className="italic">
                      “{ev.quote}”
                    </p>
                  ))}
                </div>
              )}
            </>
          ) : (
            <div className="space-y-1">
              <div className="text-sm font-semibold text-conflict">
                Cover {period(conflict, true)} before confirming
              </div>
              {(loading || preview === "generating") && <p className="text-xs text-muted">Checking eligible replacements…</p>}
              {issue && <p className="text-xs text-ink-soft">{issue}</p>}
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {data ? (
            <button
              type="button"
              className={primary + " min-h-0 px-3.5 py-2 text-xs"}
              onClick={() => save(
                `/proposals/${data.proposal_id}/apply`,
                {},
                `${replacement?.person.full_name ?? "Replacement"} staged for ${period(conflict, true)}. Review and confirm bookings.`,
              )}
            >
              Apply suggested fix
            </button>
          ) : (issue || preview === null) && (
            <button
              type="button"
              className={primary + " min-h-0 px-3.5 py-2 text-xs"}
              onClick={() => save(path, {}, "Replacement ready. Review the suggested fix.")}
            >
              {issue ? "Retry search" : "Suggest a fix"}
            </button>
          )}
          <button
            type="button"
            className={secondary + " min-h-0 px-3 py-2 text-xs"}
            onClick={() => setPickerOpen(!pickerOpen)}
          >
            {pickerOpen ? "Hide manual picker" : `Replace ${period(conflict)} manually`}
          </button>
        </div>
      </div>

      {error && <Failure error={error} retry={retry} />}

      {/* Smooth 60fps Accordion: Manual Replacement Picker for the exact conflict window! */}
      <Collapse open={pickerOpen}>
        <div className="space-y-2.5 border-t border-line-soft pt-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs font-semibold text-ink">
              Available replacements · {period(conflict, true)}
              {candidates.data && ` (${candidates.data.working_days} working days)`}
            </span>
            {!line.remote_ok && (
              <ToggleSwitch checked={remote} onChange={setIncludeRemote} label="Include remote" />
            )}
          </div>

          {remote && (
            <p role="status" className="rounded-lg bg-needs-info-bg px-3 py-2 text-xs text-needs-info">
              <strong className="font-semibold">Preview only.</strong> This need is on site. {request.account_lead.full_name} must allow remote work first, using Change plan.
            </p>
          )}

          {candidates.error ? (
            <Failure error={candidates.error} retry={candidates.retry} />
          ) : candidates.loading ? (
            <p className="text-xs text-muted">Checking daily availability for this window…</p>
          ) : !eligible.length ? (
            <p className="rounded-lg bg-page p-3 text-xs text-muted">
              No single candidate covers every day of {period(conflict, true)}.
              {!remote && !line.remote_ok && " Try turning on “Include remote” or replace the full team."}
            </p>
          ) : (
            <div className="divide-y divide-line-soft overflow-hidden rounded-xl border border-line bg-surface">
              {eligible.slice(0, 6).map((c) => (
                <div key={c.person.person_id} className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-xs">
                  <div className="flex items-center gap-2.5">
                    <Avatar small name={c.person.full_name} tone="blue" />
                    <div>
                      <Person userId={userId} person={c.person} range={conflict} className="font-semibold text-action hover:underline" />
                      <span className="ml-1.5 rounded bg-confirmed-bg px-1.5 py-0.5 text-[10px] font-semibold text-confirmed">
                        {c.free_days}/{c.total_days}d free
                      </span>
                      <div className="text-[11px] text-muted">
                        {c.person.city} · {c.skill_matches.map((s) => `${s.name} ${levels[s.level]}`).join(", ")}
                      </div>
                    </div>
                  </div>
                  <button
                    type="button"
                    disabled={request.event_id === null || remote}
                    onClick={() => save(
                      `/requests/${request.request_id}/conflicts/replace`,
                      {
                        event_id: request.event_id,
                        assignment_id: conflict.assignment_id,
                        start_date: conflict.start_date,
                        end_date: conflict.end_date,
                        person_id: c.person.person_id,
                      },
                      `${c.person.full_name} staged for ${period(conflict, true)}. Review and confirm bookings.`,
                    )}
                    className="btn btn-secondary min-h-0 px-3 py-1.5 text-xs text-action"
                  >
                    Assign for {period(conflict)}
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      </Collapse>
    </div>
  );
}

function ChangeSummaryCard({ change, today, request }: { change?: Event; today: string; request: RequestDetail }) {
  if (!change) return null;
  const unchangedCount = request.lines.filter((l) => !hasDraft(l) && !l.outdated_bookings && l.staffing.state !== "not_staffed").length;
  return (
    <section className="surface space-y-3 p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <span aria-hidden="true" className="grid size-8 shrink-0 place-items-center rounded-lg bg-action-tint text-sm font-bold text-action">⇄</span>
          <div>
            <h2 className="text-sm font-semibold">
              Plan changed{change.actor && ` by ${change.actor.full_name}`}
            </h2>
            <p className="font-mono text-xs text-muted">
              {change.at.slice(0, 10) === today ? "Today" : day(change.at, true)} · {change.at.slice(11, 16)} UTC
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {request.conflicts.length > 0 ? (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-conflict-line bg-conflict-bg px-2.5 py-0.5 text-xs font-semibold text-conflict">
              <span className="pulse-conflict size-1.5 rounded-full bg-current" />
              {request.conflicts.length} {request.conflicts.length === 1 ? "conflict" : "conflicts"}
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-confirmed-bg px-2.5 py-0.5 text-xs font-semibold text-confirmed">
              ✓ 0 conflicts
            </span>
          )}
          {unchangedCount > 0 && (
            <span className="rounded-full bg-confirmed-bg px-2.5 py-0.5 text-xs font-semibold text-confirmed">
              {unchangedCount} {unchangedCount === 1 ? "need" : "needs"} unchanged
            </span>
          )}
        </div>
      </div>

      {change.diff.length > 0 && (
        <div className="rounded-xl bg-page px-3.5 py-2.5 text-xs">
          <div className="flex flex-wrap gap-x-5 gap-y-1">
            {change.diff.map((c: FieldChange, i: number) => (
              <p key={i}>
                <strong className="font-semibold text-ink">{c.line_label ? `${c.line_label} · ` : ""}{c.field.replaceAll("_", " ")}:</strong>{" "}
                <del className="font-mono text-muted">{fieldValue(c.before)}</del>{" → "}
                <strong className="font-mono font-semibold text-action">{fieldValue(c.after)}</strong>
              </p>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}

export function PlanChangeReview({
  userId, request, line, today, change, save, selectLine, replacingTeam, onToggleReplace,
}: Props) {
  const firstConflict = request.conflicts[0];
  const st = needState(request, line);
  const draftItems = line.assignments.filter((a) => a.status === "proposed");
  const bookedItems = line.assignments.filter((a) => a.status === "confirmed");
  const active = mergeContiguous(draftItems.length ? draftItems : bookedItems);
  const lineConflicts = request.conflicts.filter((c) => line.assignments.some((a) => a.assignment_id === c.assignment_id));
  const otherConflictLine = request.conflicts.length > lineConflicts.length
    ? request.lines.find((l) => l.line_id !== line.line_id && request.conflicts.some((c) => l.assignments.some((a) => a.assignment_id === c.assignment_id)))
    : undefined;
  const outdated = awaitsRelease(line);
  const unchanged = !draftItems.length && bookedItems.length > 0 && !outdated;
  const ticks = axisTicks(line.start_date, line.end_date);
  const canConfirmAll = request.status === "proposed" && request.conflicts.length === 0 && request.event_id !== null && !!request.confirmation_coverage;
  const partialAll = !!request.confirmation_coverage?.remaining_fte_days;

  return (
    <div className="space-y-4">
      <ChangeSummaryCard change={change} today={today} request={request} />

      {otherConflictLine && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-conflict-line bg-conflict-bg px-4 py-2.5 text-xs text-conflict">
          <span className="font-semibold">
            Another need still has a conflict: {otherConflictLine.label}
          </span>
          <button type="button" className="font-semibold underline underline-offset-2" onClick={() => selectLine(otherConflictLine.line_id)}>
            Review conflict →
          </button>
        </div>
      )}

      {outdated ? (
        <section className="surface space-y-2 px-5 py-4">
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="text-sm font-semibold">{line.label}</span>
            <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${st.bg} ${st.tone}`}>Booking outdated</span>
            <span className="font-mono text-xs text-muted">{volume(line)} · {period(line, true)}</span>
          </div>
          <p className="text-xs text-ink-soft">
            The previous booking no longer fits the revised need and stays reserved until you confirm:{" "}
            <span className="font-mono text-muted line-through">
              {active.map((m) => `${m.person.full_name} · ${period(m)} · ${m.fte} FTE`).join(" / ")}
            </span>
          </p>
          <p className="text-xs text-ink-soft">
            Select a team for the revised need below, or confirm in the booking summary to release the booking and leave the need open.
          </p>
        </section>
      ) : unchanged ? (
        <section className="surface flex flex-wrap items-center justify-between gap-3 px-5 py-4">
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="text-sm font-semibold">{line.label}</span>
            <span className="rounded-full bg-confirmed-bg px-2.5 py-0.5 text-xs font-semibold text-confirmed">Booked · Unchanged</span>
            <span className="font-mono text-xs text-muted">
              {active.map((m) => `${m.person.full_name} · ${period(m)} · ${m.fte} FTE`).join(" / ")}
            </span>
          </div>
          <button type="button" className={secondary + " min-h-0 px-3 py-1.5 text-xs"} onClick={onToggleReplace}>
            {replacingTeam ? "Hide team options" : "Change team"}
          </button>
        </section>
      ) : active.length > 0 && (
        <section className={`surface overflow-hidden ${lineConflicts.length ? "border-conflict-line" : ""}`}>
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line-soft px-5 py-3.5">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="text-[15px] font-semibold">{line.label}</h3>
                <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${st.bg} ${st.tone}`}>{st.label}</span>
              </div>
              <p className="mt-0.5 font-mono text-xs text-muted">{volume(line)} · {period(line, true)}</p>
            </div>
            <button type="button" className={secondary + " min-h-0 px-3 py-1.5 text-xs"} onClick={onToggleReplace}>
              {replacingTeam ? "Hide team options" : lineConflicts.length ? "Replace full team" : "Change team or person"}
            </button>
          </div>

          {ticks.length === 4 && (
            <div className="grid grid-cols-[155px_1fr] items-center gap-3 px-5 pt-3 pb-1">
              <span className="font-mono text-[10px] uppercase tracking-wider text-muted">Revised schedule</span>
              <div className="grid grid-cols-4 font-mono text-[10px] text-muted">
                <span>{ticks[0]}</span>
                <span className="text-center">{ticks[1]}</span>
                <span className="text-center">{ticks[2]}</span>
                <span className="text-right">{ticks[3]}</span>
              </div>
            </div>
          )}

          <div className="divide-y divide-line-soft">
            {active.map((item, idx) => {
              const style = PALETTE[idx % PALETTE.length];
              const personConflicts = lineConflicts.filter((c) => item.assignment_ids.includes(c.assignment_id));
              const bar = spanPercent(line, item.start_date, item.end_date);
              const previous = bookedItems.filter((b) => b.person.person_id === item.person.person_id);
              const isFirstConflict = personConflicts.some((c) => c === firstConflict);

              return (
                <div key={`${item.person.person_id}-${item.start_date}`} className={`space-y-3 px-5 py-3.5 ${personConflicts.length ? "bg-[#fff9f8]" : ""}`}>
                  <div className="grid items-center gap-3 sm:grid-cols-[155px_1fr]">
                    <div className="flex items-center gap-2 min-w-0">
                      <Avatar small name={item.person.full_name} tone={personConflicts.length ? "peach" : "blue"} />
                      <div className="min-w-0">
                        <Person userId={userId} person={item.person} range={line} className="block truncate text-xs font-semibold text-ink hover:text-action hover:underline" />
                        <div className={`text-[11px] font-medium ${personConflicts.length ? "text-conflict" : "text-confirmed"}`}>
                          {personConflicts.length
                            ? `✕ ${personConflicts[0].conflicting_request_title || "Unavailable"}`
                            : "✓ Available"}
                        </div>
                      </div>
                    </div>

                    <div className="gantt-track relative h-8 rounded-lg">
                      <div
                        className="absolute inset-y-0.5 flex items-center justify-between gap-2 overflow-hidden rounded-[7px] px-2.5 text-[11px] font-mono font-medium text-ink"
                        style={{
                          left: `calc(${bar.left}% + 2px)`,
                          width: `calc(${bar.width}% - 4px)`,
                          background: style.bg,
                          border: `1px solid ${style.border}`,
                          borderLeft: `3px solid ${style.accent}`,
                        }}
                      >
                        <span className="truncate">{period(item)} · {item.fte} FTE</span>
                        {previous.length > 0 && (
                          <span className="hidden shrink-0 font-sans text-[10px] text-muted sm:inline">
                            was {period(previous[0])}
                          </span>
                        )}
                      </div>
                      {personConflicts.map((c, ci) => {
                        const cBar = spanPercent(line, c.start_date, c.end_date);
                        return (
                          <div
                            key={ci}
                            title={`${c.conflicting_request_title} · ${period(c, true)}`}
                            className="conflict-hatch absolute inset-y-0.5 flex items-center justify-center overflow-hidden rounded-[7px] border border-conflict px-1.5 text-[10px] font-semibold text-conflict"
                            style={{ left: `${cBar.left}%`, width: `${Math.max(cBar.width, 10)}%` }}
                          >
                            <span className="truncate">{period(c)}</span>
                          </div>
                        );
                      })}
                    </div>
                  </div>

                  {isFirstConflict && firstConflict && (
                    <ConflictInlineResolver
                      userId={userId}
                      request={request}
                      line={line}
                      conflict={firstConflict}
                      save={save}
                    />
                  )}
                </div>
              );
            })}
          </div>

          {!lineConflicts.length && canConfirmAll && (
            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line-soft bg-confirmed-bg/50 px-5 py-3">
              <p className="text-xs font-medium text-confirmed">
                ✓ Revised schedule is clear of conflicts and ready to confirm.
              </p>
              <button
                type="button"
                className={primary + " min-h-0 px-4 py-1.5 text-xs"}
                onClick={() => save(
                  `/requests/${request.request_id}/confirm`,
                  { event_id: request.event_id },
                  partialAll
                    ? "Updated bookings confirmed. Remaining work stays visible in Open seats."
                    : "Updated bookings confirmed.",
                )}
              >
                Confirm updated bookings
              </button>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
