import { useState } from "react";
import { SegmentedControl } from "../../layout/Controls";
import type { RequestDetail } from "../../types";
import { type Actions, period } from "./common";
import { awaitsRelease, hasDraft, lineHasConflict, needState, plannedAssignments, type WorkspaceStep } from "./plan";
import { type PrefillNote, WorkspaceDiscussion } from "./RequestPanel";

type Props = Actions & {
  request: RequestDetail;
  step: WorkspaceStep | null;
  select: (step: WorkspaceStep) => void;
  saving?: boolean;
  hasLeadReply?: boolean;
  prefillNote?: PrefillNote;
  tab?: "plan" | "discussion";
  onTabChange?: (tab: "plan" | "discussion") => void;
};

export function BookingSummary({
  request, step, select, userId, save, saving = false, hasLeadReply = false, prefillNote, tab: controlledTab, onTabChange,
}: Props) {
  const [localTab, setLocalTab] = useState<"plan" | "discussion">(request.status === "needs_info" ? "discussion" : "plan");
  const tab = controlledTab ?? localTab;
  const setTab = onTabChange ?? setLocalTab;

  const demand = request.staffing.demand_fte_days;
  const projection = request.confirmation_coverage;
  const covered = projection ? projection.covered_fte_days : request.staffing.covered_fte_days;
  const pct = demand && demand > 0 ? Math.min(100, Math.round((covered / demand) * 100)) : 0;
  const blocked = request.conflicts.length > 0;
  const firstConflictLineId = request.lines.find((l) => lineHasConflict(request, l))?.line_id ?? request.lines[0]?.line_id;
  const partial = !!projection?.remaining_fte_days;
  // Without any draft, confirming only releases the bookings that no longer fit a revised need.
  const releaseOnly = !!projection && !request.lines.some(hasDraft);
  const canConfirm = request.status === "proposed" && !blocked && request.event_id !== null && !!projection;
  const isConfirmed = request.status === "confirmed";
  const discussionCount = request.events.filter((e) => e.type === "question_asked" || e.type === "question_answered").length;

  return (
    <aside className="lg:sticky lg:top-20">
      <div className="surface-elevated overflow-hidden">
        <div className="border-b border-line-soft bg-page p-2">
          <SegmentedControl
            ariaLabel="Summary panel"
            fullWidth
            size="sm"
            value={tab}
            onChange={setTab}
            options={[
              { value: "plan", label: "Booking Summary" },
              {
                value: "discussion",
                label: "Discussion",
                badge: hasLeadReply ? (
                  <span className="inline-flex items-center gap-1 rounded-full bg-ready-bg px-1.5 font-mono text-[10px] font-semibold text-ready">
                    <span className="size-1.5 rounded-full bg-current" />
                    {discussionCount || "New"}
                  </span>
                ) : discussionCount > 0 ? (
                  <span className="rounded-full bg-subtle px-1.5 font-mono text-[10px] text-ink-soft">{discussionCount}</span>
                ) : undefined,
              },
            ]}
          />
        </div>

        {tab === "plan" ? (
          <div className="space-y-4 p-4">
            {/* Unified Coverage Meter */}
            <div>
              <div className="mb-1.5 flex items-baseline justify-between gap-2">
                <span className="font-mono text-[11px] uppercase tracking-wider text-muted">
                  {projection ? "Projected coverage" : "Booked coverage"}
                </span>
                <span className={`font-mono text-xs font-semibold ${
                  pct === 100 ? "text-confirmed" : pct > 0 ? "text-ink" : "text-muted"
                }`}>
                  {demand !== null ? `${pct}% · ${covered}/${demand} FTE-d` : "Volume pending"}
                </span>
              </div>
              <div className="h-2 overflow-hidden rounded-full bg-subtle">
                <div
                  className={`h-full rounded-full transition-all duration-500 ease-out ${
                    pct === 100 ? "bg-confirmed" : blocked ? "bg-conflict" : "bg-brand"
                  }`}
                  style={{ width: `${pct}%` }}
                />
              </div>
              <p className="mt-1 text-[11px] text-muted">
                1 FTE-day = 1 person full-time for 1 working day.
              </p>
            </div>

            {/* Compact Need List (Shares unified state with top tabs & main area) */}
            <div className="space-y-2">
              {request.lines.map((line, idx) => {
                const st = needState(request, line);
                const { merged } = plannedAssignments(line);
                const active = step === line.line_id;
                const draftOnLine = request.status === "proposed" && hasDraft(line);
                const outdated = awaitsRelease(line);
                return (
                  <div
                    key={line.line_id}
                    className={`rounded-xl border transition ${
                      st.key === "conflict"
                        ? "border-conflict-line bg-conflict-bg"
                        : active
                          ? "border-[#c9c3b8] bg-surface"
                          : "border-line-soft bg-page hover:border-input"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2 px-3 pt-3">
                      <button
                        type="button"
                        onClick={() => select(line.line_id)}
                        className="min-w-0 flex-1 text-left text-xs font-semibold text-ink hover:text-action"
                      >
                        <span className="block truncate">{idx + 1}. {line.label}</span>
                      </button>
                      <div className="flex shrink-0 items-center gap-2">
                        <span className={`text-[11px] font-semibold ${st.tone}`}>{st.label}</span>
                        {draftOnLine && (
                          <button
                            type="button"
                            onClick={() => save(`/lines/${line.line_id}/unstage`, {}, `Draft selection removed for ${line.label}.`)}
                            className="rounded px-1.5 py-0.5 text-[11px] font-medium text-muted transition hover:bg-conflict-bg hover:text-conflict"
                            title={`Remove draft for ${line.label}`}
                          >
                            Remove
                          </button>
                        )}
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => select(line.line_id)}
                      className="block w-full px-3 pt-1.5 pb-3 text-left"
                    >
                      {merged.length > 0 ? (
                        <div className="space-y-1 text-xs">
                          {merged.map((m) => (
                            <div key={`${m.person.person_id}-${m.start_date}`} className="flex items-center justify-between gap-2">
                              <span className={`truncate ${outdated ? "text-muted line-through" : "text-ink-soft"}`}>{m.person.full_name}</span>
                              <span className={`shrink-0 font-mono text-[11px] text-muted ${outdated ? "line-through" : ""}`}>{period(m)}</span>
                            </div>
                          ))}
                          {outdated && (
                            <p className="pt-0.5 text-[11px] text-needs-info">
                              No longer fits the revised need. Released when you confirm.
                            </p>
                          )}
                        </div>
                      ) : (
                        <p className="text-[11px] text-muted">
                          {line.missing_fields.length ? `Missing: ${line.missing_fields.join(", ")}`
                            : line.concession?.status === "pending" ? `Waiting for ${request.account_lead.full_name}’s decision on a change to this need.`
                            : "Select a team or person on the left."}
                        </p>
                      )}
                    </button>
                  </div>
                );
              })}
            </div>

            {(request.contract_warnings?.length ?? 0) > 0 && (
              <div className="rounded-lg border border-[#f2dc8c] bg-[#fffaeb] px-3 py-2 text-[11px] text-needs-info">
                <strong>Contract note:</strong>{" "}
                <a href="#contract-notice" className="underline underline-offset-2">Some work falls outside contract dates</a>. Booking does not edit the contract.
              </div>
            )}
          </div>
        ) : (
          <div className="p-3">
            <WorkspaceDiscussion userId={userId} save={save} request={request} prefillNote={prefillNote} embedded />
          </div>
        )}

        {/* Always-Visible Primary Committing Action Footer (stays visible even while reading Discussion) */}
        {request.status !== "cancelled" && (
          <div className="space-y-2 border-t border-line-soft bg-page/50 px-4 py-3.5">
            {request.status === "proposed" && (
              <div className="flex justify-between text-xs">
                <span className="text-muted">Booked now</span>
                <span className="font-mono text-ink-soft">
                  {request.staffing.covered_fte_days} / {demand ?? "—"} FTE-d
                </span>
              </div>
            )}
            {blocked ? (
              <button
                type="button"
                disabled={saving}
                onClick={() => firstConflictLineId !== undefined && select(firstConflictLineId)}
                className="btn w-full bg-conflict text-white hover:bg-[#911106]"
              >
                Resolve {request.conflicts.length} {request.conflicts.length === 1 ? "conflict" : "conflicts"} →
              </button>
            ) : (
              <button
                type="button"
                disabled={!canConfirm || saving}
                onClick={() => save(
                  `/requests/${request.request_id}/confirm`,
                  { event_id: request.event_id },
                  releaseOnly
                    ? "Outdated bookings released. The remaining work is open for staffing."
                    : partial
                      ? "Bookings confirmed. Remaining work stays visible in Open seats."
                      : "Bookings confirmed. All needs are covered.",
                )}
                className="btn btn-primary w-full"
              >
                {saving
                  ? "Saving…"
                  : isConfirmed
                    ? "✓ Bookings confirmed"
                    : !projection
                      ? "Select a team or person to confirm"
                      : releaseOnly
                        ? "Confirm and release bookings"
                        : partial
                          ? `Confirm partial bookings (${pct}%)`
                          : request.staffing.covered_fte_days > 0
                            ? "Confirm updated bookings"
                            : "Confirm bookings (100%)"}
              </button>
            )}
            <p className="text-center text-[11px] text-muted">
              {isConfirmed
                ? "Reserved atomically. Select any need to revise."
                : releaseOnly
                  ? "Outdated bookings stay reserved until you confirm."
                  : "No capacity is reserved until you confirm."}
            </p>
          </div>
        )}
      </div>
    </aside>
  );
}
