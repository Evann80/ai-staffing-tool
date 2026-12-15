import { type ReactNode, useEffect, useRef, useState } from "react";
import { api } from "../../api";
import { SegmentedControl } from "../../layout/Controls";
import { useApi } from "../../layout/useApi";
import type {
  AnswerDraft, AnswerIn, LineAnswerIn, PlanChangeDraft, ProposalOutcome, Region, RequestDetail,
  RequestLine, Skill,
} from "../../types";
import { SearchMenu } from "../SearchMenu";
import { Discussion, MissingDetails } from "./Discussion";
import LineFields, { inputSkills, type LineValues } from "./LineFields";
import {
  AiBadge, changeLabel, changeValue, errorMessage, input, label, LoadError, primary,
  secondary, Spark, tableHeading, textButton,
} from "./RequestUi";

type Props = { userId: number; request: RequestDetail };
type BodyProps = Props & {
  children: ReactNode;
  regions?: Region[];
  regionError?: string;
  retryRegions: () => void;
  saving: "answers" | "cancel" | null;
  onSend: (answer: AnswerIn) => void;
};

function changedVolumeAndDates(line: RequestLine, edited: LineValues) {
  return {
    line_id: line.line_id,
    ...(edited.headcount !== line.headcount && { headcount: edited.headcount }),
    ...(edited.fte !== line.fte && { fte: edited.fte }),
    ...(edited.start_date !== line.start_date && { start_date: edited.start_date }),
    ...(edited.end_date !== line.end_date && { end_date: edited.end_date }),
  };
}

function changesBookings(lines: RequestLine[], diff: PlanChangeDraft["diff"]) {
  const touched = new Set(diff.map((d) => d.line_id));
  return lines.some((line) => touched.has(line.line_id) && line.assignments.some((a) => a.status === "confirmed"));
}

