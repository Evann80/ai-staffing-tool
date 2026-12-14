import { useId, useRef, useState } from "react";
import { formatDate } from "../layout/format";
import { calendarPage, monthLabel, moveCursor, type CalendarKind } from "./calendar";

type Props = {
  kind: CalendarKind;
  value: string;
  onChange: (iso: string) => void;
};

function focusList(list: HTMLDivElement | null) {
  list?.focus();
}

export default function CalendarFilter({ kind, value, onChange }: Props) {
  const monthly = kind === "month";
  const label = monthly ? "Value month" : "As of";
  const display = monthly ? monthLabel : formatDate;
  const trigger = useRef<HTMLButtonElement>(null);
  const id = useId();
  // Browsing the calendar must not refresh the dashboard until a date is chosen.
  const [cursor, setCursor] = useState<string | null>(null);
  const page = cursor && calendarPage(kind, cursor);

  function close() {
    setCursor(null);
    trigger.current?.focus({ preventScroll: true });
  }

  function choose(iso: string) {
    onChange(iso);
    close();
  }

  return (
    <div className="relative min-w-0 text-sm" onBlur={(event) => {
      if (!event.currentTarget.contains(event.relatedTarget)) setCursor(null);
    }} onKeyDown={(event) => {
      if (event.key === "Escape" && cursor) close();
    }}>
      <button type="button" ref={trigger} aria-haspopup="dialog" aria-expanded={!!cursor}
        aria-controls={cursor ? id : undefined} onClick={() => cursor ? close() : setCursor(value)}
        className="flex w-full flex-col gap-1 text-left sm:w-auto group">
        <span className="text-[13px] font-medium text-muted">{label}</span>
        <span className={`flex min-h-[42px] w-full items-center gap-2 rounded-[10px] border border-input bg-surface px-3 font-medium text-ink-soft group-hover:border-action/50 group-aria-expanded:border-action group-aria-expanded:ring-2 group-aria-expanded:ring-action/10 ${monthly ? "sm:w-52" : "sm:w-44"}`}>
          <svg aria-hidden="true" width="17" height="17" viewBox="0 0 20 20" fill="none" stroke="currentColor"
            strokeWidth="1.5" strokeLinecap="round" className="text-action">
            <rect x="2.5" y="4" width="15" height="13.5" rx="2.5" />
            <path d="M6 2v4m8-4v4M3 8.5h14" />
          </svg>
          <span className="flex-1">{display(value)}</span>
          <svg aria-hidden="true" width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor"
            strokeWidth="1.6" className="text-muted group-aria-expanded:rotate-180">
            <path d="m3 5 4 4 4-4" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </span>
      </button>
      {cursor && page && (
        <div id={id} role="dialog" aria-label={label} onMouseDown={(event) => event.preventDefault()}
          className={`anim-dropdown absolute top-full z-30 mt-2 w-76 max-w-[92vw] rounded-[14px] border border-line bg-surface p-3 shadow-[0_12px_32px_-6px_rgba(31,29,26,0.16)] ${monthly ? "right-0" : "left-0"}`}>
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
              <div key={iso} id={`${id}-${iso}`} role="option" aria-selected={value === iso} aria-label={display(iso)}
                style={index === 0 ? { gridColumnStart: page.firstColumn } : undefined}
                onClick={() => choose(iso)}
                className={`grid cursor-pointer place-items-center rounded-lg hover:bg-action-tint hover:text-action aria-selected:bg-action aria-selected:font-semibold aria-selected:text-white ${monthly ? "h-10" : "h-9"} ${cursor === iso ? "group-focus-visible:outline-2 group-focus-visible:outline-offset-1 group-focus-visible:outline-action" : ""}`}>
                {text}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

type DateFieldProps = {
  label: string;
  value: string | null;
  fallback?: string;
  min?: string;
  placeholder?: string;
  empty?: boolean;
  onChange: (iso: string | null) => void;
};

/** Custom styled date picker for request & plan forms — replaces raw browser date inputs. */
export function DateField({ label, value, fallback = "2027-03-01", min, placeholder = "Pick date", empty = false, onChange }: DateFieldProps) {
  const trigger = useRef<HTMLButtonElement>(null);
  const id = useId();
  const [cursor, setCursor] = useState<string | null>(null);
  const page = cursor && calendarPage("day", cursor);

  function close() {
    setCursor(null);
    trigger.current?.focus({ preventScroll: true });
  }

  function choose(iso: string) {
    if (min && iso < min) return;
    onChange(iso);
    close();
  }

  return (
    <div className="relative min-w-0 text-sm" onBlur={(event) => {
      if (!event.currentTarget.contains(event.relatedTarget)) setCursor(null);
    }} onKeyDown={(event) => {
      if (event.key === "Escape" && cursor) close();
    }}>
      <button
        type="button"
        ref={trigger}
        aria-haspopup="dialog"
        aria-expanded={!!cursor}
        aria-controls={cursor ? id : undefined}
        aria-label={`${label}: ${value ? formatDate(value) : placeholder}`}
        onClick={() => cursor ? close() : setCursor(value || min || fallback)}
        className={`flex min-h-[40px] w-full items-center justify-between gap-2 rounded-[10px] border px-3 text-left text-[13px] transition hover:border-action/50 aria-expanded:border-action aria-expanded:ring-3 aria-expanded:ring-action/12 ${
          empty ? "border-leave bg-[#fffaeb] text-needs-info" : "border-input bg-white text-ink"
        }`}
      >
        <span className={`truncate font-mono ${value ? "" : "font-sans opacity-80"}`}>
          {value ? formatDate(value) : placeholder}
        </span>
        <svg aria-hidden="true" width="15" height="15" viewBox="0 0 20 20" fill="none" stroke="currentColor"
          strokeWidth="1.5" strokeLinecap="round" className="shrink-0 text-muted">
          <rect x="2.5" y="4" width="15" height="13.5" rx="2.5" />
          <path d="M6 2v4m8-4v4M3 8.5h14" />
        </svg>
      </button>
      {cursor && page && (
        <div id={id} role="dialog" aria-label={label} onMouseDown={(event) => event.preventDefault()}
          className="anim-dropdown absolute top-full left-0 z-30 mt-2 w-72 max-w-[92vw] rounded-[14px] border border-line bg-surface p-3 shadow-[0_12px_32px_-6px_rgba(31,29,26,0.16)]">
          <div className="mb-2 flex items-center justify-between border-b border-line-soft pb-2">
            <button type="button" aria-label="Previous month"
              className="grid size-8 place-items-center rounded-lg hover:bg-action-tint hover:text-action"
              onClick={() => setCursor(moveCursor("day", cursor, "PageUp"))}>
              <svg aria-hidden="true" width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor"
                strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"><path d="m10 3-5 5 5 5" /></svg>
            </button>
            <span aria-live="polite" className="font-semibold">{page.title}</span>
            <button type="button" aria-label="Next month"
              className="grid size-8 place-items-center rounded-lg hover:bg-action-tint hover:text-action"
              onClick={() => setCursor(moveCursor("day", cursor, "PageDown"))}>
              <svg aria-hidden="true" width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor"
                strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"><path d="m6 3 5 5-5 5" /></svg>
            </button>
          </div>
          <div aria-hidden="true" className="mb-1 grid grid-cols-7 gap-1 text-center text-xs font-medium text-muted">
            {["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"].map((day) => <span key={day}>{day}</span>)}
          </div>
          <div role="listbox" aria-label={label} ref={focusList} tabIndex={0} aria-activedescendant={`${id}-${cursor}`}
            className="group grid grid-cols-7 gap-1 text-center outline-none focus-visible:outline-none"
            onKeyDown={(event) => {
              if (event.key === "Enter" || event.key === " ") choose(cursor);
              else {
                const next = moveCursor("day", cursor, event.key);
                if (!next) return;
                setCursor(next);
              }
              event.preventDefault();
            }}>
            {page.cells.map(({ iso, label: text }, index) => {
              const disabled = Boolean(min && iso < min);
              return (
                <div key={iso} id={`${id}-${iso}`} role="option" aria-selected={value === iso} aria-disabled={disabled} aria-label={formatDate(iso)}
                  style={index === 0 ? { gridColumnStart: page.firstColumn } : undefined}
                  onClick={() => !disabled && choose(iso)}
                  className={`grid h-8 place-items-center rounded-lg text-xs ${
                    disabled ? "cursor-not-allowed text-muted/40" : "cursor-pointer hover:bg-action-tint hover:text-action"
                  } aria-selected:bg-action aria-selected:font-semibold aria-selected:text-white ${
                    cursor === iso ? "group-focus-visible:outline-2 group-focus-visible:outline-offset-1 group-focus-visible:outline-action" : ""
                  }`}>
                  {text}
                </div>
              );
            })}
          </div>
          {value && (
            <div className="mt-2 flex justify-end border-t border-line-soft pt-2">
              <button type="button" className="text-xs font-semibold text-muted hover:text-action" onClick={() => { onChange(null); close(); }}>
                Clear date
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
