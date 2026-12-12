import { NavLink, useMatch } from "react-router";
import type { NavItem } from "../roles";
import { NavIcon } from "./icons";

type Props = {
  items: NavItem[];
  openCount?: number;
};

export default function Sidebar({ items, openCount }: Props) {
  const creating = useMatch("/requests/new");
  return (
    <nav aria-label="Main" className="flex flex-wrap gap-0.5 px-3 py-3 md:w-48 md:flex-none md:flex-col md:py-5 xl:w-[225px]">
      {items.map((item) => (
        <NavLink
          key={item.path}
          to={item.path}
          end={Boolean(creating)}
          className={({ isActive }) =>
            isActive
              ? "flex items-center gap-2.5 rounded px-3 py-[9px] font-medium text-action bg-action-tint"
              : "flex items-center gap-2.5 rounded px-3 py-[9px] text-ink-soft hover:bg-line-soft"
          }
        >
          <NavIcon name={item.icon} />
          {item.label}
          {item.icon === "queue" && openCount !== undefined && (
            <span className="ml-auto font-mono text-xs">{openCount}</span>
          )}
        </NavLink>
      ))}
    </nav>
  );
}
