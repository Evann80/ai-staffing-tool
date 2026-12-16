import { useEffect, useRef, useState } from "react";
import { Link, Navigate } from "react-router";
import { api } from "../api";
import { ConfirmDialog, SegmentedControl } from "../layout/Controls";
import { useApi } from "../layout/useApi";
import type {
  Analysis, AnalyzeIn, Contract, Customer, DraftLine, NewRequestIn, Region, RequestStatusChange, Skill,
} from "../types";
import { SearchMenu } from "./SearchMenu";
import CreationDialog from "./request/CreationDialog";
import { draftWarning, missingDetails, selectedContractId } from "./request/intake";
import LineFields, { inputSkills, type LineValues } from "./request/LineFields";
import {
  AiBadge, card, dateLabel, errorMessage, input, label, LoadError, money, primary, secondary,
  Spark, textButton,
} from "./request/RequestUi";

type Props = { userId: number; today: string };
type Entry = { value: LineValues; source?: DraftLine };

function emptyLine(): Entry {
  return {
    value: {
      label: "", headcount: null, fte: null, start_date: null, end_date: null,
      region_code: null, remote_ok: false, skills: [],
    },
  };
}

function outOfContractNote(contract: Contract | undefined, value: LineValues) {
  if (!contract) return null;
  if (value.start_date && value.start_date < contract.start_date) {
    return `Starts ${dateLabel(value.start_date)} — before contract start (${dateLabel(contract.start_date)}).`;
  }
  if (value.end_date && value.end_date > contract.end_date) {
    return `Ends ${dateLabel(value.end_date)} — after contract end (${dateLabel(contract.end_date)}).`;
  }
  return null;
}

export default function NewRequestPage({ userId }: Props) {
  return <NewRequest key={userId} userId={userId} />;
}

