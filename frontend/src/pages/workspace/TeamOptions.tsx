import { useRef, useState } from "react";
import type { RequestLine, StaffingOption, StaffingOptions } from "../../types";
import { Spark } from "../request/RequestUi";
import { type Actions, AiBadge, day, link, period, primary } from "./common";
import { scheduleDifference, selectedTeam, teamsWithPerson } from "./comparison";
import { Person } from "./Person";
import { hasProposal } from "./plan";
import { timeline } from "./timeline";

const markers = ["bg-[#5587d6]", "bg-[#d58c35]", "bg-[#3d997a]", "bg-[#976cc3]", "bg-[#c76c73]"];

export type TeamLookup = { personId: number; showTeams: () => void };

type Props = {
  lookup?: TeamLookup;
  userId: number;
  line: RequestLine;
  data: StaffingOptions;
  busy: boolean;
  remote: boolean;
  save?: Actions["save"];
};

function Schedule({ line, team, colours }: {
  line: RequestLine;
  team: StaffingOption;
  colours: Map<number, string>;
}) {
  const people = new Map(team.assignments.map((a) => [a.person_id, a.full_name]));
  const rows = timeline(line, team.assignments);
  return (
    <>
      <span className="flex w-full flex-col gap-1">
        {[...people].slice(0, 4).map(([id, name]) => {
          const slots = team.assignments.filter((a) => a.person_id === id);
          const first = slots[0];
          const whole = first.start_date === line.start_date && first.end_date === line.end_date;
          return (
            <span key={id} className="flex flex-wrap items-baseline justify-between gap-x-1 text-[13px]">
              <span className="flex items-center gap-1.5 font-medium">
                <span className={`size-2 shrink-0 rounded-sm ${colours.get(id)}`} />
                {name}
              </span>
              <span className="text-xs text-muted @max-[220px]:w-full @max-[220px]:pl-3.5">
                {slots.length > 1 ? `${slots.length} periods` : whole ? "Full period" : period(first)}
              </span>
            </span>
          );
        })}
        {people.size > 4 && <span className="text-xs text-muted">+ {people.size - 4} more</span>}
      </span>
      <span aria-hidden="true" className="mt-auto flex w-full flex-col gap-1">
        {rows.map((row, i) => (
          <span key={i} className="relative block h-1.5 rounded bg-line-soft">
            {row.map(({ assignment, left, width }, j) => (
              <span key={j} title={`${assignment.full_name} · ${period(assignment, true)} · ${assignment.fte} FTE`}
                className={`absolute inset-y-0 min-w-px rounded-xs ${colours.get(assignment.person_id)}`}
                style={{ left: `${left}%`, width: `${width}%` }} />
            ))}
          </span>
        ))}
      </span>
    </>
  );
}

function ScheduleDifference({ teams, selectedKey }: { teams: StaffingOption[]; selectedKey: string }) {
  const difference = scheduleDifference(teams);
  if (!difference?.keys.includes(selectedKey)) return null;
  const { keys, name, field, values } = difference;
  const verb = { start_date: "starts", end_date: "finishes", fte: "works" }[field];
  const showYear = field !== "fte" && new Set(values.map((v) => String(v).slice(0, 4))).size > 1;
  const list = new Intl.ListFormat("en");
  const comparison = values.map((value, i) =>
    `${typeof value === "number" ? `${value} FTE` : day(value, showYear)} in ${keys[i]}`,
  );
  return (
    <p className="mb-3 rounded-lg bg-ready-bg px-3 py-2 text-[13px] leading-relaxed text-ready">
      Teams {list.format(keys)} have the same people. {name} {verb}{" "}
      <strong className="font-semibold">{list.format(comparison)}.</strong>
    </p>
  );
}

