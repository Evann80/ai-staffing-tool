import { type ReactNode, useEffect, useRef, useState } from "react";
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
  toolLabel?: string;
  ask: (messages: ChatMessage[]) => Promise<AskResult<TExtra>>;
  renderActions?: (turn: CopilotTurn<TExtra>) => ReactNode;
};

function formatToolName(name: string) {
  return name.replaceAll("_", " ");
}

function formatArgs(args: ToolUse["arguments"]) {
  const entries = Object.entries(args).filter(([, v]) => v !== null && v !== undefined && v !== "");
  if (!entries.length) return "";
  return entries.map(([k, v]) => `${k}=${String(v)}`).join(", ");
}

/** Lightweight rich formatting: preserves paragraphs and bullet lines safely without HTML injection. */
function AnswerText({ text }: { text: string }) {
  const blocks = text.trim().split(/\n{2,}/);
  return (
    <div className="space-y-2 text-[13px] leading-relaxed text-ink">
      {blocks.map((block, bIdx) => {
        const lines = block.split("\n").map((l) => l.trim()).filter(Boolean);
        const isList = lines.length > 0 && lines.every((l) => /^[-*•]\s+/.test(l));
        if (isList) {
          return (
            <ul key={bIdx} className="list-disc space-y-1 pl-4 text-ink-soft">
              {lines.map((line, lIdx) => (
                <li key={lIdx}>{line.replace(/^[-*•]\s+/, "")}</li>
              ))}
            </ul>
          );
        }
        return (
          <p key={bIdx} className="whitespace-pre-line">
            {block}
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
  toolLabel = "tool",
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
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    setOpen(defaultOpen);
  }, [defaultOpen]);

  useEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [turns, busy]);

  // Cancel stale in-flight replies on unmount
  useEffect(() => () => { activeReq.current += 1; }, []);

  async function submit(rawText: string) {
    const content = rawText.trim();
    if (!content || busy) return;
    setOpen(true);
    setInput("");
    setError("");

    const userTurn: CopilotTurn<TExtra> = { id: nextId.current++, role: "user", content };
    const nextTurns = [...turns, userTurn];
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
      setTurns(turns);
      setInput(content);
    } finally {
      if (activeReq.current === reqId) setBusy(false);
    }
  }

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
                    <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line-soft pt-2 text-[11px] text-muted">
                      {turn.tools && turn.tools.length > 0 ? (
                        <details className="group">
                          <summary className="cursor-pointer font-mono text-[11px] font-medium text-ink-soft hover:text-action">
                            {turn.tools.length} {turn.tools.length === 1 ? toolLabel : `${toolLabel}s`} run
                          </summary>
                          <ul className="mt-1.5 space-y-1 font-mono text-[11px] text-muted">
                            {turn.tools.map((tool, idx) => {
                              const args = formatArgs(tool.arguments);
                              return (
                                <li key={idx}>
                                  <span className="font-medium text-ink-soft">{formatToolName(tool.name)}</span>
                                  {args && <span> ({args})</span>}
                                </li>
                              );
                            })}
                          </ul>
                        </details>
                      ) : (
                        <span className="font-mono text-[11px]">No data tools needed</span>
                      )}
                      {turn.ai && <AiBadge ai={turn.ai} />}
                    </div>
                  )}
                </div>
              )}
            </div>
          ))}
          {busy && (
            <div role="status" className="inline-flex items-center gap-2 rounded-xl bg-page px-3.5 py-2 text-xs text-muted">
              <Spark size={12} /> Running checks with Mistral…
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
          {busy ? "Asking…" : "Ask"}
        </button>
      </form>
    </div>
  );

  return (
    <section className="surface p-4 sm:p-5">
      {header}
      {collapsible ? <Collapse open={open}>{body}</Collapse> : body}
    </section>
  );
}
