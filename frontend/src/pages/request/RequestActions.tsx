import { useApi } from "../../layout/useApi";
import { useState } from "react";
import { api } from "../../api";
import type {
  AnswerIn, LineAnswerIn, PlanChangeDraft, ProposalOutcome, Region, RequestDetail,
  RequestLine, Skill,
} from "../../types";
import { Discussion, MissingDetails } from "./Discussion";
import LineFields, { inputSkills, type LineValues } from "./LineFields";
import {
  AiBadge, changeLabel, changeValue, errorMessage, input, label, LoadError, primary,
  secondary, Spark, tableHeading, textButton,
} from "./RequestUi";

type Props = { userId: number; request: RequestDetail };
type AnswerProps = Props & {
  regions?: Region[];
  regionError?: string;
  retryRegions: () => void;
  saving: "answers" | "cancel" | null;
  onSend: (answer: AnswerIn) => void;
};

// Both endpoints take only the fields the account lead actually changed.
function changedVolumeAndDates(line: RequestLine, edited: LineValues) {
  return {
    line_id: line.line_id,
    ...(edited.headcount !== line.headcount && { headcount: edited.headcount }),
    ...(edited.fte !== line.fte && { fte: edited.fte }),
    ...(edited.start_date !== line.start_date && { start_date: edited.start_date }),
    ...(edited.end_date !== line.end_date && { end_date: edited.end_date }),
  };
}

export function Answer({ userId, request, regions, regionError, retryRegions, saving, onSend }: AnswerProps) {
  const [editing, setEditing] = useState(false);
  const skills = useApi<Skill[]>(userId, editing ? "/skills" : null);
  const [values, setValues] = useState<Record<number, LineValues>>({});
  const [note, setNote] = useState("");

  function changedLines() {
    const lines: LineAnswerIn[] = [];
    for (const line of request.lines) {
      const edited = values[line.line_id];
      if (!edited) continue;
      const changes: LineAnswerIn = changedVolumeAndDates(line, edited);
      if (edited.region_code !== line.region_code) changes.region_code = edited.region_code;
      if (edited.skills !== line.skills) {
        const updated = inputSkills(edited.skills);
        if (JSON.stringify(updated) !== JSON.stringify(inputSkills(line.skills))) changes.skills = updated;
      }
      if (Object.keys(changes).length > 1) lines.push(changes);
    }
    return lines;
  }

  const lines = changedLines();
  const reply = note.trim();
  const action = lines.length ? (reply ? "Save and send reply" : "Save details") : "Send reply";

  const incomplete = request.lines.some((line) => line.missing_fields.length);

  function detailEditor() {
    return (
      <div className="space-y-4">
        {regionError && <LoadError message={regionError} retry={retryRegions} />}
        {skills.error && <LoadError message={skills.error} retry={skills.retry} />}
        {(!regions || !skills.data) && !regionError && !skills.error && <p role="status">Loading fields…</p>}
        {regions && skills.data && request.lines.map((line) => (
          <details key={line.line_id} open={line.missing_fields.length > 0 || !incomplete}>
            <summary className="cursor-pointer font-semibold">
              {line.label}
              {line.missing_fields.length > 0 && (
                <span className="ml-2 text-[13px] font-normal text-needs-info">{line.missing_fields.join(", ")}</span>
              )}
            </summary>
            <div className="mt-3 flex flex-col gap-3">
              <LineFields mode="answer" line={values[line.line_id] ?? line} regions={regions} skills={skills.data}
                onChange={(edited) => setValues({ ...values, [line.line_id]: edited })} />
            </div>
          </details>
        ))}
        <label className={label}>
          Reply to staffing
          <textarea dir="auto" className={`${input} bg-white py-2 text-sm`} rows={2} placeholder="Add a note (optional)"
            value={note} onChange={(e) => setNote(e.target.value)} />
        </label>
      </div>
    );
  }

  return (
    <form className="surface p-5" onSubmit={(event) => {
      event.preventDefault();
      if (lines.length || reply) onSend({ lines, note: reply || null });
    }}>
      <fieldset disabled={saving !== null} className="flex min-w-0 flex-col gap-4">
        <legend className="mb-3 font-semibold">{request.pending_question ? "Your reply is needed" : "Request details"}</legend>
        <Discussion request={request} />
        {!editing && <MissingDetails request={request} />}
        {editing ? detailEditor() : (
          <label className={label}>
            {request.pending_question ? "Reply to staffing" : "Message to staffing"}
            <textarea dir="auto" className="field py-2" rows={2} placeholder="Write a message…"
              value={note} onChange={(e) => setNote(e.target.value)} />
            <span className="text-[13px] font-normal text-muted">
              {incomplete
                ? "You can reply now and complete the details later. A message won’t update the fields."
                : "Sending a reply returns this request to staffing without changing any fields."}
            </span>
          </label>
        )}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <button type="button" className={textButton} aria-expanded={editing}
            onClick={() => { setEditing(!editing); setValues({}); }}>
            {editing ? (lines.length ? "Discard edits" : "Back to message") : "Update details"}
          </button>
          <button type="submit" disabled={!lines.length && !reply} className={primary}>
            {saving === "answers" ? "Sending…" : action}
          </button>
        </div>
      </fieldset>
    </form>
  );
}

