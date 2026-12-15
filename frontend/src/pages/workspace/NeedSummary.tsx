import { skillLabel } from "../../layout/format";
import type { RequestLine } from "../../types";
import { period, volume } from "./common";

/** Volume, dates, region and skills of one need. */
export function NeedSummary({ line, region }: { line: RequestLine; region: string }) {
  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs text-ink-soft">
        <span className="text-sm font-semibold text-ink">{volume(line)}</span>
        <span className="text-line">|</span>
        <span className="font-mono">
          {period(line, true)}{line.working_days != null && ` · ${line.working_days} working ${line.working_days === 1 ? "day" : "days"}`}
        </span>
        <span className="text-line">|</span>
        <span>{region}{line.remote_ok ? " · Remote OK" : " · On site"}</span>
      </div>
      {line.skills.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {line.skills.map((skill) => (
            <span key={skill.skill_id} className="rounded-md bg-subtle px-2 py-0.5 text-[11px] font-medium text-ink-soft">
              {skillLabel(skill)}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
