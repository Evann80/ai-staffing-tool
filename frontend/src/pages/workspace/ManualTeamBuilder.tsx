import { useEffect, useState } from "react";
import { api } from "../../api";
import { Avatar } from "../../layout/icons";
import type { ManualPreviewOut, ManualWarning, RequestLine } from "../../types";
import { type Actions, Failure, messageOf, period } from "./common";
import {
  buildManualStagePayload,
  stageButtonLabel,
  visibleManualMembers,
  warningBadgeClass,
  warningBadgeLabel,
} from "./manualTeam";
import { Person } from "./Person";

type ToggleButtonProps = {
  personName?: string;
  inTeam: boolean;
  onToggle: () => void;
  addLabel?: string;
  prominent?: boolean;
  compact?: boolean;
};

/** Shared accessible button to add or remove a consultant from the manual team builder. */
export function ManualToggleButton({
  personName,
  inTeam,
  onToggle,
  addLabel = "+ Add to team",
  prominent = false,
  compact = false,
}: ToggleButtonProps) {
  const ariaLabel = personName
    ? (inTeam ? `Remove ${personName} from manual team` : `Add ${personName} to manual team`)
    : (inTeam ? "Remove from manual team" : "Add to manual team");
  const padding = compact ? "px-2.5 py-1 text-xs" : "px-3 py-1.5 text-xs";

  if (inTeam) {
    return (
      <button
        type="button"
        aria-pressed={true}
        aria-label={ariaLabel}
        onClick={onToggle}
        title={ariaLabel}
        className={`group btn btn-dark anim-pop min-h-0 min-w-[94px] ${padding} whitespace-nowrap hover:bg-conflict hover:text-white focus-visible:bg-conflict focus-visible:text-white`}
      >
        <span className="group-hover:hidden group-focus-visible:hidden">✓ In team</span>
        <span className="hidden group-hover:inline group-focus-visible:inline">✕ Remove</span>
      </button>
    );
  }
  return (
    <button
      type="button"
      aria-pressed={false}
      aria-label={ariaLabel}
      onClick={onToggle}
      className={prominent
        ? `btn btn-primary min-h-0 ${padding} whitespace-nowrap`
        : `btn btn-secondary min-h-0 ${padding} whitespace-nowrap text-action`}
    >
      {addLabel}
    </button>
  );
}

type Props = Actions & {
  line: RequestLine;
  eventId: number | null;
  personIds: number[];
  onRemove: (personId: number) => void;
  onClear: () => void;
  onStaged: () => void;
  readOnly?: boolean;
};

/** Group warnings by kind so each member displays concise badges with full details. */
function groupedWarnings(warnings: ManualWarning[]) {
  const byKind = new Map<ManualWarning["kind"], string[]>();
  for (const warning of warnings) {
    const list = byKind.get(warning.kind) ?? [];
    list.push(warning.message);
    byKind.set(warning.kind, list);
  }
  return [...byKind.entries()];
}

