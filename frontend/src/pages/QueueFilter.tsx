import { useId, useRef, useState } from "react";
import { Avatar } from "../layout/icons";
import { matchingOptions, type FilterOption } from "./search";

type Props = {
  kind: "region" | "lead";
  values: ReadonlySet<string>;
  options: FilterOption[];
  onToggle: (value: string) => void;
};

function FilterIcon({ lead }: { lead: boolean }) {
  return (
    <svg aria-hidden="true" width="17" height="17" viewBox="0 0 20 20" fill="none"
      className="shrink-0 max-[380px]:hidden" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round">
      {lead ? (
        <><circle cx="10" cy="6" r="3.5" /><path d="M3 17c0-6.7 14-6.7 14 0" /></>
      ) : (
        <><circle cx="10" cy="10" r="8" /><ellipse cx="10" cy="10" rx="3.5" ry="8" /><path d="M2 10h16" /></>
      )}
    </svg>
  );
}

export function QueueFilter({ kind, values, options, onToggle }: Props) {
  const lead = kind === "lead";
  const label = lead ? "Account lead" : "Region";
  const all = lead ? "All account leads" : "All regions";
  const names = options.filter((item) => values.has(item.value)).map((item) => item.label);
  const selected = values.size > 1 ? `${values.size} ${lead ? "account leads" : "regions"}` : names[0] ?? all;
  const trigger = useRef<HTMLButtonElement>(null);
  const listId = useId();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const rows = query.trim() ? matchingOptions(options, query) : [{ value: "", label: all }, ...options];

  function show() {
    setQuery("");
    setActive(values.size === 1 ? options.findIndex((item) => values.has(item.value)) + 1 : 0);
    setOpen(true);
  }

  function close() {
    setOpen(false);
    trigger.current?.focus({ preventScroll: true });
  }

  function isSelected(item: FilterOption) {
    return item.value ? values.has(item.value) : values.size === 0;
  }

  return (
    <div className="relative min-w-0 text-sm" onBlur={(event) => {
      if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false);
    }}>
      <button type="button" ref={trigger} title={names.join(", ") || all} aria-haspopup="listbox" aria-expanded={open}
        aria-controls={open ? listId : undefined} aria-label={`${label}: ${selected}`}
        onClick={() => open ? close() : show()}
        onKeyDown={(event) => {
          if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            event.preventDefault();
            show();
          }
        }}
        className={`flex min-h-[42px] w-full items-center gap-2 rounded-[10px] border px-3 text-left font-medium hover:border-action/50 aria-expanded:border-action aria-expanded:ring-2 aria-expanded:ring-action/10 ${lead ? "sm:w-52" : "sm:w-44"} ${values.size ? "border-brand/40 bg-action-tint text-action" : "border-input bg-surface text-ink-soft"}`}>
        <FilterIcon lead={lead} />
        <span className="flex-1 truncate">
          {lead && values.size > 1 ? <>{values.size} <span className="hidden sm:inline">account </span>leads</> : selected}
        </span>
        <svg aria-hidden="true" width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" strokeWidth="1.6"
          className={open ? "shrink-0 rotate-180" : "shrink-0"}>
          <path d="m3 5 4 4 4-4" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </button>
      {open && (
        <div className={`absolute top-full z-30 mt-2 w-72 max-w-[92vw] rounded-[15px] border border-line bg-surface p-2 shadow-[0_8px_30px_#3823091c] ${lead ? "right-0" : "left-0"}`}>
          <div className="flex items-center gap-2 rounded-lg border border-input bg-white px-3 text-muted focus-within:border-action">
            <svg aria-hidden="true" width="17" height="17" viewBox="0 0 18 18" fill="none" stroke="currentColor" strokeWidth="1.6">
              <circle cx="7.5" cy="7.5" r="5.5" /><path d="m12 12 4 4" strokeLinecap="round" />
            </svg>
            <input autoFocus type="search" role="combobox" autoComplete="off" aria-autocomplete="list"
              aria-expanded="true" aria-controls={listId} aria-activedescendant={rows[active] ? `${listId}-${active}` : undefined}
              aria-label={`Search ${lead ? "account leads" : "regions"}`} placeholder={lead ? "Search account leads…" : "Search regions…"}
              className="h-10 min-w-0 flex-1 text-ink outline-none focus-visible:outline-none"
              value={query} onChange={(event) => { setQuery(event.target.value); setActive(0); }}
              onKeyDown={(event) => {
                if (event.nativeEvent.isComposing) return;
                if (event.key === "Escape") close();
                else if (event.key === "Enter" && rows[active]) onToggle(rows[active].value);
                else if (event.key === "ArrowDown") setActive(Math.max(0, Math.min(active + 1, rows.length - 1)));
                else if (event.key === "ArrowUp") setActive(Math.max(active - 1, 0));
                else return;
                event.preventDefault();
              }} />
          </div>
          <ul id={listId} role="listbox" aria-multiselectable="true" aria-label={label} className="mt-1.5 max-h-[min(17rem,40dvh)] overflow-y-auto overscroll-contain"
            onMouseDown={(event) => event.preventDefault()}>
            {rows.map((item, index) => (
              <li key={item.value} id={`${listId}-${index}`} role="option" aria-selected={isSelected(item)}
                ref={index === active ? (row) => row?.scrollIntoView({ block: "nearest" }) : undefined}
                onClick={() => { setActive(index); onToggle(item.value); }}
                className={`flex min-h-10 cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-2 hover:bg-action-tint aria-selected:font-semibold aria-selected:text-action ${index === active ? "bg-page" : ""}`}>
                {lead && item.value && <Avatar name={item.label} tone="peach" small />}
                <span className="min-w-0 flex-1 wrap-anywhere">{item.label}</span>
                {isSelected(item) && (
                  <svg aria-hidden="true" width="17" height="17" viewBox="0 0 18 18" fill="none" stroke="currentColor" strokeWidth="2">
                    <path d="m3 9 4 4 8-8" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                )}
              </li>
            ))}
          </ul>
          {!rows.length && <p role="status" className="px-3 py-4 text-muted">No matches. Try another name.</p>}
        </div>
      )}
    </div>
  );
}
