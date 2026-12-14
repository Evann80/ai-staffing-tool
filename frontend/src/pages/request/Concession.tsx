import { useState } from "react";
import { api } from "../../api";
import { countLabel, levels, skillLabel } from "../../layout/format";
import type { ConcessionVariant, LineConcession, ProposalOutcome, RequestLine, UncoveredPeriod } from "../../types";
import { dateLabel, errorMessage, primary, secondary, textButton } from "./RequestUi";

/** The fields that describe a change to the need, shared by a computed variant and a sent concession. */
type Change = Pick<ConcessionVariant, "kind" | "skill_name" | "from_level" | "to_level" | "parts">;

function level(value?: number | null) {
  return levels[value ?? 0];
}

/** Both roles read the same words for the same change. */
export function changeTitle(change: Change) {
  if (change.kind === "split") return "Share the seat between two half-time roles";
  return `${change.skill_name} · ${level(change.from_level)} → ${level(change.to_level)}`;
}

/** What the change means for the need. It never names anyone. */
export function ChangeDetail({ change }: { change: Change }) {
  if (change.kind === "level") {
    return (
      <p className="text-xs leading-relaxed text-ink-soft">
        The skill stays mandatory at {level(change.to_level)} level. Every other requirement is unchanged.
      </p>
    );
  }
  return (
    <div className="space-y-1.5 text-xs text-ink-soft">
      {(change.parts ?? []).map((part, index) => (
        <div key={part.label} className="flex flex-wrap items-center gap-2">
          <span className="rounded-md bg-subtle px-2 py-0.5 font-mono text-[11px] font-semibold text-ink-soft">
            Role {index + 1} · {part.fte} FTE
          </span>
          <span className="font-medium text-ink">{part.skills.map(skillLabel).join(", ")}</span>
          <span className="text-muted">· {countLabel(part.people, "person", "people")} could hold it</span>
        </div>
      ))}
      <p className="leading-relaxed">
        Every level is kept and the total stays at one full-time seat. The two people work side by side on each day of the period.
      </p>
    </div>
  );
}

/** Dates the change would still leave open, so a gap at the start reads differently from one in the middle. */
export function OpenDates({ uncovered }: { uncovered: UncoveredPeriod[] }) {
  if (!uncovered.length) return null;
  return (
    <p className="font-mono text-xs text-needs-info">
      Would stay open:{" "}
      {uncovered.map((gap) => `${dateLabel(gap.start_date, false)} – ${dateLabel(gap.end_date, false)} · ${gap.fte} FTE`).join(", ")}
    </p>
  );
}

function Coverage({ concession, line }: { concession: LineConcession; line: RequestLine }) {
  return (
    <div className="space-y-1">
      <p className="font-mono text-xs text-ink-soft">
        Projected coverage {line.staffing.covered_fte_days} → {concession.covered_fte_days} of {concession.demand_fte_days} FTE-days · nobody is reserved
      </p>
      <OpenDates uncovered={concession.uncovered} />
    </div>
  );
}

const tones = {
  pending: "border-[#f4ccb4] bg-action-tint",
  accepted: "border-[#a2ddc6] bg-confirmed-bg",
  declined: "border-line bg-page",
  expired: "border-line bg-page",
  reverted: "border-line bg-page",
};

/** After an accepted split, the role that was added shows a short reminder instead of the whole decision. */
function isAddedRole(concession: LineConcession, line: RequestLine) {
  return concession.line_id !== line.line_id;
}

type StatusProps = { concession: LineConcession; line: RequestLine; lead: string };

