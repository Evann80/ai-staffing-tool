import type { DraftSkill, LineSkill, LineSkillIn, Region, RequestLine, Skill } from "../../types";
import { fteInputRange } from "./fte";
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

function field(empty: boolean) {
  const colour = empty
    ? "text-needs-info [&>*]:border-leave [&>*]:bg-[#fffaea]"
    : "text-muted [&>*]:border-input [&>*]:bg-white";
  return `flex min-w-0 flex-col gap-1.5 text-[13px] font-medium [&>*]:min-h-10 [&>*]:min-w-0 [&>*]:rounded-lg [&>*]:border [&>*]:px-2 [&>*]:text-[13px] [&>*]:text-ink ${colour}`;
}

/** Each form exposes only the fields its endpoint accepts. */
export default function LineFields({ line, regions = [], skills = [], matches, mode, onChange }: Props) {
  const plan = mode === "plan";
  const available = skills.filter((skill) => !line.skills.some((item) => item.skill_id === skill.skill_id));

  function addSkill(id: number) {
    const skill = available.find((item) => item.skill_id === id);
    if (!skill) return;
    const item = { skill_id: id, name: skill.name, required: true, min_level: 1 };
    onChange({ ...line, skills: [...line.skills, item] });
  }

  function editSkill(skill: LineSkill) {
    onChange({ ...line, skills: line.skills.map((s) => s.skill_id === skill.skill_id ? skill : s) });
  }

  return (
    <>
      <div className={`grid gap-3 sm:grid-cols-2 ${plan ? "xl:grid-cols-4" : "lg:grid-cols-[1fr_1.2fr_1.4fr_1.4fr_1.3fr]"}`}>
        <label className={field(line.headcount === null)}>
          People
          <input type="number" className="font-mono" min={1} placeholder="Missing" value={line.headcount ?? ""}
            onChange={(e) => onChange({ ...line, headcount: e.target.value ? e.target.valueAsNumber : null })} />
        </label>
        <label className={field(line.fte === null)}>
          FTE each
          <input type="number" className="font-mono" {...fteInputRange(line.fte)} placeholder="Missing · e.g. 0.4"
            value={line.fte ?? ""} onChange={(e) => onChange({ ...line, fte: e.target.value ? e.target.valueAsNumber : null })} />
        </label>
        <label className={field(!line.start_date)}>
          Start
          <input type="date" className="font-mono" value={line.start_date ?? ""}
            onChange={(e) => onChange({ ...line, start_date: e.target.value || null })} />
        </label>
        <label className={field(!line.end_date)}>
          End
          <input type="date" className="font-mono" min={line.start_date ?? undefined} value={line.end_date ?? ""}
            onChange={(e) => onChange({ ...line, end_date: e.target.value || null })} />
        </label>
        {!plan && <label className={field(!line.region_code)}>
          Based in
          <select value={line.region_code ?? ""} onChange={(e) => onChange({ ...line, region_code: e.target.value || null })}>
            <option value="">Missing</option>
            {regions.map((region) => <option key={region.region_code} value={region.region_code}>{region.name}</option>)}
          </select>
        </label>}
      </div>
      {mode !== "answer" && (
        <label className="flex items-center gap-2 text-[13px] text-ink-soft">
          <input className="size-4 shrink-0 accent-action" type="checkbox" checked={line.remote_ok}
            onChange={(e) => onChange({ ...line, remote_ok: e.target.checked })} />
          People based in other regions are fine (remote)
        </label>
      )}
      {!plan && <div className="space-y-2">
        <div className={`text-xs font-medium ${line.skills.length ? "text-muted" : "text-needs-info"}`}>Skills</div>
        <div className="flex flex-wrap items-center gap-2 text-[13px]">
          {line.skills.map((skill) => (
            <div key={skill.skill_id} className={`inline-flex flex-wrap items-center gap-1.5 rounded border px-2.5 py-1 text-muted ${skill.required ? "border-line bg-[#f2f1e8]" : "border-dashed border-input"}`}>
              <span className="font-semibold text-ink">{skill.name}</span>
              <select aria-label={`Priority for ${skill.name}`} className="cursor-pointer" value={skill.required ? "required" : "optional"}
                onChange={(e) => editSkill({ ...skill, required: e.target.value === "required" })}>
                <option value="required">required</option>
                <option value="optional">nice to have</option>
              </select>
              <select aria-label={`Minimum level for ${skill.name}`} className="cursor-pointer" value={skill.min_level}
                onChange={(e) => editSkill({ ...skill, min_level: Number(e.target.value) })}>
                <option value={1}>working</option>
                <option value={2}>advanced</option>
                <option value={3}>expert</option>
              </select>
              <button type="button" className="cursor-pointer px-1 hover:text-action" aria-label={`Remove ${skill.name}`}
                onClick={() => onChange({ ...line, skills: line.skills.filter((s) => s.skill_id !== skill.skill_id) })}>×</button>
            </div>
          ))}
          {available.length > 0 && (
            <select aria-label="Add skill" value="" className={`${textButton} w-[110px] rounded border px-2 py-1 ${line.skills.length ? "border-dashed border-input" : "border-leave bg-[#fffaea]"}`}
              onChange={(e) => addSkill(Number(e.target.value))}>
              <option value="" disabled>+ Add skill</option>
              {available.map((skill) => <option key={skill.skill_id} value={skill.skill_id}>{skill.name}</option>)}
            </select>
          )}
          {!skills.length && !line.skills.length && <span className="text-muted">No skills available.</span>}
          {matches?.map((match) => match.matched_from && line.skills.some((s) => s.skill_id === match.skill_id) && (
            <span key={match.skill_id} className="text-xs text-muted">
              “<bdi>{match.matched_from}</bdi>” matched to <strong className="font-semibold text-ink-soft">{match.name}</strong>
            </span>
          ))}
        </div>
      </div>}
    </>
  );
}
