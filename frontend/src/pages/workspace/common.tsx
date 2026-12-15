import { useState } from "react";
import { textButton as link } from "../request/RequestUi";
import { api } from "../../api";
import type { RequestLine, Staffing } from "../../types";

export type Actions = {
  userId: number;
  save: (path: string, body: unknown, message: string) => Promise<boolean>;
};

export { AiBadge, card, primary, secondary } from "../request/RequestUi";
export { link };
export const heading = "text-lg font-semibold tracking-[-0.02em]";
export const smallHeading = "text-sm font-semibold text-muted";
export const table = "w-full text-left [&_th]:px-4 [&_th]:py-2 [&_th]:font-medium [&_td]:px-4 [&_td]:py-3 [&_tr]:border-b [&_tr]:border-line-soft [&_tbody_tr:last-child]:border-0";
export const tableHeader = "text-[13px] text-muted";

export function messageOf(error: unknown) {
  return error instanceof Error ? error.message : "Something went wrong. Please try again.";
}

// Manual actions can call a model. Keep them separate from reads of saved suggestions.
export function useDraft<T>(userId: number, path: string) {
  const [data, setData] = useState<T>();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function generate() {
    setLoading(true);
    setError("");
    setData(undefined);
    try {
      setData(await api<T>(userId, path, {}));
    } catch (error) {
      setError(messageOf(error));
    } finally {
      setLoading(false);
    }
  }

  return { data, error, loading, generate };
}

export function Failure({ error, retry }: { error: string; retry?: () => void }) {
  return (
    <div role="alert" className="rounded-xl border border-conflict-line bg-conflict-bg p-3 text-[13px] text-conflict">
      {error} {retry && <button className={link} onClick={retry}>Try again</button>}
    </div>
  );
}

export function label(value: string) {
  return value.charAt(0).toUpperCase() + value.slice(1).replaceAll("_", " ");
}

export const levels = ["None", "Working", "Advanced", "Expert"];

export function day(iso: string | null, year = false) {
  if (!iso) return "TBD";
  return new Date(iso.slice(0, 10)).toLocaleDateString("en-GB", {
    day: "numeric", month: "short", year: year ? "numeric" : undefined, timeZone: "UTC",
  });
}

export function period({ start_date, end_date }: Pick<RequestLine, "start_date" | "end_date">, year = false) {
  if (start_date && start_date === end_date) return day(start_date, year);
  const crossesYear = start_date?.slice(0, 4) !== end_date?.slice(0, 4);
  return `${day(start_date, crossesYear)} – ${day(end_date, crossesYear || year)}`;
}

export function volume(line: RequestLine) {
  if (line.start_date && line.start_date === line.end_date && line.fte === 0.125) {
    return `${line.headcount ?? "?"} × 1 hour`;
  }
  return `${line.headcount ?? "?"} × ${line.fte === 1 ? "1.0" : line.fte ?? "?"} FTE`;
}

export function coverage(staffing: Staffing) {
  if (staffing.state === "partially_staffed" && staffing.demand_fte_days != null) {
    return `${staffing.covered_fte_days} of ${staffing.demand_fte_days} FTE-days`;
  }
  if (staffing.seats_total == null) return "Headcount pending";
  return `${staffing.seats_filled} of ${staffing.seats_total} ${staffing.seats_total === 1 ? "seat" : "seats"}`;
}
