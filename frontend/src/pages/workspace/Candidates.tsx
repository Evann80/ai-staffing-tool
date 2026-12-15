import { useState } from "react";
import { api } from "../../api";
import { levels } from "../../layout/format";
import { Avatar } from "../../layout/icons";
import { useApi } from "../../layout/useApi";
import type { AvailabilitySegment, Candidate, CandidateList, Conflict, PersonFit, RequestLine } from "../../types";
import { Spark } from "../request/RequestUi";
import { type Actions, Failure, label, link, messageOf, period } from "./common";
import { ManualToggleButton } from "./ManualTeamBuilder";
import { Person } from "./Person";

const availability = {
  free: { name: "Free", color: "bg-free" },
  partly_booked: { name: "Partly", color: "bg-partly" },
  booked: { name: "Booked", color: "bg-booked" },
  leave: { name: "Leave", color: "bg-leave" },
  holiday: { name: "Holiday", color: "bg-holiday ring-1 ring-inset ring-[#fec63a]" },
};

function describe(segment: AvailabilitySegment) {
  return `${period(segment)} · ${availability[segment.kind].name} · ${segment.free_fte} FTE free`;
}

export function AvailabilityBar({ candidate, showLabel }: { candidate: Candidate; showLabel?: boolean }) {
  if (!candidate.availability.length) return <span className="text-xs text-muted">No calendar</span>;
  return (
    <details className="group">
      <summary aria-label={`Availability by date for ${candidate.person.full_name}`} className="flex cursor-pointer list-none items-center gap-3 py-1.5">
        <span className="flex h-2.5 flex-1 overflow-hidden rounded-full bg-subtle">
          {candidate.availability.map((segment) => {
            const width = 1 + (Date.parse(segment.end_date) - Date.parse(segment.start_date)) / 86_400_000;
            return (
              <span
                key={segment.start_date}
                className={availability[segment.kind].color}
                title={describe(segment)}
                style={{ flex: width }}
              />
            );
          })}
        </span>
        {showLabel && (
          <span className="inline-flex items-center gap-1 text-xs font-medium text-action">
            Dates <span className="group-open:rotate-180" aria-hidden="true">⌄</span>
          </span>
        )}
      </summary>
      <div className="mt-1 space-y-0.5">
        {candidate.availability.map((segment) => (
          <p key={segment.start_date} className="font-mono text-[11px] text-muted">{describe(segment)}</p>
        ))}
      </div>
    </details>
  );
}

export function AvailabilityDays({ candidate, fte }: { candidate: Candidate; fte?: number | null }) {
  const { free_days: full, partial_days: partial, total_days: total, free_fte: min } = candidate;
  const variable = candidate.availability.some((part) => part.free_fte > min);
  return (
    <span className="inline-block">
      <span className="font-mono text-xs">{full} / {total}{fte && ` days at ${fte} FTE`}</span>
      {partial > 0 && (
        <span className="block text-[11px] font-medium text-needs-info">
          {partial} {variable ? `partial · min ${min}` : `at ${min}`} FTE
        </span>
      )}
    </span>
  );
}

type Props = {
  userId: number;
  line: RequestLine;
  remote: boolean;
  conflict: Conflict | null;
  clearPeriod: () => void;
  check?: (id: number) => void;
  /** Optional 1-click direct selection on single-seat lines (skips the intermediate Check fit screen!). */
  directSelect?: Actions["save"];
  readOnly?: boolean;
  pickPersonId?: number;
  pickQuote?: string;
  draftPersonIds?: Set<number>;
  confirmedPersonIds?: Set<number>;
  onUnstage?: () => void;
  manualIds?: Set<number>;
  onToggleManual?: (personId: number) => void;
  query?: string;
};

