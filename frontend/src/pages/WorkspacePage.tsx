import { useEffect, useState } from "react";
import { Link, useParams } from "react-router";
import { api, ConflictError } from "../api";
import { useNavigation } from "../layout/AppLayout";
import { useApi } from "../layout/useApi";
import type { Conflict, Region, RequestDetail } from "../types";
import { MissingDetails } from "./request/Discussion";
import { changeLabel, changeValue } from "./request/RequestUi";
import { BookedTeam } from "./workspace/BookedTeam";
import { BookingSummary } from "./workspace/BookingSummary";
import { day, Failure, link, messageOf } from "./workspace/common";
import { Matching } from "./workspace/Matching";
import { awaitsRelease, hasDraft, needState, resolveStep, type WorkspaceStep } from "./workspace/plan";
import { PlanChangeReview } from "./workspace/PlanChangeReview";
import { Activity, type PrefillNote, RequestHeader } from "./workspace/RequestPanel";

type Props = { userId: number; today: string };

export default function WorkspacePage({ userId, today }: Props) {
  const { id } = useParams();
  if (!id || !/^\d+$/.test(id)) return <Link className={link} to="/queue">Invalid request. Back to requests</Link>;
  return <Workspace key={`${userId}:${id}`} requestId={Number(id)} userId={userId} today={today} />;
}

