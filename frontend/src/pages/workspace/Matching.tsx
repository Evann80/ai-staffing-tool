import { useCallback, useEffect, useRef, useState } from "react";
import { api, ConflictError } from "../../api";
import { CopilotPanel } from "../../layout/CopilotPanel";
import { Collapse, SegmentedControl, ToggleSwitch } from "../../layout/Controls";
import { useApi } from "../../layout/useApi";
import type { Conflict, ExploreLineOut, RequestDetail, RequestLine, StaffingOptions } from "../../types";
import { ConcessionStatus } from "../request/Concession";
import { Spark } from "../request/RequestUi";
import { Alternatives } from "./Alternatives";
import { type Actions, Failure, link, messageOf, period, primary, secondary } from "./common";
import { FindPerson } from "./FindPerson";
import { NeedSummary } from "./NeedSummary";
import { removeManualPerson, toggleManualPerson } from "./manualTeam";
import { hasDraft, nextOpenLine } from "./plan";
import { TeamOptions, type TeamLookup } from "./TeamOptions";

type Props = Actions & {
  request: RequestDetail;
  line: RequestLine;
  region: string;
  awaitingInfo: boolean;
  conflict: Conflict | null;
  clearPeriod: () => void;
  clearProposalError?: () => void;
  selectLine: (lineId: number) => void;
  openDiscussion?: () => void;
  onDraftNote?: (text: string) => void;
};

