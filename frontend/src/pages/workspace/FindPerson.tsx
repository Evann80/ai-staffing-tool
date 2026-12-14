import { useState } from "react";
import { useApi } from "../../layout/useApi";
import type { Conflict, PersonFit, PersonRef, RequestLine } from "../../types";
import { AvailabilityBar, AvailabilityDays, Candidates } from "./Candidates";
import { type Actions, Failure, label, link, period, primary } from "./common";
import { levels } from "../../layout/format";
import { Person } from "./Person";
import { searchPeople } from "../search";

type Props = Actions & { line: RequestLine; remote: boolean };
type PickerProps = Props & {
  visible: boolean;
  conflict: Conflict | null;
  clearPeriod: () => void;
  showTeams: () => void;
  selected?: number;
  setSelected: (personId?: number) => void;
};

export function FindPerson({ visible, conflict, clearPeriod, showTeams, selected, setSelected, ...props }: PickerProps) {
  const [name, setName] = useState("");
  const searching = !!name.trim();
  const { data, error, retry } = useApi<PersonRef[]>(props.userId, visible && searching ? "/people" : null);
  // Preserve the typed name across tabs without loading candidate calendars in the background.
  if (!visible) return null;
  const matches = searchPeople(data ?? [], name);
  const multiple = props.line.headcount !== 1;

  return (
    <section aria-label="Find a person" className="space-y-3 text-sm">
      {multiple && selected === undefined && (
        <p className="rounded-lg bg-ready-bg px-4 py-3 text-ready">
          This need has {props.line.headcount} seats. Check individual profiles here, then{" "}
          <button className="font-semibold underline underline-offset-2" onClick={showTeams}>choose a team</button> to staff them together.
        </p>
      )}
      {conflict ? (
        <Candidates {...props} conflict={conflict} clearPeriod={clearPeriod} />
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-3">
            <input type="search" aria-label="Person’s name" placeholder="Search everyone by name…"
              className="field w-full sm:max-w-xs" value={name}
              onChange={(event) => { setName(event.target.value); setSelected(undefined); }} />
            {selected !== undefined
              ? <button className={link} onClick={() => setSelected(undefined)}><span aria-hidden="true">←</span> Back to {searching ? "matches" : "candidates"}</button>
              : <p className="text-[13px] text-muted">{multiple ? "Search by name across all regions." : "Check skills and availability before choosing."}</p>}
          </div>
          {selected !== undefined ? (
            <div className="surface scroll-mt-6 p-5" ref={focusFit} tabIndex={-1}>
              <Fit key={String(props.remote)} {...props} personId={selected} />
            </div>
          ) : !searching ? (
            <Candidates {...props} conflict={null} clearPeriod={clearPeriod} check={setSelected} />
          ) : error ? <Failure error={error} retry={retry} /> : !data ? (
            <p role="status">Loading names…</p>
          ) : name.trim().length < 2 ? (
            <p role="status" className="text-muted">Enter at least two letters to search across all regions.</p>
          ) : !matches.length ? (
            <p role="status">No names found. Try part of a first or last name.</p>
          ) : (
            <div className="surface divide-y divide-line-soft p-2">
              {matches.slice(0, 8).map((person) => (
                <button key={person.person_id} onClick={() => setSelected(person.person_id)}
                  className="flex w-full items-center justify-between gap-2 rounded-md p-3 text-left hover:bg-page">
                  <span><b className="font-semibold">{person.full_name}</b> · {person.city}</span>
                  <span className="shrink-0 font-medium text-action">Check fit →</span>
                </button>
              ))}
              {matches.length > 8 && <p className="p-3 text-muted">8 of {matches.length} matches. Keep typing to narrow the list.</p>}
            </div>
          )}
        </>
      )}
    </section>
  );
}

function focusFit(panel: HTMLDivElement | null) {
  if (!panel) return;
  panel.focus({ preventScroll: true });
  if (panel.getBoundingClientRect().top < 0) panel.scrollIntoView();
}

function Fit({ userId, line, remote, save, personId }: Props & { personId: number }) {
  const path = `/lines/${line.line_id}/people/${personId}`;
  const { data, error, retry } = useApi<PersonFit>(userId, path + `?include_remote=${remote}`);
  if (error) return <Failure error={error} retry={retry} />;
  if (!data) return <p role="status">Checking skills and availability…</p>;

  const { candidate, assignment, blockers, replaces } = data;
  const replacing = replaces.length > 0;
  const confirmed = line.assignments.some((item) => item.status === "confirmed");
  const { person } = candidate;
  return (
    <div className="space-y-3" aria-live="polite">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <span className="font-semibold text-action"><Person person={person} userId={userId} range={line} /></span>
          <span className="text-muted"> · {label(person.seniority)} · {person.job_title} · {person.city}, {person.region_code}</span>
          {candidate.skill_matches.map((skill) => (
            <p key={skill.skill_id} className="mt-1 text-[13px]">
              {skill.name} · {levels[skill.level]} · {levels[skill.min_level]} {skill.required ? "required" : "preferred"}
            </p>
          ))}
        </div>
        <AvailabilityDays candidate={candidate} fte={line.fte} />
      </div>
      <AvailabilityBar candidate={candidate} showLabel />
      {assignment ? (
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line-soft pt-3">
          <div className="space-y-1">
            {replacing && (
              <p className="font-semibold">
                {replaces.join(", ")} <span className="mx-1 text-muted" aria-hidden="true">→</span>
                <span className="sr-only"> replaced by </span>
                {replaces.length === 1 && replaces[0] === person.full_name ? "Full period" : person.full_name}
              </p>
            )}
            <p className="font-medium text-confirmed">Full coverage · {assignment.fte} FTE · {period(assignment, true)}</p>
            {data.enable_remote && <p className="text-needs-info">Proposing will enable remote work for this line.</p>}
            <p className="text-[13px] text-muted">
              {confirmed ? "Current bookings stay in place until you confirm staffing." : "Only confirmation reserves capacity."}
            </p>
          </div>
          <button className={primary + " max-sm:w-full"} onClick={() => save(
            path + "/propose", { event_id: data.event_id, include_remote: remote },
            `${person.full_name} added to the proposal for ${line.label}.`,
          )}>{replacing ? `Replace with ${person.full_name}` : `Add ${person.full_name} to proposal`} <span aria-hidden="true">→</span></button>
        </div>
      ) : (
        <ul className="list-disc space-y-1 pl-5 text-ink-soft">
          {blockers.map((reason) => <li key={reason}>{reason}</li>)}
        </ul>
      )}
    </div>
  );
}
