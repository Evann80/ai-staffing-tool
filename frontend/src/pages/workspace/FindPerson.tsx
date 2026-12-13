import { useState } from "react";
import { useApi } from "../../layout/useApi";
import type { PersonFit, PersonRef, RequestLine } from "../../types";
import { AvailabilityBar, AvailabilityDays } from "./Candidates";
import { type Actions, Failure, label, levels, link, period, primary, secondary } from "./common";
import { Person } from "./Person";
import { searchPeople } from "../search";

type Props = Actions & { line: RequestLine; remote: boolean };
type Search = { name: string; selected?: number };

// Keep the checked person when a remote-work change resets the generated options.
export function usePersonSearch(props: Props) {
  const [search, setSearch] = useState<Search | null>(null);
  const open = search !== null;
  const button = (
    <button type="button" className={secondary + " text-action aria-expanded:border-action aria-expanded:bg-action-tint"}
      aria-expanded={open} onClick={() => setSearch(open ? null : { name: "" })}>
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor"
        strokeWidth="2" strokeLinecap="round" aria-hidden="true">
        {open ? <path d="M6 6l12 12M18 6 6 18" /> : <><circle cx="10" cy="10" r="7" /><path d="m15 15 6 6" /></>}
      </svg>
      {open ? "Close search" : "Find a person"}
    </button>
  );
  const panel = search && <FindPerson {...props} {...search} update={setSearch} />;
  return { button, panel };
}

function FindPerson({ name, selected, update, ...props }: Props & Search & { update: (next: Search) => void }) {
  const { data, error, retry } = useApi<PersonRef[]>(props.userId, "/people");
  const matches = searchPeople(data ?? [], name);
  return (
    <section aria-label="Find a person" className="surface space-y-3 p-4 text-sm">
      <div className="flex flex-wrap items-center gap-3">
        <input type="search" autoFocus aria-label="Person’s name" placeholder="Type a name…"
          className="field w-full sm:max-w-xs" value={name}
          onChange={(event) => update({ name: event.target.value })} />
        {selected !== undefined
          ? <button className={link} onClick={() => update({ name })}>Back to matches</button>
          : <p className="text-muted">Check skills and availability without booking anyone.</p>}
      </div>
      {error ? <Failure error={error} retry={retry} /> : !data ? (
        <p role="status">Loading names…</p>
      ) : selected !== undefined ? (
        <Fit key={String(props.remote)} {...props} personId={selected} />
      ) : name.trim().length < 2 ? (
        <p className="text-muted">Enter at least two letters to search across all regions.</p>
      ) : !matches.length ? (
        <p role="status">No names found. Try part of a first or last name.</p>
      ) : (
        <div className="divide-y divide-line-soft">
          {matches.slice(0, 6).map((person) => (
            <button key={person.person_id} onClick={() => update({ name, selected: person.person_id })}
              className="flex w-full cursor-pointer items-center justify-between gap-2 rounded-md p-2 text-left hover:bg-page">
              <span><b className="font-semibold">{person.full_name}</b> · {person.city}</span>
              <span className="shrink-0 text-action">Check fit →</span>
            </button>
          ))}
          {matches.length > 6 && <p className="pt-2 text-muted">6 of {matches.length} matches. Keep typing to narrow the list.</p>}
        </div>
      )}
    </section>
  );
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
    <div className="space-y-3 border-t border-line-soft pt-3" aria-live="polite">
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
      <AvailabilityBar candidate={candidate} />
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
            `${person.full_name} proposed for ${line.label}. Review all lines before confirming.`,
          )}>{replacing ? "Propose replacement" : `Propose ${person.full_name}`}</button>
        </div>
      ) : (
        <ul className="list-disc space-y-1 pl-5 text-ink-soft">
          {blockers.map((reason) => <li key={reason}>{reason}</li>)}
        </ul>
      )}
    </div>
  );
}