export function TeamOptions(props: Props) {
  const { data, line, lookup } = props;
  const [selected, setSelected] = useState(data.options[0]);
  const option = selectedTeam(selected, data.options);
  const details = useRef<HTMLDivElement>(null);

  function inspect(team: StaffingOption) {
    setSelected(team);
    lookup?.showTeams();
    // Stacked options can put the selected schedule several screens below a tap.
    requestAnimationFrame(() => {
      const panel = details.current;
      if (!panel) return;
      if (lookup || window.innerWidth < 640) {
        panel.focus({ preventScroll: true });
        if (panel.getBoundingClientRect().top > window.innerHeight / 2) panel.scrollIntoView();
      } else {
        panel.querySelector("header")?.scrollIntoView({ block: "nearest" });
      }
    });
  }

  if (lookup) {
    const matches = teamsWithPerson(data.options, lookup.personId);
    return (
      <div className="surface space-y-3 p-4 text-sm">
        {matches.length ? (
          <>
            <h3 className="font-semibold">Teams with {matches[0].slots[0].full_name}</h3>
            <div className="grid gap-2 sm:grid-cols-2">
              {matches.map(({ team, slots }) => (
                <button key={team.key} className="rounded-lg border border-input p-3 text-left hover:border-action hover:bg-action-tint"
                  onClick={() => inspect(team)}>
                  <span className="block font-semibold text-action">Review team {team.key} →</span>
                  <span className="text-[13px] text-muted">{team.coverage_pct}% of the need covered</span>
                  {slots.map((slot) => (
                    <span key={slot.start_date} className="mt-1 block font-mono text-xs">{period(slot, true)} · {slot.fte} FTE</span>
                  ))}
                </button>
              ))}
            </div>
          </>
        ) : (
          <>
            <p>No suggested team includes this person.</p>
            <button className={link} onClick={lookup.showTeams}>View all team options →</button>
          </>
        )}
      </div>
    );
  }

  // A single schedule has nothing to compare. Show its people and action directly.
  if (data.options.length === 1 && option) {
    return (
      <div role="group" aria-label="Team options" ref={details} tabIndex={-1} className="scroll-mt-4 rounded-[15px]">
        <TeamDetails {...props} option={option} />
      </div>
    );
  }

  // The same colours follow each person across options, even after re-ranking.
  const colours = new Map<number, string>();
  for (const team of [...data.options].sort((a, b) => a.key.localeCompare(b.key))) {
    for (const { person_id } of team.assignments) {
      if (!colours.has(person_id)) colours.set(person_id, markers[colours.size % markers.length]);
    }
  }

  return (
    <>
      <div role="group" aria-label="Team options"
        className="grid gap-2.5 [grid-template-columns:repeat(auto-fit,minmax(min(100%,205px),1fr))]">
        {data.options.map((team, index) => {
          const person = line.headcount === 1 && team.assignments.length === 1 ? team.assignments[0] : null;
          return (
            <button key={team.key} aria-pressed={option === team} onClick={() => inspect(team)}
              className="group @container flex min-w-0 flex-col gap-2.5 rounded-xl border border-input bg-surface p-3.5 text-left text-sm hover:border-action/60 aria-pressed:border-action aria-pressed:bg-action-tint aria-pressed:ring-1 aria-pressed:ring-action">
              <span className="flex w-full flex-wrap items-center justify-between gap-1">
                <span className="inline-flex items-center gap-2 font-semibold">
                  <span className="grid size-4 place-items-center rounded-full border border-[#948b7d] group-aria-pressed:border-action group-aria-pressed:bg-action" aria-hidden="true">
                    {option === team && <span className="size-1.5 rounded-full bg-white" />}
                  </span>
                  {person?.full_name ?? `Team ${team.key}`}
                </span>
                <span className={`text-[13px] font-semibold ${team.short_days ? "text-needs-info" : "text-confirmed"}`}>
                  {team.coverage_pct}% covered
                </span>
              </span>
              {person ? (
                <span className="font-mono text-[13px] text-ink-soft">{period(person, true)} · {person.fte} FTE</span>
              ) : <Schedule line={line} team={team} colours={colours} />}
              <span className="flex w-full flex-wrap items-center gap-1 text-xs font-medium text-muted">
                {person && <span>Option {team.key}{(data.ai && index === 0 || team.short_days > 0) ? " ·" : ""}</span>}
                {data.ai && index === 0 ? <span className="inline-flex items-center gap-1 text-action"><Spark size={14} /> Mistral’s pick</span>
                  : team.short_days ? <span className="text-needs-info">{team.short_days} FTE-days open</span> : !person && team.title}
              </span>
            </button>
          );
        })}
      </div>
      {option ? (
        <div ref={details} tabIndex={-1} className="scroll-mt-4 rounded-[15px]">
          <ScheduleDifference teams={data.options} selectedKey={option.key} />
          <TeamDetails key={option.key} {...props} option={option} />
        </div>
      ) : (
        <p role="status" className="text-sm text-needs-info">Your selected team has changed. Choose an option to review it again.</p>
      )}
    </>
  );
}

