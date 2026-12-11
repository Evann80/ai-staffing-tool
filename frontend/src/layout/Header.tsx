import { ROLES, type Role } from "../roles";
import { BrandMark } from "./icons";

type Props = {
  role: Role;
  onRoleChange: (role: Role) => void;
};

/** Top bar: the app's name and the demo switcher between the three roles. */
export default function Header({ role, onRoleChange }: Props) {
  return (
    <header className="flex flex-wrap items-center gap-x-5 gap-y-2.5 border-b border-line bg-surface px-6 py-2.5">
      <div className="flex items-center gap-2.5">
        <BrandMark />
        <span className="text-[15px] font-semibold tracking-tight">Staffstral</span>
      </div>

      <div className="ml-auto flex flex-wrap items-center gap-2">
        <span id="view-as" className="text-xs text-muted">
          View as
        </span>
        <div role="group" aria-labelledby="view-as" className="flex flex-wrap gap-0.5 rounded bg-line-soft p-[3px]">
          {ROLES.map((option) => {
            const selected = option.id === role;
            return (
              <button
                key={option.id}
                type="button"
                aria-pressed={selected}
                onClick={() => onRoleChange(option.id)}
                className={
                  selected
                    ? "rounded-[3px] bg-surface px-3 py-[7px] text-[13px] font-medium text-ink shadow-sm"
                    : "rounded-[3px] px-3 py-[7px] text-[13px] text-muted hover:text-ink"
                }
              >
                {option.label}
              </button>
            );
          })}
        </div>
        <span className="rounded bg-needs-info-bg px-1.5 py-0.5 text-[11px] font-semibold tracking-wide text-needs-info">
          DEMO
        </span>
      </div>
    </header>
  );
}
