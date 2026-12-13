import { useApi } from "../layout/useApi";
import { useState } from "react";
import { Link, useParams } from "react-router";
import { api, ConflictError } from "../api";
import type { Conflict, Region, RequestDetail } from "../types";
import { Assignments } from "./workspace/Assignments";
import { Failure, link, messageOf } from "./workspace/common";
import { Matching } from "./workspace/Matching";
import { Activity, RequestHeader, RequestPanel, WorkspaceDiscussion } from "./workspace/RequestPanel";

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
  const [selected, setSelected] = useState<number>();
  const [conflict, setConflict] = useState<Conflict | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<{ message: string; optionLine?: number }>();
  const [notice, setNotice] = useState("");

  function reload() {
    setConflict(null);
    setSaveError(undefined);
    setNotice("");
    refresh();
  }

  async function save(path: string, body: unknown, message: string, optionLine?: number) {
    setSaving(true);
    setSaveError(undefined);
    setNotice("");
    try {
      await api(userId, path, body);
      // The write only returns an outcome. Re-read all lines, conflicts and events together.
      reload();
      setNotice(message);
    } catch (error) {
      if (error instanceof ConflictError) reload();
      setSaveError({ message: messageOf(error), optionLine });
    } finally {
      setSaving(false);
      window.scrollTo(0, 0);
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
  const line = request.lines.find((item) => item.line_id === selected) ?? request.lines[0];
  const region = regions?.find((item) => item.region_code === line?.region_code);
  const actions = { userId, save };

  function seeCandidates(lineId: number, period: Conflict) {
    setSelected(lineId);
    setConflict(period);
    requestAnimationFrame(() => document.getElementById("workspace-candidates")?.scrollIntoView());
  }

  const header = (
    <div className="min-w-0 space-y-5">
      <RequestHeader request={request} today={today} change={change} refresh={reload} />
      {saveError && <Failure error={saveError.message} />}
      {saving && <p role="status">Saving…</p>}
      {notice && <p className="rounded-xl bg-confirmed-bg px-4 py-3 text-confirmed" role="status">{notice}</p>}
    </div>
  );

  return (
    <fieldset disabled={saving} className="min-w-0 leading-[1.45] wrap-anywhere">
      <div className="request-columns">
        {header}
        <WorkspaceDiscussion {...actions} request={request} />
        <div className="flex min-w-0 flex-col gap-5">
          <Assignments {...actions} request={request} seeCandidates={seeCandidates} />
          <RequestPanel
            request={request}
            selected={line?.line_id}
            select={(id) => { setSelected(id); setConflict(null); }}
          />
          {line ? <Matching
            key={line.line_id}
            userId={userId}
            save={(path, body, message) => save(path, body, message, line.line_id)}
            clearProposalError={saveError?.optionLine === line.line_id ? () => setSaveError(undefined) : undefined}
            line={line}
            region={region?.name ?? line.region_code ?? "Region pending"}
            awaitingInfo={request.status === "needs_info"}
            cancelled={request.status === "cancelled"}
            conflict={conflict}
            clearPeriod={() => setConflict(null)}
          /> : <p>No staffing lines for this request.</p>}
          <Activity request={request} events={events} userId={userId} />
        </div>
      </div>
    </fieldset>
  );
}
