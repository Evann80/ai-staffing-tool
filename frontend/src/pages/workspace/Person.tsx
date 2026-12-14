import { useState } from "react";
import { Link } from "react-router";
import { Avatar } from "../../layout/icons";
import { useApi } from "../../layout/useApi";
import type { PersonDetail, PersonRef, RequestLine } from "../../types";
import { day, Failure, label, levels, link, period } from "./common";

type Props = {
  userId: number;
  person: Pick<PersonRef, "person_id" | "full_name">;
  range: Pick<RequestLine, "start_date" | "end_date">;
  className?: string;
};

export function Person({ userId, person, range, className }: Props) {
  const [open, setOpen] = useState(false);

  return (
    <>
      <button
        type="button"
        className={className ?? "cursor-pointer text-left hover:text-action hover:underline"}
        aria-haspopup="dialog"
        onClick={(e) => { e.stopPropagation(); setOpen(true); }}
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
      ref={(dialog) => { if (dialog && !dialog.open) dialog.showModal(); }}
      aria-label={person.full_name}
      onClose={onClose}
      onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}
      className="st-drawer fixed inset-y-0 right-0 m-0 ml-auto h-dvh max-h-dvh w-[440px] max-w-full overflow-y-auto border-l border-line bg-surface p-6 text-left font-sans text-sm font-normal text-ink shadow-2xl"
    >
      <div className="mb-5 flex items-start justify-between gap-3">
        <div className="flex items-center gap-3">
          <Avatar name={person.full_name} tone="blue" />
          <div>
            <h2 className="text-lg font-semibold leading-tight">{person.full_name}</h2>
            {data && (
              <p className="mt-0.5 text-xs text-muted">
                {label(data.seniority)} · {data.job_title} · {data.city}, {data.country_code}
              </p>
            )}
          </div>
        </div>
        <form method="dialog">
          <button type="submit" aria-label="Close profile" className="btn btn-secondary grid size-8 min-h-0 place-items-center p-0 text-sm">
            ✕
          </button>
        </form>
      </div>

      {error ? <Failure error={error} retry={refresh} /> : !data ? (
        <p role="status" className="text-muted">Loading profile…</p>
      ) : data.person_id !== person.person_id ? (
        <Failure error="This profile is unavailable." retry={refresh} />
      ) : (
        <div className="space-y-5">
          <section className="space-y-1.5">
            <h3 className="font-mono text-[11px] uppercase tracking-wider text-muted">Experience bio</h3>
            <p className="whitespace-pre-line text-sm leading-relaxed text-ink-soft">
              {data.bio || "No biography available."}
            </p>
          </section>

          <section className="space-y-2">
            <h3 className="font-mono text-[11px] uppercase tracking-wider text-muted">Skills & levels</h3>
            {!data.skills.length ? <p className="text-xs text-muted">No skills listed.</p> : (
              <div className="flex flex-wrap gap-1.5">
                {data.skills.map((skill) => (
                  <span key={skill.skill_id} className="rounded-lg border border-line bg-page px-2.5 py-1 text-xs font-medium text-ink-soft">
                    {skill.name} · <strong className="font-semibold text-ink">{levels[skill.level]}</strong>
                  </span>
                ))}
              </div>
            )}
          </section>

          <section className="space-y-2">
            <h3 className="font-mono text-[11px] uppercase tracking-wider text-muted">
              Assignments · {dates && range ? period(range, true) : "next three months"}
            </h3>
            {!data.assignments.length ? <p className="text-xs text-muted">No assignments in this period.</p> : (
              <div className="divide-y divide-line-soft rounded-xl border border-line bg-page/50">
                {data.assignments.map((item) => (
                  <div key={item.assignment_id} className="px-3.5 py-2.5 text-xs">
                    <Link to={`/queue/${item.request_id}`} onClick={onClose} className={link + " text-xs"}>{item.request_title}</Link>
                    <span className="text-muted"> · {item.line_label}</span>
                    <p className="mt-0.5 font-mono text-[11px] text-muted">{period(item, true)} · {item.fte} FTE · {label(item.status)}</p>
                  </div>
                ))}
              </div>
            )}
          </section>

          {data.time_off.length > 0 && (
            <section className="space-y-1.5">
              <h3 className="font-mono text-[11px] uppercase tracking-wider text-muted">Scheduled leave</h3>
              <div className="flex flex-wrap gap-1.5">
                {data.time_off.map((off) => (
                  <span key={off.start_date} className="rounded-lg bg-needs-info-bg px-2.5 py-1 font-mono text-xs text-needs-info">
                    {period(off, true)}
                  </span>
                ))}
              </div>
            </section>
          )}

          {/* Custom empty-track weekly load bars (fixes native <progress> full-dark bug on 0 FTE!) */}
          <section className="space-y-2.5 border-t border-line-soft pt-4">
            <div className="flex items-center justify-between">
              <h3 className="font-mono text-[11px] uppercase tracking-wider text-muted">Confirmed load by week</h3>
              <span className="text-[11px] text-confirmed">Empty track = free</span>
            </div>
            {!data.load.length ? <p className="text-xs text-muted">No weekly load available.</p> : (
              <div className="space-y-2">
                {data.load.map((week) => {
                  const ratio = data.capacity_fte > 0 ? Math.min(100, (week.booked_fte / data.capacity_fte) * 100) : 0;
                  const free = week.booked_fte <= 0;
                  return (
                    <div key={week.week_start} className="grid grid-cols-[76px_1fr_76px] items-center gap-2.5 font-mono text-xs">
                      <span className="text-muted">{day(week.week_start)}</span>
                      <div aria-label={`Week of ${week.week_start}: ${week.booked_fte} FTE`} className="h-2.5 overflow-hidden rounded-full bg-subtle">
                        {!free && (
                          <div
                            className={`h-full rounded-full transition-all duration-300 ${ratio >= 99 ? "bg-booked" : "bg-brand"}`}
                            style={{ width: `${ratio}%` }}
                          />
                        )}
                      </div>
                      <span className={`text-right text-[11px] ${free ? "text-muted" : "font-medium text-ink"}`}>
                        {free ? "0 FTE" : `${week.booked_fte} FTE`}
                      </span>
                    </div>
                  );
                })}
              </div>
            )}
          </section>
        </div>
      )}
    </dialog>
  );
}
