import { useState } from "react";
import type { PeopleStaffed, ValuePerFte, UnfilledDemand, Kpis } from "../types";
import { countLabel, formatDate } from "../layout/format";
import LoadError from "../layout/LoadError";
import { useApi } from "../layout/useApi";

const euros = new Intl.NumberFormat("en-GB", {
  style: "currency",
  currency: "EUR",
  maximumFractionDigits: 0,
});
const fte = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 3 });

function monthLabel(iso: string) {
  return new Date(iso).toLocaleDateString("en-GB", { month: "long", year: "numeric", timeZone: "UTC" });
}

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
    <section className="flex flex-col gap-2.5 rounded-md border border-line bg-surface p-5">
      <h2 className="font-medium text-ink-soft">People staffed on customer contracts · {formatDate(asOf)}</h2>
      <div className="flex flex-wrap items-baseline gap-2.5">
        <span className="font-mono text-[40px] font-semibold tracking-[-0.02em]">{data.people}</span>
        <span className="text-muted">of {countLabel(data.total_people, "person", "people")}</span>
      </div>
      <div className="flex flex-col gap-1 font-mono text-[13px] text-ink-soft">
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
    <section className="flex min-w-0 flex-col gap-2.5 rounded-md border border-line bg-surface p-5">
      <h2 className="font-medium text-ink-soft">Contract value per staffed FTE · {month}</h2>
      <div className="flex flex-wrap items-baseline gap-2.5">
        <span className="font-mono text-[40px] font-semibold tracking-[-0.02em] wrap-anywhere">
          {data.eur_per_fte === null ? "—" : euros.format(data.eur_per_fte)}
        </span>
        <span className="text-muted">{data.eur_per_fte === null ? "No staffed FTE this month" : "per FTE"}</span>
      </div>
      <p className="font-mono text-[13px] text-ink-soft">
        {euros.format(data.value_eur_in_month)} of contract value in {month} · {fte.format(data.avg_fte)} FTE on average
      </p>
      <div className="rounded border border-line-soft bg-page px-3 py-2.5 text-[13px]">
        <h3 className="font-medium">{countLabel(contracts.length, "active contract")} with nobody staffed</h3>
        <ul className="max-h-40 space-y-1.5 overflow-y-auto font-mono not-empty:mt-1.5">
          {contracts.map((contract) => (
            <li key={contract.contract_id} className="flex flex-wrap justify-between gap-x-2">
              <span className="wrap-anywhere">{contract.customer_name} · {contract.contract_name}</span>
              <span>{euros.format(contract.value_eur)}</span>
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
  const regions = [...data.by_region].sort((a, b) => b.fte - a.fte);
  const maximum = regions[0]?.fte ?? 0;
  return (
    <section className="flex flex-col gap-3.5 rounded-md border border-line bg-surface p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <h2 className="font-medium text-ink-soft">Unfilled demand by region · {monthLabel(data.month)}</h2>
        <span className="text-[13px] text-muted">FTE still needed in the month after the “As of” date</span>
      </div>
      {regions.length === 0 && <p className="text-muted">No regional demand to display.</p>}
      <ul className="flex flex-col gap-2.5">
        {regions.map((region) => (
          <li key={region.region_code} className="grid grid-cols-[96px_1fr_auto] items-center gap-3 sm:grid-cols-[130px_1fr_64px]">
            <span className="font-medium">{region.name}</span>
            <div aria-hidden="true" className="h-[18px] rounded-r bg-[#f2f1e8]">
              <div
                className="h-full rounded-r-[3px] bg-brand"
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
        <span className="text-needs-info">
          {countLabel(data.lines_without_volume, "line")} excluded for missing dates or volume.
        </span>
        <Definition>
          For each non-cancelled request line, subtract confirmed assignments from the requested FTE-days, keeping at least zero. Sum by region and divide by weekdays in the month.
        </Definition>
      </div>
    </section>
  );
}

export default function DashboardPage({ userId, today }: { userId: number; today: string }) {
  const [asOf, setAsOf] = useState(today);
  const [month, setMonth] = useState(today.slice(0, 7));
  // The value KPI takes a full date. The API derives the demand month from as_of.
  const path = asOf && /^\d{4}-(0[1-9]|1[0-2])$/.test(month)
    ? `/kpis?as_of=${asOf}&month=${month}-01`
    : null;
  const { data, loading, error, retry } = useApi<Kpis>(userId, path);

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-[24px] font-semibold tracking-[-0.02em]">Staffing overview</h1>
          <p className="mt-1 text-muted">Confirmed assignments only. Weekdays, Monday to Friday.</p>
        </div>
        <div className="flex flex-wrap gap-2.5">
          <label className="flex flex-col gap-1 text-[12px] font-medium text-muted">
            As of
            <input
              type="date"
              className="min-h-[38px] rounded border border-input bg-surface px-2.5 text-[13px] font-normal text-ink"
              value={asOf}
              onChange={(event) => setAsOf(event.target.value)}
            />
          </label>
          <label className="flex flex-col gap-1 text-[12px] font-medium text-muted">
            Value month
            <input
              type="month"
              placeholder="YYYY-MM"
              className="min-h-[38px] rounded border border-input bg-surface px-2.5 text-[13px] font-normal text-ink"
              value={month}
              onChange={(event) => setMonth(event.target.value)}
            />
          </label>
        </div>
      </div>
      {!path ? (
        <p role="status" className="text-needs-info">Choose a valid date and value month.</p>
      ) : loading ? (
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
