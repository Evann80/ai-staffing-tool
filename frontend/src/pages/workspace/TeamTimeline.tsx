import type { ProposedAssignment, RequestLine } from "../../types";
import { day, period } from "./common";
import { Person } from "./Person";
import { axisTicks } from "./plan";
import { timeline } from "./timeline";

// Editorial soft-tinted person palette (Mistral precision, high-contrast dark ink)
const PALETTE = [
  { bg: "#eef4fc", border: "#c4d9f8", accent: "#2f66c4" },
  { bg: "#fef5ea", border: "#f5d4a6", accent: "#c76b12" },
  { bg: "#ebf7f2", border: "#b7e1cf", accent: "#187958" },
  { bg: "#f6f0fc", border: "#d7bff0", accent: "#7e4fb3" },
  { bg: "#fef2f2", border: "#f5c6c6", accent: "#b84b52" },
];

type Colours = Map<number, (typeof PALETTE)[number]>;

function initialsOf(name: string) {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase();
}

export function personColours(assignments: ProposedAssignment[]): Colours {
  const colours: Colours = new Map();
  for (const { person_id } of assignments) {
    if (!colours.has(person_id)) colours.set(person_id, PALETTE[colours.size % PALETTE.length]);
  }
  return colours;
}

export function TimelineAxis({ line }: { line: RequestLine }) {
  const ticks = axisTicks(line.start_date, line.end_date);
  if (ticks.length !== 4) return null;
  return (
    <div className="grid grid-cols-[54px_1fr] gap-3 px-4">
      <span />
      <div className="grid grid-cols-4 font-mono text-[10px] uppercase tracking-wider text-muted">
        <span>{ticks[0]}</span>
        <span className="text-center">{ticks[1]}</span>
        <span className="text-center">{ticks[2]}</span>
        <span className="text-right">{ticks[3]}</span>
      </div>
    </div>
  );
}

type Props = { userId: number; line: RequestLine; assignments: ProposedAssignment[]; colours: Colours };

/** One row per seat, shared by the proposed teams and the booked one. */
export function TeamTimeline({ userId, line, assignments, colours }: Props) {
  const rows = timeline(line, assignments);
  return (
    <div className="space-y-2">
      {rows.map((row, rIdx) => (
        <div key={rIdx} className="grid grid-cols-[54px_1fr] items-center gap-3">
          <span className="font-mono text-[11px] text-muted">Seat {rIdx + 1}</span>
          <div className="gantt-track relative h-8 overflow-visible rounded-lg">
            {row.map(({ assignment, left, width }, sIdx) => {
              const style = colours.get(assignment.person_id) ?? PALETTE[0];
              const partial = line.fte !== null && assignment.fte < line.fte;
              const handoverMarker = sIdx > 0 && width >= 18;
              // A one-day booking stays visible without running past the end of the row.
              const barWidth = Math.max(width, 4);
              return (
                <div key={`${assignment.person_id}-${assignment.start_date}`}>
                  {handoverMarker && (
                    <span
                      aria-hidden="true"
                      className="pointer-events-none absolute -top-2.5 z-10 hidden rounded-full border border-line bg-white px-1.5 py-0.5 font-mono text-[9px] font-semibold text-ink-soft shadow-xs md:inline-flex"
                      style={{ left: `calc(${left}% - 22px)` }}
                    >
                      ⇄ {day(assignment.start_date)}
                    </span>
                  )}
                  <div
                    title={`${assignment.full_name} · ${period(assignment, true)} · ${assignment.fte} FTE`}
                    className="absolute inset-y-0.5 flex items-center justify-between gap-1.5 overflow-hidden rounded-[7px] px-2 text-xs text-ink"
                    style={{
                      left: `calc(${Math.min(left, 100 - barWidth)}% + 2px)`,
                      width: `calc(${barWidth}% - 4px)`,
                      background: style.bg,
                      border: `1px ${partial ? "dashed" : "solid"} ${style.border}`,
                      borderLeft: `3px solid ${style.accent}`,
                    }}
                  >
                    <span className="flex min-w-0 items-center gap-1.5">
                      <span
                        className="grid size-4 shrink-0 place-items-center rounded-full text-[9px] font-bold text-white"
                        style={{ background: style.accent }}
                      >
                        {initialsOf(assignment.full_name)}
                      </span>
                      <Person
                        userId={userId}
                        person={assignment}
                        range={line}
                        className="truncate font-semibold text-ink hover:text-action hover:underline"
                      />
                    </span>
                    <span className="hidden shrink-0 font-mono text-[10px] text-ink-soft sm:inline">
                      {period(assignment)}{partial ? ` · ${assignment.fte} FTE` : ""}
                    </span>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      ))}
    </div>
  );
}
