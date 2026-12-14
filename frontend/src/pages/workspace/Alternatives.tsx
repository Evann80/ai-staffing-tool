import { useState } from "react";
import type { Alternatives as Found, ConcessionVariant, RequestDetail, RequestLine } from "../../types";
import { ChangeDetail, changeTitle, OpenDates } from "../request/Concession";
import { type Actions, AiBadge, link, primary } from "./common";
import { Person } from "./Person";

type Props = Actions & {
  request: RequestDetail;
  line: RequestLine;
  found: Found;
  busy: boolean;
  /** Recompute the alternatives and ask Mistral again. */
  refresh: () => void;
  /** The alternative the account lead just declined, which Mistral was not asked about again. */
  declined?: string;
  /** Set while a proposal is still pending: sending replaces it, and this keeps it instead. */
  keepPending?: () => void;
};

type Draft = { note?: string; condition?: string };

function coverage(variant: ConcessionVariant) {
  const full = variant.covered_fte_days >= variant.demand_fte_days;
  return `${variant.covered_fte_days} of ${variant.demand_fte_days} FTE-days${full ? " · full coverage" : ""}`;
}

/**
 * Shown when nobody can staff the need as written. Python computed each change to the
 * need. Mistral read the profiles behind them and says which one they support. The
 * manager chooses one and sends it to the account lead, who decides for the customer.
 */