/** Read-only view for the staffing manager, who sent the proposal and waits for the answer. */
export function ConcessionStatus({ concession, line, lead }: StatusProps) {
  const title = changeTitle(concession);
  const headline = {
    pending: `Waiting for ${lead}'s decision`,
    accepted: isAddedRole(concession, line) ? `Half-time role added when ${lead} accepted the split` : `${lead} accepted this change`,
    declined: `${lead} declined this change`,
    expired: "This proposal was withdrawn because the request changed",
    reverted: `${lead} restored the original need`,
  }[concession.status];

  return (
    <section aria-label="Proposal to the account lead" className={`space-y-2 rounded-xl border px-4 py-3 ${tones[concession.status]}`}>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="text-sm font-semibold text-ink">{headline}</h3>
        <span className="text-xs font-medium text-ink-soft">{title}</span>
      </div>
      {concession.status === "pending" && (
        <>
          <ChangeDetail change={concession} />
          <Coverage concession={concession} line={line} />
          <p className="text-xs text-ink-soft">Your message: “{concession.note}”</p>
          {concession.condition && <p className="text-xs text-ink-soft">To settle with the customer: {concession.condition}</p>}
          {concession.team_available === false ? (
            <p role="alert" className="text-xs font-medium text-conflict">
              Availability changed since you sent this, so {lead} cannot accept it. Check again: someone may now fit the need as written.
            </p>
          ) : (
            <p className="text-xs text-muted">
              Nobody is reserved. Staffing this need another way, or changing another need of this request, withdraws the proposal.
            </p>
          )}
        </>
      )}
      {concession.status === "accepted" && (
        <>
          {concession.condition && <p className="text-xs text-ink-soft">Settled with the customer: {concession.condition}</p>}
          <p className="text-xs text-ink-soft">
            {concession.team_available === false
              ? "Nobody is available for the changed need any more. Ask the account lead to restore the original need or revise the plan."
              : line.assignments.length
                ? "The people on this need were chosen for the changed need."
                : "Nobody is reserved yet. Choose a team below for the changed need."}
          </p>
        </>
      )}
      {concession.status === "declined" && (
        <p className="text-xs text-ink-soft">
          {concession.reason ? <>Their reason: “{concession.reason}” </> : "They gave no reason. "}
          The need is unchanged. You can put another alternative to them.
        </p>
      )}
      {concession.status === "expired" && (
        <p className="text-xs text-ink-soft">Nothing was decided. If nobody fits the need as written, send the alternative again.</p>
      )}
    </section>
  );
}

type DecisionProps = { userId: number; concession: LineConcession; line: RequestLine; onChanged: () => void };

