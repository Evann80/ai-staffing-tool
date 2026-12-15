import type { RequestLine } from "../../types";
import { secondary } from "./common";
import { NeedSummary } from "./NeedSummary";
import { mergeContiguous } from "./plan";
import { personColours, TeamTimeline, TimelineAxis } from "./TeamTimeline";

type Props = {
  userId: number;
  line: RequestLine;
  region: string;
  replacing: boolean;
  onToggleReplace: () => void;
};

/** The confirmed team of a fully staffed need. Other teams stay hidden until the manager asks for them. */
export function BookedTeam({ userId, line, region, replacing, onToggleReplace }: Props) {
  const team = mergeContiguous(line.assignments.filter((a) => a.status === "confirmed"))
    .map(({ person, start_date, end_date, fte }) => ({
      person_id: person.person_id, full_name: person.full_name, start_date, end_date, fte,
    }));

  return (
    <section aria-label="Booked team" className="surface space-y-5 p-5">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line-soft pb-4">
        <NeedSummary line={line} region={region} />
        <button type="button" className={secondary + " min-h-0 px-3 py-1.5 text-xs"} onClick={onToggleReplace}>
          {replacing ? "Hide team options" : "Change team"}
        </button>
      </div>
      <div className="space-y-3">
        <TimelineAxis line={line} />
        <div className="space-y-3.5 rounded-2xl border border-confirmed/55 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-[15px] font-semibold text-ink">Booked team</h3>
            <span className="rounded-lg bg-confirmed-bg px-3 py-1.5 text-xs font-semibold text-confirmed">✓ Fully staffed</span>
          </div>
          <TeamTimeline userId={userId} line={line} assignments={team} colours={personColours(team)} />
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
            <span>{[...new Set(team.map((person) => person.full_name))].join(" · ")}</span>
            <span>Click any name for bio & weekly load</span>
          </div>
        </div>
      </div>
    </section>
  );
}
