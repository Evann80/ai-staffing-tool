import { useEffect, useRef, useState } from "react";
import { api, ConflictError } from "../../api";
import { useApi } from "../../layout/useApi";
import type { Conflict, RequestLine, StaffingOptions } from "../../types";
import { Spark } from "../request/RequestUi";
import {
  type Actions, coverage, Failure, levels, link, messageOf, period, primary, secondary, volume,
} from "./common";
import { FindPerson } from "./FindPerson";
import { TeamOptions, type TeamLookup } from "./TeamOptions";
import { plannedPeople } from "./plan";

type LineProps = Actions & { line: RequestLine; clearProposalError?: () => void };

type OptionsProps = LineProps & {
  remote: boolean;
  readOnly: boolean;
  browse: () => void;
  lookup?: TeamLookup;
};

function Options({ userId, save, line, remote, readOnly, browse, lookup, clearProposalError }: OptionsProps) {
  const base = `/lines/${line.line_id}/options`;
  const path = `${base}?include_remote=${remote}`;
  // Keep the last review visible while comparing. Only read the saved preview before a manual action.
  const [manual, setManual] = useState<StaffingOptions | null>();
  const [busy, setBusy] = useState(false);
  const [compared, setCompared] = useState(false);
  const [error, setError] = useState("");
  const saved = useApi<StaffingOptions | null>(userId, remote || manual !== undefined ? null : base);
  const data = manual === undefined ? saved.data : manual;
  const failure = error || saved.error;
  const [polls, setPolls] = useState(0);
  const waiting = saved.loading || (saved.data?.generating && polls < 60);
  useEffect(() => {
    if (!saved.data?.generating || !waiting) return;
    const timer = window.setTimeout(() => {
      setPolls((count) => count + 1);
      saved.retry();
    }, 1000);
    return () => window.clearTimeout(timer);
  }, [saved.data, saved.retry, waiting]);

  async function generate(recommend: boolean) {
    clearProposalError?.();
    setBusy(true);
    setCompared(recommend);
    setError("");
    setManual(recommend ? data : null);
    try {
      setManual(await api<StaffingOptions>(userId, recommend ? path : path + "&recommend=false", {}));
    } catch (reason) {
      // An unavailable comparison can be retried. A stale proposal cannot be used again.
      if (reason instanceof ConflictError) setManual(null);
      setError(messageOf(reason));
    } finally {
      setBusy(false);
    }
  }

  const empty = data && !data.issue && !data.generating && !data.options.length;
  const available = !!data?.options.length;
  return (
    <section aria-label={readOnly ? "Team preview" : "Team suggestions"} className="space-y-3.5">
      {failure && <Failure error={failure} />}
      {waiting ? (
        <p role="status" className="surface p-5 text-sm text-muted">Preparing team options…</p>
      ) : !available && (
        <div className="surface flex flex-wrap items-center justify-between gap-4 p-5">
          <div className="max-w-lg space-y-1">
            <h3 className="font-semibold">
              {empty ? "No match for these requirements" : readOnly ? "No current team preview"
                : data?.issue === "stale" ? "Availability changed" : "Find teams for this need"}
            </h3>
            <p className="text-sm leading-relaxed text-muted">
              {data?.issue === "failed" && "Automatic matching stopped. "}
              {data?.generating && "Suggestions are taking longer than expected. "}
              {empty && !remote && !line.remote_ok ? "Include remote candidates to widen the search, or check a person’s skills and availability by name."
                : empty ? "Check individual skills and availability, or review the requirements with the account lead."
                : readOnly ? "You can still check candidates while you wait."
                : "Compare schedules based on the required skills and availability. You can also look up a person by name."}
            </p>
          </div>
          <div className="flex flex-wrap gap-3">
            {!readOnly && (
              <button className={empty ? secondary : primary} disabled={busy} onClick={() => generate(false)}>
                {busy ? "Finding teams…" : empty || data?.issue ? "Retry search" : "Find teams"}
              </button>
            )}
            {!lookup && (empty || readOnly || failure) && <button className={link} onClick={browse}>Browse people →</button>}
          </div>
        </div>
      )}
      {data && available && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2" hidden={!!lookup}>
            <h3 className="text-sm font-medium text-ink-soft">
              {readOnly ? "Team preview" : data.options.length === 1 ? "One suggested schedule"
                : line.headcount === 1 ? "Select an option to review the fit" : "Choose a team to see its schedule"}
            </h3>
            {!readOnly && (
              <button className={link + " inline-flex items-center gap-1.5"} disabled={busy} onClick={() => generate(true)}>
                <Spark /> {busy ? "Comparing experience…" : data.ai ? "Refresh recommendation" : "Compare with Mistral"}
              </button>
            )}
          </div>
          {!lookup && !data.ai && !busy && compared && !failure && (
            <p role="status" className="text-[13px] text-muted">No recommendation available. You can still choose a team based on skills and availability.</p>
          )}
          <TeamOptions lookup={lookup} userId={userId} line={line} data={data} busy={busy} remote={remote} save={readOnly ? undefined : save} />
        </>
      )}
    </section>
  );
}

