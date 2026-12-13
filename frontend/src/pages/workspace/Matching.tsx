import { useEffect, useState } from "react";
import { api, ConflictError } from "../../api";
import { useApi } from "../../layout/useApi";
import type { Conflict, RequestLine, StaffingOption, StaffingOptions } from "../../types";
import { Candidates } from "./Candidates";
import {
  type Actions, AiBadge, card, coverage, Failure, heading, levels, link, period,
  messageOf, primary, secondary, volume,
} from "./common";
import { selectedTeam } from "./comparison";
import { usePersonSearch } from "./FindPerson";
import { Person } from "./Person";
import { timeline } from "./timeline";

const barColours = ["bg-[#deeafc] text-[#244b77]", "bg-[#fce8cb] text-[#774419]", "bg-[#dcefe4] text-[#215f46]", "bg-[#eee6fa] text-[#68467f]"];

function TeamTimeline({ option, line, colours }: {
  option: StaffingOption; line: RequestLine; colours: Map<number, string>;
}) {
  const rows = timeline(line, option.assignments);
  return (
    <span className="flex min-w-0 flex-col gap-1.5 max-md:col-span-2 max-md:row-start-2">
      {rows.map((row, i) => (
        <span key={i} className="relative block h-7 rounded-md bg-line-soft">
          {row.map(({ assignment, left, width }, j) => (
            <span key={j} title={`${assignment.full_name} · ${period(assignment, true)} · ${assignment.fte} FTE`}
              className={`absolute inset-y-0 min-w-px truncate rounded-md border-r border-surface text-[13px] leading-7 ${colours.get(assignment.person_id)}`}
              style={{ left: `${left}%`, width: `${width}%` }}>
              <span className="pl-2.5 font-medium">{assignment.full_name}</span>
              <span className="font-mono text-xs">{assignment.fte !== 1 && ` · ${assignment.fte} FTE`} · {period(assignment)}</span>
            </span>
          ))}
        </span>
      ))}
    </span>
  );
}

type ComparisonProps = {
  userId: number;
  line: RequestLine;
  data: StaffingOptions;
  busy: boolean;
  save?: Actions["save"];
};

function Comparison({ userId, line, data, busy, save }: ComparisonProps) {
  const [selected, setSelected] = useState(data.options[0]);
  const option = selectedTeam(selected, data.options);

  // Make each person easy to follow across alternatives, even after re-ranking.
  const colours = new Map<number, string>();
  for (const team of [...data.options].sort((a, b) => a.key.localeCompare(b.key))) {
    for (const { person_id } of team.assignments) {
      if (!colours.has(person_id)) colours.set(person_id, barColours[colours.size % barColours.length]);
    }
  }

  return (
    <>
      <div role="group" aria-label="Team options" className="surface divide-y divide-line overflow-hidden">
        {data.options.map((item, index) => (
          <button key={item.key} aria-pressed={option === item} onClick={() => setSelected(item)}
            className="grid w-full grid-cols-[1fr_auto] items-center gap-3 border-l-4 border-transparent p-4 text-left hover:bg-page focus-visible:-outline-offset-2 aria-pressed:border-action aria-pressed:bg-action-tint md:grid-cols-[200px_minmax(0,1fr)_130px] md:gap-5 md:px-5">
            <span className="flex items-start gap-3">
              <span className={`grid size-7 shrink-0 place-items-center rounded-lg font-mono text-sm font-medium ${option === item ? "bg-action text-white" : "bg-line-soft"}`}>
                {item.key}
              </span>
              <span className="self-center text-sm font-semibold">
                {item.title}
                {data.ai && index === 0 && <span className="mt-1 block text-[13px] font-medium text-action">✧ Mistral’s pick</span>}
              </span>
            </span>
            <TeamTimeline line={line} option={item} colours={colours} />
            <span className={`text-right text-xs ${item.short_days ? "text-needs-info" : "text-confirmed"}`}>
              <span className="block font-mono text-lg font-medium">{item.coverage_pct}%</span>
              {item.short_days ? `${item.short_days} FTE-days short` : "Full coverage"}
            </span>
          </button>
        ))}
      </div>
      {option ? (
        <TeamDetails userId={userId} line={line} data={data} busy={busy} save={save} option={option} />
      ) : (
        <p role="status" className="text-sm text-needs-info">Your selected team has changed. Choose an option to review it again.</p>
      )}
    </>
  );
}

