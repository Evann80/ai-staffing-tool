import { useState } from "react";
import { Collapse } from "../../layout/Controls";
import type { RequestLine, StaffingOption, StaffingOptions } from "../../types";
import { Spark } from "../request/RequestUi";
import { type Actions, AiBadge, day, link, period } from "./common";
import { selectedTeam, teamsWithPerson } from "./comparison";
import { Person } from "./Person";
import { axisTicks, matchesConfirmed, matchesDraft } from "./plan";
import { timeline } from "./timeline";

// Editorial soft-tinted person palette (Mistral precision, high-contrast dark ink)
const PALETTE = [
  { bg: "#eef4fc", border: "#c4d9f8", accent: "#2f66c4" },
  { bg: "#fef5ea", border: "#f5d4a6", accent: "#c76b12" },
  { bg: "#ebf7f2", border: "#b7e1cf", accent: "#187958" },
  { bg: "#f6f0fc", border: "#d7bff0", accent: "#7e4fb3" },
  { bg: "#fef2f2", border: "#f5c6c6", accent: "#b84b52" },
];

export type TeamLookup = { personId: number; showTeams: () => void };

type Props = {
  lookup?: TeamLookup;
  userId: number;
  line: RequestLine;
  data: StaffingOptions;
  busy: boolean;
  remote: boolean;
  save?: Actions["save"];
  onUnstage?: () => void;
};

function initialsOf(name: string) {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase();
}

/** Explain concisely how this option differs from the top option when they share the exact same people. */
function teamDiffChip(team: StaffingOption, all: StaffingOption[]) {
  if (team.short_days > 0) return `${team.short_days} FTE-days open`;
  const first = all[0];
  if (!first || first.key === team.key) return team.title;
  const setA = new Set(first.assignments.map((a) => a.person_id));
  const setB = new Set(team.assignments.map((a) => a.person_id));
  const samePeople = setA.size === setB.size && [...setA].every((id) => setB.has(id));
  if (samePeople) {
    for (const a of team.assignments) {
      const other = first.assignments.find((o) => o.person_id === a.person_id && o.start_date !== a.start_date);
      if (other) {
        return `Same people as ${first.key} · handover ${day(a.start_date)}`;
      }
    }
    return `Same people as Team ${first.key}`;
  }
  return team.title;
}

