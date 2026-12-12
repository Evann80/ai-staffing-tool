import { Link } from "react-router";
import type { DemoRole } from "../roles";
import type { Meta } from "../types";
import { formatDate } from "./format";
import { BrandMark } from "./icons";

export type HeaderProps = {
  meta: Meta;
  roles: DemoRole[];
  current: DemoRole;
  onLeadChange: (id: number) => void;
};

export default function Header({ meta, roles, current, onLeadChange }: HeaderProps) {
  return (
    <header className="flex flex-wrap items-center gap-x-5 gap-y-2.5 border-b border-line bg-surface px-4 py-2.5 sm:px-6">
      <div className="flex items-center gap-2.5">
        <BrandMark />
        <span className="text-[15px] font-semibold tracking-[-0.01em]">{meta.app_name}</span>
      </div>
      <time dateTime={meta.today} className="rounded border border-line px-2 py-[3px] font-mono text-[12px] text-muted">
        As of {formatDate(meta.today)}
      </time>

      <div className="flex flex-wrap items-center gap-2 max-sm:w-full md:ml-auto">
        <span id="view-as" className="text-xs text-muted">View as</span>
        <nav aria-labelledby="view-as" className="flex flex-wrap gap-0.5 rounded bg-line-soft p-[3px] text-[13px] max-sm:order-last max-sm:grid max-sm:w-full max-sm:grid-cols-3">
          {roles.map(({ id, label, user, accounts, home }) => {
            if (!user) return null;
            const selected = id === current.id;
            const canSwitchLead = id === "account_lead" && accounts.length > 1;
            return (
              <div
                key={id}
                className={`flex rounded-[3px] ${selected ? "bg-surface font-medium shadow-sm" : "text-muted hover:text-ink"}`}
              >
                <Link
                  to={home}
                  title={user.full_name}
                  aria-current={selected ? "true" : undefined}
                  className={`py-[7px] pl-3 max-sm:flex-1 max-sm:px-1 max-sm:text-center ${canSwitchLead ? "pr-1" : "pr-3"}`}
                >
                  {user.full_name.split(" ")[0]}<span className="max-sm:hidden"> · </span>
                  <span className="max-sm:block max-sm:text-[11px]">{label}</span>
                </Link>
                {canSwitchLead && (
                  <label className="relative grid w-6 place-items-center sm:w-7 rounded-r-[3px] hover:bg-action-tint focus-within:outline-2 focus-within:outline-action">
                    <svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true">
                      <path d="m2 4 4 4 4-4" />
                    </svg>
                    <select
                      aria-label="Switch account lead"
                      title="Switch account lead"
                      className="absolute inset-0 w-full cursor-pointer opacity-0"
                      value={user.user_id}
                      onChange={(event) => onLeadChange(Number(event.target.value))}
                    >
                      {accounts.map((account) => (
                        <option key={account.user_id} value={account.user_id}>{account.full_name}</option>
                      ))}
                    </select>
                  </label>
                )}
              </div>
            );
          })}
        </nav>
        <span className="rounded bg-needs-info-bg px-1.5 py-0.5 text-[11px] font-semibold tracking-[0.03em] text-needs-info">
          DEMO
        </span>
      </div>
    </header>
  );
}