function TeamDetails({ userId, line, data, busy, save, option }: ComparisonProps & { option: StaffingOption }) {
  const recommended = !!data.ai && option === data.options[0];
  return (
    <>
      <article key={option.key} className="surface space-y-3 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h4 className="font-semibold">{recommended ? `Why Mistral recommends ${option.key}` : `Option ${option.key} · ${option.title}`}</h4>
          {recommended && data.ai && <AiBadge ai={data.ai} />}
        </div>
        <p className="text-sm leading-relaxed text-ink-soft">{option.rationale}</p>
        <ul className="flex flex-wrap gap-x-6 gap-y-2 text-sm">
          {option.assignments.map((item, index) => (
            <li key={index}>
              <Person userId={userId} person={item} range={line} />
              <span className="font-mono text-[13px] text-muted"> · {period(item)} · {item.fte} FTE</span>
            </li>
          ))}
        </ul>
        {!!option.uncovered?.length && (
          <div className="space-y-1 rounded-lg bg-needs-info-bg px-3 py-2 text-sm text-needs-info">
            {option.uncovered.map((gap) => (
              <p key={gap.start_date}>{gap.fte} FTE still needed · {period(gap, true)}</p>
            ))}
          </div>
        )}
        {!!option.evidence?.length && (
          <details className="space-y-2">
            <summary className={link}>Read profile excerpts ({option.evidence.length})</summary>
            {option.evidence.map((evidence, index) => {
              const person = option.assignments.find((item) => item.person_id === evidence.person_id);
              return (
                <blockquote key={index} className="border-l-2 border-brand pl-3 text-sm text-muted">
                  <span className="font-medium">{person?.full_name ?? "Profile"} · </span>
                  “{evidence.quote}”
                </blockquote>
              );
            })}
          </details>
        )}
        {recommended && !option.evidence?.length && <p className="text-sm text-muted">No verified profile quotes.</p>}
      </article>
      {save && (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm text-muted">Proposing a team won’t reserve anyone. You’ll confirm staffing separately.</p>
          <button className={primary} disabled={busy || !option.assignments.length}
            onClick={() => save(
              `/proposals/${data.proposal_id}/apply`,
              { option_key: option.key },
              `Option ${option.key} proposed for ${line.label}. Review all lines before confirming.`,
            )}>
            Propose option {option.key}
          </button>
        </div>
      )}
    </>
  );
}

type LineProps = Actions & { line: RequestLine; clearProposalError?: () => void };

type OptionsProps = LineProps & {
  remote: boolean;
  readOnly: boolean;
  search: ReturnType<typeof usePersonSearch>;
};

