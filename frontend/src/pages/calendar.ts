export type CalendarKind = "day" | "month";

const fullMonth = new Intl.DateTimeFormat("en-GB", { month: "long", year: "numeric", timeZone: "UTC" });
const shortMonth = new Intl.DateTimeFormat("en-GB", { month: "short", timeZone: "UTC" });

export function monthLabel(iso: string) {
  return fullMonth.format(new Date(iso));
}

/** Reject dates that JavaScript would silently roll into the next month. */
export function validDay(iso: string) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(iso) || iso.startsWith("0000")) return false;
  const date = new Date(iso);
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === iso;
}

// API values are calendar dates. Use UTC throughout so daylight saving never moves a cell.
function daysInMonth(date: Date) {
  const end = new Date(date);
  end.setUTCMonth(end.getUTCMonth() + 1, 0);
  return end.getUTCDate();
}

export function calendarPage(kind: CalendarKind, cursor: string) {
  const first = new Date(cursor);
  first.setUTCDate(1);
  const monthly = kind === "month";
  if (monthly) first.setUTCMonth(0);
  const cells = Array.from({ length: monthly ? 12 : daysInMonth(first) }, (_, index) => {
    const date = new Date(first);
    if (monthly) date.setUTCMonth(index);
    else date.setUTCDate(index + 1);
    return {
      iso: date.toISOString().slice(0, 10),
      label: monthly ? shortMonth.format(date) : String(index + 1),
    };
  });
  return {
    title: monthly ? cursor.slice(0, 4) : monthLabel(cursor),
    firstColumn: monthly ? 1 : first.getUTCDay() || 7, // Monday first
    cells,
  };
}

export function moveCursor(kind: CalendarKind, cursor: string, key: string) {
  const date = new Date(cursor);
  const monthly = kind === "month";
  const columns = monthly ? 3 : 7;
  if (key === "PageUp" || key === "PageDown") {
    const step = monthly ? 12 : 1;
    const day = date.getUTCDate();
    // Keep the 31st from overflowing into March when paging through February.
    date.setUTCMonth(date.getUTCMonth() + (key === "PageUp" ? -step : step), 1);
    date.setUTCDate(Math.min(day, daysInMonth(date)));
  } else {
    let step;
    switch (key) {
      case "ArrowLeft": step = -1; break;
      case "ArrowRight": step = 1; break;
      case "ArrowUp": step = -columns; break;
      case "ArrowDown": step = columns; break;
      default: return null;
    }
    if (monthly) date.setUTCMonth(date.getUTCMonth() + step);
    else date.setUTCDate(date.getUTCDate() + step);
  }
  return date.toISOString().slice(0, 10);
}