/** The account lead decides on behalf of the customer. Accepting changes the need and reserves nobody. */
export function ConcessionDecision({ userId, concession, line, onChanged }: DecisionProps) {
  const [confirmed, setConfirmed] = useState(false);
  // Declining takes two steps, so the account lead can say why before it is sent.
  const [declining, setDeclining] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const title = changeTitle(concession);
  const split = concession.kind === "split";

  async function send(action: "apply" | "reject" | "revert") {
    setBusy(true);
    setError("");
    try {
      const body = action === "apply" ? { condition_confirmed: confirmed } : action === "reject" ? { reason: reason.trim() || null } : {};
      await api<ProposalOutcome>(userId, `/proposals/${concession.proposal_id}/${action}`, body);
      onChanged();
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setBusy(false);
    }
  }

  if (concession.status === "accepted" && isAddedRole(concession, line)) {
    return (
      <p className="mx-5 my-3.5 rounded-xl border border-[#a2ddc6] bg-confirmed-bg px-4 py-2.5 text-xs text-ink-soft">
        Second half-time role of the seat you agreed to share. The two roles together are still one full-time seat.
      </p>
    );
  }

  if (concession.status !== "pending") {
    const outcome = {
      accepted: "You accepted this change",
      declined: "You declined this change · the need is unchanged",
      expired: "Staffing withdrew this proposal because the request changed",
      reverted: "You restored the original need",
    }[concession.status];
    return (
      <section aria-label="Staffing proposal" className={`mx-5 my-3.5 space-y-2 rounded-xl border px-4 py-3 ${tones[concession.status]}`}>
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h3 className="text-sm font-semibold text-ink">{outcome}</h3>
          <span className="text-xs font-medium text-ink-soft">{title}</span>
        </div>
        {concession.status === "accepted" && concession.condition && (
          <p className="text-xs text-ink-soft">Settled with the customer: {concession.condition}</p>
        )}
        {concession.status === "declined" && concession.reason && (
          <p className="text-xs text-ink-soft">Your reason: “{concession.reason}”</p>
        )}
        {concession.status === "accepted" && concession.team_available === false && (
          <p role="alert" className="text-xs font-medium text-conflict">
            Nobody is available for the changed need any more. {concession.can_revert ? "You can restore the original need." : ""}
          </p>
        )}
        {concession.status === "accepted" && concession.can_revert && (
          <div className="flex flex-wrap items-center gap-3">
            <button type="button" className={secondary + " min-h-0 px-3 py-1.5 text-xs"} disabled={busy} onClick={() => send("revert")}>
              {split ? "Merge the two roles back" : `Restore ${level(concession.from_level)} level`}
            </button>
            <span className="text-xs text-muted">Possible while nobody is assigned.</span>
          </div>
        )}
        {error && <p role="alert" className="text-xs text-conflict">{error}</p>}
      </section>
    );
  }

  const blocked = concession.team_available === false;
  return (
    <section aria-label="Staffing proposal" className={`mx-5 my-3.5 space-y-3 rounded-xl border px-4 py-3.5 ${tones.pending}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="rounded-full bg-action px-2.5 py-0.5 text-xs font-semibold text-white">Your decision</span>
        <span className="text-xs text-ink-soft">
          Nobody available meets this need as written. {concession.sent_by} proposes a change.
        </span>
      </div>
      <h3 className="text-[15px] font-semibold tracking-tight text-ink">{title}</h3>
      <ChangeDetail change={concession} />
      <Coverage concession={concession} line={line} />
      <div className="space-y-2 rounded-lg bg-surface px-3 py-2.5 text-xs">
        {concession.evidence.length > 0 && (
          <div className="space-y-1">
            <p className="font-semibold text-ink-soft">From the profiles of the people who would do the work · checked word for word</p>
            {concession.evidence.map((item) => (
              <p key={item.quote} className="leading-snug text-ink-soft">
                {item.role && <span className="mr-1.5 rounded bg-subtle px-1.5 py-0.5 font-mono text-[11px] font-semibold">Role {item.role}</span>}
                <span className="italic">“{item.quote}”</span>
              </p>
            ))}
          </div>
        )}
        <div className="space-y-1">
          <p className="font-semibold text-ink-soft">{concession.sent_by} · Staffing</p>
          <p className="leading-relaxed whitespace-pre-wrap text-ink">{concession.note}</p>
        </div>
      </div>
      {concession.condition && (
        <div className="space-y-2 text-xs text-ink">
          <p><strong className="font-semibold">To settle with the customer first:</strong> {concession.condition}</p>
          <label className="flex items-center gap-2.5">
            <input type="checkbox" className="size-4 accent-action" checked={confirmed}
              onChange={(event) => setConfirmed(event.target.checked)} />
            I have settled this with the customer
          </label>
        </div>
      )}
      {blocked && (
        <p role="alert" className="text-xs font-medium text-conflict">
          Availability changed since this was sent, so it cannot be accepted as it stands. Staffing will come back to you.
        </p>
      )}
      {error && <p role="alert" className="text-xs text-conflict">{error}</p>}
      {declining ? (
        <div className="space-y-2 rounded-lg bg-surface px-3 py-2.5">
          <label className="flex flex-col gap-1.5 text-xs font-medium text-ink-soft">
            Why does this not work for the customer? (optional)
            <input className="field" value={reason} maxLength={500}
              placeholder="Staffing reads this before proposing something else"
              onChange={(event) => setReason(event.target.value)} />
          </label>
          <div className="flex flex-wrap items-center gap-3">
            <button type="button" className={secondary} disabled={busy} onClick={() => send("reject")}>Confirm decline</button>
            <button type="button" className={textButton + " text-xs"} disabled={busy} onClick={() => setDeclining(false)}>Back</button>
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap items-center gap-2.5">
          <button type="button" className={primary} disabled={busy || blocked || (!!concession.condition && !confirmed)}
            onClick={() => send("apply")}>
            {split ? "Split into two half-time roles" : `Apply ${level(concession.to_level)} level to this need`}
          </button>
          <button type="button" className={secondary} disabled={busy} onClick={() => setDeclining(true)}>Decline</button>
          <span className="text-xs text-muted">Accepting changes the need only. Staffing then selects and confirms the team.</span>
        </div>
      )}
    </section>
  );
}
