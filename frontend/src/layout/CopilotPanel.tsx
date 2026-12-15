import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { Spark } from "../pages/request/RequestUi";
import { AiBadge } from "../pages/workspace/common";
import type { AiMeta, ChatMessage, ToolUse } from "../types";
import { Collapse } from "./Controls";

export type CopilotTurn<TExtra = unknown> = {
  id: number;
  role: "user" | "assistant";
  content: string;
  tools?: ToolUse[];
  ai?: AiMeta;
  extra?: TExtra;
};

type AskResult<TExtra> = {
  answer: string;
  tools_used: ToolUse[];
  ai: AiMeta;
  extra?: TExtra;
};

type Props<TExtra> = {
  title: string;
  subtitle: string;
  placeholder: string;
  suggestions: string[];
  collapsible?: boolean;
  defaultOpen?: boolean;
  tone?: "default" | "accent";
  toolLabel?: string;
  loadingLabel?: string;
  trigger?: { id: number; prompt: string } | null;
  onActiveChange?: (active: boolean) => void;
  ask: (messages: ChatMessage[]) => Promise<AskResult<TExtra>>;
  renderActions?: (turn: CopilotTurn<TExtra>) => ReactNode;
};

const TOOL_LABELS: Record<string, string> = {
  simulate_remote: "Remote",
  simulate_date_shift: "Date shift",
  simulate_concessions: "Concessions",
  inspect_near_misses: "Near misses",
  get_headcount_snapshot: "Headcount",
  get_utilization_by_region: "Utilization",
  get_contract_value_metrics: "Contract value",
  get_unfilled_demand: "Unfilled demand",
  get_monthly_trend: "Monthly trend",
};

function toolChipLabel(tool: ToolUse) {
  const base = TOOL_LABELS[tool.name] ?? tool.name.replaceAll("_", " ");
  if (tool.name === "simulate_date_shift" && typeof tool.arguments.shift_weeks === "number") {
    const w = tool.arguments.shift_weeks;
    return `${base} (${w > 0 ? `+${w}` : w}w)`;
  }
  if (tool.name === "get_unfilled_demand" && typeof tool.arguments.group_by === "string") {
    return `${base} · ${tool.arguments.group_by}`;
  }
  if (typeof tool.arguments.region_code === "string" && tool.arguments.region_code) {
    return `${base} · ${tool.arguments.region_code}`;
  }
  return base;
}

function formatArgs(args: ToolUse["arguments"]) {
  const entries = Object.entries(args).filter(([, v]) => v !== null && v !== undefined && v !== "");
  if (!entries.length) return "";
  return entries.map(([k, v]) => `${k}=${String(v)}`).join(", ");
}

/** Render inline **bold** segments safely without HTML injection. */
function InlineFormatted({ text }: { text: string }) {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return (
    <>
      {parts.map((part, idx) =>
        part.startsWith("**") && part.endsWith("**") && part.length > 4
          ? <strong key={idx} className="font-semibold text-ink">{part.slice(2, -2)}</strong>
          : <span key={idx}>{part}</span>,
      )}
    </>
  );
}

/** Lightweight rich formatting: preserves paragraphs, bullet lists, numbered lists, and **bold**. */
function AnswerText({ text }: { text: string }) {
  const blocks = text.trim().split(/\n{2,}/);
  return (
    <div className="space-y-2 text-[13px] leading-relaxed text-ink">
      {blocks.map((block, bIdx) => {
        const lines = block.split("\n").map((l) => l.trim()).filter(Boolean);
        const isBullet = lines.length > 0 && lines.every((l) => /^[-*•]\s+/.test(l));
        if (isBullet) {
          return (
            <ul key={bIdx} className="list-disc space-y-1 pl-4 text-ink-soft">
              {lines.map((line, lIdx) => (
                <li key={lIdx}><InlineFormatted text={line.replace(/^[-*•]\s+/, "")} /></li>
              ))}
            </ul>
          );
        }
        const isNumbered = lines.length > 0 && lines.every((l) => /^\d+[.)]\s+/.test(l));
        if (isNumbered) {
          return (
            <ol key={bIdx} className="list-decimal space-y-1 pl-4 text-ink-soft">
              {lines.map((line, lIdx) => (
                <li key={lIdx}><InlineFormatted text={line.replace(/^\d+[.)]\s+/, "")} /></li>
              ))}
            </ol>
          );
        }
        return (
          <p key={bIdx} className="whitespace-pre-line">
            <InlineFormatted text={block} />
          </p>
        );
      })}
    </div>
  );
}

