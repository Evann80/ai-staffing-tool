import { type ReactNode, useId, useRef, useState } from "react";
import { positionMenu } from "../layout/positionMenu";
import { Avatar } from "../layout/icons";
import { matchingOptions, type FilterOption } from "./search";

type Props = {
  id?: string;
  label: string;
  placeholder: string;
  options: FilterOption[];
  value?: string | ReadonlySet<string>;
  onSelect: (value: string) => void;
  className?: string;
  children?: ReactNode;
  title?: string;
  avatars?: boolean;
  searchLabel?: string;
};

function focusSearch(input: HTMLInputElement | null) {
  input?.focus({ preventScroll: true });
}

// Scroll only the option list. Scrolling the whole page can push the trigger off screen.
function revealOption(row: HTMLLIElement | null) {
  const list = row?.parentElement;
  if (!row || !list) return;
  const option = row.getBoundingClientRect();
  const box = list.getBoundingClientRect();
  if (option.top < box.top) list.scrollTop += option.top - box.top;
  if (option.bottom > box.bottom) list.scrollTop += option.bottom - box.bottom;
}

/** Queue filters toggle multiple values. Form fields close after a single choice. */
export function SearchMenu({ id, label, placeholder, options, value, onSelect, className = "field", children, title, avatars, searchLabel }: Props) {
  const trigger = useRef<HTMLButtonElement>(null);
  const listId = useId();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const multiple = typeof value === "object";
  const choice = options.find((item) => item.value === value);
  const selected = choice?.detail ? `${choice.label} · ${choice.detail}` : choice?.label ?? placeholder;
  const search = searchLabel ?? `Search ${label.toLowerCase()}s`;
  const choices = multiple ? [{ value: "", label: placeholder }, ...options] : options;
  const rows = query.trim() ? matchingOptions(options, query) : choices;

  function isSelected(item: FilterOption) {
    if (!multiple) return item.value === value;
    return item.value ? value.has(item.value) : value.size === 0;
  }

  function show() {
    setQuery("");
    setActive(multiple && value.size > 1 ? 0 : Math.max(0, choices.findIndex(isSelected)));
    setOpen(true);
  }

  function close() {
    setOpen(false);
    trigger.current?.focus({ preventScroll: true });
  }

  function choose(index: number) {
    if (!rows[index]) return;
    if (multiple) setActive(index);
    else close();
    if (rows[index].value !== value) onSelect(rows[index].value);
  }

  return (
    <div className="relative min-w-0 text-sm" onBlur={(event) => {
      if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false);
    }}>
      <button type="button" ref={trigger} id={id} disabled={!multiple && !options.length} title={title ?? selected} aria-haspopup="listbox" aria-expanded={open}
        aria-controls={open ? listId : undefined} aria-label={value === undefined ? placeholder : `${label}: ${title ?? selected}`}
        onClick={() => open ? close() : show()}
        onKeyDown={(event) => {
          if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            event.preventDefault();
            show();
          }
        }}
        className={`flex w-full items-center gap-2 text-left hover:border-action/50 aria-expanded:border-action aria-expanded:ring-2 aria-expanded:ring-action/10 ${className}`}>
        {children ?? <span className="min-w-0 flex-1 wrap-anywhere">{selected}</span>}
        <svg aria-hidden="true" width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" strokeWidth="1.6"
          className={open ? "shrink-0 rotate-180" : "shrink-0"}>
          <path d="m3 5 4 4 4-4" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </button>
      {open && (
        <div ref={positionMenu} className="absolute top-full left-0 z-30 w-full min-w-[min(18rem,92vw)] rounded-[15px] border border-line bg-surface p-2 font-normal shadow-[0_8px_30px_#3823091c]">
          <div className="flex items-center gap-2 rounded-lg border border-input bg-white px-3 text-muted focus-within:border-action">
            <svg aria-hidden="true" width="17" height="17" viewBox="0 0 18 18" fill="none" stroke="currentColor" strokeWidth="1.6">
              <circle cx="7.5" cy="7.5" r="5.5" /><path d="m12 12 4 4" strokeLinecap="round" />
            </svg>
            <input ref={focusSearch} type="search" role="combobox" autoComplete="off" aria-autocomplete="list"
              aria-expanded="true" aria-controls={listId} aria-activedescendant={rows[active] ? `${listId}-${active}` : undefined}
              aria-label={search} placeholder={`${search}…`}
              className="h-10 min-w-0 flex-1 text-ink outline-none focus-visible:outline-none"
              value={query} onChange={(event) => { setQuery(event.target.value); setActive(0); }}
              onKeyDown={(event) => {
                if (event.nativeEvent.isComposing) return;
                if (event.key === "Escape") { event.stopPropagation(); close(); }
                else if (event.key === "Enter") choose(active);
                else if (event.key === "ArrowDown") setActive(Math.max(0, Math.min(active + 1, rows.length - 1)));
                else if (event.key === "ArrowUp") setActive(Math.max(active - 1, 0));
                else return;
                event.preventDefault();
              }} />
          </div>
          <ul id={listId} role="listbox" tabIndex={-1} aria-multiselectable={multiple} aria-label={label} className="mt-1.5 max-h-[min(17rem,40dvh)] overflow-y-auto overscroll-contain"
            onMouseDown={(event) => event.preventDefault()}>
            {rows.map((item, index) => (
              <li key={item.value} id={`${listId}-${index}`} role="option" aria-selected={isSelected(item)}
                ref={index === active ? revealOption : undefined}
                onClick={() => choose(index)}
                className={`flex min-h-10 cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-2 hover:bg-action-tint aria-selected:font-semibold aria-selected:text-action ${index === active ? "bg-page" : ""}`}>
                {avatars && item.value && <Avatar name={item.label} tone="peach" small />}
                <span className="min-w-0 flex-1 wrap-anywhere">
                  {item.label}
                  {item.detail && <span className="block text-xs font-normal text-muted">{item.detail}</span>}
                </span>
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