function NewRequest({ userId }: { userId: number }) {
  const [created, setCreated] = useState<RequestStatusChange>();
  const review = useRef<HTMLHeadingElement>(null);
  const incompleteNeed = useRef<HTMLElement>(null);
  const customers = useApi<Customer[]>(userId, "/customers");
  const regions = useApi<Region[]>(userId, "/regions");
  const skills = useApi<Skill[]>(userId, "/skills");
  const [customer, setCustomer] = useState("");
  const [contract, setContract] = useState("");
  const [creating, setCreating] = useState<"customer" | "contract" | null>(null);
  const [replacing, setReplacing] = useState(false);
  const [checking, setChecking] = useState(false);
  const [delivery, setDelivery] = useState(true);
  const [text, setText] = useState("");
  const [title, setTitle] = useState("");
  const [lines, setLines] = useState<Entry[]>([]);
  const [analysis, setAnalysis] = useState<{ input: AnalyzeIn; result: Analysis }>();
  const [busy, setBusy] = useState<"analyze" | "submit" | null>(null);
  const [analysisError, setAnalysisError] = useState("");
  const [submitError, setSubmitError] = useState("");

  const customerId = customer || (customers.data?.length === 1 ? String(customers.data[0].customer_id) : "");
  const contracts = useApi<Contract[]>(userId, delivery && customerId ? `/customers/${customerId}/contracts` : null);
  const contractId = selectedContractId(contract, contracts.data);
  const selectedContract = (contracts.data ?? []).find((c) => c.contract_id === contractId);
  const ready = Boolean(customerId && (!delivery || contractId) && text.trim());
  const description: AnalyzeIn = {
    customer_id: Number(customerId), engagement_type: delivery ? "delivery" : "pre_sales",
    contract_id: contractId, raw_text: text.trim(),
  };
  const warning = draftWarning(analysis?.input, description);
  const firstIncomplete = lines.findIndex(({ value }) => missingDetails(value).length > 0);
  const incomplete = firstIncomplete >= 0;

  const hasDraft = lines.length > 0;
  useEffect(() => {
    if (!hasDraft) return;
    review.current?.focus({ preventScroll: true });
    review.current?.scrollIntoView({ block: "start" });
  }, [hasDraft, analysis]);

  function selectCustomer(id: string) {
    setCustomer(id);
    setContract("");
  }

  async function analyze() {
    if (!ready || busy) return;
    setBusy("analyze");
    setAnalysisError("");
    setSubmitError("");
    try {
      const result = await api<Analysis>(userId, "/requests/analyze", description);
      if (!result.lines.length) throw new Error("No needs were identified.");
      setTitle(result.title);
      setLines(result.lines.map((line) => ({ value: line, source: line })));
      setAnalysis({ input: description, result });
    } catch (error) {
      setAnalysisError(errorMessage(error));
    } finally {
      setBusy(null);
    }
  }

  /** Submit a complete request; otherwise ask the account lead to complete it first. */
  function checkThenSubmit() {
    if (!ready || busy || !lines.length) return;
    setSubmitError("");
    if (!title.trim() || lines.some(({ value }) => !value.label.trim())) {
      setSubmitError("Give the request and each need a title.");
      return;
    }
    if (incomplete) setChecking(true);
    else void submit();
  }

  async function submit() {
    const body: NewRequestIn = {
      ...description, title: title.trim(),
      lines: lines.map(({ value }) => ({
        label: value.label.trim(), headcount: value.headcount, fte: value.fte,
        start_date: value.start_date, end_date: value.end_date, region_code: value.region_code,
        remote_ok: value.remote_ok, skills: inputSkills(value.skills),
      })),
    };
    setBusy("submit");
    try {
      const saved = await api<RequestStatusChange>(userId, "/requests", body);
      setCreated(saved);
    } catch (error) {
      setSubmitError(errorMessage(error));
      setBusy(null);
    }
  }

  if (created) return <Navigate to={`/requests/${created.request_id}`} state={created} replace />;
  const failed = [customers, regions, skills].find((item) => item.error);
  if (failed?.error) return <LoadError message={failed.error} retry={failed.retry} />;
  if (!customers.data || !regions.data || !skills.data) return <p role="status" className="text-muted">Loading request form…</p>;
  const selectedCustomer = customers.data.find((item) => String(item.customer_id) === customerId);
  const options = { skills: skills.data, regions: regions.data };

  return (
    <>
      <form className="mx-auto max-w-[880px] wrap-anywhere" onSubmit={(e) => { e.preventDefault(); checkThenSubmit(); }}>
        <fieldset disabled={busy !== null} className="flex min-w-0 flex-col gap-5">
          <header>
            <Link to="/requests" className="text-xs font-medium text-muted hover:text-action">← My requests</Link>
            <h1 className="page-title mt-3">Who do you need?</h1>
            <p className="mt-1.5 text-sm text-muted">Paste a client message or describe the work in any language. Mistral drafts structured needs for your review.</p>
          </header>

          <section className="surface-elevated flex flex-col gap-5 p-5 sm:p-6">
            <div>
              <label htmlFor="description" className="mb-2 block text-sm font-semibold">Your request</label>
              <textarea
                dir="auto"
                id="description"
                required
                maxLength={4000}
                rows={4}
                value={text}
                onChange={(e) => setText(e.target.value)}
                placeholder="For example, we need two people in France to forecast energy demand from March to April. We’ll also need part-time help to scope the work."
                className="field w-full resize-y py-3 text-[15px] leading-relaxed placeholder:text-muted/75"
              />
            </div>

            <div className="grid gap-4 border-t border-line-soft pt-5 sm:grid-cols-3">
              <div className="flex min-w-0 flex-col gap-1.5 text-xs font-medium text-ink-soft">
                <div className="flex items-center justify-between gap-2">
                  <label htmlFor="customer">Customer</label>
                  <button type="button" className={textButton + " text-xs"} aria-haspopup="dialog" onClick={() => setCreating("customer")}>
                    + New
                  </button>
                </div>
                <SearchMenu id="customer" label="Customer" value={customerId} onSelect={selectCustomer}
                  placeholder={customers.data.length ? "Choose a customer" : "No customers yet"}
                  options={customers.data.map((item) => ({ value: String(item.customer_id), label: item.name }))} />
              </div>

              <div className="flex min-w-0 flex-col gap-1.5 text-xs font-medium text-ink-soft">
                <span>Engagement</span>
                <SegmentedControl
                  ariaLabel="Engagement"
                  fullWidth
                  tone="action"
                  value={delivery ? "delivery" : "pre_sales"}
                  onChange={(val) => setDelivery(val === "delivery")}
                  options={[
                    { value: "delivery", label: "Delivery" },
                    { value: "pre_sales", label: "Pre-sales" },
                  ]}
                />
              </div>

              {delivery && (
                <div className="flex min-w-0 flex-col gap-1.5 text-xs font-medium text-ink-soft">
                  <div className="flex items-center justify-between gap-2">
                    <label htmlFor="contract">Contract</label>
                    <button type="button" className={textButton + " text-xs"} aria-haspopup="dialog" disabled={!selectedCustomer}
                      onClick={() => setCreating("contract")}>
                      + New
                    </button>
                  </div>
                  <SearchMenu id="contract" label="Contract" value={String(contractId ?? "")} onSelect={setContract}
                    placeholder={!customerId ? "Choose customer first" : contracts.error ? "Unavailable"
                      : !contracts.data ? "Loading…" : contracts.data.length ? "Choose a contract" : "No contracts"}
                    options={(contracts.data ?? []).map((item) => ({
                      value: String(item.contract_id), label: item.name,
                      detail: `${dateLabel(item.start_date)} – ${dateLabel(item.end_date)} · ${money(item.value_eur)}`,
                    }))} />
                </div>
              )}
            </div>

            {selectedContract && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line-soft bg-page px-3.5 py-2.5 text-xs">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-semibold text-ink-soft">Contract window</span>
                  <span className="rounded-md border border-line bg-white px-2 py-0.5 font-mono font-medium">
                    {dateLabel(selectedContract.start_date)} – {dateLabel(selectedContract.end_date)}
                  </span>
                  <span className="font-mono text-muted">{money(selectedContract.value_eur)}</span>
                </div>
                <span className="text-muted">Needs outside these dates are flagged before submission.</span>
              </div>
            )}

            {contracts.error && <LoadError message={contracts.error} retry={contracts.retry} />}

            <div className="flex flex-wrap items-center justify-between gap-3">
              {!lines.length ? (
                <button type="button" className={textButton + " text-xs"} disabled={!ready} onClick={() => setLines([emptyLine()])}>
                  Enter manually
                </button>
              ) : (
                <span className="text-xs text-muted">Edit the drafted needs below or re-run Mistral.</span>
              )}
              <div className="flex items-center gap-3">
                {!ready && (
                  <span className="text-xs text-muted">
                    {!text.trim() ? "Describe the work first" : !customerId ? "Select a customer" : "Select a contract"}
                  </span>
                )}
                <button type="button" className={lines.length ? secondary : primary} disabled={!ready} onClick={() => lines.length ? setReplacing(true) : void analyze()}>
                  <Spark size={14} /> {busy === "analyze" ? "Drafting…" : lines.length || analysisError ? "Draft again" : "Draft with Mistral"}
                </button>
              </div>
            </div>

            {analysisError && (
              <p role="alert" className="text-xs text-conflict">
                {analysisError} {lines.length ? "You can edit your lines below." : "Try again or enter the lines manually."}
              </p>
            )}
            {warning && <p role="status" className="rounded-lg bg-needs-info-bg px-3 py-2 text-xs text-needs-info">{warning} Check your lines or draft again.</p>}
          </section>

          {!lines.length && <p className="text-center text-xs text-muted">A rough idea is enough to draft. Staffing needs every detail to book a team.</p>}

          {lines.length > 0 && (
            <>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <h2 className="section-title scroll-mt-8 focus:outline-none" tabIndex={-1} ref={review}>
                  {lines.length} {lines.length === 1 ? "need" : "needs"}
                  {analysis && lines.every((line) => line.source) && lines.length === analysis.result.lines.length && " drafted"}
                  <span className="font-normal text-muted"> · verify dates and skill levels</span>
                </h2>
                {analysis && <AiBadge ai={analysis.result.ai} />}
              </div>

              <label className={label}>
                <span className="text-xs">Request title {analysis && <span className="font-normal text-muted">· suggested from your text</span>}</span>
                <input dir="auto" required className={`${input} text-[15px] font-semibold`} value={title} onChange={(e) => setTitle(e.target.value)} />
              </label>

              {lines.map(({ value, source }, index) => {
                const missing = missingDetails(value).length;
                const contractNote = outOfContractNote(selectedContract, value);
                const sameDates = source && source.start_date === value.start_date && source.end_date === value.end_date;
                function update(next: LineValues) {
                  setLines(lines.map((item, i) => i === index ? { ...item, value: next } : item));
                }
                return (
                  <section key={index} aria-label={`Need ${index + 1}`} tabIndex={-1}
                    ref={index === firstIncomplete ? incompleteNeed : undefined}
                    className={`surface flex scroll-mt-8 flex-col gap-4 p-5 ${missing ? "border-leave" : ""}`}>
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <label className="flex min-w-0 basis-full items-center gap-2 text-[15px] font-semibold sm:flex-1">
                        <span className="grid size-6 shrink-0 place-items-center rounded-full bg-subtle font-mono text-xs">{index + 1}</span>
                        <input dir="auto" className="min-w-0 flex-1 rounded-md px-1.5 py-0.5 hover:bg-page focus:bg-white" required value={value.label}
                          autoFocus={!source && index > 0} placeholder="Name this need" aria-label={`Need ${index + 1} title`}
                          onChange={(e) => update({ ...value, label: e.target.value })} />
                      </label>
                      {missing > 0 ? (
                        <span className="rounded-full bg-needs-info-bg px-2.5 py-0.5 text-xs font-semibold text-needs-info">
                          {missing} {missing === 1 ? "field" : "fields"} missing
                        </span>
                      ) : contractNote ? (
                        <span className="rounded-full bg-needs-info-bg px-2.5 py-0.5 text-xs font-semibold text-needs-info">
                          Outside contract
                        </span>
                      ) : (
                        <span className="rounded-full bg-confirmed-bg px-2.5 py-0.5 text-xs font-semibold text-confirmed">
                          ✓ Complete
                        </span>
                      )}
                      {lines.length > 1 && (
                        <button type="button" className={textButton + " text-xs"} aria-label={`Remove need ${index + 1}`}
                          onClick={() => setLines(lines.filter((_, i) => i !== index))}>Remove</button>
                      )}
                    </div>

                    {source?.source_quote && (
                      <p className="rounded-lg bg-page px-3 py-2 text-xs text-muted italic">
                        Source quote · “<bdi>{source.source_quote}</bdi>”
                      </p>
                    )}

                    <LineFields {...options} mode="request" line={value} matches={source?.skills} onChange={update} />

                    {contractNote ? (
                      <p className="rounded-xl border border-[#f2dc8c] bg-[#fffaeb] px-3.5 py-2.5 text-xs text-needs-info">
                        <strong>Outside contract window:</strong> {contractNote} You can still submit — Staffing will see this note.
                      </p>
                    ) : sameDates && !warning && source.warning && (
                      <p className="rounded-xl bg-needs-info-bg px-3.5 py-2.5 text-xs text-needs-info">{source.warning}</p>
                    )}

                    {missing > 0 && source?.question && (
                      <div className="flex items-start gap-2.5 rounded-xl border border-[#f7d5c2] bg-action-tint px-3.5 py-2.5 text-xs font-medium">
                        <Spark size={14} /> <span>{source.question}</span>
                      </div>
                    )}
                  </section>
                );
              })}

              {submitError && <p role="alert" className="text-sm text-conflict">{submitError}</p>}

              <div className={`${card} flex flex-wrap items-center justify-between gap-4 px-5 py-4`}>
                <button type="button" className={secondary} onClick={() => setLines([...lines, emptyLine()])}>+ Add need</button>
                <div className="ml-auto flex flex-wrap items-center gap-3">
                  <span role="status" className="text-xs text-muted">
                    {incomplete
                      ? <span className="text-needs-info">Enters <strong>Needs info</strong> until completed.</span>
                      : <>Complete — enters <strong>Ready to staff</strong> immediately.</>}
                  </span>
                  <button className={`${primary} px-5 max-sm:w-full`} type="submit" disabled={!ready}>
                    {busy === "submit" ? "Submitting…" : incomplete ? "Submit with missing details →" : "Submit to staffing →"}
                  </button>
                </div>
              </div>
            </>
          )}
        </fieldset>
      </form>

      {replacing && (
        <ConfirmDialog title="Replace the current draft?" action="Draft again"
          detail="A new analysis will replace the request title, needs and any edits you made."
          onConfirm={analyze} onClose={() => setReplacing(false)} />
      )}
      {checking && (
        <ConfirmDialog title="Complete this request first?" action="Submit as is"
          detail={
            <>
              <p>Staffing can't book a team until every need is complete. Adding these details now avoids a round trip.</p>
              <ul className="mt-3 flex flex-col gap-1.5 rounded-lg bg-needs-info-bg px-3.5 py-2.5 text-xs text-needs-info">
                {lines.map(({ value }, index) => missingDetails(value).length > 0 && (
                  <li key={index}><strong><bdi>{value.label}</bdi></strong>: {missingDetails(value).join(", ")}</li>
                ))}
              </ul>
            </>
          }
          stay={{ label: "Complete the request", onStay: () => incompleteNeed.current?.focus() }}
          onConfirm={submit} onClose={() => setChecking(false)} />
      )}
      {creating === "customer" && (
        <CreationDialog kind="customer" userId={userId} onClose={() => setCreating(null)}
          onCreated={(id) => {
            selectCustomer(String(id));
            customers.retry();
          }} />
      )}
      {creating === "contract" && selectedCustomer && (
        <CreationDialog kind="contract" userId={userId} customer={selectedCustomer} onClose={() => setCreating(null)}
          onCreated={(id) => {
            setContract(String(id));
            contracts.retry();
          }} />
      )}
    </>
  );
}