export function Candidates({
  userId, line, remote, conflict, clearPeriod, check, directSelect, readOnly, pickPersonId, pickQuote, draftPersonIds, confirmedPersonIds, onUnstage, manualIds, onToggleManual, query = "",
}: Props) {
  const dates = conflict ? `&start=${conflict.start_date}&end=${conflict.end_date}` : "";
  const path = `/lines/${line.line_id}/candidates?include_remote=${remote}${dates}`;
  const { data, error, retry: refresh } = useApi<CandidateList>(userId, path);
  const [limit, setLimit] = useState(8);
  const [pickingId, setPickingId] = useState<number | null>(null);
  const [pickError, setPickError] = useState("");
  const wrongLine = data && data.line_id !== line.line_id;

  const q = query.trim().toLowerCase();
  const candidates = (data?.candidates ?? []).filter((c) => {
    if (!q) return true;
    return c.person.full_name.toLowerCase().includes(q) || c.person.city.toLowerCase().includes(q);
  });

  // Pin Mistral's pick at top when present
  const ordered = pickPersonId
    ? [...candidates].sort((a, b) => Number(b.person.person_id === pickPersonId) - Number(a.person.person_id === pickPersonId))
    : candidates;

  async function selectDirectly(candidate: Candidate) {
    if (!directSelect || pickingId !== null) return;
    setPickingId(candidate.person.person_id);
    setPickError("");
    try {
      const personPath = `/lines/${line.line_id}/people/${candidate.person.person_id}`;
      const fit = await api<PersonFit>(userId, `${personPath}?include_remote=${remote}`);
      if (!fit.assignment) {
        setPickError(fit.blockers.join(" ") || `${candidate.person.full_name} cannot cover the full period.`);
        return;
      }
      directSelect(
        `${personPath}/propose`,
        { event_id: fit.event_id, include_remote: remote },
        `${candidate.person.full_name} selected for ${line.label}.`,
      );
    } catch (reason) {
      setPickError(messageOf(reason));
    } finally {
      setPickingId(null);
    }
  }

  return (
    <section id="workspace-candidates" className="overflow-hidden rounded-2xl border border-line bg-surface">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line-soft bg-page/60 px-4 py-2.5">
        <span className="text-xs font-semibold text-ink">
          Candidates{data && ` · ${ordered.length}`}
        </span>
        <div className="flex flex-wrap gap-3 text-[11px] text-muted">
          {Object.values(availability).map(({ name, color }) => (
            <span key={name} className="inline-flex items-center gap-1">
              <span className={color + " h-2 w-2.5 rounded-xs"} />{name}
            </span>
          ))}
        </div>
      </div>

      {conflict && (
        <div className="flex flex-wrap justify-between gap-2 bg-needs-info-bg px-4 py-2 text-xs text-needs-info">
          <span>Conflict window · {period(conflict, true)}{data && ` · ${data.working_days} working days`}</span>
          <button type="button" className={link + " text-xs"} onClick={clearPeriod}>Show full period</button>
        </div>
      )}

      {pickError && <div className="p-3"><Failure error={pickError} /></div>}

      {error || wrongLine ? (
        <div className="p-4"><Failure error={error || "No results for the selected line."} retry={refresh} /></div>
      ) : !data ? (
        <p className="p-4 text-xs text-muted" role="status">Loading candidates…</p>
      ) : !ordered.length ? (
        <div className="space-y-1 p-5 text-sm" role="status">
          <p className="font-semibold">No available match for {period(data, true)}.</p>
          <p className="text-xs text-muted">
            Candidates need every required skill and some availability.
            {!remote && !line.remote_ok && data.hidden_out_of_region > 0 && ` Turn on “Include remote” to view ${data.hidden_out_of_region} people in other regions.`}
          </p>
        </div>
      ) : (
        <>
          <ul className="divide-y divide-line-soft">
            {ordered.slice(0, limit).map((candidate) => {
              const p = candidate.person;
              const isPick = p.person_id === pickPersonId;
              const isDraft = !!draftPersonIds?.has(p.person_id);
              const isConfirmed = !isDraft && !!confirmedPersonIds?.has(p.person_id);
              const isSelected = isDraft || isConfirmed;
              const inManual = !!manualIds?.has(p.person_id);
              const hasManualTeam = (manualIds?.size ?? 0) > 0;
              const fullCover = candidate.free_days >= candidate.total_days && candidate.total_days > 0;
              const canOneClick = !!directSelect && !readOnly && !isConfirmed && line.headcount === 1 && fullCover;
              const canManual = !conflict && !readOnly && !!onToggleManual;
              return (
                <li
                  key={p.person_id}
                  className={`p-4 transition-colors ${inManual || isSelected ? "bg-[#fffaf4]" : "bg-surface"}`}
                >
                  <div className="grid items-center gap-3 sm:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)_auto]">
                    <div className="flex items-start gap-3 min-w-0">
                      <Avatar name={p.full_name} tone={inManual || isSelected ? "peach" : "blue"} />
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Person userId={userId} person={p} range={data} className="font-semibold text-sm text-ink hover:text-action hover:underline" />
                          {isPick && (
                            <span className="inline-flex items-center gap-1 rounded-full bg-action-tint px-2 py-0.5 text-[11px] font-semibold text-action">
                              <Spark size={10} /> Mistral’s pick
                            </span>
                          )}
                          {canManual && isDraft && (
                            <span className="rounded-full bg-proposed-bg px-2 py-0.5 text-[10px] font-semibold text-proposed">
                              In draft
                            </span>
                          )}
                          {canManual && isConfirmed && (
                            <span className="rounded-full bg-confirmed-bg px-2 py-0.5 text-[10px] font-semibold text-confirmed">
                              Booked
                            </span>
                          )}
                        </div>
                        <p className="mt-0.5 truncate text-xs text-muted">
                          {label(p.seniority)} · {p.job_title} · {p.city}
                        </p>
                        <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px]">
                          {candidate.skill_matches.map((skill) => (
                            <span
                              key={skill.skill_id}
                              className={`rounded px-1.5 py-0.5 font-medium ${
                                skill.level >= skill.min_level ? "bg-confirmed-bg text-confirmed" : "bg-needs-info-bg text-needs-info"
                              }`}
                            >
                              {skill.level >= skill.min_level ? "✓ " : ""}{skill.name} · {levels[skill.level]}
                            </span>
                          ))}
                          <span className="font-mono text-muted">Match <strong className="text-ink">{candidate.score}/100</strong></span>
                        </div>
                      </div>
                    </div>

                    <div>
                      <AvailabilityDays candidate={candidate} fte={line.fte} />
                      <AvailabilityBar candidate={candidate} />
                    </div>

                    <div className="flex items-center justify-end gap-2">
                      {canManual && inManual ? (
                        <ManualToggleButton
                          personName={p.full_name}
                          inTeam={true}
                          onToggle={() => onToggleManual(p.person_id)}
                        />
                      ) : isDraft && onUnstage && !readOnly && !hasManualTeam ? (
                        <>
                          {canManual && line.headcount !== 1 && (
                            <ManualToggleButton
                              personName={p.full_name}
                              inTeam={false}
                              onToggle={() => onToggleManual(p.person_id)}
                            />
                          )}
                          <button
                            type="button"
                            disabled={pickingId !== null}
                            onClick={() => { setPickError(""); onUnstage(); }}
                            title="Click to remove from draft"
                            className="group btn btn-dark anim-pop min-h-0 min-w-[98px] px-3.5 py-1.5 text-xs whitespace-nowrap hover:bg-conflict hover:text-white focus-visible:bg-conflict focus-visible:text-white"
                          >
                            <span className="group-hover:hidden group-focus-visible:hidden">✓ Selected</span>
                            <span className="hidden group-hover:inline group-focus-visible:inline">✕ Remove</span>
                          </button>
                        </>
                      ) : isConfirmed && !hasManualTeam ? (
                        <>
                          {canManual && (
                            <ManualToggleButton
                              personName={p.full_name}
                              inTeam={false}
                              onToggle={() => onToggleManual(p.person_id)}
                            />
                          )}
                          <span className="rounded-lg bg-confirmed-bg px-3 py-1.5 text-xs font-semibold text-confirmed whitespace-nowrap">
                            ✓ Booked
                          </span>
                        </>
                      ) : canOneClick && !hasManualTeam ? (
                        <>
                          {canManual && (
                            <ManualToggleButton
                              personName={p.full_name}
                              inTeam={false}
                              onToggle={() => onToggleManual(p.person_id)}
                            />
                          )}
                          <button
                            type="button"
                            disabled={pickingId !== null}
                            onClick={() => void selectDirectly(candidate)}
                            className="btn btn-secondary min-h-0 px-3.5 py-1.5 text-xs whitespace-nowrap"
                          >
                            {pickingId === p.person_id ? "Selecting…" : "Select"}
                          </button>
                        </>
                      ) : canManual ? (
                        <>
                          {check && (
                            <button
                              type="button"
                              className={link + " text-xs whitespace-nowrap"}
                              onClick={() => check(p.person_id)}
                            >
                              Inspect
                            </button>
                          )}
                          <ManualToggleButton
                            personName={p.full_name}
                            inTeam={false}
                            onToggle={() => onToggleManual(p.person_id)}
                          />
                        </>
                      ) : isConfirmed ? (
                        <span className="rounded-lg bg-confirmed-bg px-3 py-1.5 text-xs font-semibold text-confirmed whitespace-nowrap">
                          ✓ Booked
                        </span>
                      ) : check ? (
                        <button
                          type="button"
                          className="btn btn-secondary min-h-0 px-3 py-1.5 text-xs whitespace-nowrap text-action"
                          onClick={() => check(p.person_id)}
                        >
                          See teams →
                        </button>
                      ) : (
                        <span className="rounded-md bg-subtle px-2 py-1 text-[11px] text-muted">Partial only</span>
                      )}
                    </div>
                  </div>
                  {isPick && pickQuote && (
                    <div className="mt-2.5 flex items-start gap-2 border-t border-line-soft pt-2 text-xs text-muted italic">
                      <Spark size={11} /> <span>“{pickQuote}”</span>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
          {limit < ordered.length && (
            <div className="border-t border-line-soft px-4 py-2.5">
              <button type="button" className={link + " text-xs"} onClick={() => setLimit(limit + 8)}>
                Show more ({limit} of {ordered.length})
              </button>
            </div>
          )}
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line-soft bg-page/50 px-4 py-2.5 text-xs text-muted">
            <span>
              {data.hidden_out_of_region > 0 && !line.remote_ok && !remote
                ? `${data.hidden_out_of_region} matching people in other regions hidden. Turn on “Include remote” to see them.`
                : "Click a name for full bio & weekly load, or click any bar for dates."}
            </span>
            <button type="button" className={link + " text-xs"} onClick={refresh}>Refresh</button>
          </div>
        </>
      )}
    </section>
  );
}
