import { useApi } from "../layout/useApi";
import { useEffect, useRef, useState } from "react";
import { Link, Navigate } from "react-router";
import { api } from "../api";
import type {
  Analysis, AnalyzeIn, Contract, Customer, DraftLine, NewRequestIn, Region, RequestStatusChange, Skill,
} from "../types";
import { ConfirmDialog } from "./request/ConfirmDialog";
import CreationDialog from "./request/CreationDialog";
import { SearchMenu } from "./SearchMenu";
import { draftWarning, selectedContractId } from "./request/intake";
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

// After an edit, highlight empty inputs only. The API decides status on submission.
function emptyFields({ value, source }: Entry) {
  if (value === source) return source.missing_fields.length;
  const inputs = [value.headcount, value.fte, value.start_date, value.end_date, value.region_code, value.skills.length];
  return inputs.filter((item) => !item).length;
}

export default function NewRequestPage({ userId }: Props) {
  return <NewRequest key={userId} userId={userId} />;
}

function NewRequest({ userId }: { userId: number }) {
  const [created, setCreated] = useState<RequestStatusChange>();
  const review = useRef<HTMLHeadingElement>(null);
  const customers = useApi<Customer[]>(userId, "/customers");
  const regions = useApi<Region[]>(userId, "/regions");
  const skills = useApi<Skill[]>(userId, "/skills");
  const [customer, setCustomer] = useState("");
  const [contract, setContract] = useState("");
  const [creating, setCreating] = useState<"customer" | "contract" | null>(null);
  const [replacing, setReplacing] = useState(false);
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
  const ready = Boolean(customerId && (!delivery || contractId) && text.trim());
  const description: AnalyzeIn = {
    customer_id: Number(customerId), engagement_type: delivery ? "delivery" : "pre_sales",
    contract_id: contractId, raw_text: text.trim(),
  };
  const warning = draftWarning(analysis?.input, description);
  const incomplete = lines.some((entry) => emptyFields(entry) > 0);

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

  async function submit() {
    if (!ready || busy || !lines.length) return;
    setSubmitError("");
    if (!title.trim() || lines.some(({ value }) => !value.label.trim())) {
      setSubmitError("Give the request and each need a title.");
      return;
    }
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
  if (!customers.data || !regions.data || !skills.data) return <p role="status">Loading request form…</p>;
  const selectedCustomer = customers.data.find((item) => String(item.customer_id) === customerId);
  const options = { skills: skills.data, regions: regions.data };

  const requestForm = (
    <form className="mx-auto max-w-[860px] wrap-anywhere" onSubmit={(e) => { e.preventDefault(); void submit(); }}>
      <fieldset disabled={busy !== null} className="flex min-w-0 flex-col gap-5">
        <header>
          <Link to="/requests" className="text-sm text-muted hover:text-action">← My requests</Link>
          <h1 className="page-title mt-5">Who do you need?</h1>
          <p className="mt-2 text-muted">Paste a message or describe the work in your language. You’ll review the details before sending.</p>
        </header>
        <section className={`${card} flex flex-col gap-5 p-5 sm:p-7`}>
          <div className="flex items-center justify-between gap-2">
            <label htmlFor="description" className="font-semibold">Your request</label>
            {!text && !lines.length && (
              <button type="button" className={textButton} onClick={() => {
                setText("Two full-time people in France for time series analysis from March 1 to April 30, plus one person part time in France for scoping before delivery.");
                const example = customers.data?.find((item) => item.name === "Orvane Energy");
                if (!customerId && example) selectCustomer(String(example.customer_id));
              }}>Try an example ↗</button>
            )}
          </div>
          <textarea dir="auto" id="description" required maxLength={4000} rows={4} value={text} onChange={(e) => setText(e.target.value)}
            placeholder="For example, we need two people in France to forecast energy demand from March to April. We’ll also need part-time help to scope the work."
            className="w-full resize-y rounded-md text-[17px] leading-relaxed placeholder:text-muted/80" />
          <div className="flex flex-wrap gap-4 border-t border-line pt-5">
            <div className={`${label} min-w-0 flex-[1_1_240px]`}>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <label htmlFor="customer">Customer</label>
                <button type="button" className={textButton} aria-haspopup="dialog"
                  onClick={() => setCreating("customer")}>
                  <span aria-hidden="true">+ </span>New customer
                </button>
              </div>
              <SearchMenu id="customer" label="Customer" value={customerId} onSelect={selectCustomer}
                placeholder={customers.data.length ? "Choose a customer" : "No customers yet"}
                options={customers.data.map((item) => ({ value: String(item.customer_id), label: item.name }))} />
            </div>
            <div role="group" aria-label="Engagement" className={`${label} min-w-0 flex-[1_1_160px]`}>
              Engagement
              <div className="grid min-h-[42px] grid-cols-2 rounded-[10px] bg-line-soft p-1">
                <button type="button" aria-pressed={delivery} className="segment" onClick={() => setDelivery(true)}>Delivery</button>
                <button type="button" aria-pressed={!delivery} className="segment" onClick={() => setDelivery(false)}>Pre-sales</button>
              </div>
            </div>
            {delivery && <div className={`${label} min-w-0 basis-full`}>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <label htmlFor="contract">Contract</label>
                <button type="button" className={textButton} aria-haspopup="dialog" disabled={!selectedCustomer}
                  onClick={() => setCreating("contract")}>
                  <span aria-hidden="true">+ </span>New contract
                </button>
              </div>
              <SearchMenu id="contract" label="Contract" value={String(contractId ?? "")} onSelect={setContract}
                placeholder={!customerId ? "Choose a customer first" : contracts.error ? "Unavailable"
                  : !contracts.data ? "Loading…" : contracts.data.length ? "Choose a contract" : "No contracts available"}
                options={(contracts.data ?? []).map((item) => ({
                  value: String(item.contract_id), label: item.name,
                  detail: `${dateLabel(item.start_date)} – ${dateLabel(item.end_date)} · ${money(item.value_eur)}`,
                }))} />
            </div>}
          </div>
          {contracts.error && <LoadError message={contracts.error} retry={contracts.retry} />}
          <div className="flex flex-wrap items-center justify-between gap-3">
            {!lines.length && (
              <button type="button" className={textButton} disabled={!ready} onClick={() => setLines([emptyLine()])}>
                Enter manually
              </button>
            )}
            <button type="button" className={lines.length ? secondary : primary} disabled={!ready} onClick={() => lines.length ? setReplacing(true) : void analyze()}>
              <Spark /> {busy === "analyze" ? "Drafting…" : lines.length || analysisError ? "Draft again" : "Draft with Mistral"}
            </button>
          </div>
          {analysisError && (
            <p role="alert" className="text-[13px] text-conflict">
              {analysisError} {lines.length ? "You can edit your lines below." : "Try again or enter the lines manually."}
            </p>
          )}
          {warning && <p role="status" className="text-needs-info">{warning} Check your lines or draft again.</p>}
        </section>

        {!lines.length && <p className="text-center text-sm text-muted">A rough idea is enough. You can fill in missing dates or hours later.</p>}
        {lines.length > 0 && (
          <>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 className="section-title scroll-mt-8 focus:outline-none" tabIndex={-1} ref={review}>
                {lines.length} {lines.length === 1 ? "need" : "needs"}
                {analysis && lines.every((line) => line.source) && lines.length === analysis.result.lines.length && " found"}
                <span className="font-normal text-muted"> · check and complete {lines.length === 1 ? "it" : "them"}</span>
              </h2>
              {analysis && <AiBadge ai={analysis.result.ai} />}
            </div>
            <label className={label}>
              Request title
              {analysis && <span className="font-normal text-muted">· suggested from your text, edit if needed</span>}
              <input dir="auto" required className={`${input} min-h-[42px] px-3 text-[15px] font-semibold`} value={title} onChange={(e) => setTitle(e.target.value)} />
            </label>
            {lines.map(({ value, source }, index) => {
              const missing = emptyFields({ value, source });
              const sameDates = source && source.start_date === value.start_date && source.end_date === value.end_date;
              function update(next: LineValues) {
                setLines(lines.map((item, i) => i === index ? { ...item, value: next } : item));
              }
              return (
                <section key={index} aria-label={`Need ${index + 1}`}
                  className={`flex flex-col gap-4 rounded-[15px] border bg-surface p-5 ${missing ? "border-leave" : "border-line"}`}>
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <label className="flex min-w-0 basis-full items-center gap-1 text-[15px] font-semibold sm:flex-1">
                      {index + 1} ·
                      <input dir="auto" className="min-w-0 flex-1 rounded hover:bg-page focus:bg-white" required value={value.label}
                        autoFocus={!source && index > 0} placeholder="Name this need" aria-label={`Need ${index + 1} title`}
                        onChange={(e) => update({ ...value, label: e.target.value })} />
                    </label>
                    {missing > 0 && (
                      <span className="text-xs font-medium text-needs-info">ⓘ {missing} {missing === 1 ? "field" : "fields"} missing</span>
                    )}
                    {!missing && <span className="text-xs font-medium text-muted">Ready for review</span>}
                    {lines.length > 1 && <button type="button" className={textButton} aria-label={`Remove need ${index + 1}`}
                      onClick={() => setLines(lines.filter((_, i) => i !== index))}>Remove</button>}
                  </div>
                  {source?.source_quote && <p className="text-[13px] text-muted italic">From your text · “<bdi>{source.source_quote}</bdi>”</p>}
                  <LineFields {...options} mode="request" line={value} matches={source?.skills} onChange={update} />
                  {sameDates && !warning && source.warning && (
                    <p className="rounded-lg bg-needs-info-bg px-3 py-2 text-sm text-needs-info">{source.warning}</p>
                  )}
                  {missing > 0 && source?.question && (
                    <div className="flex items-start gap-3 rounded border border-[#ffdccf] bg-[#fff7f3] px-3.5 py-3 font-medium">
                      <Spark /> {source.question}
                    </div>
                  )}
                </section>
              );
            })}
            {submitError && <p role="alert" className="text-conflict">{submitError}</p>}
            <div className={`${card} flex flex-wrap items-center justify-between gap-4 px-5 py-4`}>
              <button type="button" className={secondary} onClick={() => setLines([...lines, emptyLine()])}>+ Add need</button>
              {incomplete ? (
                <span role="status" className="flex-1 basis-60 rounded bg-needs-info-bg px-3 py-2 text-[13px] text-needs-info">
                  <strong className="font-semibold">Missing details.</strong> You can submit now and answer later.
                </span>
              ) : <span className="flex-1 basis-60 text-[13px] text-muted">Check the dates and skill levels before submitting. Matching starts on submission.</span>}
              <button className={`${primary} min-h-10 px-4 max-sm:w-full`} type="submit" disabled={!ready}>
                {busy === "submit" ? "Submitting…" : "Submit request"}
              </button>
            </div>
          </>
        )}
      </fieldset>
    </form>
  );

  return (
    <>
      {requestForm}
      {replacing && (
        <ConfirmDialog title="Replace the current draft?" action="Draft again"
          detail="A new analysis will replace the request title, needs and any edits you made."
          onConfirm={analyze} onClose={() => setReplacing(false)} />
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
