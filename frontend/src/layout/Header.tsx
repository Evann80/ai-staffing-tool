import { Link, useLocation } from "react-router";
import { demoDestination, type DemoRequest, type DemoRole } from "../roles";
import { SearchMenu } from "../pages/SearchMenu";
import type { Meta, User } from "../types";
import { formatDate } from "./format";
import { Avatar, BrandMark } from "./icons";

export type HeaderProps = {
  meta: Meta;
  roles: DemoRole[];
  current: DemoRole;
  onLeadChange: (id: number, path?: string) => void;
  requestLead?: User;
  openCount?: number;
};

const tones = { account_lead: "peach", staffing_manager: "lilac", leadership: "green" } as const;

export default function Header({ meta, roles, current, onLeadChange, openCount, requestLead }: HeaderProps) {
  const { pathname, search, state } = useLocation();
  const requestId = pathname.match(/^\/(?:requests|queue)\/(\d+)\/?$/)?.[1];
  const request: DemoRequest | undefined = requestId ? {
    id: requestId,
    ownerId: current.id === "account_lead" ? current.user?.user_id : requestLead?.user_id,
    source: current.id,
    search,
  } : current.id === "leadership" ? state?.request : undefined;
  const back = pathname === current.home ? current.home : current.home + search;
  return (
    <header className="border-b border-line bg-surface">
      <div className="mx-auto flex w-[92%] max-w-[1280px] flex-wrap items-center gap-x-4 gap-y-3 py-3">
        <Link to={current.home} className="flex items-center gap-2.5 text-[19px] font-bold tracking-[-0.045em]">
          <BrandMark /> {meta.app_name}
        </Link>
        <Link to={back} className="border-l border-line pl-4 text-sm text-muted hover:text-action sm:pl-5">
          {current.section}
          {current.id === "staffing_manager" && !requestId && openCount !== undefined && <span className="ml-2 font-mono text-xs">{openCount}</span>}
        </Link>
        <time dateTime={meta.today} className="ml-auto font-mono text-xs whitespace-nowrap text-muted max-sm:hidden">
          <span className="sr-only">As of </span>{formatDate(meta.today)}
        </time>
        <span className="rounded-md bg-[#fbf0d7] px-2 py-1 font-mono text-[11px] font-medium tracking-[0.07em] text-needs-info max-sm:ml-auto">
          DEMO
        </span>
        <nav aria-label="View as" className="grid w-full grid-cols-3 gap-0.5 rounded-xl bg-page p-1 text-[13px] sm:flex lg:w-auto">
          {roles.map((role) => {
            const { id, label, accounts } = role;
            const { person, to, requestId: targetId } = demoDestination(role, current.id, request);
            if (!person) return null;
            const selected = id === current.id;
            const lead = id === "account_lead";
            const title = targetId ? `View request #${targetId} as ${person.full_name}` : person.full_name;
            const style = "flex min-h-9 min-w-0 items-center gap-2 px-2 max-sm:text-center";
            const identity = (
              <>
                {selected && <span className="hidden sm:block"><Avatar small name={person.full_name} tone={tones[id]} /></span>}
                <span className="wrap-anywhere">
                  {person.full_name.split(" ")[0]}<span className="max-sm:hidden"> · </span>
                  <span className="max-sm:block max-sm:text-[11px]">{label}</span>
                </span>
              </>
            );
            return (
              <div key={id} className={`flex min-w-0 items-center justify-center rounded-lg sm:px-0.5 ${selected ? "bg-surface font-semibold shadow-sm ring-1 ring-line" : "text-muted hover:text-action"}`}>
                {lead && targetId ? (
                  <button type="button" className={style} title={title} onClick={() => onLeadChange(person.user_id, to)}>{identity}</button>
                ) : (
                  <Link to={to} title={title} aria-current={selected ? "page" : undefined} className={style}
                    state={id === "leadership" && requestId ? { request } : undefined}>{identity}</Link>
                )}
                {lead && accounts.length > 1 && (
                  <SearchMenu label="Account lead" placeholder="Switch account lead" value={String(person.user_id)}
                    title={`Switch account lead · ${person.full_name}`} avatars
                    options={accounts.map((account) => ({ value: String(account.user_id), label: account.full_name }))}
                    className="min-h-8 min-w-6 justify-center rounded-md hover:bg-action-tint hover:text-action"
                    onSelect={(value) => onLeadChange(Number(value))}>
                    <span className="sr-only">Switch account lead</span>
                  </SearchMenu>
                )}
              </div>
            );
          })}
        </nav>
      </div>
    </header>
  );
}
