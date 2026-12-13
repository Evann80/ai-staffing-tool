import { useNavigation } from "../layout/AppLayout";
import { useApi } from "../layout/useApi";
import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router";
import { api, ConflictError } from "../api";
import type { Conflict, Region, RequestDetail } from "../types";
import { Assignments } from "./workspace/Assignments";
import { Failure, link, messageOf } from "./workspace/common";
import { Matching } from "./workspace/Matching";
import { MissingDetails } from "./request/Discussion";
import { planStep, type Step } from "./workspace/plan";
import { StaffingPlan } from "./workspace/StaffingPlan";
import { Activity, RequestHeader, WorkspaceDiscussion } from "./workspace/RequestPanel";

type Props = { userId: number; today: string };

export default function WorkspacePage({ userId, today }: Props) {
  const { id } = useParams();
  if (!id || !/^\d+$/.test(id)) return <Link className={link} to="/queue">Invalid request. Back to requests</Link>;

  // Never reuse a previous manager's selection, draft or remote permission.
  return <Workspace key={`${userId}:${id}`} requestId={Number(id)} userId={userId} today={today} />;
}

function Workspace({ requestId, userId, today }: Props & { requestId: number }) {
  const { data: request, error, retry: refresh } = useApi<RequestDetail>(userId, `/requests/${requestId}`);
  const { data: regions } = useApi<Region[]>(userId, "/regions");
  const [selected, setSelected] = useState<Step | "next">();
  const content = useRef<HTMLDivElement>(null);
  const moveFocus = useRef(false);
  const [conflict, setConflict] = useState<Conflict | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<{ message: string; optionLine?: number }>();
  const [notice, setNotice] = useState("");

  const { setRequestLead, switchLead } = useNavigation();
  useEffect(() => {
    setRequestLead(request?.account_lead);
    return () => setRequestLead(undefined);
  }, [setRequestLead, request]);

  // Keep the new task in reach after a choice, including when the plan stacks on mobile.
  useEffect(() => {
    if (!request || !moveFocus.current) return;
    moveFocus.current = false;
    content.current?.focus({ preventScroll: true });
    if (content.current && (content.current.getBoundingClientRect().top < 0 || window.innerWidth < 1024)) {
      content.current.scrollIntoView({ block: "start" });
    }
  }, [request, selected, conflict, saveError]);

  function select(step: Step, period: Conflict | null = null) {
    if (step === selected && period === conflict) {
      content.current?.focus();
      return;
    }
    moveFocus.current = true;
    setNotice("");
    setConflict(period);
    setSelected(step);
  }

  function reload() {
    setConflict(null);
    setSaveError(undefined);
    setNotice("");
    refresh();
  }

  async function save(path: string, body: unknown, message: string, optionLine?: number) {
    if (saving) return;
    setSaving(true);
    setSaveError(undefined);
    setNotice("");
    try {
      await api(userId, path, body);
      // The write only returns an outcome. Re-read all lines, conflicts and events together.
      setSelected(optionLine ? "next" : undefined);
      reload();
      setNotice(message);
    } catch (error) {
      if (error instanceof ConflictError) {
        setSelected(optionLine);
        reload();
      }
      setSaveError({ message: messageOf(error), optionLine });
    } finally {
      setSaving(false);
      moveFocus.current = true;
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
  if (!request) return <p role="status">{notice} Loading request…</p>;

  const events = [...request.events].sort((a, b) => b.at.localeCompare(a.at) || b.event_id - a.event_id);
  const latestPlan = events.find((event) => event.type === "plan_changed" || event.type === "confirmed");
  const change = latestPlan?.type === "plan_changed" && request.status !== "cancelled" ? latestPlan : undefined;
  const step = planStep(request, selected);
  const line = request.lines.find((item) => item.line_id === step);
  const actions = { userId, save };

  const needsInfo = request.status === "needs_info";
  return (
    <fieldset disabled={saving} className="min-w-0 leading-[1.45] wrap-anywhere">
      <div className="grid min-w-0 items-start gap-3.5 lg:gap-5 lg:grid-cols-[minmax(0,1fr)_clamp(300px,25vw,350px)] lg:grid-rows-[auto_1fr] xl:gap-x-6">
        <div className="min-w-0 space-y-4">
          <RequestHeader request={request} today={today} change={change} refresh={reload} />
          <MissingDetails request={request} />
        </div>
        <div className="contents lg:col-start-2 lg:row-span-2 lg:row-start-1 lg:sticky lg:top-5 lg:flex lg:min-w-0 lg:flex-col lg:gap-4">
          <StaffingPlan request={request} step={step} select={select} />
          <div className={needsInfo ? "max-lg:row-start-2" : "max-lg:order-last"}>
            <WorkspaceDiscussion {...actions} request={request} />
          </div>
        </div>
        <div ref={content} tabIndex={-1} aria-label="Staffing workspace" role="region"
          className="flex min-w-0 scroll-mt-5 flex-col gap-4 focus-visible:outline-none">
          {saveError && <Failure error={saveError.message} />}
          {saving && <p role="status">Saving…</p>}
          {notice && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-confirmed-bg px-4 py-3 text-sm text-confirmed">
              <p role="status">{notice}</p>
              {(request.pending_question || request.status === "confirmed") && (
                <button className="font-semibold underline underline-offset-2" onClick={() =>
                  switchLead(request.account_lead.user_id, `/requests/${requestId}`)}>
                  {request.pending_question ? "Reply as" : "View as"} {request.account_lead.full_name} →
                </button>
              )}
            </div>
          )}
          {step !== "review" && request.status === "proposed" && (
            <button className="text-action-link self-start lg:hidden" onClick={() => select("review")}>Review proposal →</button>
          )}
          {step === "review" ? (
            <Assignments {...actions} request={request} choose={select}
              seeCandidates={(id, period) => select(id, period)} />
          ) : line && (
            <Matching
              key={line.line_id}
              userId={userId}
              save={(path, body, message) => save(path, body, message, line.line_id)}
              clearProposalError={saveError?.optionLine === line.line_id ? () => setSaveError(undefined) : undefined}
              line={line}
              region={regions?.find((item) => item.region_code === line.region_code)?.name ?? line.region_code ?? "Region pending"}
              awaitingInfo={needsInfo}
              conflict={conflict}
              clearPeriod={() => setConflict(null)}
            />
          )}
          {request.status !== "cancelled" && (
            <a href="#staffing-plan" className="text-action-link self-start lg:hidden">↑ Staffing plan</a>
          )}
          <Activity request={request} events={events} userId={userId} />
        </div>
      </div>
    </fieldset>
  );
}