export function ManualTeamBuilder({
  userId, line, eventId, personIds, onRemove, onClear, onStaged, save, readOnly,
}: Props) {
  const [preview, setPreview] = useState<ManualPreviewOut | null>(null);
  const [loading, setLoading] = useState(false);
  const [staging, setStaging] = useState(false);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const idsKey = personIds.join(",");

  useEffect(() => {
    let cancelled = false;
    if (!personIds.length) {
      setPreview(null);
      setError("");
      setLoading(false);
      return () => {
        cancelled = true;
      };
    }
    setLoading(true);
    setError("");
    api<ManualPreviewOut>(userId, `/lines/${line.line_id}/manual-preview`, {
      person_ids: personIds,
    })
      .then((res) => {
        if (cancelled) return;
        setPreview(res);
      })
      .catch((reason) => {
        if (cancelled) return;
        setPreview(null);
        setError(messageOf(reason));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [attempt, eventId, idsKey, line.line_id, userId]);

  if (!personIds.length) {
    if (readOnly) return null;
    return (
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-dashed border-line bg-page/60 px-3.5 py-2 text-xs text-muted">
        <span>
          <strong className="font-semibold text-ink-soft">Manual team builder</strong> · Click{" "}
          <span className="font-semibold text-action">+ Add to team</span> on any candidate or searched person to compose a custom draft.
        </span>
      </div>
    );
  }

  const validPreview = preview && preview.line_id === line.line_id ? preview : null;
  const members = visibleManualMembers(validPreview, line.line_id, personIds);
  const scheduledCount = members.filter((m) => m.assignments.length > 0).length;
  const countLabel = validPreview && scheduledCount !== personIds.length
    ? `${scheduledCount} scheduled · ${personIds.length} selected`
    : `${personIds.length} ${personIds.length === 1 ? "person" : "people"}`;

  async function stageTeam() {
    if (!validPreview || !validPreview.can_stage || staging || readOnly) return;
    setStaging(true);
    try {
      const ok = await save(
        `/lines/${line.line_id}/manual-stage`,
        buildManualStagePayload(validPreview),
        `Manual team staged for ${line.label}.`,
      );
      if (ok) {
        onStaged();
      } else {
        setAttempt((count) => count + 1);
      }
    } finally {
      setStaging(false);
    }
  }

  const pct = validPreview?.coverage_pct ?? 0;
  const coverageTone = !validPreview
    ? "bg-subtle text-muted"
    : validPreview.short_days === 0 && validPreview.assignments.length > 0
      ? "bg-confirmed-bg text-confirmed"
      : validPreview.assignments.length > 0
        ? "bg-needs-info-bg text-needs-info"
        : "bg-conflict-bg text-conflict";
  const replaces = validPreview?.replaces ?? [];

  return (
    <section
      aria-label="Manual team builder"
      className="space-y-3 rounded-2xl border border-[#cfc9bd] bg-surface-warm p-4 shadow-[0_2px_10px_-6px_rgba(31,29,26,0.12)]"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="text-sm font-semibold text-ink">Manual team builder</h3>
          <span className="rounded-full bg-subtle px-2 py-0.5 font-mono text-[11px] font-medium text-ink-soft">
            {countLabel}
          </span>
          {loading && <span role="status" className="text-xs text-muted">Updating…</span>}
        </div>
        {validPreview && (
          <span className={`rounded-md px-2.5 py-0.5 font-mono text-xs font-semibold ${coverageTone}`}>
            {pct}% · {validPreview.covered_fte_days}/{validPreview.demand_fte_days} FTE-d
          </span>
        )}
      </div>

      {error && (
        <Failure error={error} retry={() => setAttempt((count) => count + 1)} />
      )}

      {members.length > 0 ? (
        <ul className="divide-y divide-line-soft rounded-xl border border-line bg-surface">
          {members.map((member) => {
            const p = member.person;
            const memberWarnings = member.warnings ?? [];
            const badges = groupedWarnings(memberWarnings);
            return (
              <li key={p.person_id} className="flex flex-wrap items-start justify-between gap-3 px-3.5 py-2.5">
                <div className="flex min-w-0 flex-1 items-start gap-2.5">
                  <Avatar small name={p.full_name} tone={member.assignments.length ? "peach" : "blue"} />
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Person
                        userId={userId}
                        person={p}
                        range={line}
                        className="text-xs font-semibold text-ink hover:text-action hover:underline"
                      />
                      <span className="text-[11px] text-muted">{p.city}, {p.region_code}</span>
                      {badges.map(([kind, messages]) => (
                        <span
                          key={kind}
                          title={messages.join(" · ")}
                          className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${warningBadgeClass(kind)}`}
                        >
                          {warningBadgeLabel(kind)}
                        </span>
                      ))}
                    </div>
                    {member.assignments.length > 0 ? (
                      <div className="flex flex-wrap gap-x-3 gap-y-0.5 font-mono text-[11px] text-ink-soft">
                        {member.assignments.map((slot) => (
                          <span key={`${slot.start_date}-${slot.end_date}-${slot.fte}`}>
                            {period(slot, true)} · {slot.fte} FTE
                          </span>
                        ))}
                      </div>
                    ) : (
                      <p className="text-[11px] text-muted">No slots assigned</p>
                    )}
                    {memberWarnings.length > 0 && (
                      <p className="text-[11px] text-needs-info">
                        {memberWarnings.map((w) => w.message).join(" · ")}
                      </p>
                    )}
                  </div>
                </div>
                <button
                  type="button"
                  aria-label={`Remove ${p.full_name} from manual team`}
                  onClick={() => onRemove(p.person_id)}
                  className="shrink-0 rounded-md px-2 py-1 text-xs font-medium text-muted hover:bg-conflict-bg hover:text-conflict"
                >
                  ✕ Remove
                </button>
              </li>
            );
          })}
        </ul>
      ) : loading ? (
        <p role="status" className="rounded-xl border border-line bg-surface px-3.5 py-3 text-xs text-muted">
          Calculating available slots and coverage…
        </p>
      ) : null}

      {validPreview && (validPreview.uncovered?.length ?? 0) > 0 && (
        <div className="flex flex-wrap gap-1.5 text-xs text-needs-info">
          {validPreview.uncovered?.map((gap) => (
            <span key={`${gap.start_date}-${gap.end_date}`} className="rounded-md bg-needs-info-bg px-2 py-0.5 font-medium">
              {gap.fte} FTE open · {period(gap)}
            </span>
          ))}
        </div>
      )}

      {validPreview && (replaces.length > 0 || (validPreview.warnings?.length ?? 0) > 0) && (
        <div className="space-y-0.5 text-xs text-needs-info">
          {replaces.length > 0 && (
            <p>ⓘ Staging replaces the current schedule ({replaces.join(", ")}) for this need.</p>
          )}
          {validPreview.warnings?.map((w) => (
            <p key={`${w.kind}-${w.message}`} className={w.kind === "skill_gap" || w.kind === "remote" ? "font-medium text-conflict" : undefined}>ⓘ {w.message}</p>
          ))}
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line-soft pt-3">
        <span className="text-xs text-muted">
          Draft only — no capacity is reserved until you confirm bookings.
        </span>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={staging}
            onClick={onClear}
            className="btn btn-secondary min-h-0 px-3 py-1.5 text-xs"
          >
            Clear
          </button>
          <button
            type="button"
            disabled={!validPreview?.can_stage || loading || staging || readOnly}
            onClick={() => void stageTeam()}
            className="btn btn-primary min-h-0 px-3.5 py-1.5 text-xs"
          >
            {staging ? "Staging…" : stageButtonLabel(validPreview)}
          </button>
        </div>
      </div>
    </section>
  );
}