/** Shared contextual mini-thread UI used by Leadership (Ask the data) and Staffing (What-If Explorer). */
export function CopilotPanel<TExtra = unknown>({
  title,
  subtitle,
  placeholder,
  suggestions,
  collapsible = false,
  defaultOpen = true,
  tone = "default",
  toolLabel = "tool",
  loadingLabel = "Running checks with Mistral…",
  trigger = null,
  onActiveChange,
  ask,
  renderActions,
}: Props<TExtra>) {
  const [open, setOpen] = useState(defaultOpen);
  const [turns, setTurns] = useState<CopilotTurn<TExtra>[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const nextId = useRef(1);
  const activeReq = useRef(0);
  const lastTriggerId = useRef(0);
  const turnsRef = useRef(turns);
  turnsRef.current = turns;
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (defaultOpen) setOpen(true);
  }, [defaultOpen]);

  useEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [turns, busy]);

  useEffect(() => {
    onActiveChange?.(turns.length > 0 || busy);
  }, [turns.length, busy, onActiveChange]);

  // Cancel stale in-flight replies on unmount
  useEffect(() => () => { activeReq.current += 1; }, []);

  const submit = useCallback(async (rawText: string) => {
    const content = rawText.trim();
    if (!content || busy) return;
    setOpen(true);
    setInput("");
    setError("");

    const priorTurns = turnsRef.current;
    const userTurn: CopilotTurn<TExtra> = { id: nextId.current++, role: "user", content };
    const nextTurns = [...priorTurns, userTurn];
    setTurns(nextTurns);

    // Send at most the last 6 messages (3 turns) to match backend bounds
    const history: ChatMessage[] = nextTurns
      .slice(-6)
      .map((t) => ({ role: t.role, content: t.content.slice(0, 1000) }));

    const reqId = ++activeReq.current;
    setBusy(true);
    try {
      const result = await ask(history);
      if (activeReq.current !== reqId) return;
      setTurns((prev) => [
        ...prev,
        {
          id: nextId.current++,
          role: "assistant",
          content: result.answer,
          tools: result.tools_used,
          ai: result.ai,
          extra: result.extra,
        },
      ]);
    } catch (reason) {
      if (activeReq.current !== reqId) return;
      setError(reason instanceof Error ? reason.message : "Could not reach Mistral right now.");
      setTurns(priorTurns);
      setInput(content);
    } finally {
      if (activeReq.current === reqId) setBusy(false);
    }
  }, [ask, busy]);

  useEffect(() => {
    if (!trigger || trigger.id === lastTriggerId.current) return;
    lastTriggerId.current = trigger.id;
    void submit(trigger.prompt);
  }, [trigger, submit]);

  function clear() {
    activeReq.current += 1;
    setTurns([]);
    setError("");
    setBusy(false);
  }

  const header = (
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div className="flex items-center gap-2.5 min-w-0">
        <span className="grid size-7 shrink-0 place-items-center rounded-lg bg-action-tint text-action">
          <Spark size={13} />
        </span>
        <div className="min-w-0">
          <h3 className="text-sm font-semibold tracking-tight text-ink">{title}</h3>
          <p className="truncate text-xs text-muted">{subtitle}</p>
        </div>
      </div>
      <div className="flex items-center gap-2">
        {turns.length > 0 && (
          <button
            type="button"
            onClick={clear}
            className="rounded-md px-2 py-1 text-xs font-medium text-muted hover:bg-subtle hover:text-ink"
          >
            Clear
          </button>
        )}
        {collapsible && (
          <button
            type="button"
            aria-expanded={open}
            onClick={() => setOpen(!open)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-page px-2.5 py-1 text-xs font-semibold text-ink-soft hover:border-input hover:text-ink"
          >
            <span>{open ? "Hide" : "Explore"}</span>
            <span className={`st-chevron text-[10px] ${open ? "is-open" : ""}`} aria-hidden="true">▸</span>
          </button>
        )}
      </div>
    </div>
  );

  const body = (
    <div className="space-y-3 pt-3.5">
      {turns.length === 0 ? (
        <div className="flex flex-wrap gap-2">
          {suggestions.map((prompt) => (
            <button
              key={prompt}
              type="button"
              disabled={busy}
              onClick={() => void submit(prompt)}
              className="rounded-full border border-line bg-page px-3 py-1.5 text-left text-xs font-medium text-ink-soft transition hover:border-action/50 hover:bg-action-tint hover:text-action disabled:opacity-50"
            >
              {prompt}
            </button>
          ))}
        </div>
      ) : (
        <div ref={scrollRef} className="max-h-96 space-y-3 overflow-y-auto pr-1">
          {turns.map((turn) => (
            <div key={turn.id} className={turn.role === "user" ? "flex justify-end" : ""}>
              {turn.role === "user" ? (
                <div className="max-w-[85%] rounded-2xl rounded-br-md bg-ink px-3.5 py-2 text-xs leading-relaxed text-white">
                  {turn.content}
                </div>
              ) : (
                <div className="space-y-2.5 rounded-2xl rounded-bl-md border border-line-soft bg-page/80 px-4 py-3">
                  <AnswerText text={turn.content} />
                  {renderActions?.(turn)}
                  {(turn.ai || (turn.tools && turn.tools.length > 0)) && (
                    <div className="space-y-2 border-t border-line-soft pt-2.5 text-[11px] text-muted">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        {turn.tools && turn.tools.length > 0 ? (
                          <div className="flex flex-wrap items-center gap-1.5">
                            {turn.tools.map((tool, idx) => (
                              <span
                                key={idx}
                                title={formatArgs(tool.arguments) || tool.name}
                                className="inline-flex items-center gap-1 rounded-md border border-line bg-surface px-2 py-0.5 font-mono text-[10px] font-medium text-ink-soft"
                              >
                                <span className="text-confirmed">✓</span>
                                {toolChipLabel(tool)}
                              </span>
                            ))}
                          </div>
                        ) : (
                          <span className="font-mono text-[11px]">No data tools needed</span>
                        )}
                        {turn.ai && <AiBadge ai={turn.ai} />}
                      </div>
                      {turn.tools && turn.tools.length > 0 && (
                        <details className="group">
                          <summary className="cursor-pointer font-mono text-[10px] text-muted hover:text-action">
                            Inspect {turn.tools.length} {turn.tools.length === 1 ? toolLabel : `${toolLabel}s`} parameters
                          </summary>
                          <ul className="mt-1 space-y-0.5 font-mono text-[10px] text-muted">
                            {turn.tools.map((tool, idx) => {
                              const args = formatArgs(tool.arguments);
                              return (
                                <li key={idx}>
                                  <span className="font-medium text-ink-soft">{tool.name}</span>
                                  ({args})
                                </li>
                              );
                            })}
                          </ul>
                        </details>
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>
          ))}
          {busy && (
            <div role="status" className="inline-flex items-center gap-2 rounded-xl border border-[#f4ccb4] bg-action-tint/70 px-3.5 py-2 text-xs font-medium text-action">
              <span className="animate-pulse"><Spark size={12} /></span>
              {loadingLabel}
            </div>
          )}
        </div>
      )}

      {error && (
        <p role="alert" className="rounded-lg border border-conflict-line bg-conflict-bg px-3 py-2 text-xs text-conflict">
          {error}
        </p>
      )}

      <form
        className="flex items-center gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          void submit(input);
        }}
      >
        <input
          type="text"
          maxLength={1000}
          disabled={busy}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder={placeholder}
          aria-label={title}
          className="field min-h-[38px] flex-1 text-xs sm:text-sm"
        />
        <button
          type="submit"
          disabled={busy || !input.trim()}
          className="btn btn-primary min-h-[38px] px-4 text-xs"
        >
          {busy ? "Thinking…" : "Ask"}
        </button>
      </form>
    </div>
  );

  return (
    <section
      className={`surface p-4 sm:p-5 ${
        tone === "accent" ? "border-[#ecc5ad] bg-[#fffdfb]" : ""
      }`}
    >
      {header}
      {collapsible ? <Collapse open={open}>{body}</Collapse> : body}
    </section>
  );
}
