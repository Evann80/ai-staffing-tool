import { Avatar } from "../../layout/icons";
import { useApi } from "../../layout/useApi";
import { useState } from "react";
import type { AvailabilitySegment, Candidate, CandidateList, Conflict, RequestLine } from "../../types";
import { card, Failure, heading, label, link, period, secondary } from "./common";
import { levels } from "../../layout/format";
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

export function AvailabilityBar({ candidate, showLabel }: { candidate: Candidate; showLabel?: boolean }) {
  if (!candidate.availability.length) return <span className="text-muted">No calendar</span>;
  return (
    <details className="group">
      <summary aria-label={`Availability by date for ${candidate.person.full_name}`} className="flex cursor-pointer list-none items-center gap-3 py-2">
        <span className="flex h-3 flex-1 overflow-hidden rounded-[3px]">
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
        {showLabel && (
          <span className="inline-flex items-center gap-1 text-[13px] font-medium text-action">
            Availability by date <span className="group-open:rotate-180" aria-hidden="true">⌄</span>
          </span>
        )}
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

type RankingProps = {
  data: CandidateList;
  userId: number;
  fte: number | null;
  check?: (id: number) => void;
};

function Ranking({ data, userId, fte, check }: RankingProps) {
  const [limit, setLimit] = useState(8);
  if (!data.candidates.length) {
    return (
      <div className="space-y-1 p-5 text-sm" role="status">
        <p className="font-semibold">No available match for {period(data, true)}.</p>
        <p className="text-muted">Candidates need every required skill and some availability.{check && " Search by name to check an individual."}</p>
      </div>
    );
  }
  return (
    <>
      <ul className="divide-y divide-line-soft">
        {data.candidates.slice(0, limit).map((candidate) => (
          <li key={candidate.person.person_id} className="grid items-center gap-3 px-5 py-4 sm:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)_auto] xl:gap-6">
            <div className="flex items-start gap-3">
              <Avatar name={candidate.person.full_name} tone="blue" />
              <div>
                <div className="text-sm font-semibold"><Person person={candidate.person} userId={userId} range={data} /></div>
                <p className="mt-0.5 text-[13px] text-muted">
                  {label(candidate.person.seniority)} · {candidate.person.job_title} · {candidate.person.city}
                </p>
                {candidate.skill_matches.map((skill) => (
                  <p key={skill.skill_id} className="mt-1 text-[13px] font-medium text-ink-soft">
                    {skill.name} · {levels[skill.level]}
                  </p>
                ))}
              </div>
            </div>
            <div className="text-[13px]">
              <AvailabilityDays candidate={candidate} fte={fte} />
              <AvailabilityBar candidate={candidate} />
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2 sm:flex-col">
              <span className="text-[13px] text-muted">Match <strong className="font-semibold text-ink">{candidate.score}/100</strong></span>
              {check && (
                <button className={secondary + " text-action"} onClick={() => check(candidate.person.person_id)}>
                  Check fit<span className="sr-only"> for {candidate.person.full_name}</span> →
                </button>
              )}
            </div>
          </li>
        ))}
      </ul>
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
  check?: (id: number) => void;
};

export function Candidates({ userId, line, remote, conflict, clearPeriod, check }: Props) {
  const dates = conflict ? `&start=${conflict.start_date}&end=${conflict.end_date}` : "";
  const path = `/lines/${line.line_id}/candidates?include_remote=${remote}${dates}`;
  const { data, error, retry: refresh } = useApi<CandidateList>(userId, path);
  const wrongLine = data && data.line_id !== line.line_id;

  return (
    <section id="workspace-candidates" className={card + " scroll-mt-4 overflow-hidden"}>
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line-soft px-4 py-3.5">
        <h3 className={heading}>Candidates{data && ` · ${data.candidates.length}`}</h3>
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
          <Ranking key={path} userId={userId} data={data} fte={line.fte} check={check} />
          <div className="flex flex-wrap justify-between gap-2 border-t border-line-soft px-4 py-3 text-[13px] text-muted">
            <span>
              {data.hidden_out_of_region > 0 && !line.remote_ok && !remote
                ? `${data.hidden_out_of_region} outside the region hidden. Select “Include remote candidates” to see them.`
                : "Select a name for the profile or a bar for dates and free FTE."}
            </span>
            <button className={link} onClick={refresh}>Refresh candidates</button>
          </div>
        </>
      )}
    </section>
  );
}