export function TeamOptions(props: Props) {
  const { data, line, lookup, userId, busy, remote, save, onUnstage } = props;
  const [expandedKey, setExpandedKey] = useState<string | null>(data.options[0]?.key ?? null);
  const current = selectedTeam(
    data.options.find((o) => o.key === expandedKey) ?? data.options[0],
    data.options,
  );

  // Assign stable soft editorial colors per person across all options
  const colours = new Map<number, (typeof PALETTE)[number]>();
  for (const team of [...data.options].sort((a, b) => a.key.localeCompare(b.key))) {
    for (const { person_id } of team.assignments) {
      if (!colours.has(person_id)) colours.set(person_id, PALETTE[colours.size % PALETTE.length]);
    }
  }

  // Bridge view when searching a person on a multi-seat need (1-click Select right here, zero dead end!)
  if (lookup) {
    const matches = teamsWithPerson(data.options, lookup.personId);
    return (
      <div className="rounded-2xl border border-line bg-surface p-4 text-sm">
        {matches.length ? (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-xs font-semibold text-ink">
                Teams including {matches[0].slots[0].full_name} ({matches.length})
              </h3>
              <button type="button" className={link + " text-xs"} onClick={lookup.showTeams}>
                Compare all teams →
              </button>
            </div>
            <div className="grid gap-2.5 sm:grid-cols-2">
              {matches.map(({ team, slots }) => {
                const isStaged = matchesDraft(line, team);
                const isBooked = matchesConfirmed(line, team);
                return (
                  <div
                    key={team.key}
                    className={`flex flex-wrap items-center justify-between gap-2 rounded-xl border p-3 ${
                      isStaged ? "border-ink bg-surface" : isBooked ? "border-confirmed/50 bg-surface" : "border-line bg-page"
                    }`}
                  >
                    <div className="min-w-0">
                      <div className="text-xs font-semibold">Team {team.key} · {team.coverage_pct}% covered</div>
                      {slots.map((slot) => (
                        <div key={slot.start_date} className="mt-0.5 font-mono text-[11px] text-muted">
                          {period(slot, true)} · {slot.fte} FTE
                        </div>
                      ))}
                    </div>
                    {save && (
                      isStaged && onUnstage ? (
                        <button
                          type="button"
                          disabled={busy}
                          title="Click to remove from draft"
                          className="group btn btn-dark min-h-0 min-w-[94px] px-3 py-1.5 text-xs hover:bg-conflict hover:text-white"
                          onClick={onUnstage}
                        >
                          <span className="group-hover:hidden">✓ Selected</span>
                          <span className="hidden group-hover:inline">✕ Remove</span>
                        </button>
                      ) : isBooked ? (
                        <span className="rounded-lg bg-confirmed-bg px-3 py-1.5 text-xs font-semibold text-confirmed whitespace-nowrap">
                          ✓ Booked
                        </span>
                      ) : (
                        <button
                          type="button"
                          disabled={busy}
                          className="btn btn-secondary min-h-0 px-3 py-1.5 text-xs"
                          onClick={() => save(
                            `/proposals/${data.proposal_id}/apply`,
                            { option_key: team.key },
                            `Team ${team.key} selected for ${line.label}.`,
                          )}
                        >
                          Select
                        </button>
                      )
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        ) : (
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <p className="text-muted">No calculated team includes this person.</p>
            <button type="button" className={link + " text-xs"} onClick={lookup.showTeams}>View all team options →</button>
          </div>
        )}
      </div>
    );
  }

  const ticks = axisTicks(line.start_date, line.end_date);

  return (
    <div className="space-y-3">
      {ticks.length === 4 && (
        <div className="grid grid-cols-[54px_1fr] gap-3 px-4">
          <span />
          <div className="grid grid-cols-4 font-mono text-[10px] uppercase tracking-wider text-muted">
            <span>{ticks[0]}</span>
            <span className="text-center">{ticks[1]}</span>
            <span className="text-center">{ticks[2]}</span>
            <span className="text-right">{ticks[3]}</span>
          </div>
        </div>
      )}

      {data.options.map((team, index) => {
        const isAiRanked = !!data.ai && index === 0;
        const isPick = isAiRanked && data.options.length > 1 && team.coverage_pct >= 80;
        const isWeakLocal = index === 0 && team.short_days > 0 && (data.options.length === 1 || team.coverage_pct < 80);
        const isStaged = matchesDraft(line, team);
        const isBooked = matchesConfirmed(line, team);
        const isExpanded = (current?.key ?? expandedKey) === team.key && expandedKey !== null;
        const rows = timeline(line, team.assignments);
        const individual = line.headcount === 1 && team.assignments.length === 1;
        const titleName = individual ? team.assignments[0].full_name : `Team ${team.key}`;
        const diffChip = teamDiffChip(team, data.options);
        const uniquePeople = [...new Map(team.assignments.map((a) => [a.person_id, a])).values()];

        return (
          <article
            key={team.key}
            onClick={() => setExpandedKey(isExpanded ? null : team.key)}
            className={`st-team-card cursor-pointer overflow-hidden rounded-2xl border ${
              isStaged
                ? "border-ink bg-surface shadow-[0_4px_16px_-6px_rgba(31,29,26,0.12)]"
                : isBooked
                  ? "border-confirmed/55 bg-surface shadow-[0_4px_16px_-6px_rgba(24,121,88,0.1)]"
                  : isExpanded
                    ? "border-[#cfc9bd] bg-surface"
                    : "border-line bg-surface-warm"
            }`}
          >
            <div className="space-y-3.5 p-4">
              {/* Header row */}
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-[15px] font-semibold text-ink">{titleName}</span>
                  <span className={`rounded-md px-2 py-0.5 font-mono text-xs font-semibold ${
                    team.short_days ? "bg-needs-info-bg text-needs-info" : "bg-confirmed-bg text-confirmed"
                  }`}>
                    {team.coverage_pct}%
                  </span>
                  {isPick ? (
                    <span className="inline-flex items-center gap-1 rounded-full bg-action-tint px-2.5 py-0.5 text-xs font-semibold text-action">
                      <Spark size={11} /> Mistral’s pick
                    </span>
                  ) : isWeakLocal && (
                    <span className="inline-flex items-center gap-1 rounded-full border border-[#f2cc5a] bg-[#fffaeb] px-2.5 py-0.5 text-xs font-semibold text-needs-info">
                      {data.options.length === 1 ? "Only local option" : "Incomplete coverage"}
                    </span>
                  )}
                  <span className="rounded-full border border-line-soft bg-page px-2.5 py-0.5 text-xs text-ink-soft">
                    {diffChip}
                  </span>
                </div>

                {save && (
                  isStaged && onUnstage ? (
                    <button
                      type="button"
                      disabled={busy}
                      title="Click to remove from draft"
                      onClick={(e) => {
                        e.stopPropagation();
                        onUnstage();
                      }}
                      className="group btn btn-dark anim-pop min-h-0 min-w-[98px] px-3.5 py-1.5 text-xs hover:bg-conflict hover:text-white"
                    >
                      <span className="group-hover:hidden">✓ Selected</span>
                      <span className="hidden group-hover:inline">✕ Remove</span>
                    </button>
                  ) : isBooked ? (
                    <span className="inline-flex items-center gap-1 rounded-lg bg-confirmed-bg px-3 py-1.5 text-xs font-semibold text-confirmed whitespace-nowrap">
                      ✓ Currently booked
                    </span>
                  ) : (
                    <button
                      type="button"
                      disabled={busy || !team.assignments.length}
                      onClick={(e) => {
                        e.stopPropagation();
                        setExpandedKey(team.key);
                        save(
                          `/proposals/${data.proposal_id}/apply`,
                          { option_key: team.key },
                          `${titleName} selected for ${line.label}.`,
                        );
                      }}
                      className="btn btn-secondary min-h-0 px-3.5 py-1.5 text-xs"
                    >
                      Select
                    </button>
                  )
                )}
              </div>

              {/* Editorial Soft-Tinted Gantt rows */}
              <div className="space-y-2">
                {rows.map((row, rIdx) => (
                  <div key={rIdx} className="grid grid-cols-[54px_1fr] items-center gap-3">
                    <span className="font-mono text-[11px] text-muted">Seat {rIdx + 1}</span>
                    <div className="gantt-track relative h-8 overflow-visible rounded-lg">
                      {row.map(({ assignment, left, width }, sIdx) => {
                        const style = colours.get(assignment.person_id) ?? PALETTE[0];
                        const partial = line.fte !== null && assignment.fte < line.fte;
                        const handoverMarker = sIdx > 0 && width >= 18;
                        return (
                          <div key={`${assignment.person_id}-${assignment.start_date}`}>
                            {handoverMarker && (
                              <span
                                aria-hidden="true"
                                className="pointer-events-none absolute -top-2.5 z-10 hidden rounded-full border border-line bg-white px-1.5 py-0.5 font-mono text-[9px] font-semibold text-ink-soft shadow-xs md:inline-flex"
                                style={{ left: `calc(${left}% - 22px)` }}
                              >
                                ⇄ {day(assignment.start_date)}
                              </span>
                            )}
                            <div
                              title={`${assignment.full_name} · ${period(assignment, true)} · ${assignment.fte} FTE`}
                              className="absolute inset-y-0.5 flex items-center justify-between gap-1.5 overflow-hidden rounded-[7px] px-2 text-xs text-ink"
                              style={{
                                left: `calc(${left}% + 2px)`,
                                width: `calc(${Math.max(width, 4)}% - 4px)`,
                                background: style.bg,
                                border: `1px ${partial ? "dashed" : "solid"} ${style.border}`,
                                borderLeft: `3px solid ${style.accent}`,
                              }}
                            >
                              <span className="flex min-w-0 items-center gap-1.5">
                                <span
                                  className="grid size-4 shrink-0 place-items-center rounded-full text-[9px] font-bold text-white"
                                  style={{ background: style.accent }}
                                >
                                  {initialsOf(assignment.full_name)}
                                </span>
                                <Person
                                  userId={userId}
                                  person={assignment}
                                  range={line}
                                  className="truncate font-semibold text-ink hover:text-action hover:underline"
                                />
                              </span>
                              <span className="hidden shrink-0 font-mono text-[10px] text-ink-soft sm:inline">
                                {period(assignment)}{partial ? ` · ${assignment.fte} FTE` : ""}
                              </span>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                ))}
              </div>

              {!!team.uncovered?.length && (
                <div className="flex flex-wrap gap-2 text-xs text-needs-info">
                  {team.uncovered.map((gap) => (
                    <span key={gap.start_date} className="rounded-md bg-needs-info-bg px-2 py-0.5 font-medium">
                      {gap.fte} FTE open · {period(gap)}
                    </span>
                  ))}
                </div>
              )}

              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="text-muted">
                  {uniquePeople.map((p) => p.full_name).join(" · ")}
                  {remote && " · Enables remote"}
                </span>
                <span className="inline-flex items-center gap-1 font-medium text-ink-soft">
                  <span className={`st-chevron ${isExpanded ? "is-open" : ""}`} aria-hidden="true">▸</span>
                  {isExpanded ? "Hide details" : isWeakLocal ? "Coverage gap & bios" : "Why this team?"}
                </span>
              </div>
            </div>

            {/* Inline smooth 60fps accordion for Mistral rationale & verified profile quotes */}
            <Collapse open={isExpanded}>
              <div
                className="flex gap-3 border-t border-line-soft bg-page px-4 py-3.5"
                onClick={(e) => e.stopPropagation()}
              >
                <div className="mistral-rail my-0.5 shrink-0" aria-hidden="true" />
                <div className="min-w-0 flex-1 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    {(isAiRanked || (team.evidence?.length ?? 0) > 0) && data.ai ? (
                      <AiBadge ai={data.ai} />
                    ) : (
                      <span className="text-xs font-semibold text-ink">Schedule summary</span>
                    )}
                    <span className="text-[11px] text-muted">Click any name for bio & weekly load</span>
                  </div>
                  <p className="text-xs leading-relaxed text-ink-soft">{team.rationale}</p>
                  {team.handover && (
                    <p className="text-xs leading-relaxed text-ink-soft"><strong>Handover:</strong> {team.handover}</p>
                  )}
                  <div className="grid gap-2 sm:grid-cols-3">
                    {uniquePeople.map((person) => {
                      const excerpt = team.evidence?.find((ev) => ev.person_id === person.person_id);
                      const slots = team.assignments.filter((a) => a.person_id === person.person_id);
                      return (
                        <div key={person.person_id} className="space-y-1 rounded-xl border border-line bg-surface p-2.5">
                          <div className="flex items-center justify-between gap-1 text-xs">
                            <Person userId={userId} person={person} range={line} className="truncate font-semibold text-action hover:underline" />
                            <span className="shrink-0 font-mono text-[10px] text-muted">{slots[0]?.fte} FTE</span>
                          </div>
                          {excerpt ? (
                            <p className="line-clamp-2 text-[11px] leading-snug text-muted italic">“{excerpt.quote}”</p>
                          ) : (
                            <p className="font-mono text-[11px] text-muted">{slots.map((s) => period(s)).join(", ")}</p>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </div>
              </div>
            </Collapse>
          </article>
        );
      })}
    </div>
  );
}
