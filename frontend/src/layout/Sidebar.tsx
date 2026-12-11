import { NavLink } from "react-router";
import type { NavItem } from "../roles";
import { NavIcon } from "./icons";

/** Left menu: the entries of the current role. NavLink highlights the page being shown. */
export default function Sidebar({ items }: { items: NavItem[] }) {
  return (
    <nav aria-label="Main" className="flex w-full flex-col gap-0.5 px-3 py-5 md:w-58 md:flex-none">
      {items.map((item) => (
        <NavLink
          key={item.path}
          to={item.path}
          end
          className={({ isActive }) =>
            isActive
              ? "flex items-center gap-2.5 rounded px-3 py-[9px] font-medium text-action bg-action-tint"
              : "flex items-center gap-2.5 rounded px-3 py-[9px] text-ink-soft hover:bg-line-soft"
          }
        >
          <NavIcon name={item.icon} />
          {item.label}
        </NavLink>
      ))}
    </nav>
  );
}
