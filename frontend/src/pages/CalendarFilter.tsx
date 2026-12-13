import { useId, useLayoutEffect, useRef, useState } from "react";
import { positionMenu } from "../layout/positionMenu";
import { useNavigation } from "../layout/AppLayout";
import { formatDate } from "../layout/format";
import { calendarPage, monthLabel, moveCursor, validDay, type CalendarKind } from "./calendar";

type Props = {
  kind: CalendarKind;
  field?: string;
  min?: string;
  required?: boolean;
  value: string;
  onChange: (iso: string) => void;
};

function focusList(list: HTMLDivElement | null) {
  list?.focus({ preventScroll: true });
}

function CalendarIcon() {
  return (
    <svg aria-hidden="true" width="17" height="17" viewBox="0 0 20 20" fill="none" stroke="currentColor"
      strokeWidth="1.5" strokeLinecap="round" className="shrink-0 text-action">
      <rect x="2.5" y="4" width="15" height="13.5" rx="2.5" />
      <path d="M6 2v4m8-4v4M3 8.5h14" />
    </svg>
  );
}

export default function CalendarFilter({ kind, value, onChange, field, min, required }: Props) {
  const { today } = useNavigation();
  const [typing, setTyping] = useState(false);
  const earliest = min && validDay(min) ? min : "";
  const valid = validDay(value);
  const initial = valid && value >= earliest ? value : earliest || today;
  const error = value && !valid ? "Use YYYY-MM-DD." : value && value < earliest ? "End must be on or after start." : "";
  const monthly = kind === "month";
  const label = field ?? (monthly ? "Value month" : "As of");
  const display = monthly ? monthLabel : formatDate;
  const trigger = useRef<HTMLButtonElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const id = useId();
  // Browsing the calendar must not refresh the dashboard until a date is chosen.
  const [cursor, setCursor] = useState<string | null>(null);
  const page = cursor && calendarPage(kind, cursor);

  // Select the ISO text before the next keystroke or paste can reach an existing date.
  useLayoutEffect(() => {
    if (typing) input.current?.select();
  }, [typing]);
  useLayoutEffect(() => {
    input.current?.setCustomValidity(error);
  }, [error]);
  const toggle = () => cursor ? close() : setCursor(initial);

  function close() {
    setCursor(null);
    trigger.current?.focus({ preventScroll: true });
  }

  function choose(iso: string) {
    if (iso < earliest) return;
    onChange(iso);
    close();
  }

  return (
    <div className="relative min-w-0 text-sm" onBlur={(event) => {
      if (!event.currentTarget.contains(event.relatedTarget)) setCursor(null);
    }} onKeyDown={(event) => {
      if (event.key === "Escape" && cursor) {
        event.preventDefault();
        event.stopPropagation();
        close();
      }
    }}>
      {field ? (
        <div className="space-y-1.5">
          <label htmlFor={id + "-input"} className={`block text-[13px] font-medium ${value || required ? "text-muted" : "text-needs-info"}`}>{field}</label>
          <div className={`flex min-h-[42px] items-center rounded-lg border focus-within:ring-2 focus-within:ring-action ${error ? "border-conflict" : value || required ? "border-input" : "border-leave"} ${value || required ? "bg-white" : "bg-[#fffaea]"}`}>
            <input id={id + "-input"} type="text" required={required} placeholder="YYYY-MM-DD" autoComplete="off"
              aria-invalid={!!error} aria-describedby={error && !typing ? id + "-error" : undefined}
              className="h-10 min-w-0 flex-1 pl-2.5 font-mono text-[13px] text-ink focus-visible:outline-none"
              ref={input}
              value={typing || !valid ? value : formatDate(value)}
              onMouseDown={(event) => {
                if (typing || event.button !== 0) return;
                // Keep the first click from moving the caret inside the selected ISO date.
                event.preventDefault();
                event.currentTarget.focus();
              }}
              onFocus={() => setTyping(true)}
              onBlur={() => setTyping(false)} onChange={(event) => onChange(event.target.value)} />
            <button type="button" ref={trigger} aria-haspopup="dialog" aria-expanded={!!cursor} aria-label={`Choose ${label.toLowerCase()}`}
              aria-controls={cursor ? id : undefined} onClick={toggle} className="grid size-9 shrink-0 place-items-center rounded-lg hover:bg-action-tint">
              <CalendarIcon />
            </button>
          </div>
          {error && !typing && <p id={id + "-error"} className="text-xs text-conflict">{error}</p>}
        </div>
      ) : (
        <button type="button" ref={trigger} aria-haspopup="dialog" aria-expanded={!!cursor}
          aria-controls={cursor ? id : undefined} onClick={toggle}
          className="group flex w-full flex-col gap-1 text-left sm:w-auto">
          <span className="text-[13px] font-medium text-muted">{label}</span>
          <span className={`flex min-h-[42px] w-full items-center gap-2 rounded-[10px] border border-input bg-surface px-3 font-medium text-ink-soft group-hover:border-action/50 group-aria-expanded:border-action group-aria-expanded:ring-2 group-aria-expanded:ring-action/10 ${monthly ? "sm:w-52" : "sm:w-44"}`}>
            <CalendarIcon />
            <span className="flex-1">{display(value)}</span>
            <svg aria-hidden="true" width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor"
              strokeWidth="1.6" className="text-muted group-aria-expanded:rotate-180">
              <path d="m3 5 4 4 4-4" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </span>
        </button>
      )}
      {cursor && page && (
        <div id={id} ref={positionMenu} role="dialog" aria-label={label} onMouseDown={(event) => event.preventDefault()}
          className="absolute top-full left-0 z-30 w-76 max-w-[92vw] rounded-[15px] border border-line bg-surface p-3 shadow-[0_8px_30px_#3823091c]">
          <div className="mb-2 flex items-center justify-between border-b border-line-soft pb-2">
            <button type="button" aria-label={monthly ? "Previous year" : "Previous month"}
              className="grid size-8 place-items-center rounded-lg hover:bg-action-tint hover:text-action"
              onClick={() => setCursor(moveCursor(kind, cursor, "PageUp"))}>
              <svg aria-hidden="true" width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor"
                strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"><path d="m10 3-5 5 5 5" /></svg>
            </button>
            <span aria-live="polite" className="font-semibold">{page.title}</span>
            <button type="button" aria-label={monthly ? "Next year" : "Next month"}
              className="grid size-8 place-items-center rounded-lg hover:bg-action-tint hover:text-action"
              onClick={() => setCursor(moveCursor(kind, cursor, "PageDown"))}>
              <svg aria-hidden="true" width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor"
                strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"><path d="m6 3 5 5-5 5" /></svg>
            </button>
          </div>
          {!monthly && (
            <div aria-hidden="true" className="mb-1 grid grid-cols-7 gap-1 text-center text-xs font-medium text-muted">
              {["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"].map((day) => <span key={day}>{day}</span>)}
            </div>
          )}
          <div role="listbox" aria-label={label} ref={focusList} tabIndex={0} aria-activedescendant={`${id}-${cursor}`}
            className={`group grid gap-1 text-center outline-none focus-visible:outline-none ${monthly ? "grid-cols-3" : "grid-cols-7"}`}
            onKeyDown={(event) => {
              if (event.key === "Enter" || event.key === " ") choose(cursor);
              else {
                const next = moveCursor(kind, cursor, event.key);
                if (!next) return;
                setCursor(next);
              }
              event.preventDefault();
            }}>
            {page.cells.map(({ iso, label: text }, index) => (
              <div key={iso} id={`${id}-${iso}`} role="option" aria-selected={value === iso} aria-disabled={iso < earliest} aria-label={display(iso)}
                style={index === 0 ? { gridColumnStart: page.firstColumn } : undefined}
                onClick={() => choose(iso)}
                className={`grid cursor-pointer place-items-center rounded-lg aria-disabled:cursor-not-allowed aria-disabled:text-muted aria-disabled:line-through hover:bg-action-tint hover:text-action aria-selected:bg-action aria-selected:font-semibold aria-selected:text-white ${monthly ? "h-10 text-[13px]" : "h-9"} ${cursor === iso ? "group-focus-visible:outline-2 group-focus-visible:outline-offset-1 group-focus-visible:outline-action" : ""}`}>
                {text}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