function Workspace({ requestId, userId, today }: Props & { requestId: number }) {
  const { data: request, error, retry: refresh } = useApi<RequestDetail>(userId, `/requests/${requestId}`);
  const { data: regions } = useApi<Region[]>(userId, "/regions");
  const [selected, setSelected] = useState<WorkspaceStep>();
  const [replaceLineId, setReplaceLineId] = useState<number | null>(null);
  const [conflict, setConflict] = useState<Conflict | null>(null);
  const [summaryTab, setSummaryTab] = useState<"plan" | "discussion">();
  const [prefillNote, setPrefillNote] = useState<PrefillNote>();
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<{ message: string; optionLine?: number }>();
  const [notice, setNotice] = useState("");

  const { setRequestLead } = useNavigation();
  useEffect(() => {
    setRequestLead(request?.account_lead);
    return () => setRequestLead(undefined);
  }, [setRequestLead, request]);

  function select(step: WorkspaceStep, period: Conflict | null = null) {
    setNotice("");
    setConflict(period);
    setReplaceLineId(null);
    setSelected(step);
  }

  function reload() {
    setConflict(null);
    setSaveError(undefined);
    setNotice("");
    refresh();
  }

  async function save(path: string, body: unknown, message: string, optionLine?: number): Promise<boolean> {
    if (saving) return false;
    setSaving(true);
    setSaveError(undefined);
    setNotice("");
    try {
      await api(userId, path, body);
      // Stay in place after selecting a team/person (never violently teleport!); only reset on full confirm.
      if (path.endsWith("/confirm")) {
        setSelected(undefined);
        setReplaceLineId(null);
      }
      reload();
      setNotice(message);
      return true;
    } catch (reason) {
      if (reason instanceof ConflictError && optionLine) {
        setSelected(optionLine);
        reload();
      }
      setSaveError({ message: messageOf(reason), optionLine });
      return false;
    } finally {
      setSaving(false);
    }
  }

  if (error || (request && request.request_id !== requestId)) {
    return (
      <div className="space-y-4">
        <Link className={link} to="/queue">Back to requests</Link>
        {notice && <p>{notice}</p>}
        <Failure error={error || "Could not load this request."} retry={refresh} />
      </div>
    );
  }
  if (!request) return <p role="status" className="text-muted">Loading request…</p>;

  const events = [...request.events].sort((a, b) => b.at.localeCompare(a.at) || b.event_id - a.event_id);
  const latestPlan = events.find((event) => event.type === "plan_changed" || event.type === "confirmed");
  const change = latestPlan?.type === "plan_changed" && request.status !== "cancelled" ? latestPlan : undefined;
  const latestReply = request.status === "ready_to_staff" && events[0]?.type === "question_answered"
    ? events[0]
    : undefined;
  const isPlanChangeReview = request.conflicts.length > 0 || (!!change && request.status === "proposed");
  const step = resolveStep(request, selected);
  const line = typeof step === "number" ? request.lines.find((item) => item.line_id === step) : undefined;
  const needsInfo = request.status === "needs_info";
  const lineHasAnyAssignment = !!line && line.assignments.some((a) => a.status === "proposed" || a.status === "confirmed");
  // A need whose bookings no longer fit goes straight to the search for a new team.
  const needsNewTeam = !!line && awaitsRelease(line);
  const region = regions?.find((item) => item.region_code === line?.region_code)?.name ?? line?.region_code ?? "Region pending";
  const replacing = !!line && replaceLineId === line.line_id;
  const toggleReplace = () => setReplaceLineId(replacing || !line ? null : line.line_id);
  // Once a need is fully booked, show the team in place instead of searching for others.
  const showBooked = !!line && !isPlanChangeReview && needState(request, line).key === "booked";
  const showMatching = replacing || (!showBooked && (!isPlanChangeReview || !lineHasAnyAssignment || needsNewTeam));

  return (
    <div aria-busy={saving || undefined} className="min-w-0 space-y-5 wrap-anywhere">
      <RequestHeader request={request} refresh={reload} planChange={isPlanChangeReview} />
      <MissingDetails request={request} />
      {latestReply && (
        <section className="flex flex-wrap items-start justify-between gap-3 rounded-xl border border-[#bfd5f6] bg-ready-bg/75 px-4 py-3 text-xs sm:text-sm">
          <div className="min-w-0 space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 font-semibold text-ready">
                <span className="size-1.5 rounded-full bg-current" />
                Reply from {latestReply.actor?.full_name ?? request.account_lead.full_name}
              </span>
              <span className="font-mono text-[11px] text-muted">{day(latestReply.at, true)}</span>
            </div>
            {latestReply.text && (
              <p dir="auto" className="line-clamp-3 whitespace-pre-line text-ink" title={latestReply.text}>“{latestReply.text}”</p>
            )}
            {latestReply.diff.length > 0 && (
              <div className="flex flex-wrap gap-x-4 gap-y-0.5 pt-0.5 text-xs text-ink-soft">
                {latestReply.diff.map((d, i) => (
                  <span key={i}>
                    <strong>{changeLabel(d)}:</strong>{" "}
                    <span className="font-mono text-ready">{changeValue(d.after)}</span>
                  </span>
                ))}
              </div>
            )}
          </div>
          <button
            type="button"
            onClick={() => setSummaryTab("discussion")}
            className="shrink-0 text-xs font-semibold text-ready hover:underline"
          >
            View in Discussion →
          </button>
        </section>
      )}

      {/* Horizontal Need Tab Strip (zero duplicate Plan change tab!) */}
      {request.status !== "cancelled" && (
        <div role="tablist" aria-label="Request needs" className="flex flex-wrap items-center gap-2">
          {request.lines.map((item, idx) => {
            const st = needState(request, item);
            const active = step === item.line_id;
            const done = !awaitsRelease(item) && (hasDraft(item) || item.staffing.state === "fully_staffed");
            return (
              <button
                key={item.line_id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => select(item.line_id)}
                className={`flex items-center gap-2.5 rounded-xl border px-4 py-2.5 text-left transition ${
                  active
                    ? "border-ink bg-surface shadow-[0_2px_6px_rgba(31,29,26,0.06)]"
                    : "border-line bg-surface/60 text-muted hover:border-input hover:bg-surface"
                }`}
              >
                <span className={`grid size-5 shrink-0 place-items-center rounded-full font-mono text-[11px] font-bold ${
                  st.key === "conflict"
                    ? "bg-conflict text-white"
                    : done
                      ? "bg-confirmed text-white"
                      : active
                        ? "bg-ink text-white"
                        : "bg-subtle text-muted"
                }`}>
                  {done && st.key !== "conflict" ? "✓" : idx + 1}
                </span>
                <span className="text-sm font-semibold text-ink">{item.label}</span>
                <span className={`rounded-md px-2 py-0.5 font-mono text-[11px] font-semibold ${st.bg} ${st.tone}`}>
                  {st.label}
                </span>
              </button>
            );
          })}
        </div>
      )}

      {/* Unified 2-Column Builder: Decision Workspace (Left) + Sticky Booking Summary (Right) */}
      <div className="grid min-w-0 items-start gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div className="flex min-w-0 flex-col gap-4">
          {saveError && <Failure error={saveError.message} />}
          {saving && <p role="status" className="text-xs text-muted">Saving…</p>}
          {notice && (
            <p role="status" className="rounded-xl border border-[#a2ddc6] bg-confirmed-bg px-4 py-3 text-xs font-medium text-confirmed sm:text-sm">
              ✓ {notice}
            </p>
          )}

          {request.status === "cancelled" ? (
            <p className="surface p-5 text-sm text-muted">This request has been cancelled.</p>
          ) : line && (
            <>
              {isPlanChangeReview && (
                <PlanChangeReview
                  userId={userId}
                  request={request}
                  line={line}
                  today={today}
                  change={change}
                  save={save}
                  selectLine={(lineId) => select(lineId)}
                  replacingTeam={replacing}
                  onToggleReplace={toggleReplace}
                />
              )}

              {showBooked && (
                <BookedTeam userId={userId} line={line} region={region} replacing={replacing} onToggleReplace={toggleReplace} />
              )}

              {showMatching && (
                <Matching
                  key={`${line.line_id}-${line.remote_ok}-${isPlanChangeReview ? "alt" : "main"}`}
                  userId={userId}
                  request={request}
                  save={(path, body, message) => save(path, body, message, line.line_id)}
                  clearProposalError={saveError?.optionLine === line.line_id ? () => setSaveError(undefined) : undefined}
                  line={line}
                  region={region}
                  awaitingInfo={needsInfo}
                  conflict={conflict}
                  clearPeriod={() => setConflict(null)}
                  selectLine={(lineId) => select(lineId)}
                  openDiscussion={() => setSummaryTab("discussion")}
                  onDraftNote={(text) => {
                    setPrefillNote({ id: Date.now(), text });
                    setSummaryTab("discussion");
                  }}
                />
              )}
            </>
          )}

          <Activity request={request} events={events} userId={userId} />
        </div>

        <BookingSummary
          userId={userId}
          request={request}
          step={step}
          select={select}
          save={save}
          saving={saving}
          hasLeadReply={!!latestReply}
          prefillNote={prefillNote}
          tab={summaryTab ?? (request.status === "needs_info" ? "discussion" : "plan")}
          onTabChange={setSummaryTab}
        />
      </div>
    </div>
  );
}
