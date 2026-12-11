import type { ReactNode } from "react";
import type { NavItem } from "../roles";

const PATHS: Record<NavItem["icon"], ReactNode> = {
  requests: (
    <>
      <rect x="2" y="2.5" width="12" height="11" rx="2" />
      <path d="M5 6h6M5 9h4" />
    </>
  ),
  new: <path d="M8 3v10M3 8h10" strokeLinecap="round" />,
  queue: <path d="M2.5 4h11M2.5 8h11M2.5 12h7" strokeLinecap="round" />,
  overview: <path d="M3 13V8M8 13V3M13 13v-7" strokeLinecap="round" />,
};

/** 16 px line icon for a menu entry, drawn in the current text colour. */
export function NavIcon({ name }: { name: NavItem["icon"] }) {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
      {PATHS[name]}
    </svg>
  );
}

/** The app's mark: five horizontal bands from yellow to red. Not the Mistral logo. */
export function BrandMark() {
  const bands = ["#FFD800", "#FFAF00", "#FF8205", "#FA500F", "#E10500"];
  return (
    <svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true">
      {bands.map((colour, index) => (
        <rect key={colour} y={index * 4.75} width="24" height="5" fill={colour} />
      ))}
    </svg>
  );
}
