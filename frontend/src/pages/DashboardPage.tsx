import { Link, useLocation } from "react-router";
import type { PeopleStaffed, ValuePerFte, UnfilledDemand, Kpis } from "../types";
import { countLabel, formatDate } from "../layout/format";
import LoadError from "../layout/LoadError";
import { useApi } from "../layout/useApi";
import CalendarFilter from "./CalendarFilter";
import { monthLabel } from "./calendar";

const euros = new Intl.NumberFormat("en-GB", {
  style: "currency",
  currency: "EUR",
  maximumFractionDigits: 0,
});
const fte = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 3 });

function Definition({ children }: { children: string }) {
  return (
    <details className="mt-auto max-w-[520px] text-[13px] text-muted">
      <summary className="cursor-pointer text-action hover:text-action-hover">How is this computed?</summary>
      <p className="mt-1.5">{children}</p>
    </details>
  );
}

function PeopleCard({ data, asOf }: { data: PeopleStaffed; asOf: string }) {
  return (
    <section className="flex flex-col gap-2.5 surface p-5 sm:p-6">
      <h2 className="text-lg font-semibold tracking-[-0.02em]">People staffed on customer contracts · {formatDate(asOf)}</h2>
      <div className="flex flex-wrap items-baseline gap-2.5">
        <span className="font-mono text-[36px] font-medium tracking-[-0.02em]">{data.people}</span>
        <span className="text-muted">of {countLabel(data.total_people, "person", "people")}</span>
      </div>
      <div className="flex flex-col gap-1 text-sm text-ink-soft">
        <span>{fte.format(data.fte)} FTE allocated on {countLabel(data.contracts, "contract")}</span>
        <span className="text-muted">
          Pre-sales counted separately · {countLabel(data.presales_people, "person", "people")} · {fte.format(data.presales_fte)} FTE
        </span>
      </div>
      <Definition>
        {`Each person counts once if they have a confirmed assignment on ${formatDate(asOf)} for a request tied to a contract.`}
      </Definition>
    </section>
  );
}

function ValueCard({ data }: { data: ValuePerFte }) {
  const month = monthLabel(data.month);
  const contracts = data.unstaffed_contracts;
  return (
    <section className="flex min-w-0 flex-col gap-2.5 surface p-5 sm:p-6">
      <h2 className="text-lg font-semibold tracking-[-0.02em]">Contract value per staffed FTE · {month}</h2>
      <div className="flex flex-wrap items-baseline gap-2.5">
        <span className="font-mono text-[36px] font-medium tracking-[-0.02em] wrap-anywhere">
          {data.eur_per_fte === null ? "—" : euros.format(data.eur_per_fte)}
        </span>
        <span className="text-muted">{data.eur_per_fte === null ? "No staffed FTE this month" : "per FTE"}</span>
      </div>
      <p className="text-sm text-ink-soft">
        {euros.format(data.value_eur_in_month)} of contract value in {month} · {fte.format(data.avg_fte)} FTE on average
      </p>
      <div className="rounded-lg border border-line-soft bg-page px-3 py-2.5 text-[13px]">
        <h3 className="font-medium">{countLabel(contracts.length, "active contract")} with nobody staffed</h3>
        <ul className="max-h-40 space-y-1.5 overflow-y-auto not-empty:mt-1.5">
          {contracts.map((contract) => (
            <li key={contract.contract_id} className="flex flex-wrap justify-between gap-x-2">
              <span className="wrap-anywhere">{contract.customer_name} · {contract.contract_name}</span>
              <span className="font-mono">{euros.format(contract.value_eur)}</span>
            </li>
          ))}
        </ul>
      </div>
      <Definition>
        {`Each active contract contributes the share of its value corresponding to its weekdays in ${month}. The total is divided by the average FTE on those contracts for the month.`}
      </Definition>
    </section>
  );
}

