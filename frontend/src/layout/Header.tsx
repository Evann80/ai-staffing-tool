import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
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

  const trackRef = useRef<HTMLElement>(null);
  const itemsRef = useRef<Map<string, HTMLDivElement>>(new Map());
  const readyRef = useRef(false);
  const [slider, setSlider] = useState({ left: 0, top: 0, width: 0, height: 0, ready: false });

  const measure = useCallback(() => {
    const active = itemsRef.current.get(current.id);
    if (!active) return;
    setSlider({
      left: active.offsetLeft,
      top: active.offsetTop,
      width: active.offsetWidth,
      height: active.offsetHeight,
      ready: readyRef.current,
    });
    readyRef.current = true;
  }, [current.id]);

  useLayoutEffect(() => {
    measure();
  }, [measure, roles]);

  useEffect(() => {
    const el = trackRef.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => measure());
    observer.observe(el);
    return () => observer.disconnect();
  }, [measure]);

  return (
    <header className="sticky top-0 z-30 border-b border-line bg-surface/95 backdrop-blur-sm">
      <div className="mx-auto flex w-[92%] max-w-[1280px] flex-wrap items-center gap-x-4 gap-y-2.5 py-2.5">
        <Link to={current.home} className="flex items-center gap-2.5 text-[18px] font-bold tracking-[-0.04em]">
          <BrandMark /> {meta.app_name}
        </Link>
        <Link to={back} className="border-l border-line pl-4 text-sm text-muted hover:text-action sm:pl-5">
          {current.section}
          {current.id === "staffing_manager" && !requestId && openCount !== undefined && (
            <span className="ml-2 font-mono text-xs">{openCount}</span>
          )}
        </Link>

        <div className="ml-auto flex flex-wrap items-center gap-2.5">
          <time dateTime={meta.today} className="hidden items-center gap-1.5 rounded-md bg-page px-2.5 py-1 font-mono text-xs whitespace-nowrap text-muted md:inline-flex">
            <span className="opacity-70">As of</span>
            <strong className="font-medium text-ink-soft">{formatDate(meta.today)}</strong>
          </time>
          <span className="rounded-md bg-needs-info-bg px-2 py-1 font-mono text-[11px] font-semibold tracking-[0.06em] text-needs-info">
            DEMO
          </span>
          <nav ref={trackRef} aria-label="View as" className="st-pill-track grid w-full grid-cols-3 gap-0.5 rounded-xl bg-page p-1 text-[13px] sm:flex lg:w-auto">
            <span
              aria-hidden="true"
              className="st-pill-slider bg-surface shadow-xs ring-1 ring-line"
              style={{
                width: slider.width,
                height: slider.height,
                transform: `translate(${slider.left}px, ${slider.top}px)`,
                opacity: slider.width > 0 ? 1 : 0,
                transition: slider.ready ? undefined : "none",
              }}
            />
            {roles.map((role) => {
              const { id, label, accounts } = role;
              const { person, to, requestId: targetId } = demoDestination(role, current.id, request);
              if (!person) return null;
              const selected = id === current.id;
              const lead = id === "account_lead";
              const title = targetId ? `View request #${targetId} as ${person.full_name}` : person.full_name;
              const style = "flex min-h-8 min-w-0 items-center gap-1.5 px-2.5 py-1 max-sm:text-center";
              const identity = (
                <>
                  <span className={`hidden transition-opacity duration-200 sm:block ${selected ? "opacity-100" : "opacity-55"}`}>
                    <Avatar small name={person.full_name} tone={tones[id]} />
                  </span>
                  <span className="wrap-anywhere">
                    {person.full_name.split(" ")[0]}<span className="max-sm:hidden"> · </span>
                    <span className="max-sm:block max-sm:text-[11px]">{label}</span>
                  </span>
                </>
              );
              return (
                <div
                  key={id}
                  ref={(node) => {
                    if (node) itemsRef.current.set(id, node);
                    else itemsRef.current.delete(id);
                  }}
                  className={`relative z-10 flex min-w-0 items-center justify-center rounded-lg transition-colors ${selected ? "font-semibold text-ink" : "text-muted hover:text-ink"}`}
                >
                  {lead && targetId ? (
                    <button type="button" className={style} title={title} onClick={() => onLeadChange(person.user_id, to)}>{identity}</button>
                  ) : (
                    <Link to={to} title={title} aria-current={selected ? "page" : undefined} className={style}
                      state={id === "leadership" && requestId ? { request } : undefined}>{identity}</Link>
                  )}
                  {lead && accounts.length > 1 && (
                    <SearchMenu
                      label="Account lead"
                      placeholder="Switch account lead"
                      value={String(person.user_id)}
                      title={`Switch account lead · ${person.full_name}`}
                      avatars
                      options={accounts.map((account) => ({ value: String(account.user_id), label: account.full_name }))}
                      className="min-h-7 min-w-6 justify-center rounded-md border-0 bg-transparent px-1 hover:bg-action-tint hover:text-action"
                      onSelect={(value) => onLeadChange(Number(value))}
                    >
                      <span className="sr-only">Switch account lead</span>
                    </SearchMenu>
                  )}
                </div>
              );
            })}
          </nav>
        </div>
      </div>
    </header>
  );
}