type Props = LineProps & {
  region: string;
  awaitingInfo: boolean;
  conflict: Conflict | null;
  clearPeriod: () => void;
};

export function Matching({ region, awaitingInfo, conflict, clearPeriod, ...options }: Props) {
  const { line } = options;
  const [remote, setRemote] = useState(false);
  const [people, setPeople] = useState(!!conflict);
  const [selected, setSelected] = useState<number>();
  const teamTab = useRef<HTMLButtonElement>(null);
  const complete = !line.missing_fields.length;
  const multiple = line.headcount !== 1;
  const { proposed, names } = plannedPeople(line);

  function showTeams() {
    setPeople(false);
    teamTab.current?.focus();
  }

  const lookup = people && multiple && !conflict && selected !== undefined
    ? { personId: selected, showTeams }
    : undefined;
  return (
    <div className="min-w-0 space-y-3">
      <div className="space-y-2">
        <h2 className="section-title">{line.label}</h2>
        <div className="flex flex-wrap gap-x-3 gap-y-1 text-sm text-ink-soft">
          <span className="font-semibold">{volume(line)}</span>
          <span>{period(line, true)}{line.working_days != null && ` · ${line.working_days} working ${line.working_days === 1 ? "day" : "days"}`}</span>
          <span>{region}{line.remote_ok ? " · Remote allowed" : " · On site"}</span>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {line.skills.map((skill) => (
            <span key={skill.skill_id} className="rounded-md bg-line-soft px-2 py-1 text-xs font-medium text-ink-soft">
              {skill.name} · {levels[skill.min_level]}{!skill.required && " (preferred)"}
            </span>
          ))}
        </div>
      </div>
      {names.length > 0 && (
        <div className="space-y-1 rounded-lg bg-ready-bg px-4 py-3 text-[13px] text-ready">
          <p><strong className="font-semibold">{proposed ? "Proposed" : "Booked"} · {names.join(", ")}</strong></p>
          <p>A new choice replaces this need’s entire schedule. Bookings change only when you confirm.</p>
          {line.uncovered.length > 0 && line.staffing.state !== "not_staffed" && (
            <details>
              <summary className="cursor-pointer font-medium">Gaps in confirmed coverage · {coverage(line.staffing)}</summary>
              {line.uncovered.map((gap) => (
                <p key={gap.start_date}>{period(gap, true)} · {gap.fte} FTE open</p>
              ))}
            </details>
          )}
        </div>
      )}
      {!complete ? (
        <p className="surface p-5 text-sm text-muted">Ask the account lead for the missing details to see teams for this need.</p>
      ) : (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-3">
            <div role="group" aria-label="Staffing method" className="inline-flex max-w-full rounded-[11px] bg-line-soft p-1">
              <button ref={teamTab} className="segment" aria-pressed={!people} onClick={showTeams}>
                <svg aria-hidden="true" width="17" height="17" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round">
                  <circle cx="7" cy="6" r="3" /><path d="M1.5 17v-1a5.5 4 0 0 1 11 0v1M13 3a3 3 0 0 1 0 6m2 3a4 4 0 0 1 3.5 4v1" />
                </svg>
                {awaitingInfo ? "Team preview" : multiple ? "Team options" : "Suggestions"}
              </button>
              <button className="segment" aria-pressed={people} onClick={() => setPeople(true)}>
                <svg aria-hidden="true" width="16" height="16" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
                  <circle cx="8" cy="8" r="5.8" /><path d="m12.5 12.5 5.2 5.2" />
                </svg>
                {multiple || awaitingInfo ? "Browse people" : "Search people"}
              </button>
            </div>
            {!line.remote_ok && (
              <button role="switch" aria-checked={remote} className="switch" onClick={() => setRemote(!remote)}>
                Include remote candidates
              </button>
            )}
          </div>
          {awaitingInfo && <p className="text-sm text-needs-info">Preview only. You can propose a team once the account lead clarifies this request.</p>}
          {/* Switching methods keeps a reviewed schedule. Changing remote permission invalidates it. */}
          <FindPerson {...options} visible={people} remote={remote} conflict={conflict} clearPeriod={clearPeriod}
            showTeams={showTeams} selected={selected} setSelected={setSelected} />
          <div hidden={people && !lookup}>
            <Options key={String(remote)} {...options} remote={remote} readOnly={awaitingInfo}
              lookup={lookup} browse={() => setPeople(true)} />
          </div>
        </>
      )}
    </div>
  );
}