function Options({ userId, save, line, remote, readOnly, search, clearProposalError }: OptionsProps) {
  const base = `/lines/${line.line_id}/options`;
  const path = `${base}?include_remote=${remote}`;
  // Keep the last review visible while comparing. Only read the saved preview before a manual action.
  const [manual, setManual] = useState<StaffingOptions | null>();
  const [busy, setBusy] = useState(false);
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

  const replacing = line.assignments.some((item) => item.status !== "released");

  async function generate(recommend: boolean) {
    clearProposalError?.();
    setBusy(true);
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

  return (
    <section className="flex flex-col gap-3.5">
      <div className="flex flex-wrap items-center gap-2 max-[360px]:flex-col max-[360px]:items-stretch">
        <h3 className={heading + " mr-auto max-sm:w-full"}>{readOnly ? "Team preview" : "Staffing options"}</h3>
        {search.button}
        {waiting && <span role="status" className="text-sm text-muted">Preparing team options…</span>}
        {!readOnly && !waiting && (data?.options.length ? (
          <button className={data.ai ? link : secondary} disabled={busy}
            onClick={() => generate(true)}>
            {busy ? "Comparing experience…" : data.ai ? "Refresh recommendation" : "Compare with Mistral"}
          </button>
        ) : (
          <button className={primary} disabled={busy} onClick={() => generate(false)}>
            {busy ? "Generating options…" : "Generate options"}
          </button>
        ))}
      </div>
      {readOnly && (
        <p className="rounded-lg bg-needs-info-bg px-3 py-2 text-sm text-needs-info">
          You can propose a team once the account lead clarifies this request.
          {remote && " Remote candidates are shown below. On-site previews are hidden."}
        </p>
      )}
      {search.panel}
      {readOnly && data === null && (
        <p role="status" className="text-sm text-muted">No current preview. You can still check candidates while you wait.</p>
      )}
      {replacing && !!data?.options.length && (
        <p className="rounded-lg bg-needs-info-bg px-3 py-2 text-[13px] text-needs-info">
          Choosing a team updates the full line. Existing bookings stay in place until you confirm staffing.
        </p>
      )}
      {failure && <Failure error={failure} />}
      {data?.generating && !waiting && (
        <p role="status" className="text-sm text-muted">
          Suggestions are taking longer than expected.{!readOnly && " You can generate options manually."}
        </p>
      )}
      {data?.issue === "failed" && (
        <Failure error={readOnly ? "Team preview unavailable." : "Automatic matching stopped. Generate options to try again."} />
      )}
      {data?.issue === "stale" && !clearProposalError && (
        <p role="status" className="text-sm text-needs-info">
          Availability changed. {readOnly ? "This preview is out of date." : "Generate fresh options to review the current teams."}
        </p>
      )}
      {data && !data.issue && !data.generating && !data.options.length && (
        <p role="status">No feasible option. Check skills, availability and the region for this line.</p>
      )}
      {!!data?.options.length && !data.ai && !busy && (
        <p role="status" className="text-sm text-muted">These options use skills and availability. No Mistral recommendation is available.</p>
      )}
      {data && data.options.length > 0 && (
        <Comparison userId={userId} line={line} data={data}
          busy={busy} save={readOnly ? undefined : save} />
      )}
    </section>
  );
}

type Props = LineProps & {
  region: string;
  cancelled: boolean;
  awaitingInfo: boolean;
  conflict: Conflict | null;
  clearPeriod: () => void;
};

export function Matching({ region, cancelled, awaitingInfo, conflict, clearPeriod, ...options }: Props) {
  const { userId, line } = options;
  const [remote, setRemote] = useState(false);
  const search = usePersonSearch({ ...options, remote });
  const canMatch = !cancelled && !awaitingInfo && !line.missing_fields.length;

  return (
    <div className="flex min-w-0 flex-col gap-4">
      <div className="space-y-1.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="section-title">{canMatch && "Choose a team · "}{line.label}</h2>
          {!cancelled && !line.missing_fields.length && !line.remote_ok && (
            <label className="flex cursor-pointer items-center gap-2 text-[13px] text-ink-soft">
              <input type="checkbox" className="size-4 accent-action" checked={remote} onChange={(event) => setRemote(event.target.checked)} />
              Include remote candidates for this need
            </label>
          )}
        </div>
        <p className="text-sm text-muted">
          {volume(line)} · <span className="font-mono">{period(line, true)}</span>
          {line.working_days != null && ` · ${line.working_days} working ${line.working_days === 1 ? "day" : "days"}`}
          {" · "}{region}, {line.remote_ok || remote ? "remote allowed" : "on site"}
          {line.skills.map((skill) => (
            <span key={skill.skill_id}>
              {" · "}{skill.name}, {levels[skill.min_level].toLowerCase()}{!skill.required && " (preferred)"}
            </span>
          ))}
        </p>
      </div>
      {line.uncovered.length > 0 && line.assignments.some((item) => item.status !== "released") && (
        <details className={card + " px-4 py-3 text-[13px]"}>
          <summary className="cursor-pointer font-medium">Gaps in confirmed coverage · {coverage(line.staffing)}</summary>
          {line.uncovered.map((gap) => (
            <p className="mt-1 font-mono text-muted" key={gap.start_date}>{period(gap, true)} · {gap.fte} FTE open</p>
          ))}
        </details>
      )}
      {cancelled ? (
        <p>This request has been cancelled.</p>
      ) : line.missing_fields.length ? null : (
        <>
          {/* Changing scope discards any draft generated with the previous permission. */}
          <Options key={String(remote)} {...options} remote={remote} readOnly={awaitingInfo} search={search} />
          <Candidates userId={userId} line={line} remote={remote} conflict={conflict} clearPeriod={clearPeriod} />
        </>
      )}
    </div>
  );
}
