import { Link, useLocation } from "react-router";
import type { DemoRole } from "../roles";
import type { Meta } from "../types";
import { formatDate } from "./format";
import { Avatar, BrandMark } from "./icons";

export type HeaderProps = {
  meta: Meta;
  roles: DemoRole[];
  current: DemoRole;
  onLeadChange: (id: number) => void;
  openCount?: number;
};

const tones = { account_lead: "peach", staffing_manager: "lilac", leadership: "green" } as const;

export default function Header({ meta, roles, current, onLeadChange, openCount }: HeaderProps) {
  const { pathname, search } = useLocation();
  const back = pathname === current.home ? current.home : current.home + search;
  return (
    <header className="border-b border-line bg-surface">
      <div className="mx-auto flex w-[92%] max-w-[1280px] flex-wrap items-center gap-x-4 gap-y-3 py-3">
        <Link to={current.home} className="flex items-center gap-2.5 text-[19px] font-bold tracking-[-0.045em]">
          <BrandMark /> {meta.app_name}
        </Link>
        <Link to={back} className="border-l border-line pl-4 text-sm text-muted hover:text-action sm:pl-5">
          {current.section}
          {current.id === "staffing_manager" && openCount !== undefined && <span className="ml-2 font-mono text-xs">{openCount}</span>}
        </Link>
        <time dateTime={meta.today} className="ml-auto font-mono text-xs whitespace-nowrap text-muted max-sm:hidden">
          <span className="sr-only">As of </span>{formatDate(meta.today)}
        </time>
        <span className="rounded-md bg-[#fbf0d7] px-2 py-1 font-mono text-[11px] font-medium tracking-[0.07em] text-needs-info max-sm:ml-auto">
          DEMO
        </span>
        <nav aria-label="View as" className="grid w-full grid-cols-3 gap-1 text-[13px] sm:flex sm:gap-3 lg:w-auto">
          {roles.map(({ id, label, user, accounts, home }) => {
            if (!user) return null;
            const selected = id === current.id;
            return (
              <div key={id} className={`flex min-w-0 items-center rounded-lg max-sm:justify-center ${selected ? "font-semibold max-sm:bg-action-tint" : "text-muted hover:text-action"}`}>
                <Link to={home} title={user.full_name} aria-current={selected ? "true" : undefined}
                  className="flex min-h-9 min-w-0 items-center gap-2 max-sm:text-center">
                  {selected && <span className="hidden sm:block"><Avatar small name={user.full_name} tone={tones[id]} /></span>}
                  <span className="wrap-anywhere">
                    {user.full_name.split(" ")[0]}<span className="max-sm:hidden"> · </span>
                    <span className="max-sm:block max-sm:text-[11px]">{label}</span>
                  </span>
                </Link>
                {id === "account_lead" && accounts.length > 1 && (
                  <label className="relative grid size-6 shrink-0 place-items-center rounded-md hover:bg-action-tint focus-within:outline-2 focus-within:outline-action">
                    <svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true">
                      <path d="m2 4 4 4 4-4" />
                    </svg>
                    <select aria-label="Switch account lead" title="Switch account lead"
                      className="absolute inset-0 w-full opacity-0" value={user.user_id}
                      onChange={(event) => onLeadChange(Number(event.target.value))}>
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
      </div>
    </header>
  );
}
