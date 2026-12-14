import { useId } from "react";
import { levels } from "../../layout/format";
import type { DraftSkill, LineSkill, LineSkillIn, Region, RequestLine, Skill } from "../../types";
import CalendarFilter from "../CalendarFilter";
import { SearchMenu } from "../SearchMenu";
import { fteInputRange } from "./fte";
import { skillOptions } from "./intake";
import { textButton } from "./RequestUi";

export type LineValues = Pick<RequestLine,
  "label" | "headcount" | "fte" | "start_date" | "end_date" | "region_code" | "remote_ok" | "skills"
>;

// Names and quotes explain the draft on screen. Only official ids and requirements are written.
export function inputSkills(skills: LineSkill[]): LineSkillIn[] {
  return skills.map(({ skill_id, required, min_level }) => ({ skill_id, required, min_level }));
}

type Props = {
  line: LineValues;
  regions?: Region[];
  skills?: Skill[];
  matches?: DraftSkill[];
  mode: "request" | "answer" | "plan";
  onChange: (value: LineValues) => void;
};

function SkillSource({ match, skill }: { match?: DraftSkill; skill: LineSkill }) {
  if (!match?.matched_from) return null;
  return (
    <p className="order-last w-full border-t border-line pt-2 text-xs leading-relaxed text-muted">
      Mistral read “<bdi>{match.matched_from}</bdi>” as{" "}
      <strong className="font-semibold text-ink-soft">{match.name} · {levels[match.min_level]}</strong>
      {match.min_level !== skill.min_level && (
        <span className="font-semibold text-action"> → You selected {levels[skill.min_level]}</span>
      )}
    </p>
  );
}

function Amount({ label, value, onChange }: {
  label: "People" | "FTE each"; value: number | null; onChange: (value: number | null) => void;
}) {
  const id = useId();
  const allocation = label === "FTE each";
  const range = label === "People" ? { min: 1, max: undefined, step: 1 } : fteInputRange(value);

  function step(up: boolean) {
    // Change the controlled value through React so keyboard edits see the same value.
    const delta = up ? range.step : -range.step;
    onChange(Number(((value ?? 0) + delta).toFixed(3)));
  }

  return (
    <div className="min-w-0 space-y-1.5">
      <div className="flex items-center justify-between gap-1">
        <label htmlFor={id} className={`text-[13px] font-medium ${value == null ? "text-needs-info" : "text-muted"}`}>{label}</label>
        {allocation && (
          <span id={id + "-percent"} className="text-xs text-muted">
            {value == null ? "1 = 100%" : value.toLocaleString("en-GB", { style: "percent", maximumFractionDigits: 1 })}
          </span>
        )}
      </div>
      <div className={`flex min-h-[42px] items-center gap-0.5 rounded-lg border px-1 focus-within:ring-2 focus-within:ring-action ${value == null ? "border-leave bg-[#fffaea]" : "border-input bg-white"}`}>
        <button type="button" className="counter" aria-label={`Decrease ${label}`} disabled={value == null || value <= range.min} onClick={() => step(false)}>−</button>
        <input id={id} type="number" className="h-10 min-w-0 flex-1 text-center font-mono text-[13px] focus-visible:outline-none"
          {...range} placeholder="—" value={value ?? ""} inputMode={allocation ? "decimal" : "numeric"}
          aria-describedby={allocation ? id + "-percent" : undefined}
          onChange={(e) => onChange(e.target.value ? e.target.valueAsNumber : null)} />
        <button type="button" className="counter" aria-label={`Increase ${label}`} disabled={range.max != null && value != null && value + range.step > range.max} onClick={() => step(true)}>+</button>
      </div>
    </div>
  );
}