function DemandCard({ data }: { data: UnfilledDemand }) {
  const regions = data.by_region;
  const maximum = regions[0]?.fte ?? 0;
  return (
    <section className="flex flex-col gap-3.5 surface p-5 sm:p-6">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <h2 className="text-lg font-semibold tracking-[-0.02em]">Unfilled demand by region · {monthLabel(data.month)}</h2>
        <span className="text-[13px] text-muted">FTE still needed in the month after the “As of” date</span>
      </div>
      {regions.length === 0 && <p className="text-muted">No regional demand to display.</p>}
      <ul className="flex flex-col gap-2.5">
        {regions.map((region) => (
          <li key={region.region_code} className="grid grid-cols-[96px_1fr_auto] items-center gap-3 sm:grid-cols-[130px_1fr_64px]">
            <span className="font-medium">{region.name}</span>
            <div aria-hidden="true" className="h-3 rounded-full bg-page">
              <div
                className="h-full rounded-full bg-brand"
                style={{ width: maximum > 0 ? `${100 * region.fte / maximum}%` : "0%" }}
              />
            </div>
            <span className="text-right font-mono">
              {fte.format(region.fte)}<span className="sr-only"> FTE</span>
            </span>
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap items-baseline justify-between gap-3 text-[13px]">
        <div className="flex flex-wrap gap-x-5 gap-y-1">
          <span>
            <span className="font-mono font-medium">{fte.format(data.fte_without_region)} FTE</span> with no region specified
          </span>
          <span className="text-needs-info">
            {countLabel(data.lines_without_volume, "line")} excluded for missing dates or volume (all months).
          </span>
        </div>
        <Definition>
          For each active line, subtract confirmed assignments from demand each weekday, keeping at least zero. Sum by region and divide by weekdays in the month. Lines without a region use the same calculation and appear separately.
        </Definition>
      </div>
    </section>
  );
}

export type ReportPeriod = { asOf: string; month: string };
type Props = {
  userId: number;
  today: string;
  period?: ReportPeriod;
  setPeriod: (period?: ReportPeriod) => void;
};

export default function DashboardPage({ userId, today, period, setPeriod }: Props) {
  const previous = useLocation().state?.fromRequest;
  const requestId = previous?.match(/^\/(?:queue|requests)\/(\d+)/)?.[1];
  const currentMonth = today.slice(0, 7) + "-01";
  const { asOf, month } = period ?? { asOf: today, month: currentMonth };
  // The value month is independent. The API derives the demand month from as_of.
  const path = `/kpis?as_of=${asOf}&month=${month}`;
  const { data, loading, error, retry } = useApi<Kpis>(userId, path);

  return (
    <div className="flex flex-col gap-5">
      {requestId && (
        <Link to={previous} className="self-start text-sm text-muted hover:text-action">← Back to request #{requestId}</Link>
      )}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="page-title">Staffing overview</h1>
          <div className="mt-2 flex flex-wrap items-baseline gap-x-3 gap-y-1">
            <p className="text-muted">Confirmed assignments only. Weekdays, Monday to Friday.</p>
            {(asOf !== today || month !== currentMonth) && (
              <button type="button" className="text-action-link" onClick={() => setPeriod()}>Reset dates</button>
            )}
          </div>
        </div>
        <div className="grid w-full gap-2.5 sm:w-auto sm:grid-cols-[auto_auto]">
          <CalendarFilter kind="day" value={asOf} onChange={(asOf) => setPeriod({ asOf, month })} />
          <CalendarFilter kind="month" value={month} onChange={(month) => setPeriod({ asOf, month })} />
        </div>
      </div>
      {loading ? (
        <p role="status" className="text-muted">Loading staffing figures…</p>
      ) : error ? (
        <LoadError message={error} retry={retry} />
      ) : data && (
        <div className="flex flex-col gap-4">
          <div className="grid gap-4 lg:grid-cols-2">
            <PeopleCard data={data.people_staffed} asOf={data.as_of} />
            <ValueCard data={data.value_per_fte} />
          </div>
          <DemandCard data={data.unfilled_demand} />
          <p className="text-[12px] text-muted">
            National public holidays only · Part-time is an average with no weekday pattern · All values in EUR · Contract value spread linearly
          </p>
        </div>
      )}
    </div>
  );
}
