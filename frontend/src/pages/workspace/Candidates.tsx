import { Avatar } from "../../layout/icons";
import { useApi } from "../../layout/useApi";
import { useState } from "react";
import type { AvailabilitySegment, Candidate, CandidateList, Conflict, RequestLine } from "../../types";
import { card, day, Failure, heading, label, levels, link, period, table, tableHeader } from "./common";
import { Person } from "./Person";

const availability = {
  free: { name: "Free", color: "bg-free" },
  partly_booked: { name: "Partly booked", color: "bg-partly" },
  booked: { name: "Booked", color: "bg-booked" },
  leave: { name: "Leave", color: "bg-leave" },
  holiday: { name: "Public holiday", color: "bg-holiday ring-1 ring-inset ring-[#fec63a]" },
};

function describe(segment: AvailabilitySegment) {
  return `${period(segment)} · ${availability[segment.kind].name} · ${segment.free_fte} FTE free`;
}

export function AvailabilityBar({ candidate }: { candidate: Candidate }) {
  if (!candidate.availability.length) return <span className="text-muted">No calendar</span>;
  return (
    <details>
      <summary aria-label={`Availability for ${candidate.person.full_name}`} className="cursor-pointer list-none py-2">
        <span className="flex h-3 overflow-hidden rounded-[3px]">
          {candidate.availability.map((segment) => {
            // Scale the bar to inclusive calendar dates. Working days and FTE come from the API.
            const width = 1 + (Date.parse(segment.end_date) - Date.parse(segment.start_date)) / 86_400_000;
            return (
              <span
                key={segment.start_date}
                className={availability[segment.kind].color}
                title={describe(segment)}
                style={{ flex: width }}
              />
            );
          })}
        </span>
      </summary>
      {candidate.availability.map((segment) => (
        <p key={segment.start_date} className="mb-1 text-xs text-muted">{describe(segment)}</p>
      ))}
    </details>
  );
}

export function AvailabilityDays({ candidate, fte }: { candidate: Candidate; fte?: number | null }) {
  const { free_days: full, partial_days: partial, total_days: total, free_fte: min } = candidate;
  const variable = candidate.availability.some((part) => part.free_fte > min);
  return (
    <span className="inline-block">
      <span className="font-mono">{full} / {total}{fte && ` days at ${fte} FTE`}</span>
      {partial > 0 && (
        <span className="block text-[13px] font-medium text-needs-info">
          {partial} {variable ? `partial · min ${min}` : `at ${min}`} FTE
        </span>
      )}
    </span>
  );
}

function Ranking({ data, userId, fte }: { data: CandidateList; userId: number; fte: number | null }) {
  const [limit, setLimit] = useState(8);
  if (!data.candidates.length) {
    return <p className="p-4 text-muted">No candidates match this line for {period(data, true)}.</p>;
  }

  return (
    <>
      <div className="overflow-x-auto">
        <table className={table + " min-w-[740px]"}>
          <thead className={tableHeader}>
            <tr>
              <th className="w-[8%] text-right whitespace-nowrap">Match</th>
              <th className="w-[27%]">Person</th>
              <th className="w-[20%]">Skill levels</th>
              <th className="w-[33%]">
                <div className="flex justify-between font-mono">
                  <span>{day(data.start_date)}</span>
                  {data.start_date !== data.end_date && <span>{day(data.end_date)}</span>}
                </div>
              </th>
              <th className="text-right whitespace-nowrap">Days at {fte} FTE</th>
            </tr>
          </thead>
          <tbody>
            {data.candidates.slice(0, limit).map((candidate) => (
              <tr key={candidate.person.person_id}>
                <td className="text-right font-mono font-semibold">{candidate.score}</td>
                <td>
                  <div className="flex items-center gap-3">
                    <Avatar name={candidate.person.full_name} tone="blue" />
                    <div>
                      <div className="font-semibold"><Person person={candidate.person} userId={userId} range={data} /></div>
                      <p className="text-[13px] text-muted">
                        {label(candidate.person.seniority)} · {candidate.person.job_title} · {candidate.person.city}
                      </p>
                    </div>
                  </div>
                </td>
                <td className="text-[13px]">
                  {candidate.skill_matches.map((skill) => (
                    <p key={skill.skill_id}>
                      {skill.name} · {levels[skill.level]}
                    </p>
                  ))}
                  {!candidate.skill_matches.length && "—"}
                </td>
                <td><AvailabilityBar candidate={candidate} /></td>
                <td className="text-right whitespace-nowrap">
                  <AvailabilityDays candidate={candidate} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {limit < data.candidates.length && (
        <button className={link + " mx-4 mb-3 text-[13px]"} onClick={() => setLimit(limit + 8)}>
          Show more ({limit} of {data.candidates.length})
        </button>
      )}
    </>
  );
}

type Props = {
  userId: number;
  line: RequestLine;
  remote: boolean;
  conflict: Conflict | null;
  clearPeriod: () => void;
};

export function Candidates({ userId, line, remote, conflict, clearPeriod }: Props) {
  const dates = conflict ? `&start=${conflict.start_date}&end=${conflict.end_date}` : "";
  const path = `/lines/${line.line_id}/candidates?include_remote=${remote}${dates}`;
  const { data, error, retry: refresh } = useApi<CandidateList>(userId, path);
  const wrongLine = data && data.line_id !== line.line_id;

  return (
    <section id="workspace-candidates" className={card + " scroll-mt-4 overflow-hidden"}>
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line-soft px-4 py-3.5">
        <h3 className={heading}>Candidates</h3>
        <div className="flex flex-wrap gap-3.5 text-xs text-ink-soft">
          {Object.values(availability).map(({ name, color }) => (
            <span key={name} className="inline-flex items-center gap-1.5">
              <span className={color + " h-2 w-3 rounded-xs"} />{name}
            </span>
          ))}
        </div>
      </div>
      {conflict && (
        <div className="flex flex-wrap justify-between gap-2 bg-needs-info-bg px-4 py-2 text-[13px]">
          <span>Conflict only · {period(conflict, true)}{data && ` · ${data.working_days} working days`}</span>
          <button className={link} onClick={clearPeriod}>Show full period</button>
        </div>
      )}
      {error || wrongLine ? <Failure error={error || "No results for the selected line."} retry={refresh} /> : !data ? (
        <p className="p-4 text-muted" role="status">Loading candidates…</p>
      ) : (
        <>
          <Ranking key={path} userId={userId} data={data} fte={line.fte} />
          <div className="flex flex-wrap justify-between gap-2 border-t border-line-soft px-4 py-3 text-[13px] text-muted">
            <span>
              {data.hidden_out_of_region > 0 && !line.remote_ok && !remote
                ? `${data.hidden_out_of_region} outside the region hidden. Allow remote work above to include them.`
                : "Select a name for the profile or a bar for dates and free FTE."}
            </span>
            <button className={link} onClick={refresh}>Refresh candidates</button>
          </div>
        </>
      )}
    </section>
  );
}