/** Each form exposes only the fields its endpoint accepts. */
export default function LineFields({ line, regions = [], skills = [], matches, mode, onChange }: Props) {
  const plan = mode === "plan";
  const available = skillOptions(skills, line.skills);

  function addSkill(value: string) {
    const skill = available.find((item) => item.value === value);
    if (!skill) return;
    const item = { skill_id: Number(value), name: skill.label, required: true, min_level: 1 };
    onChange({ ...line, skills: [...line.skills, item] });
  }

  function editSkill(skill: LineSkill) {
    onChange({ ...line, skills: line.skills.map((s) => s.skill_id === skill.skill_id ? skill : s) });
  }

  return (
    <>
      <div className="@container">
        <div className={`grid grid-cols-2 gap-3 ${plan ? "@min-[620px]:grid-cols-4" : "@min-[760px]:grid-cols-[1fr_1.1fr_1.3fr_1.3fr_1.35fr]"}`}>
          <Amount label="People" value={line.headcount} onChange={(headcount) => onChange({ ...line, headcount })} />
          <Amount label="FTE each" value={line.fte} onChange={(fte) => onChange({ ...line, fte })} />
          <div className="min-w-0 @max-[306px]:col-span-2">
            <CalendarFilter kind="day" field="Start" value={line.start_date ?? ""}
              onChange={(start) => onChange({ ...line, start_date: start || null })} />
          </div>
          <div className="min-w-0 @max-[306px]:col-span-2">
            <CalendarFilter kind="day" field="End" value={line.end_date ?? ""} min={line.start_date ?? undefined}
              onChange={(end) => onChange({ ...line, end_date: end || null })} />
          </div>
          {!plan && (
            <div className={`min-w-0 space-y-1.5 text-[13px] font-medium @max-[760px]:col-span-2 ${line.region_code ? "text-muted" : "text-needs-info"}`}>
              <span className="block">Based in</span>
              <SearchMenu label="Based in" searchLabel="Search regions" value={line.region_code ?? ""}
                placeholder="Missing" className={line.region_code ? "field" : "field border-leave! bg-[#fffaea]!"}
                options={[{ value: "", label: "Not specified" }, ...regions.map((r) => ({ value: r.region_code, label: r.name, code: r.region_code }))]}
                onSelect={(value) => onChange({ ...line, region_code: value || null })} />
            </div>
          )}
        </div>
      </div>
      {mode !== "answer" && (
        <button type="button" className="switch self-start text-left" role="switch" aria-checked={line.remote_ok}
          onClick={() => onChange({ ...line, remote_ok: !line.remote_ok })}>
          Allow remote work from other regions
        </button>
      )}
      {!plan && <div className="space-y-2">
        <div className={`text-xs font-medium ${line.skills.length ? "text-muted" : "text-needs-info"}`}>Skills</div>
        <div className="space-y-2.5 text-[13px]">
          {line.skills.map((skill) => (
            <div key={skill.skill_id} className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-xl border border-line-soft bg-page px-3 py-2">
              <span className="min-w-0 grow basis-36 font-semibold">{skill.name}</span>
              <button type="button" className="order-1 grid size-8 shrink-0 place-items-center rounded-lg text-muted hover:bg-conflict-bg hover:text-conflict sm:order-last"
                aria-label={`Remove ${skill.name}`} onClick={() => onChange({ ...line, skills: line.skills.filter((s) => s.skill_id !== skill.skill_id) })}>
                <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" aria-hidden="true">
                  <path d="m4 4 8 8m0-8-8 8" />
                </svg>
              </button>
              <div role="group" aria-label={`Priority for ${skill.name}`} className="order-2 inline-flex max-w-full rounded-lg bg-line p-0.5 sm:order-none">
                <button type="button" className="segment" aria-pressed={skill.required} onClick={() => editSkill({ ...skill, required: true })}>Required</button>
                <button type="button" className="segment" aria-pressed={!skill.required} onClick={() => editSkill({ ...skill, required: false })}>Preferred</button>
              </div>
              <div role="group" aria-label={`Minimum level for ${skill.name}`} className="order-3 inline-flex max-w-full rounded-lg bg-line p-0.5 sm:order-none">
                {levels.slice(1).map((level, index) => (
                  <button type="button" key={level} className="segment px-2! text-xs!" aria-pressed={skill.min_level === index + 1}
                    onClick={() => editSkill({ ...skill, min_level: index + 1 })}>
                    {level}
                  </button>
                ))}
              </div>
              <SkillSource match={matches?.find((m) => m.skill_id === skill.skill_id)} skill={skill} />
            </div>
          ))}
          <div className="flex flex-wrap items-center gap-2">
            {available.length > 0 && (
              <SearchMenu label="Skill" placeholder="Add skill" onSelect={addSkill} options={available}
                className={`${textButton} rounded border px-2 py-1 ${line.skills.length ? "border-dashed border-input" : "border-leave bg-[#fffaea]"}`}>
                + Add skill
              </SearchMenu>
            )}
            {!skills.length && !line.skills.length && <span className="text-muted">No skills available.</span>}
          </div>
        </div>
      </div>}
    </>
  );
}