function TeamDetails({ userId, line, data, busy, save, option, remote }: Props & { option: StaffingOption }) {
  const recommended = !!data.ai && option === data.options[0];
  const replacing = hasProposal(line);
  const individual = line.headcount === 1 && option.assignments.length === 1;
  const name = individual ? option.assignments[0].full_name : `Team ${option.key}`;
  const choice = individual ? name : `team ${option.key}`;
  return (
    <article className="surface text-sm">
      <header className="flex scroll-m-4 flex-wrap items-center justify-between gap-3 border-b border-line-soft px-5 py-3.5">
        <div>
          <h4 className="text-base font-semibold">{individual ? "Option" : "Team"} {option.key} · {option.title}</h4>
          {data.options.length === 1 && (
            <p className={option.short_days ? "text-needs-info" : "text-confirmed"}>
              {option.coverage_pct}% covered{option.short_days > 0 && ` · ${option.short_days} FTE-days open`}
            </p>
          )}
          {save && <p className="mt-1 text-[13px] text-muted">
            {replacing ? "Replaces this need’s proposal only." : "Review before booking. You can still change this choice."}
          </p>}
          {save && remote && <p className="text-[13px] font-medium text-needs-info">Adding this team enables remote work for this need.</p>}
        </div>
        {save && (
          <button className={primary + " max-sm:w-full"} disabled={busy || !option.assignments.length}
            onClick={() => save(
              `/proposals/${data.proposal_id}/apply`,
              { option_key: option.key },
              `${name} added to the proposal for ${line.label}.`,
            )}>
            {replacing ? `Replace with ${choice}` : `Add ${choice} to proposal`} <span aria-hidden="true">→</span>
          </button>
        )}
      </header>
      <div className="space-y-3 px-5 py-4">
        <ul className="space-y-2.5">
          {option.assignments.map((item, index) => (
            <li key={index} className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
              <span className="font-semibold"><Person userId={userId} person={item} range={line} /></span>
              <span className="font-mono text-[13px] text-ink-soft">{period(item, true)} · {item.fte} FTE</span>
            </li>
          ))}
        </ul>
        {!!option.uncovered?.length && (
          <div className="space-y-1 rounded-lg bg-needs-info-bg px-3 py-2 text-needs-info">
            {option.uncovered.map((gap) => (
              <p key={gap.start_date}>{gap.fte} FTE still needed · {period(gap, true)}</p>
            ))}
          </div>
        )}
        <div className="space-y-2 border-t border-line-soft pt-3">
          {recommended && data.ai && <AiBadge ai={data.ai} />}
          <p className="leading-relaxed text-ink-soft">{option.rationale}</p>
        </div>
        {!!option.evidence?.length && (
          <details className="space-y-2">
            <summary className={link}>Read profile excerpts ({option.evidence.length})</summary>
            {option.evidence.map((evidence, index) => {
              const person = option.assignments.find((item) => item.person_id === evidence.person_id);
              return (
                <blockquote key={index} className="border-l-2 border-brand pl-3 text-muted">
                  <span className="font-medium">{person?.full_name ?? "Profile"} · </span>
                  “{evidence.quote}”
                </blockquote>
              );
            })}
          </details>
        )}
        {recommended && !option.evidence?.length && <p className="text-muted">No verified profile quotes.</p>}
      </div>
    </article>
  );
}
