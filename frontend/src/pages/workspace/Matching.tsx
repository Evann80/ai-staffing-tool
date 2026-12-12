import { useState } from "react";
import type { Conflict, RequestLine, StaffingOption, StaffingOptions } from "../../types";
import { Candidates } from "./Candidates";
import {
  type Actions, AiBadge, card, coverage, Failure, heading, levels, link, period,
  primary, secondary, useDraft, volume,
} from "./common";
import { Person } from "./Person";

type OptionProps = {
  userId: number;
  option: StaffingOption;
  recommended: boolean;
  onPropose: () => void;
};

function Option({ userId, option, recommended, onPropose }: OptionProps) {
  return (
    <article className="flex flex-col gap-2.5 rounded border border-line p-3.5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h4 className="font-semibold">{option.key} · {option.title}</h4>
        <span className={`text-xs font-semibold ${option.short_days ? "text-needs-info" : "text-confirmed"}`}>
          {option.coverage_pct}% covered{option.short_days > 0 && ` · ${option.short_days} FTE-days short`}
        </span>
        {recommended && <span className="text-xs font-semibold text-action">Recommended</span>}
      </div>
      <ul className="space-y-1 font-mono text-[13px]">
        {option.assignments.map((item, index) => (
          <li key={index}>
            <Person userId={userId} person={item} /> · {item.fte} FTE · {period(item)}
          </li>
        ))}
      </ul>
      <p className="text-[13px] text-ink-soft">{option.rationale}</p>
      {!!option.evidence?.length && (
        <details className="space-y-2" open={recommended}>
          <summary className="cursor-pointer text-[13px] font-medium text-action">
            Profile evidence ({option.evidence.length})
          </summary>
          {option.evidence.map((evidence, index) => {
            const person = option.assignments.find((item) => item.person_id === evidence.person_id);
            return (
              <blockquote key={index} className="border-l-2 border-brand pl-2.5 text-[13px] text-muted">
                <span className="font-medium">{person?.full_name ?? "Profile"} · </span>
                “{evidence.quote}”
              </blockquote>
            );
          })}
        </details>
      )}
      {recommended && !option.evidence?.length && <p className="text-xs text-muted">No verified profile quotes.</p>}
      <button
        className={(recommended ? primary : secondary) + " mt-auto self-start"}
        disabled={!option.assignments.length}
        onClick={onPropose}
      >
        Propose this option
      </button>
    </article>
  );
}

type OptionsProps = Actions & { line: RequestLine; remote: boolean };

function Options({ userId, save, line, remote }: OptionsProps) {
  const path = `/lines/${line.line_id}/options?include_remote=${remote}`;
  const plans = useDraft<StaffingOptions>(userId, path + "&recommend=false");
  const ranked = useDraft<StaffingOptions>(userId, path);
  const data = ranked.data ?? plans.data;
  const error = ranked.error || plans.error;
  const replacing = line.assignments.some((item) => item.status !== "released");

  return (
    <section className="flex flex-col gap-3.5 rounded-md border border-[#ffdccf] bg-surface p-[18px]">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h3 className={heading}>Staffing options</h3>
        {data?.ai && <AiBadge ai={data.ai} />}
        {data ? (
          <button className={data.ai ? link : primary} disabled={ranked.loading} onClick={ranked.generate}>
            {ranked.loading ? "Comparing experience…" : data.ai ? "Refresh recommendation" : "Compare with Mistral"}
          </button>
        ) : (
          <button className={primary} disabled={plans.loading} onClick={plans.generate}>
            {plans.loading ? "Generating options…" : "Generate options"}
          </button>
        )}
      </div>
      {replacing && (
        <p className="rounded bg-needs-info-bg px-3 py-2 text-[13px] text-needs-info">
          Proposing an option replaces all assignments on this line for the full period.
          Other lines stay unchanged.
        </p>
      )}
      {error && <Failure error={error} />}
      {data && !data.options.length && (
        <p role="status">No feasible option. Check skills, availability and the region for this line.</p>
      )}
      {data && data.options.length > 0 && (
        <div className="grid gap-3 @[680px]:grid-cols-2">
          {data.options.map((option, index) => (
            <Option
              key={option.key}
              userId={userId}
              option={option}
              recommended={!!data.ai && index === 0}
              onPropose={() => save(
                `/proposals/${data.proposal_id}/apply`,
                { option_key: option.key },
                `Option ${option.key} proposed for ${line.label}. Review all lines before confirming.`,
              )}
            />
          ))}
        </div>
      )}
      <p className="text-xs text-muted">
        {ranked.data && !ranked.data.ai && "Mistral could not recommend a team. You can still select any option. "}
        Staffstral computes coverage and availability for the full line.
        {data?.ai && " The model recommends an option and explains the trade-offs."}
      </p>
    </section>
  );
}

type Props = Actions & {
  line: RequestLine;
  region: string;
  cancelled: boolean;
  awaitingInfo: boolean;
  conflict: Conflict | null;
  clearPeriod: () => void;
};

export function Matching({ userId, save, line, region, cancelled, awaitingInfo, conflict, clearPeriod }: Props) {
  const [remote, setRemote] = useState(false);

  return (
    <div className="@container flex min-w-0 flex-col gap-4">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <h2 className="text-lg font-semibold">{line.label}</h2>
        <p className="font-mono text-muted">
          {volume(line)} · {period(line, true)}
          {line.working_days != null && ` · ${line.working_days} working ${line.working_days === 1 ? "day" : "days"}`}
          {" · "}{region}, {line.remote_ok ? "remote allowed" : "on site"}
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
      ) : line.missing_fields.length ? (
        <p className="rounded border border-[#ffdd73] bg-[#fffaea] p-4 text-needs-info">
          Ask the account lead to complete this line before matching. Missing fields · {line.missing_fields.join(", ")}
        </p>
      ) : (
        <>
          {!line.remote_ok && (
            <label className="flex cursor-pointer items-center gap-2 text-[13px] text-ink-soft">
              <input type="checkbox" className="size-4 accent-action" checked={remote} onChange={(event) => setRemote(event.target.checked)} />
              Allow remote work for candidates and options on this line
            </label>
          )}
          {/* Changing scope discards any draft generated with the previous permission. */}
          {awaitingInfo
            ? <p className="text-muted">You can review candidates while you wait for the remaining details.</p>
            : <Options key={String(remote)} userId={userId} save={save} line={line} remote={remote} />}
          <Candidates userId={userId} line={line} remote={remote} conflict={conflict} clearPeriod={clearPeriod} />
        </>
      )}
    </div>
  );
}