/** The lead confirms what the reply does: apply the detected updates or, without any, close the question. */
function ReplyModal({
  draft,
  note,
  saving,
  onApply,
  onTextOnly,
  onClose,
}: {
  draft: AnswerDraft;
  note: string;
  saving: boolean;
  onApply: () => void;
  onTextOnly: () => void;
  onClose: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const changes = draft.diff ?? [];

  useEffect(() => {
    const dialog = ref.current;
    if (dialog && !dialog.open) dialog.showModal();
  }, []);

  return (
    <dialog
      ref={ref}
      onCancel={(e) => {
        e.preventDefault();
        if (!saving) onClose();
      }}
      onClick={(e) => {
        if (e.target === ref.current && !saving) onClose();
      }}
      className="m-auto w-[min(480px,92vw)] rounded-2xl border border-line bg-surface p-6 text-ink shadow-xl backdrop:bg-ink/30 backdrop:backdrop-blur-[2px]"
    >
      <div className="space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="flex items-center gap-2">
            {changes.length > 0 && (
              <span className="grid size-7 shrink-0 place-items-center rounded-lg bg-action-tint text-action">
                <Spark size={13} />
              </span>
            )}
            <h2 className="text-base font-semibold tracking-tight">
              {changes.length ? "Apply updates from your reply?" : "Is this your answer to Staffing?"}
            </h2>
          </div>
          {changes.length > 0 && draft.ai && <AiBadge ai={draft.ai} />}
        </div>

        <p className="text-xs leading-relaxed text-ink-soft sm:text-sm">
          {changes.length
            ? `Mistral detected the following request ${changes.length === 1 ? "update" : "updates"} in your message. Confirm to update the request details before notifying Staffing.`
            : "This message leaves the request details unchanged. If it is your answer, the request goes back to Staffing as it stands. If you need more time, keep the question open."}
        </p>
        {!changes.length && !draft.ai && (
          <p className="rounded-xl bg-needs-info-bg px-4 py-2.5 text-xs leading-relaxed text-needs-info sm:text-sm">
            Mistral could not read your message. To change the request, cancel and use Update details.
          </p>
        )}

        <div className="divide-y divide-line-soft rounded-xl border border-line bg-page px-4 py-1 text-xs sm:text-sm">
          {!changes.length && <p dir="auto" className="whitespace-pre-line py-2.5">“{note}”</p>}
          {changes.map((item, idx) => (
            <div key={idx} className="flex flex-wrap items-baseline justify-between gap-2 py-2.5">
              <span className="font-medium text-ink">{changeLabel(item)}</span>
              <span className="font-mono text-xs">
                <del className="text-muted">{changeValue(item.before)}</del>
                {" → "}
                <strong className="font-semibold text-action">{changeValue(item.after)}</strong>
              </span>
            </div>
          ))}
        </div>

        <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
          <button type="button" disabled={saving} onClick={onClose} className={textButton + " mr-auto text-xs text-muted"}>
            Cancel
          </button>
          <button type="button" disabled={saving} onClick={onTextOnly} className={secondary + " min-h-0 px-3.5 py-2 text-xs"}>
            {changes.length ? "Send message only" : "Keep question open"}
          </button>
          <button type="button" disabled={saving} onClick={onApply} className={primary + " min-h-0 px-4 py-2 text-xs"}>
            {changes.length ? "Apply updates & send" : "Send as my answer"}
          </button>
        </div>
      </div>
    </dialog>
  );
}

/** Keep only line_id and the exact fields listed in draft.diff so untouched defaults never overwrite existing values. */
function pickDiffLines(draft: AnswerDraft): LineAnswerIn[] {
  const fieldsByLine = new Map<number, Set<string>>();
  for (const item of draft.diff ?? []) {
    if (item.line_id === null) continue;
    const set = fieldsByLine.get(item.line_id) ?? new Set<string>();
    set.add(item.field);
    fieldsByLine.set(item.line_id, set);
  }
  return (draft.lines ?? [])
    .map((line) => {
      const allowed = fieldsByLine.get(line.line_id);
      if (!allowed?.size) return null;
      const out: Record<string, unknown> = { line_id: line.line_id };
      for (const field of allowed) {
        if (field in line) out[field] = line[field as keyof LineAnswerIn];
      }
      return out as LineAnswerIn;
    })
    .filter((item): item is LineAnswerIn => item !== null);
}

export function RequestBody({ userId, request, regions, regionError, retryRegions, saving, onSend, children }: BodyProps) {
  const canEdit = request.status === "needs_info";
  const canReply = request.status === "needs_info" || request.status === "ready_to_staff";
  const [editing, setEditing] = useState(false);
  const skills = useApi<Skill[]>(userId, editing ? "/skills" : null);
  const [values, setValues] = useState<Record<number, LineValues>>({});
  const [note, setNote] = useState("");
  const [checking, setChecking] = useState(false);
  const [pendingDraft, setPendingDraft] = useState<{ draft: AnswerDraft; note: string } | null>(null);
  const latestAnsweredId = request.events
    .filter((e) => e.type === "question_answered" || e.type === "answer_pending").at(-1)?.event_id ?? 0;
  const lastAnsweredRef = useRef(latestAnsweredId);

  useEffect(() => {
    if (latestAnsweredId !== lastAnsweredRef.current) {
      lastAnsweredRef.current = latestAnsweredId;
      setNote("");
      setEditing(false);
      setValues({});
      setPendingDraft(null);
    }
  }, [latestAnsweredId]);

  function changedLines() {
    const lines: LineAnswerIn[] = [];
    for (const line of request.lines) {
      const edited = values[line.line_id];
      if (!edited) continue;
      const changes: LineAnswerIn = changedVolumeAndDates(line, edited);
      if (edited.region_code !== line.region_code) changes.region_code = edited.region_code;
      if (edited.remote_ok !== line.remote_ok) changes.remote_ok = edited.remote_ok;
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
        {(!regions || !skills.data) && !regionError && !skills.error && <p role="status" className="text-muted">Loading fields…</p>}
        {regions && skills.data && request.lines.map((line) => (
          <details key={line.line_id} open={line.missing_fields.length > 0 || !incomplete} className="rounded-xl border border-line-soft bg-page/50 p-4">
            <summary className="cursor-pointer font-semibold">
              {line.label}
              {line.missing_fields.length > 0 && (
                <span className="ml-2 text-xs font-normal text-needs-info">{line.missing_fields.join(", ")}</span>
              )}
            </summary>
            <div className="mt-3">
              <LineFields mode="answer" line={values[line.line_id] ?? line} regions={regions} skills={skills.data}
                onChange={(edited) => setValues({ ...values, [line.line_id]: edited })} />
            </div>
          </details>
        ))}
        <label className={label}>
          <span className="text-xs">Your reply (optional)</span>
          <textarea dir="auto" className={`${input} py-2 text-sm`} rows={2} placeholder="Add a note for Staffing…"
            value={note} onChange={(e) => setNote(e.target.value)} />
        </label>
      </div>
    );
  }

  /** Send a message that changes no field. Closing the question sends the request back to Staffing: the lead confirms it. */
  function sendMessage(text: string, keepOpen: boolean, ai: AnswerDraft["ai"]) {
    if (keepOpen || incomplete) {
      setPendingDraft(null);
      onSend({ lines: [], note: text, keep_open: keepOpen });
    } else {
      setPendingDraft({ draft: { ai }, note: text });
    }
  }

  async function submitReply() {
    if (saving || checking) return;
    if (lines.length || !canEdit) {
      if (lines.length || reply) onSend({ lines, note: reply || null });
      return;
    }
    if (!reply) return;
    // Ask Mistral whether the reply implies structured field updates (e.g. "ok for remote")
    // or only postpones the answer (e.g. "let me check with my client").
    let draft: AnswerDraft = {};
    setChecking(true);
    try {
      draft = await api<AnswerDraft>(userId, `/requests/${request.request_id}/answers/draft`, { text: reply });
    } catch {
      // Never block a reply when AI is unavailable: the lead decides without it.
    } finally {
      setChecking(false);
    }
    if (draft.diff?.length) setPendingDraft({ draft, note: reply });
    else sendMessage(reply, draft.keep_open ?? false, draft.ai);
  }

  const composer = (
    <form className={editing ? "surface-elevated scroll-mt-4 p-5" : ""}
      ref={editing ? scrollToEditor : undefined}
      onSubmit={(event) => {
        event.preventDefault();
        void submitReply();
      }}>
      <fieldset disabled={saving !== null || checking} className="flex min-w-0 flex-col gap-3">
        {editing ? (
          <>
            <legend className="mb-2 text-base font-semibold">Update missing details</legend>
            {detailEditor()}
          </>
        ) : (
          <label className="block">
            <span className="sr-only">Your reply</span>
            <textarea dir="auto" className="field w-full resize-y py-2.5 text-sm leading-relaxed" rows={3}
              placeholder={canEdit ? "Write a reply…" : "Add a follow-up note for Staffing…"}
              value={note} onChange={(e) => setNote(e.target.value)} />
            {canEdit && incomplete && <span className="mt-1 block text-xs text-muted">You can reply now and complete the details later.</span>}
          </label>
        )}
        <div className="flex flex-wrap items-center justify-between gap-2">
          {canEdit && (editing || !incomplete) && (
            <button type="button" className={textButton + " text-xs"} aria-expanded={editing}
              onClick={() => { setEditing(!editing); setValues({}); }}>
              {editing ? (lines.length ? "Discard edits" : "Back to message") : "Update details"}
            </button>
          )}
          <button type="submit" disabled={!lines.length && !reply} className={primary + " ml-auto"}>
            {checking ? "Checking reply…" : saving === "answers" ? "Sending…" : canEdit ? action : "Send note"}
          </button>
        </div>
      </fieldset>
    </form>
  );

  return (
    <>
      {pendingDraft && (
        <ReplyModal
          draft={pendingDraft.draft}
          note={pendingDraft.note}
          saving={saving === "answers"}
          onClose={() => setPendingDraft(null)}
          onTextOnly={() => {
            const { draft, note: text } = pendingDraft;
            // Without updates on screen, this button is "Keep question open".
            sendMessage(text, draft.diff?.length ? draft.keep_open ?? false : true, draft.ai);
          }}
          onApply={() => {
            const payload: AnswerIn = { lines: pickDiffLines(pendingDraft.draft), note: pendingDraft.note };
            setPendingDraft(null);
            onSend(payload);
          }}
        />
      )}
      <div className="flex min-w-0 flex-col gap-4 lg:sticky lg:top-20 lg:col-start-2 lg:row-span-2 lg:row-start-1">
        <Discussion request={request} viewer="account_lead">
          {canReply && !editing && composer}
        </Discussion>
      </div>
      <div className="flex min-w-0 flex-col gap-4">
        {editing ? composer : (
          <MissingDetails request={request}>
            {canEdit && (
              <button type="button" className={primary} disabled={!!saving} onClick={() => setEditing(true)}>
                Update details
              </button>
            )}
          </MissingDetails>
        )}
        {children}
      </div>
    </>
  );
}

function scrollToEditor(form: HTMLElement | null) {
  if (!form) return;
  const top = form.getBoundingClientRect().top;
  if (top < 0 || top > window.innerHeight / 2) {
    form.scrollIntoView({ block: "start" });
  }
}

function focusPlanHeading(heading: HTMLHeadingElement | null) {
  heading?.focus({ preventScroll: true });
  scrollToEditor(heading);
}

function Review({ draft }: { draft: PlanChangeDraft }) {
  return (
    <>
      {draft.warning && (
        <div id="change-warning" role="alert" className="rounded-xl border border-[#f2cc5a] bg-[#fffaeb] p-3.5 text-xs text-needs-info sm:text-[13px]">
          <div className="font-semibold">{draft.warning}</div>
          <p className="mt-1">Staffing will also see this warning. Sending this plan change will <strong>not</strong> extend the contract dates.</p>
        </div>
      )}
      {draft.diff.length ? (
        <div className="overflow-hidden rounded-xl border border-line">
          <table className="w-full table-fixed text-left text-xs sm:text-sm">
            <thead className={`${tableHeading} bg-page font-mono text-[11px] uppercase`}>
              <tr><th>Need & field</th><th className="w-[30%]">Current</th><th className="w-[30%]">Requested</th></tr>
            </thead>
            <tbody className="divide-y divide-line-soft [&_td]:px-4 [&_td]:py-2.5">
              {draft.diff.map((item, index) => (
                <tr key={index}>
                  <th scope="row" className="px-4 py-2.5 font-medium">{changeLabel(item)}</th>
                  <td className="font-mono text-muted line-through">{changeValue(item.before)}</td>
                  <td className="font-mono font-semibold text-action">{changeValue(item.after)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <p className="text-sm text-muted">No changes were found. Discard this draft and try again.</p>}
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

  const affectsBooked = draft ? changesBookings(request.lines, draft.diff) : false;

  return (
    <section className="surface-elevated border-action p-5">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h2 key={draft ? "review" : "edit"} tabIndex={-1} ref={focusPlanHeading} className="scroll-mt-16 text-base font-semibold">
          {draft ? "Review plan change" : "Change plan"}
        </h2>
        {draft?.ai && <AiBadge ai={draft.ai} />}
        {!draft && (
          <SegmentedControl
            ariaLabel="Plan change input method"
            size="sm"
            value={manual ? "manual" : "text"}
            onChange={(val) => { setManual(val === "manual"); setError(""); }}
            options={[
              { value: "text", label: "Describe change" },
              { value: "manual", label: "Edit manually" },
            ]}
          />
        )}
      </div>

      {draft ? (
        <div className="flex flex-col gap-3.5">
          {!manual && (
            <div className="rounded-xl border border-line bg-page px-3.5 py-2.5 text-sm">
              <div className="mb-1 font-mono text-[10px] uppercase tracking-wider text-muted">Your update</div>
              <p dir="auto" className="whitespace-pre-wrap">{text}</p>
            </div>
          )}
          <Review draft={draft} />
          {draft.diff.length > 0 && (
            <p id="change-effect" className="text-xs leading-relaxed text-ink-soft sm:text-[13px]">
              {affectsBooked ? (
                <>
                  <strong>Current bookings stay in place</strong> until Staffing confirms the revised schedule.
                  You cannot edit the plan again while this review is open.
                </>
              ) : "Only unstaffed needs change. You can still edit the plan after sending."}
            </p>
          )}
          <div className="flex flex-wrap justify-end gap-2 pt-1">
            <button type="button" className={secondary} disabled={!!busy} onClick={() => decide("reject")}>
              {busy === "reject" ? "Discarding…" : "Discard draft"}
            </button>
            <button type="button" className={primary} disabled={!!busy || !draft.diff.length}
              aria-describedby={draft.diff.length ? (draft.warning ? "change-warning change-effect" : "change-effect") : undefined}
              onClick={() => decide("apply")}>
              {busy === "apply" ? "Sending…" : affectsBooked ? "Send change to staffing →" : "Update open need →"}
            </button>
          </div>
        </div>
      ) : (
        <form onSubmit={(e) => { e.preventDefault(); void review(); }}>
          <fieldset disabled={!!busy} className="flex min-w-0 flex-col gap-3.5">
            {manual ? (
              <>
                <div className="flex flex-col gap-1.5 text-xs font-medium text-ink-soft">
                  <span>Which need changed?</span>
                  <SearchMenu label="Need" placeholder="Choose a need" value={String(line.line_id)}
                    options={request.lines.map((item) => ({ value: String(item.line_id), label: item.label }))}
                    onSelect={(value) => {
                      const next = request.lines.find((item) => item.line_id === Number(value));
                      if (!next) return;
                      setLine(next);
                      setEdited(next);
                      setError("");
                    }} />
                </div>
                <LineFields mode="plan" line={edited} onChange={setEdited} />
              </>
            ) : (
              <label className={label}>
                <span className="text-xs">What changed?</span>
                <textarea dir="auto" className={`${input} resize-y py-2.5 text-sm`} rows={3} maxLength={4000}
                  placeholder="e.g. Please push the delivery back by two weeks, keeping the duration and leaving scoping unchanged."
                  required value={text} onChange={(e) => setText(e.target.value)} />
              </label>
            )}
            <div className="flex flex-wrap justify-end gap-2">
              <button type="button" className={secondary} onClick={onClose}>Cancel</button>
              <button type="submit" className={primary} disabled={!manual && !text.trim()}>
                {!manual && <Spark size={14} />} {busy ? "Preparing…" : "Review changes"}
              </button>
            </div>
          </fieldset>
        </form>
      )}
      {error && (
        <p role="alert" className="mt-3 text-xs text-conflict">
          {error} {!draft && !manual && "Try again or switch to Edit manually."}
        </p>
      )}
    </section>
  );
}
