import { useState } from "react";
import { useApi } from "../../layout/useApi";
import type { PersonFit, PersonRef, RequestLine } from "../../types";
import { AvailabilityBar, AvailabilityDays } from "./Candidates";
import { type Actions, Failure, label, levels, link, period, primary } from "./common";
import { Person } from "./Person";
import { searchPeople } from "./personSearch";

type Props = Actions & { line: RequestLine; remote: boolean };

export function FindPerson(props: Props) {
  const [open, setOpen] = useState(false);
  return (
    <div>
      <button className={link} aria-expanded={open} onClick={() => setOpen(!open)}>
        {open ? "Close person search" : "Find a person"}
      </button>
      {open && <Search {...props} />}
    </div>
  );
}

function Search(props: Props) {
  const [name, setName] = useState("");
  const [selected, setSelected] = useState<number>();
  const { data, error, retry } = useApi<PersonRef[]>(props.userId, "/people");
  const matches = searchPeople(data ?? [], name);
  return (
    <section aria-label="Find a person" className="surface mt-2 space-y-3 p-4 text-sm">
      <div className="flex flex-wrap items-center gap-3">
        <input type="search" autoFocus aria-label="Person’s name" placeholder="Type a name…"
          className="field w-full sm:max-w-xs" value={name}
          onChange={(event) => { setName(event.target.value); setSelected(undefined); }} />
        <p className="text-muted">{props.line.label} · {period(props.line, true)} · Checking availability won’t book anyone.</p>
        {selected && <button className={link} onClick={() => setSelected(undefined)}>Back to matches</button>}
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
            <button key={person.person_id} onClick={() => setSelected(person.person_id)}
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

  const { candidate, assignment, blockers } = data;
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
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <p className="font-medium text-confirmed">Full coverage · {assignment.fte} FTE · {period(assignment, true)}</p>
            {data.enable_remote && <p className="text-needs-info">Proposing will enable remote work for this line.</p>}
            <p className="text-muted">Only confirmation reserves capacity.</p>
          </div>
          <button className={primary} onClick={() => save(
            path + "/propose", { event_id: data.event_id, include_remote: remote },
            `${person.full_name} proposed for ${line.label}. Review all lines before confirming.`,
          )}>Propose {person.full_name}</button>
        </div>
      ) : (
        <ul className="list-disc space-y-1 pl-5 text-ink-soft">
          {blockers.map((reason) => <li key={reason}>{reason}</li>)}
        </ul>
      )}
    </div>
  );
}
