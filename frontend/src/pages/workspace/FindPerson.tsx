import { useState } from "react";
import { levels } from "../../layout/format";
import { Avatar } from "../../layout/icons";
import { useApi } from "../../layout/useApi";
import type { Conflict, PersonFit, PersonRef, RequestLine } from "../../types";
import { searchPeople } from "../search";
import { AvailabilityBar, AvailabilityDays, Candidates } from "./Candidates";
import { type Actions, Failure, label, link, period, primary } from "./common";
import { ManualTeamBuilder, ManualToggleButton } from "./ManualTeamBuilder";
import { Person } from "./Person";

type Props = Actions & { line: RequestLine; remote: boolean };
type PickerProps = Props & {
  eventId: number | null;
  visible: boolean;
  conflict: Conflict | null;
  clearPeriod: () => void;
  showTeams: () => void;
  selected?: number;
  setSelected: (personId?: number) => void;
  manualIds: number[];
  onToggleManual: (personId: number) => void;
  onRemoveManual: (personId: number) => void;
  onClearManual: () => void;
  readOnly?: boolean;
  pickPersonId?: number;
  pickQuote?: string;
  draftPersonIds?: Set<number>;
  confirmedPersonIds?: Set<number>;
  onUnstage?: () => void;
};

export function FindPerson({
  eventId, visible, conflict, clearPeriod, showTeams, selected, setSelected, manualIds, onToggleManual, onRemoveManual, onClearManual, readOnly, pickPersonId, pickQuote, draftPersonIds, confirmedPersonIds, onUnstage, ...props
}: PickerProps) {
  const [name, setName] = useState("");
  const searching = !!name.trim();
  const { data, error, retry } = useApi<PersonRef[]>(props.userId, visible && searching ? "/people" : null);
  if (!visible) return null;
  const matches = searchPeople(data ?? [], name);
  const multiple = props.line.headcount !== 1;
  const manualSet = new Set(manualIds);

  return (
    <section aria-label="Find a person" className="space-y-3.5 text-sm">
      {conflict ? (
        <Candidates {...props} conflict={conflict} clearPeriod={clearPeriod} />
      ) : (
        <>
          <ManualTeamBuilder
            userId={props.userId}
            save={props.save}
            line={props.line}
            eventId={eventId}
            personIds={manualIds}
            onRemove={onRemoveManual}
            onClear={onClearManual}
            onStaged={() => {
              onClearManual();
              setSelected(undefined);
            }}
            readOnly={readOnly}
          />

          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="field flex w-full items-center gap-2 sm:max-w-xs">
              <svg aria-hidden="true" width="15" height="15" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" className="shrink-0 text-muted">
                <circle cx="8.5" cy="8.5" r="5.5" /><path d="M13 13l4.5 4.5" />
              </svg>
              <input
                type="search"
                aria-label="Search everyone by name"
                placeholder="Search everyone by name…"
                className="min-w-0 flex-1 bg-transparent text-sm text-ink focus:outline-none"
                value={name}
                onChange={(event) => { setName(event.target.value); setSelected(undefined); }}
              />
              {name && (
                <button
                  type="button"
                  aria-label="Clear search"
                  className="grid size-5 place-items-center rounded-full text-xs text-muted hover:bg-subtle"
                  onClick={() => { setName(""); setSelected(undefined); }}
                >
                  ✕
                </button>
              )}
            </div>
            {selected !== undefined ? (
              <button type="button" className={link + " text-xs"} onClick={() => setSelected(undefined)}>
                ← Back to {searching ? "search results" : "candidates"}
              </button>
            ) : (
              <p className="text-xs text-muted">
                {multiple
                  ? "Add any candidate or searched person to compose a manual team across seats."
                  : "Select a full-coverage candidate directly, or add people to build a custom team."}
              </p>
            )}
          </div>

          {selected !== undefined ? (
            <div className="surface p-5">
              <Fit
                key={String(props.remote)}
                {...props}
                personId={selected}
                readOnly={readOnly}
                showTeams={showTeams}
                inManualTeam={manualSet.has(selected)}
                onToggleManual={() => onToggleManual(selected)}
              />
            </div>
          ) : !searching ? (
            <Candidates
              {...props}
              conflict={null}
              clearPeriod={clearPeriod}
              check={setSelected}
              directSelect={multiple ? undefined : props.save}
              readOnly={readOnly}
              pickPersonId={pickPersonId}
              pickQuote={pickQuote}
              draftPersonIds={draftPersonIds}
              confirmedPersonIds={confirmedPersonIds}
              onUnstage={onUnstage}
              manualIds={manualSet}
              onToggleManual={onToggleManual}
            />
          ) : error ? (
            <Failure error={error} retry={retry} />
          ) : !data ? (
            <p role="status" className="text-xs text-muted">Loading directory…</p>
          ) : name.trim().length < 2 ? (
            <p role="status" className="text-xs text-muted">Type at least two letters to search across all regions.</p>
          ) : !matches.length ? (
            <p role="status" className="text-xs text-muted">No matching names found.</p>
          ) : (
            <div className="surface divide-y divide-line-soft p-1.5">
              {matches.slice(0, 8).map((person) => {
                const inTeam = manualSet.has(person.person_id);
                return (
                  <div
                    key={person.person_id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg p-2.5 transition hover:bg-page"
                  >
                    <button
                      type="button"
                      onClick={() => setSelected(person.person_id)}
                      className="flex min-w-0 flex-1 items-center gap-2.5 text-left"
                    >
                      <Avatar small name={person.full_name} tone={inTeam ? "peach" : "blue"} />
                      <span className="truncate">
                        <b className="font-semibold text-ink">{person.full_name}</b>{" "}
                        <span className="text-xs text-muted">· {person.city}</span>
                      </span>
                    </button>
                    <div className="flex shrink-0 items-center gap-2">
                      <button
                        type="button"
                        onClick={() => setSelected(person.person_id)}
                        className={link + " text-xs"}
                      >
                        Inspect fit
                      </button>
                      {!readOnly && (
                        <ManualToggleButton
                          personName={person.full_name}
                          inTeam={inTeam}
                          onToggle={() => onToggleManual(person.person_id)}
                          compact
                        />
                      )}
                    </div>
                  </div>
                );
              })}
              {matches.length > 8 && (
                <p className="p-2.5 text-xs text-muted">Showing 8 of {matches.length} matches. Keep typing to narrow.</p>
              )}
            </div>
          )}
        </>
      )}
    </section>
  );
}

function Fit({
  userId, line, remote, save, personId, readOnly, showTeams, inManualTeam, onToggleManual,
}: Props & {
  personId: number;
  readOnly?: boolean;
  showTeams: () => void;
  inManualTeam: boolean;
  onToggleManual: () => void;
}) {
  const path = `/lines/${line.line_id}/people/${personId}`;
  const { data, error, retry } = useApi<PersonFit>(userId, `${path}?include_remote=${remote}`);
  if (error) return <Failure error={error} retry={retry} />;
  if (!data) return <p role="status" className="text-xs text-muted">Checking skills and availability…</p>;

  const { candidate, assignment, blockers, replaces } = data;
  const replacing = replaces.length > 0;
  const { person } = candidate;
  const multiSeat = line.headcount !== 1;
  const visibleBlockers = blockers.filter((b) => !multiSeat || !b.includes("multiple seats"));

  return (
    <div className="space-y-3.5" aria-live="polite">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <Avatar name={person.full_name} tone="blue" />
          <div>
            <Person person={person} userId={userId} range={line} className="font-semibold text-action hover:underline" />
            <p className="text-xs text-muted">{label(person.seniority)} · {person.job_title} · {person.city}, {person.region_code}</p>
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {candidate.skill_matches.map((skill) => (
                <span key={skill.skill_id} className={`rounded px-2 py-0.5 text-[11px] font-medium ${
                  skill.level >= skill.min_level ? "bg-confirmed-bg text-confirmed" : "bg-needs-info-bg text-needs-info"
                }`}>
                  {skill.name} · {levels[skill.level]} ({levels[skill.min_level]} {skill.required ? "req." : "pref."})
                </span>
              ))}
            </div>
          </div>
        </div>
        <AvailabilityDays candidate={candidate} fte={line.fte} />
      </div>

      <AvailabilityBar candidate={candidate} showLabel />

      {assignment && !readOnly ? (
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line-soft pt-3">
          <div className="space-y-0.5 text-xs">
            <p className="font-semibold text-confirmed">Full coverage · {assignment.fte} FTE · {period(assignment, true)}</p>
            {data.enable_remote && <p className="text-needs-info">Selecting enables remote work for this need.</p>}
            <p className="text-muted">No capacity is reserved until you confirm bookings.</p>
          </div>
          <div className="flex flex-wrap items-center gap-2 max-sm:w-full">
            <ManualToggleButton
              personName={person.full_name}
              inTeam={inManualTeam}
              onToggle={onToggleManual}
            />
            <button
              type="button"
              className={primary + " max-sm:flex-1"}
              onClick={() => save(
                `${path}/propose`,
                { event_id: data.event_id, include_remote: remote },
                `${person.full_name} selected for ${line.label}.`,
              )}
            >
              {replacing ? `Replace with ${person.full_name}` : `Select ${person.full_name}`}
            </button>
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap items-start justify-between gap-3 border-t border-line-soft pt-3 text-xs text-ink-soft">
          <div className="min-w-0 flex-1 space-y-1.5">
            {visibleBlockers.map((reason) => (
              <p key={reason} className="text-needs-info">ⓘ {reason}</p>
            ))}
            <p className="text-muted">
              {readOnly ? (
                <>Preview only while other details are missing, or{" "}</>
              ) : (
                <>Add {person.full_name} to the Manual team builder to stage them with non-blocking warnings, or{" "}</>
              )}
              <button type="button" className={link + " text-xs"} onClick={showTeams}>compare all teams</button>.
            </p>
          </div>
          {!readOnly && (
            <ManualToggleButton
              personName={person.full_name}
              inTeam={inManualTeam}
              onToggle={onToggleManual}
              addLabel={`+ Add ${person.full_name.split(" ")[0]} to team`}
              prominent
            />
          )}
        </div>
      )}
    </div>
  );
}