export function Matching({
  request, line, region, awaitingInfo, conflict, clearPeriod, clearProposalError, selectLine, openDiscussion, onDraftNote, userId, save,
}: Props) {
  const multiple = line.headcount !== 1;
  const complete = !line.missing_fields.length;
  const [includeRemote, setIncludeRemote] = useState(false);
  // Other regions are only a preview until the account lead allows remote work on the need.
  const remote = includeRemote && !line.remote_ok;
  const previewOnly = awaitingInfo || remote;
  const [mode, setMode] = useState<"teams" | "manual">(conflict ? "manual" : "teams");
  const [selectedPerson, setSelectedPerson] = useState<number>();
  const [manualIds, setManualIds] = useState<number[]>([]);

  function handleToggleManual(personId: number) {
    setManualIds((prev) => toggleManualPerson(prev, personId));
  }

  function handleRemoveManual(personId: number) {
    setManualIds((prev) => removeManualPerson(prev, personId));
  }

  // While the account lead is deciding, the alternatives stay closed unless the manager
  // reopens them to replace that proposal. Sending a new one changes the id and closes them.
  const concession = line.concession;
  const [replacing, setReplacing] = useState<number>();
  const awaitingDecision = concession?.status === "pending" && replacing !== concession.proposal_id;

  // Load or trigger team options (also supplies Mistral's pick highlight for single-seat candidates!)
  const base = `/lines/${line.line_id}/options`;
  const path = `${base}?include_remote=${remote}`;
  const [manualOptions, setManualOptions] = useState<StaffingOptions | null>();
  const [busy, setBusy] = useState(false);
  const [compared, setCompared] = useState(false);
  const [refreshedId, setRefreshedId] = useState<number>();
  const [optError, setOptError] = useState("");
  const [diagnoseTrigger, setDiagnoseTrigger] = useState<{ id: number; prompt: string } | null>(null);
  const [explorerActive, setExplorerActive] = useState(false);
  const [explorerPinnedTop, setExplorerPinnedTop] = useState(false);
  const saved = useApi<StaffingOptions | null>(userId, !complete || remote || manualOptions !== undefined ? null : base);
  const data = manualOptions === undefined ? saved.data : manualOptions;
  const failure = optError || saved.error;
  const [polls, setPolls] = useState(0);
  const waiting = complete && (saved.loading || (saved.data?.generating && polls < 60));

  useEffect(() => {
    if (!saved.data?.generating || !waiting) return;
    const timer = window.setTimeout(() => {
      setPolls((count) => count + 1);
      saved.retry();
    }, 1000);
    return () => window.clearTimeout(timer);
  }, [saved.data, saved.retry, waiting]);

  const autoKeyRef = useRef("");
  const generate = useCallback(async (recommend: boolean) => {
    clearProposalError?.();
    setBusy(true);
    setCompared(recommend);
    setOptError("");
    setManualOptions((prev) => (recommend ? (prev ?? saved.data) : null));
    try {
      setManualOptions(await api<StaffingOptions>(userId, recommend ? path : `${path}&recommend=false`, {}));
      return true;
    } catch (reason) {
      if (reason instanceof ConflictError) setManualOptions(null);
      setOptError(messageOf(reason));
      return false;
    } finally {
      setBusy(false);
    }
  }, [clearProposalError, path, saved.data, userId]);

  // Someone was booked or took leave since the saved teams were calculated. Show the current
  // ones at once, like the queue does, then let Mistral compare them.
  const staleId = saved.data?.issue === "stale" ? saved.data.proposal_id : undefined;
  const outdated = staleId !== undefined && staleId !== refreshedId && manualOptions === undefined;
  const refreshed = refreshedId !== undefined && !remote && !!manualOptions;
  const autoKey = `${line.line_id}:${remote}:${request.event_id ?? 0}:${outdated}`;
  const needsAutoFetch = complete
    && !awaitingInfo
    && !awaitingDecision
    && !busy
    && !optError
    && (remote
      ? manualOptions === undefined
      : outdated || (!saved.loading && !saved.error && saved.data === null && manualOptions === undefined));

  useEffect(() => {
    if (!needsAutoFetch || autoKeyRef.current === autoKey) return;
    autoKeyRef.current = autoKey;
    if (!outdated) {
      void generate(true);
      return;
    }
    setRefreshedId(staleId);
    void generate(false).then((found) => found && generate(true));
  }, [autoKey, generate, needsAutoFetch, outdated, staleId]);

  function handleRemoteToggle(next: boolean) {
    // Each switch starts a new search, even when it returns to a setting already tried.
    autoKeyRef.current = "";
    setIncludeRemote(next);
    setManualOptions(undefined);
    setOptError("");
  }

  const lookup: TeamLookup | undefined = mode === "manual" && !conflict && selectedPerson !== undefined
    ? {
      personId: selectedPerson,
      showTeams: () => setMode("teams"),
      inManualTeam: manualIds.includes(selectedPerson),
      onToggleManual: previewOnly ? undefined : () => handleToggleManual(selectedPerson),
    }
    : undefined;

  const topOption = data?.ai && data.options[0];
  const singlePickId = !multiple && topOption && topOption.assignments.length === 1
    ? topOption.assignments[0].person_id
    : undefined;
  const singlePickQuote = singlePickId
    ? topOption?.evidence?.find((e) => e.person_id === singlePickId)?.quote ?? topOption?.rationale
    : undefined;

  const draftPersonIds = new Set(
    line.assignments.filter((a) => a.status === "proposed").map((a) => a.person.person_id),
  );
  const confirmedPersonIds = new Set(
    line.assignments.filter((a) => a.status === "confirmed").map((a) => a.person.person_id),
  );
  const unstageLine = hasDraft(line)
    ? () => save(`/lines/${line.line_id}/unstage`, {}, `Draft selection removed for ${line.label}.`)
    : undefined;
  const nextNeed = hasDraft(line) ? nextOpenLine(request, line.line_id) : undefined;
  const empty = data && !data.issue && !data.generating && !data.options.length;
  const available = !!data?.options.length;
  // Changes to the need that Python found when nobody fits it as written.
  const alternatives = !remote && !awaitingInfo && data?.alternatives?.variants.length ? data.alternatives : undefined;
  const bestOption = available ? data.options[0] : undefined;
  const bestCoverage = bestOption?.coverage_pct ?? 0;
  const hasConfirmed = request.lines.some((l) => l.assignments.some((a) => a.status === "confirmed"));
  const canAskLead = request.status === "ready_to_staff" || request.status === "needs_info" || (request.status === "proposed" && !hasConfirmed);
  const leadFirstName = request.account_lead.full_name.split(" ")[0];
  const isHardNeed = !awaitingInfo && !waiting && (!!empty || !!alternatives || !!conflict || (available && bestCoverage < 100));

  // Keep the trade-off explorer pinned at the top once shown for a hard need or used,
  // so toggling "Include remote" recomputes teams without moving or wiping the chat.
  useEffect(() => {
    if (isHardNeed || explorerActive) setExplorerPinnedTop(true);
  }, [isHardNeed, explorerActive]);

  const showExplorerTop = explorerPinnedTop || isHardNeed;

  function askForRemote() {
    const coverage = remote && bestOption ? ` With people from other regions, we can cover ${bestCoverage}% of it.` : "";
    onDraftNote?.(`Hi ${leadFirstName}, can “${line.label}” (${period(line, true)}) be done remotely?${coverage}`);
  }

  const explorerPanel = !awaitingInfo && (
    <CopilotPanel<ExploreLineOut["suggested_levers"]>
      key={line.line_id}
      title="Explore trade-offs with Mistral"
      subtitle="Simulate remote, date shifts, concessions, or near-miss profiles without changing bookings."
      placeholder="Ask e.g. compare remote vs +2 weeks vs lowering a skill level…"
      toolLabel="simulation"
      loadingLabel="Running deterministic simulations with Mistral…"
      tone={showExplorerTop ? "accent" : "default"}
      collapsible
      defaultOpen={showExplorerTop}
      trigger={diagnoseTrigger}
      onActiveChange={setExplorerActive}
      suggestions={[
        "Compare remote work, a +2 week shift, and lowering a skill level",
        "Who are the closest near-miss candidates and what blocks them?",
        "Check if a +1 week or +4 week shift unlocks full coverage",
      ]}
      ask={async (messages) => {
        const res = await api<ExploreLineOut>(userId, `/lines/${line.line_id}/explore`, { messages });
        return { answer: res.answer, tools_used: res.tools_used, ai: res.ai, extra: res.suggested_levers };
      }}
      renderActions={(turn) => {
        const levers = turn.extra ?? [];
        const canEnableRemote = levers.includes("enable_remote") && !remote && !line.remote_ok;
        const canDraftForLead = canAskLead && !!onDraftNote;
        const cleanSummary = turn.content.replaceAll("**", "").trim();
        if (!canEnableRemote && !canDraftForLead && !(levers.includes("ask_lead") && openDiscussion)) return null;
        return (
          <div className="flex flex-wrap gap-2 pt-0.5">
            {canDraftForLead && (
              <button
                type="button"
                onClick={() => onDraftNote(
                  `Hi ${leadFirstName}, regarding “${line.label}” (${period(line, true)}):\n\n${cleanSummary}\n\nWhat flexibility does ${request.customer.name} have on this need?`,
                )}
                className="btn btn-secondary min-h-0 px-3 py-1 text-xs text-action"
              >
                <Spark size={11} /> Draft note for {leadFirstName}
              </button>
            )}
            {canEnableRemote && (
              <button
                type="button"
                disabled={busy}
                onClick={() => handleRemoteToggle(true)}
                className="btn btn-secondary min-h-0 px-3 py-1 text-xs"
              >
                Turn on “Include remote”
              </button>
            )}
            {!canDraftForLead && levers.includes("ask_lead") && openDiscussion && (
              <button
                type="button"
                onClick={openDiscussion}
                className="btn btn-secondary min-h-0 px-3 py-1 text-xs text-action"
              >
                Open Discussion →
              </button>
            )}
          </div>
        );
      }}
    />
  );

  return (
    <div className="surface space-y-5 p-5">
      {/* Clean Single Header Row */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line-soft pb-4">
        <NeedSummary line={line} region={region} />

        {complete && (
          <div className="flex flex-wrap items-center gap-3">
            {!line.remote_ok && (
              <ToggleSwitch checked={remote} onChange={handleRemoteToggle} label="Include remote" disabled={busy} />
            )}
            <SegmentedControl
              ariaLabel="Staffing view"
              size="sm"
              value={mode}
              onChange={(val) => { setMode(val); if (val === "teams") setSelectedPerson(undefined); }}
              options={[
                { value: "teams", label: available ? `Compare teams (${data.options.length})` : "Compare teams" },
                { value: "manual", label: "Pick manually" },
              ]}
            />
          </div>
        )}
      </div>

      {!complete ? (
        <div className="rounded-xl border border-[#f2dc8c] bg-[#fffaeb] p-4 text-xs text-needs-info sm:text-sm">
          Missing details ({line.missing_fields.join(", ")}). Use the <strong>Discussion</strong> tab on the right to ask {request.account_lead.full_name}.
        </div>
      ) : (
        <div className="flex flex-col gap-5">
          {awaitingInfo && (
            <p className="order-1 rounded-lg bg-needs-info-bg px-3.5 py-2 text-xs text-needs-info">
              {request.pending_question
                ? `Preview only until ${request.account_lead.full_name} replies to your question.`
                : "Preview only while other details on this request are missing. You can select once the request is ready."}
            </p>
          )}

          {remote && !awaitingInfo && (
            <div role="status" className="order-1 flex flex-wrap items-center justify-between gap-3 rounded-lg bg-needs-info-bg px-3.5 py-2 text-xs text-needs-info">
              <span>
                <strong className="font-semibold">Preview only.</strong> This need is on site. {request.account_lead.full_name} must allow remote work before you can select a team here
                {canAskLead ? "." : ", using Change plan."}
              </span>
              {canAskLead && onDraftNote && (
                <button type="button" className="btn btn-primary min-h-0 px-3 py-1.5 text-xs" disabled={busy} onClick={askForRemote}>
                  Ask {leadFirstName} to allow remote
                </button>
              )}
            </div>
          )}

          {refreshed && !failure && (
            <p role="status" className="order-1 rounded-lg bg-ready-bg px-3.5 py-2 text-xs text-ink-soft">
              <strong className="font-semibold">Availability changed</strong> since the last search, so this need was recalculated.
            </p>
          )}

          {/* Single stable slot for diagnosis banner & trade-off explorer (never unmounts on remote toggle) */}
          {!awaitingInfo && (
            <div className={`${showExplorerTop ? "order-1" : "order-3"} space-y-3`}>
              <Collapse open={isHardNeed && !explorerActive}>
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#f0c7a8] bg-[#fffaf4] px-4 py-3">
                  <div className="min-w-0 space-y-0.5">
                    <div className="flex flex-wrap items-center gap-2 text-xs font-semibold text-ink sm:text-sm">
                      <span className="inline-flex items-center gap-1 text-action"><Spark size={12} /></span>
                      {available && bestOption
                        ? `Current constraints cap coverage at ${bestCoverage}% (${bestOption.short_days} FTE-days open)`
                        : "No full-coverage team under current constraints"}
                    </div>
                    <p className="text-xs text-ink-soft">
                      Before confirming an incomplete schedule, ask Mistral to compare remote work, date shifts, and skill concessions.
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setDiagnoseTrigger({
                      id: Date.now(),
                      prompt: "Compare remote work, a +2 week shift, and lowering a skill level",
                    })}
                    className="btn btn-primary min-h-0 shrink-0 px-3.5 py-2 text-xs"
                  >
                    <Spark size={12} /> Diagnose & compare trade-offs
                  </button>
                </div>
              </Collapse>
              {explorerPanel}
            </div>
          )}

          <div className="order-2 space-y-5">
          {concession && (
            <div className="space-y-2">
              <ConcessionStatus concession={concession} line={line} lead={request.account_lead.full_name} />
              {awaitingDecision && (
                <button type="button" className={link + " text-xs"} disabled={busy}
                  onClick={() => { setReplacing(concession.proposal_id); void generate(true); }}>
                  {concession.team_available === false ? "Check again" : "Replace it with another alternative"}
                </button>
              )}
            </div>
          )}

          {/* Manual / Unified 1-click candidate picker */}
          <FindPerson
            userId={userId}
            save={save}
            line={line}
            eventId={request.event_id}
            visible={mode === "manual"}
            remote={remote}
            conflict={conflict}
            clearPeriod={clearPeriod}
            showTeams={() => setMode("teams")}
            selected={selectedPerson}
            setSelected={setSelectedPerson}
            manualIds={manualIds}
            onToggleManual={handleToggleManual}
            onRemoveManual={handleRemoveManual}
            onClearManual={() => setManualIds([])}
            readOnly={previewOnly}
            pickPersonId={singlePickId}
            pickQuote={singlePickQuote}
            draftPersonIds={draftPersonIds}
            confirmedPersonIds={confirmedPersonIds}
            onUnstage={unstageLine}
          />

          {/* Team Comparison Gantt (or bridge below a searched person on multi-seat!) */}
          {(mode === "teams" || !!lookup) && !(awaitingDecision && !available && !failure) && (
            <section aria-label={previewOnly ? "Team preview" : "Team comparison"} className="space-y-3.5">
              {failure && <Failure error={failure} />}
              {awaitingDecision && !available ? null : waiting || (busy && !available && !alternatives) ? (
                <p role="status" className="rounded-xl bg-page p-5 text-xs text-muted">
                  {busy && !compared ? "Updating teams with current availability…" : "Finding feasible teams and ranking with Mistral…"}
                </p>
              ) : alternatives && !available ? (
                <Alternatives
                  key={data?.proposal_id}
                  userId={userId}
                  save={save}
                  request={request}
                  line={line}
                  found={alternatives}
                  busy={busy}
                  refresh={() => void generate(true)}
                  declined={concession?.status === "declined" ? concession.variant_id : undefined}
                  keepPending={concession?.status === "pending" ? () => setReplacing(undefined) : undefined}
                />
              ) : !available ? (
                <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-line bg-page p-5">
                  <div className="max-w-lg space-y-1">
                    <h3 className="font-semibold">
                      {empty ? "No eligible match for these requirements"
                        : awaitingInfo ? "No current team preview"
                        : data?.issue === "stale" ? "Availability changed"
                        : "Find feasible teams"}
                    </h3>
                    <p className="text-xs leading-relaxed text-muted">
                      {empty && !remote && !line.remote_ok
                        ? "Turn on “Include remote” to search outside the region, or inspect individuals in Pick manually."
                        : empty
                          ? data.alternatives?.blocker
                            ?? "No candidate covers these dates and skills. Review requirements or discuss a compromise with the account lead."
                          : "Calculate feasible team schedules based on required skills and daily availability."}
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {!awaitingInfo && (
                      <button type="button" className={empty ? secondary : primary} disabled={busy} onClick={() => void generate(true)}>
                        {busy ? "Finding & ranking teams…" : empty || data?.issue ? "Retry search" : "Find & rank teams"}
                      </button>
                    )}
                    {!lookup && mode === "teams" && (
                      <button type="button" className={link + " text-xs"} onClick={() => setMode("manual")}>Browse people →</button>
                    )}
                  </div>
                </div>
              ) : (
                <>
                  {!lookup && (
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                      <span className="text-muted">Aligned timelines · click any card to inspect Mistral’s rationale</span>
                      {!awaitingInfo && (
                        <button type="button" className={link + " inline-flex items-center gap-1.5 text-xs"} disabled={busy} onClick={() => void generate(true)}>
                          <Spark size={12} /> {busy ? "Comparing experience…" : data.ai ? "Refresh Mistral ranking" : "Rank with Mistral"}
                        </button>
                      )}
                    </div>
                  )}
                  {!lookup && !data.ai && !busy && compared && !failure && (
                    <p role="status" className="text-xs text-muted">No AI recommendation returned. All calculated teams remain selectable.</p>
                  )}
                  <TeamOptions
                    key={String(remote)}
                    lookup={lookup}
                    userId={userId}
                    line={line}
                    data={data}
                    busy={busy}
                    save={previewOnly ? undefined : save}
                    onUnstage={previewOnly ? undefined : unstageLine}
                  />
                </>
              )}
            </section>
          )}
          </div>

          {/* Gentle Natural Flow Nudge to the Next Open Need (never forcefully teleports!) */}
          {nextNeed && (
            <div className="order-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#f4ccb4] bg-action-tint px-4 py-3">
              <span className="text-xs font-medium text-ink">
                ✓ Selection staged for <strong>{line.label}</strong>.
              </span>
              <button type="button" className="btn btn-dark min-h-0 px-3.5 py-1.5 text-xs" onClick={() => selectLine(nextNeed.line_id)}>
                Next: {nextNeed.label} →
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
