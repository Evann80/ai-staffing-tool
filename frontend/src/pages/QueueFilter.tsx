import { SearchMenu } from "./SearchMenu";
import type { FilterOption } from "./search";

type Kind = "region" | "lead" | "customer" | "status";

type Props = {
  kind: Kind;
  values: ReadonlySet<string>;
  options: FilterOption[];
  onToggle: (value: string) => void;
};

const CONFIG: Record<Kind, { label: string; all: string; plural: string; width: string }> = {
  region: { label: "Region", all: "All regions", plural: "regions", width: "sm:w-44" },
  lead: { label: "Account lead", all: "All account leads", plural: "account leads", width: "sm:w-52" },
  customer: { label: "Customer", all: "All customers", plural: "customers", width: "sm:w-48" },
  status: { label: "Status", all: "All statuses", plural: "statuses", width: "sm:w-44" },
};

function FilterIcon({ kind }: { kind: Kind }) {
  return (
    <svg aria-hidden="true" width="17" height="17" viewBox="0 0 20 20" fill="none"
      className="shrink-0 max-[380px]:hidden" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
      {kind === "lead" ? (
        <><circle cx="10" cy="6" r="3.5" /><path d="M3 17c0-6.7 14-6.7 14 0" /></>
      ) : kind === "customer" ? (
        <><path d="M3 17h14M5 17V5l5-2 5 2v12M8.5 8.5h3M8.5 12h3" /></>
      ) : kind === "status" ? (
        <><circle cx="10" cy="10" r="7.5" /><path d="M7.2 10.2l2 2 3.8-4.2" /></>
      ) : (
        <><circle cx="10" cy="10" r="8" /><ellipse cx="10" cy="10" rx="3.5" ry="8" /><path d="M2 10h16" /></>
      )}
    </svg>
  );
}

export function QueueFilter({ kind, values, options, onToggle }: Props) {
  const { label, all, plural, width } = CONFIG[kind];
  const lead = kind === "lead";
  const names = options.filter((item) => values.has(item.value)).map((item) => item.label);
  const selected = values.size > 1 ? `${values.size} ${plural}` : names[0] ?? all;
  return (
    <SearchMenu label={label} placeholder={all} options={options} value={values} onSelect={onToggle}
      title={names.join(", ") || all} avatars={lead}
      className={`min-h-[42px] rounded-[10px] border px-3 font-medium ${width} ${values.size ? "border-brand/40 bg-action-tint text-action" : "border-input bg-surface text-ink-soft"}`}>
      <FilterIcon kind={kind} />
      <span className="flex-1 truncate">
        {lead && values.size > 1 ? <>{values.size} <span className="hidden sm:inline">account </span>leads</> : selected}
      </span>
    </SearchMenu>
  );
}
