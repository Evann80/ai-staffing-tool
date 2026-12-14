import { useApi } from "../../layout/useApi";
import { useState } from "react";
import { Link } from "react-router";
import type { PersonDetail, PersonRef, RequestLine } from "../../types";
import { day, Failure, heading, label, link, period, secondary } from "./common";
import { levels } from "../../layout/format";

type Props = {
  userId: number;
  person: Pick<PersonRef, "person_id" | "full_name">;
  range: Pick<RequestLine, "start_date" | "end_date">;
};

export function Person({ userId, person, range }: Props) {
  const [open, setOpen] = useState(false);

  return (
    <>
      <button
        className="cursor-pointer text-left underline decoration-input underline-offset-4 hover:text-action hover:decoration-action"
        aria-haspopup="dialog"
        onClick={() => setOpen(true)}
      >
        {person.full_name}
      </button>
      {open && <Profile userId={userId} person={person} range={range} onClose={() => setOpen(false)} />}
    </>
  );
}

function Profile({ userId, person, range, onClose }: Props & { onClose: () => void }) {
  const dates = range?.start_date && range.end_date ? `?start=${range.start_date}&end=${range.end_date}` : "";
  const { data, error, retry: refresh } = useApi<PersonDetail>(userId, `/people/${person.person_id}${dates}`);

  return (
    <dialog
      ref={(dialog) => dialog?.showModal()}
      aria-label={person.full_name}
      onClose={onClose}
      className="fixed inset-y-0 right-0 m-0 ml-auto h-dvh max-h-dvh w-[460px] max-w-full overflow-y-auto bg-surface p-6 text-left font-sans text-sm font-normal text-ink shadow-xl backdrop:bg-ink/25"
    >
      <div className="mb-4 flex items-center justify-between gap-2">
        <h2 className="text-xl font-semibold">{person.full_name}</h2>
        <form method="dialog"><button className={secondary}>Close</button></form>
      </div>
      {error ? <Failure error={error} retry={refresh} /> : !data ? (
        <p role="status">Loading profile…</p>
      ) : data.person_id !== person.person_id ? (
        <Failure error="This profile is unavailable." retry={refresh} />
      ) : (
        <div className="space-y-5">
          <div>
            <p className="text-muted">
              {label(data.seniority)} · {data.job_title} · {data.city}, {data.country_code} · {data.capacity_fte} FTE
            </p>
            <p className="mt-3 whitespace-pre-line">{data.bio || "No biography available."}</p>
          </div>
          <section>
            <h3 className={heading}>Skills</h3>
            {!data.skills.length && <p>No skills listed.</p>}
            {data.skills.map((skill) => (
              <div key={skill.skill_id} className="flex justify-between gap-2 border-b border-line-soft py-1.5">
                <span>{skill.name}</span><span className="text-muted">{levels[skill.level]}</span>
              </div>
            ))}
          </section>
          <section>
            <h3 className={heading}>Assignments · {dates && range ? period(range, true) : "next three months"}</h3>
            {!data.assignments.length && <p>No assignments in this period.</p>}
            {data.assignments.map((item) => (
              <div key={item.assignment_id} className="border-b border-line-soft py-2">
                <Link to={`/queue/${item.request_id}`} onClick={onClose} className={link}>{item.request_title}</Link>
                {" · "}{item.line_label}
                <p className="font-mono text-[13px] text-muted">{period(item, true)} · {item.fte} FTE · {label(item.status)}</p>
              </div>
            ))}
          </section>
          <section>
            <h3 className={heading}>Time off</h3>
            {!data.time_off.length && <p>No time off in this period.</p>}
            {data.time_off.map((range) => <p key={range.start_date} className="font-mono">{period(range, true)}</p>)}
          </section>
          <section>
            <h3 className={heading}>Confirmed load by week</h3>
            {!data.load.length && <p>No weekly load available.</p>}
            {data.load.map((week) => (
              <div key={week.week_start} className="mt-2 flex items-center gap-3 font-mono text-[13px]">
                <span className="w-24">{day(week.week_start, true)}</span>
                <progress aria-label={`Week of ${week.week_start}`} className="h-2 min-w-0 flex-1 accent-brand" max={data.capacity_fte} value={week.booked_fte} />
                <span className="w-20 text-right">{week.booked_fte} FTE</span>
              </div>
            ))}
          </section>
        </div>
      )}
    </dialog>
  );
}
