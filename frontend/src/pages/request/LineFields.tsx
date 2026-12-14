import { SegmentedControl, ToggleSwitch } from "../../layout/Controls";
import { levels } from "../../layout/format";
import type { DraftSkill, LineSkill, LineSkillIn, Region, RequestLine, Skill } from "../../types";
import { DateField } from "../CalendarFilter";
import { SearchMenu } from "../SearchMenu";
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

function stepFte(current: number | null, delta: number) {
  const base = current ?? 0;
  const next = Math.round((base + delta) * 10) / 10;
  return Math.min(1, Math.max(0.1, next));
}

/** Each form exposes only the fields its endpoint accepts, using 100% custom Mistral controls. */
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

  const pctLabel = line.fte !== null ? `${Math.round(line.fte * 100)}%` : null;

  return (
    <div className="space-y-4">
      <div className={`grid gap-3 sm:grid-cols-2 ${plan ? "xl:grid-cols-4" : "lg:grid-cols-[1fr_1.2fr_1.35fr_1.35fr_1.35fr]"}`}>
        {/* People stepper */}
        <div className="flex min-w-0 flex-col gap-1.5 text-xs font-medium">
          <span className={line.headcount === null ? "text-needs-info" : "text-muted"}>People</span>
          <div className={`flex min-h-[40px] items-center justify-between rounded-[10px] border px-1.5 ${
            line.headcount === null ? "border-leave bg-[#fffaeb]" : "border-input bg-white"
          }`}>
            <button type="button" className="counter" aria-label="Decrease people"
              disabled={(line.headcount ?? 1) <= 1}
              onClick={() => onChange({ ...line, headcount: Math.max(1, (line.headcount ?? 2) - 1) })}>−</button>
            <input type="number" aria-label="People" className="w-full min-w-0 bg-transparent text-center font-mono text-sm text-ink focus:outline-none"
              min={1} placeholder="—" value={line.headcount ?? ""}
              onChange={(e) => onChange({ ...line, headcount: e.target.value ? e.target.valueAsNumber : null })} />
            <button type="button" className="counter" aria-label="Increase people"
              onClick={() => onChange({ ...line, headcount: (line.headcount ?? 0) + 1 })}>+</button>
          </div>
        </div>

        {/* FTE stepper */}
        <div className="flex min-w-0 flex-col gap-1.5 text-xs font-medium">
          <div className="flex items-center justify-between">
            <span className={line.fte === null ? "text-needs-info" : "text-muted"}>FTE each</span>
            {pctLabel && <span className="font-mono text-[11px] text-muted">{pctLabel}</span>}
          </div>
          <div className={`flex min-h-[40px] items-center justify-between rounded-[10px] border px-1.5 ${
            line.fte === null ? "border-leave bg-[#fffaeb]" : "border-input bg-white"
          }`}>
            <button type="button" className="counter" aria-label="Decrease FTE"
              disabled={line.fte !== null && line.fte <= 0.1}
              onClick={() => onChange({ ...line, fte: stepFte(line.fte, -0.1) })}>−</button>
            <input type="number" aria-label="FTE each" className="w-full min-w-0 bg-transparent text-center font-mono text-sm text-ink focus:outline-none"
              min={0.001} max={1} step={0.001} placeholder="e.g. 0.4" value={line.fte ?? ""}
              onChange={(e) => onChange({ ...line, fte: e.target.value ? e.target.valueAsNumber : null })} />
            <button type="button" className="counter" aria-label="Increase FTE"
              disabled={line.fte !== null && line.fte >= 1}
              onClick={() => onChange({ ...line, fte: stepFte(line.fte, 0.1) })}>+</button>
          </div>
        </div>

        {/* Custom Start DatePicker */}
        <div className="flex min-w-0 flex-col gap-1.5 text-xs font-medium">
          <span className={!line.start_date ? "text-needs-info" : "text-muted"}>Start</span>
          <DateField
            label="Start date"
            value={line.start_date}
            empty={!line.start_date}
            onChange={(iso) => onChange({ ...line, start_date: iso })}
          />
        </div>

        {/* Custom End DatePicker */}
        <div className="flex min-w-0 flex-col gap-1.5 text-xs font-medium">
          <span className={!line.end_date ? "text-needs-info" : "text-muted"}>End</span>
          <DateField
            label="End date"
            value={line.end_date}
            min={line.start_date ?? undefined}
            fallback={line.start_date ?? "2027-03-01"}
            empty={!line.end_date}
            onChange={(iso) => onChange({ ...line, end_date: iso })}
          />
        </div>

        {/* Custom Region Dropdown */}
        {!plan && (
          <div className="flex min-w-0 flex-col gap-1.5 text-xs font-medium">
            <span className={!line.region_code ? "text-needs-info" : "text-muted"}>Based in</span>
            <SearchMenu
              label="Region"
              placeholder="Missing"
              value={line.region_code ?? ""}
              options={regions.map((region) => ({ value: region.region_code, label: region.name, code: region.region_code }))}
              className={!line.region_code ? "min-h-[40px] rounded-[10px] border border-leave bg-[#fffaeb] px-3 text-[13px] text-needs-info" : "field text-[13px]"}
              onSelect={(val) => onChange({ ...line, region_code: val || null })}
            />
          </div>
        )}
      </div>

      {mode !== "answer" && (
        <ToggleSwitch
          checked={line.remote_ok}
          onChange={(remote_ok) => onChange({ ...line, remote_ok })}
          label="Allow remote work from other regions"
        />
      )}

      {!plan && (
        <div className="space-y-2.5">
          <div className={`text-xs font-medium ${line.skills.length ? "text-muted" : "text-needs-info"}`}>Skills</div>
          <div className="space-y-2">
            {line.skills.map((skill) => {
              const match = matches?.find((m) => m.skill_id === skill.skill_id);
              return (
                <div
                  key={skill.skill_id}
                  className={`flex flex-wrap items-center justify-between gap-2.5 rounded-xl border px-3.5 py-2.5 ${
                    skill.required ? "border-line-soft bg-page" : "border-dashed border-input bg-surface"
                  }`}
                >
                  <div className="min-w-0">
                    <div className="text-sm font-semibold text-ink">{skill.name}</div>
                    {match?.matched_from && (
                      <div className="mt-0.5 text-xs text-muted">
                        From “<bdi>{match.matched_from}</bdi>” · Level <strong className="font-medium text-ink-soft">{levels[skill.min_level]}</strong>
                      </div>
                    )}
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <SegmentedControl
                      ariaLabel={`Priority for ${skill.name}`}
                      size="sm"
                      tone="action"
                      value={skill.required ? "required" : "preferred"}
                      onChange={(val) => editSkill({ ...skill, required: val === "required" })}
                      options={[
                        { value: "required", label: "Required" },
                        { value: "preferred", label: "Preferred" },
                      ]}
                    />
                    <SegmentedControl
                      ariaLabel={`Minimum level for ${skill.name}`}
                      size="sm"
                      tone="action"
                      value={String(skill.min_level)}
                      onChange={(val) => editSkill({ ...skill, min_level: Number(val) })}
                      options={[
                        { value: "1", label: "Working" },
                        { value: "2", label: "Advanced" },
                        { value: "3", label: "Expert" },
                      ]}
                    />
                    <button
                      type="button"
                      className="grid size-7 place-items-center rounded-lg text-muted hover:bg-conflict-bg hover:text-conflict"
                      aria-label={`Remove ${skill.name}`}
                      onClick={() => onChange({ ...line, skills: line.skills.filter((s) => s.skill_id !== skill.skill_id) })}
                    >
                      ×
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
          {available.length > 0 && (
            <div className="w-fit">
              <SearchMenu
                label="Skill"
                placeholder="Add skill"
                onSelect={addSkill}
                options={available}
                className={`${textButton} rounded-lg border px-3 py-1.5 text-xs ${line.skills.length ? "border-dashed border-input bg-surface" : "border-leave bg-[#fffaeb]"}`}
              >
                + Add skill
              </SearchMenu>
            </div>
          )}
          {!skills.length && !line.skills.length && <span className="text-xs text-muted">No skills available.</span>}
        </div>
      )}
    </div>
  );
}