export function Alternatives({ request, line, found, busy, refresh, declined, keepPending, userId, save }: Props) {
  const lead = request.account_lead.full_name;
  const advice = found.advice;
  const [chosen, setChosen] = useState<string>();
  // What the manager typed, per variant. Until they type, Mistral's draft is shown.
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});

  // Start on Mistral's pick, otherwise on the first alternative that was not just declined.
  const untried = found.variants.find((variant) => variant.variant_id !== declined) ?? found.variants[0];
  const selectedKey = chosen ?? advice?.key ?? untried.key;
  const selected = found.variants.find((variant) => variant.key === selectedKey) ?? found.variants[0];
  const advised = advice?.key === selected.key ? advice : undefined;
  const note = drafts[selected.key]?.note ?? advised?.risk ?? "";
  const condition = drafts[selected.key]?.condition ?? advised?.question ?? "";
  const names = new Map(found.variants.flatMap((variant) => variant.assignments).map((a) => [a.person_id, a.full_name]));

  function edit(change: Draft) {
    setDrafts({ ...drafts, [selected.key]: { ...drafts[selected.key], ...change } });
  }

  function send() {
    save(
      `/lines/${line.line_id}/concessions`,
      {
        event_id: request.event_id,
        variant_id: selected.variant_id,
        note: note.trim(),
        condition: condition.trim() || null,
        // The excerpts were checked against the profiles of this variant's people only.
        evidence: advised?.evidence ?? [],
      },
      `Sent to ${lead}. The need changes only if they accept.`,
    );
  }

  return (
    <div className="space-y-4 rounded-2xl border border-line bg-page p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="max-w-2xl space-y-1">
          <h3 className="font-semibold">Nobody available meets this need as written</h3>
          <p className="text-xs leading-relaxed text-muted">
            {found.variants.length === 1 ? "One change to the need would" : `${found.variants.length} changes to the need would each`} make
            it staffable. Changing the need is {lead}’s call, so nothing moves until they accept.
          </p>
        </div>
        <button type="button" className={link + " text-xs"} disabled={busy} onClick={refresh}>
          {busy ? "Recomputing…" : "Recompute"}
        </button>
      </div>

      {advice ? (
        <section aria-label="Mistral’s advice" className="flex gap-3 rounded-xl border border-line bg-surface p-4">
          <span aria-hidden="true" className="mistral-rail shrink-0" />
          <div className="min-w-0 space-y-2 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h4 className="text-sm font-semibold text-ink">
                {advice.key
                  ? <>Mistral suggests {advice.key} · {changeTitle(found.variants.find((v) => v.key === advice.key) ?? selected)}</>
                  : "Mistral recommends none of these"}
              </h4>
              <AiBadge ai={advice.ai} />
            </div>
            {advice.evidence.map((item) => (
              <p key={item.quote} className="leading-relaxed text-ink-soft">
                <span className="italic">“{item.quote}”</span>{" "}
                <span className="text-muted">
                  — <Person userId={userId} person={{ person_id: item.person_id, full_name: names.get(item.person_id) ?? "Profile" }} range={line} />
                  {" "}· excerpt checked against the profile
                </span>
              </p>
            ))}
            <p className="leading-relaxed text-ink"><strong className="font-semibold">{advice.key ? "Mistral’s reading: " : "Why: "}</strong>{advice.risk}</p>
            {advice.question && (
              <p className="leading-relaxed text-ink"><strong className="font-semibold">To settle with the customer: </strong>{advice.question}</p>
            )}
          </div>
        </section>
      ) : (
        <p role="status" className="rounded-xl border border-line bg-surface px-4 py-3 text-xs text-muted">
          {found.advice_issue
            ? <>No advice from Mistral: {found.advice_issue.replace(/\.$/, "")}. The computed alternatives below stay usable. </>
            : "These alternatives were computed without asking Mistral. "}
          {!declined && <button type="button" className={link + " text-xs"} disabled={busy} onClick={refresh}>Ask Mistral</button>}
        </p>
      )}

      <fieldset className="space-y-2.5">
        <legend className="mb-2 text-xs font-semibold text-ink-soft">Choose what to put to {lead}</legend>
        {found.variants.map((variant) => {
          const active = variant.key === selected.key;
          return (
            <label key={variant.key}
              className={`flex cursor-pointer gap-3 rounded-xl border bg-surface p-4 ${active ? "border-action ring-3 ring-action/12" : "border-line hover:border-input"}`}>
              <input type="radio" name={`alternative-${line.line_id}`} className="mt-1 size-4 shrink-0 accent-action"
                checked={active} onChange={() => setChosen(variant.key)} />
              <div className="min-w-0 flex-1 space-y-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="grid size-5 place-items-center rounded-md bg-subtle font-mono text-[11px] font-bold text-ink-soft">{variant.key}</span>
                  <span className="text-sm font-semibold text-ink">{changeTitle(variant)}</span>
                  {advice?.key === variant.key && (
                    <span className="rounded-full bg-action-tint px-2 py-0.5 text-[11px] font-semibold text-action">Mistral’s pick</span>
                  )}
                  {variant.variant_id === declined && (
                    <span className="rounded-full bg-subtle px-2 py-0.5 text-[11px] font-semibold text-muted">Declined by {lead}</span>
                  )}
                  <span className="ml-auto font-mono text-[11px] text-muted">{coverage(variant)}</span>
                </div>
                <ChangeDetail change={variant} />
                <OpenDates uncovered={variant.uncovered} />
                <p className="text-xs text-muted">
                  Would then be staffed by{" "}
                  {variant.assignments.map((assignment, index) => (
                    <span key={`${assignment.person_id}-${assignment.start_date}`}>
                      {index > 0 && " + "}
                      <Person userId={userId} person={assignment} range={line}
                        className="cursor-pointer font-medium text-ink-soft hover:text-action hover:underline" />
                      <span className="font-mono"> {assignment.fte} FTE</span>
                    </span>
                  ))}
                  {" "}· nobody is reserved
                </p>
              </div>
            </label>
          );
        })}
      </fieldset>

      <div className="space-y-3 rounded-xl border border-line bg-surface p-4">
        <label className="flex flex-col gap-1.5 text-xs font-medium text-ink-soft">
          Message to {lead}
          <textarea className="field min-h-20 py-2 leading-relaxed" value={note} maxLength={1000}
            placeholder="Say what this change gives up and why you would still go ahead."
            onChange={(event) => edit({ note: event.target.value })} />
        </label>
        <label className="flex flex-col gap-1.5 text-xs font-medium text-ink-soft">
          To settle with the customer before accepting (optional)
          <input className="field" value={condition} maxLength={500}
            placeholder="For example: who reviews the work on the customer’s side"
            onChange={(event) => edit({ condition: event.target.value })} />
        </label>
        <div className="flex flex-wrap items-center gap-3">
          <button type="button" className={primary} disabled={busy || !note.trim()} onClick={send}>
            {keepPending ? `Replace the pending proposal with ${selected.key}` : `Send ${selected.key} to ${lead}`}
          </button>
          {keepPending && (
            <button type="button" className={link + " text-xs"} disabled={busy} onClick={keepPending}>Keep the current proposal</button>
          )}
          <span className="text-xs text-muted">
            {lead} sees the change, your message{advised?.evidence.length ? ", the profile excerpts" : ""} and the projected coverage. No names are shared.
          </span>
        </div>
      </div>
    </div>
  );
}
