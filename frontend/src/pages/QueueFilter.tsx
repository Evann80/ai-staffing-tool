import { SearchMenu } from "./SearchMenu";
import type { FilterOption } from "./search";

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
  return (
    <SearchMenu label={label} placeholder={all} options={options} value={values} onSelect={onToggle}
      title={names.join(", ") || all} avatars={lead}
      className={`min-h-[42px] rounded-[10px] border px-3 font-medium ${lead ? "sm:w-52" : "sm:w-44"} ${values.size ? "border-brand/40 bg-action-tint text-action" : "border-input bg-surface text-ink-soft"}`}>
      <FilterIcon lead={lead} />
      <span className="flex-1 truncate">
        {lead && values.size > 1 ? <>{values.size} <span className="hidden sm:inline">account </span>leads</> : selected}
      </span>
    </SearchMenu>
  );
}