function Review({ draft }: { draft: PlanChangeDraft }) {
  return (
    <>
      {draft.warning && <p role="alert" className="rounded border border-[#ffdd73] bg-[#fffaea] p-3 text-needs-info">{draft.warning}</p>}
      {draft.diff.length ? (
        <div className="overflow-x-auto rounded border border-line">
          <table className="w-full min-w-[480px] text-left">
            <thead className={`${tableHeading} bg-page`}>
              <tr><th>Line · field</th><th className="w-1/3">Before</th><th className="w-1/3">After</th></tr>
            </thead>
            <tbody className="divide-y divide-line-soft [&_td]:px-3.5 [&_td]:py-2.5">
              {draft.diff.map((item, index) => (
                <tr key={index}>
                  <th scope="row" className="px-3.5 py-2.5 font-medium">{changeLabel(item)}</th>
                  <td className="text-muted line-through">{changeValue(item.before)}</td>
                  <td className="font-semibold text-action">{changeValue(item.after)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <p>No changes were found. Reject this draft and try again.</p>}
    </>
  );
}

export function ChangePlan({ userId, request, onDone, onClose }: Props & { onDone: () => void; onClose: () => void }) {
  const [manual, setManual] = useState(false);
  const [text, setText] = useState("");
  const [line, setLine] = useState(request.lines[0]);
  const [edited, setEdited] = useState<LineValues>(line);
  const [draft, setDraft] = useState<PlanChangeDraft>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState<"review" | "apply" | "reject" | null>(null);

  async function review() {
    const changes = {
      ...changedVolumeAndDates(line, edited),
      ...(line.remote_ok !== edited.remote_ok && { remote_ok: edited.remote_ok }),
    };
    if (manual && Object.keys(changes).length === 1) {
      setError("Change a date, volume or remote preference first.");
      return;
    }
    if (manual && Object.values(changes).includes(null)) {
      setError("Enter a new value for each field you change.");
      return;
    }
    setBusy("review");
    setError("");
    try {
      const body = manual ? changes : { text: text.trim() };
      setDraft(await api<PlanChangeDraft>(userId, `/requests/${request.request_id}/plan-change`, body));
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy(null);
    }
  }

  async function decide(action: "apply" | "reject") {
    if (!draft || busy) return;
    setBusy(action);
    setError("");
    try {
      await api<ProposalOutcome>(userId, `/proposals/${draft.proposal_id}/${action}`, {});
      if (action === "apply") onDone();
      else onClose();
    } catch (reason) {
      setError(errorMessage(reason));
      setBusy(null);
    }
  }

  return (
    <section className="rounded-[15px] border-2 border-action bg-surface p-5">
      <div className="mb-3.5 flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-base font-semibold">Change plan</h2>
        {draft?.ai && <AiBadge ai={draft.ai} />}
        {!draft && <button className={textButton} disabled={!!busy}
          onClick={() => { setManual(!manual); setError(""); }}>
          {manual ? "Describe the change" : "Enter changes manually"}
        </button>}
      </div>
      {draft ? (
        <div className="flex flex-col gap-3.5">
          {!manual && (
            <div className={label}>
              What changed?
              <p dir="auto" className="min-h-[63px] rounded-lg border border-input bg-white px-3 py-2.5 text-sm whitespace-pre-wrap">{text}</p>
            </div>
          )}
          <Review draft={draft} />
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-[13px] text-muted">
              {request.status === "confirmed"
                ? <>Confirming moves the request back to <strong className="text-proposed">Proposed</strong> for review.</>
                : "Confirm to apply these changes to your request."}
            </p>
            <div className="flex flex-wrap gap-2">
              <button className={secondary} disabled={!!busy} onClick={() => decide("reject")}>
                {busy === "reject" ? "Rejecting…" : "Reject change"}
              </button>
              <button className={primary} disabled={!!busy || !draft.diff.length} onClick={() => decide("apply")}>
                {busy === "apply" ? "Confirming…" : "Confirm change"}
              </button>
            </div>
          </div>
        </div>
      ) : (
        <form onSubmit={(e) => { e.preventDefault(); void review(); }}>
          <fieldset disabled={!!busy} className="flex min-w-0 flex-col gap-3.5">
            {manual ? (
              <>
                <label className={label}>
                  Which need changed?
                  <select className={input} value={line.line_id} onChange={(e) => {
                    const next = request.lines[e.target.selectedIndex];
                    setLine(next);
                    setEdited(next);
                    setError("");
                  }}>
                    {request.lines.map((item) => <option key={item.line_id} value={item.line_id}>{item.label}</option>)}
                  </select>
                </label>
                <LineFields mode="plan" line={edited} onChange={setEdited} />
              </>
            ) : (
              <label className={label}>
                What changed?
                <textarea dir="auto" className={`${input} resize-y bg-white px-3 py-2.5 text-sm`} rows={2} maxLength={4000}
                  required value={text} onChange={(e) => setText(e.target.value)} />
              </label>
            )}
            <div className="flex flex-wrap justify-end gap-2">
              <button type="button" className={secondary} onClick={onClose}>Cancel</button>
              <button type="submit" className={secondary} disabled={!manual && !text.trim()}>
                {!manual && <Spark />} {busy ? "Preparing…" : "Review changes"}
              </button>
            </div>
          </fieldset>
        </form>
      )}
      {error && <p role="alert" className="mt-3 text-conflict">
        {error} {!draft && !manual && "Try again or enter changes manually."}
      </p>}
    </section>
  );
}
