import { useState } from "react";
import { api } from "../api";
import { Collapse } from "../layout/Controls";
import { CopilotPanel } from "../layout/CopilotPanel";
import { countLabel, formatDate } from "../layout/format";
import LoadError from "../layout/LoadError";
import { useApi } from "../layout/useApi";
import type { Kpis, LeadershipAskOut, PeopleStaffed, SuggestedPeriod, UnfilledDemand, ValuePerFte } from "../types";
import { monthLabel } from "./calendar";
import CalendarFilter from "./CalendarFilter";

const euros = new Intl.NumberFormat("en-GB", {
  style: "currency",
  currency: "EUR",
  maximumFractionDigits: 0,
});
const fteOne = new Intl.NumberFormat("en-GB", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const fteExact = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 3 });

function previousMonthStart(monthIso: string) {
  const [y, m] = monthIso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 2, 1)).toISOString().slice(0, 10);
}

function Definition({ children }: { children: string }) {
  return (
    <details className="mt-auto max-w-[520px] text-xs text-muted">
      <summary className="cursor-pointer font-semibold text-action hover:text-action-hover">How is this computed?</summary>
      <p className="mt-1.5 leading-relaxed">{children}</p>
    </details>
  );
}

function PeopleCard({ data, asOf }: { data: PeopleStaffed; asOf: string }) {
  const pct = data.total_people > 0 ? Math.round((data.people / data.total_people) * 100) : 0;
  const presalesPct = data.total_people > 0 ? Math.min(100 - pct, (data.presales_people / data.total_people) * 100) : 0;

  return (
    <section className="surface flex flex-col gap-3 p-5 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h2 className="text-base font-semibold tracking-tight">People staffed on customer contracts</h2>
        <span className="rounded-md bg-ready-bg px-2 py-0.5 font-mono text-[11px] font-medium text-ready">
          As of {formatDate(asOf)}
        </span>
      </div>

      <div className="flex flex-wrap items-baseline gap-3">
        <span className="font-mono text-4xl font-medium tracking-[-0.02em]">{data.people}</span>
        <span className="text-sm text-muted">of {countLabel(data.total_people, "person", "people")}</span>
        <span className="rounded-full bg-confirmed-bg px-2.5 py-0.5 font-mono text-xs font-semibold text-confirmed">
          {pct}% allocated
        </span>
      </div>

      <div className="space-y-1.5">
        <div aria-hidden="true" className="flex h-2.5 overflow-hidden rounded-full bg-subtle">
          <span className="bg-brand transition-all duration-500" style={{ width: `${pct}%` }} />
          {presalesPct > 0 && <span className="bg-ready transition-all duration-500" style={{ width: `${Math.max(1.5, presalesPct)}%` }} />}
        </div>
        <div className="flex flex-wrap justify-between gap-2 text-xs text-ink-soft">
          <span><strong>{fteExact.format(data.fte)} FTE</strong> across {countLabel(data.contracts, "contract")}</span>
          <span className="text-muted">
            Pre-sales (separate): {countLabel(data.presales_people, "person", "people")} · {fteExact.format(data.presales_fte)} FTE
          </span>
        </div>
      </div>

      <Definition>
        {`Each person counts once if they have a confirmed booking on ${formatDate(asOf)} for a request tied to a delivery contract.`}
      </Definition>
    </section>
  );
}

function ValueCard({ data }: { data: ValuePerFte }) {
  const month = monthLabel(data.month);
  const contracts = data.unstaffed_contracts;
  const hasUnstaffed = contracts.length > 0;
  return (
    <section className="surface flex min-w-0 flex-col gap-3 p-5 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h2 className="text-base font-semibold tracking-tight">Contract value per staffed FTE</h2>
        <span className="rounded-md bg-proposed-bg px-2 py-0.5 font-mono text-[11px] font-medium text-proposed">
          Value month · {month}
        </span>
      </div>

      <div className="flex flex-wrap items-baseline gap-2.5">
        <span className="font-mono text-4xl font-medium tracking-[-0.02em] wrap-anywhere">
          {data.eur_per_fte === null ? "—" : euros.format(data.eur_per_fte)}
        </span>
        <span className="text-sm text-muted">{data.eur_per_fte === null ? "No staffed FTE this month" : "per FTE"}</span>
      </div>

      <p className="text-xs text-ink-soft">
        <strong>{euros.format(data.value_eur_in_month)}</strong> linear contract value in {month} ÷ <strong>{fteOne.format(data.avg_fte)}</strong> avg staffed FTE
      </p>

      <div className={`rounded-xl border px-3.5 py-2.5 text-xs ${
        hasUnstaffed ? "border-[#f2cc5a] bg-[#fffaeb]" : "border-line-soft bg-page"
      }`}>
        <h3 className={`font-semibold ${hasUnstaffed ? "text-needs-info" : "text-ink-soft"}`}>
          {hasUnstaffed
            ? `⚠ ${countLabel(contracts.length, "active contract")} with nobody staffed`
            : "✓ 0 active contracts with nobody staffed"}
        </h3>
        {hasUnstaffed && (
          <ul className="mt-1.5 max-h-36 space-y-1 overflow-y-auto">
            {contracts.map((contract) => (
              <li key={contract.contract_id} className="flex flex-wrap justify-between gap-x-2">
                <span className="wrap-anywhere text-ink">{contract.customer_name} · {contract.contract_name}</span>
                <span className="font-mono font-medium">{euros.format(contract.value_eur)}</span>
              </li>
            ))}
          </ul>
        )}
      </div>

      <Definition>
        {`Each active contract contributes the share of its value proportional to its weekdays in ${month}, divided by average staffed FTE on those contracts.`}
      </Definition>
    </section>
  );
}

function DemandCard({ data }: { data: UnfilledDemand }) {
  const regions = data.by_region;
  const maximum = regions[0]?.fte ?? 0;
  const [expanded, setExpanded] = useState<string | null>(regions[0]?.drivers?.length ? regions[0].region_code : null);

  return (
    <section className="surface flex flex-col gap-4 p-5 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="text-base font-semibold tracking-tight">Unfilled demand by region</h2>
          <p className="mt-0.5 text-xs text-muted">Click any region with open demand to inspect the underlying requests.</p>
        </div>
        <span className="rounded-md bg-action-tint px-2.5 py-1 font-mono text-[11px] font-medium text-action">
          Next month after As of · {monthLabel(data.month)}
        </span>
      </div>

      {regions.length === 0 && <p className="text-sm text-muted">No regional demand to display.</p>}

      <div className="space-y-1.5">
        {regions.map((region) => {
          const drivers = region.drivers ?? [];
          const expandable = drivers.length > 0;
          const isOpen = expandable && expanded === region.region_code;
          return (
            <div
              key={region.region_code}
              className={`overflow-hidden rounded-xl border transition-colors duration-200 ${
                isOpen ? "border-[#d8cbb8] bg-[#fffdf9]" : "border-transparent"
              }`}
            >
              <button
                type="button"
                disabled={!expandable}
                aria-expanded={expandable ? isOpen : undefined}
                onClick={() => expandable && setExpanded(isOpen ? null : region.region_code)}
                className={`grid w-full grid-cols-[120px_1fr_76px] items-center gap-3 rounded-xl px-3 py-2.5 text-left sm:grid-cols-[140px_1fr_84px] ${
                  expandable ? "hover:bg-page" : "cursor-default opacity-80"
                }`}
              >
                <span className="flex items-center gap-2 text-sm font-semibold">
                  {expandable ? (
                    <span className={`st-chevron text-[11px] text-muted ${isOpen ? "is-open" : ""}`} aria-hidden="true">▸</span>
                  ) : (
                    <span className="inline-block w-2.5" aria-hidden="true" />
                  )}
                  <span className="truncate">{region.name}</span>
                </span>
                <div aria-hidden="true" className="h-2.5 overflow-hidden rounded-full bg-subtle">
                  <div
                    className="h-full rounded-full bg-brand transition-all duration-500"
                    style={{ width: maximum > 0 ? `${(100 * region.fte) / maximum}%` : "0%" }}
                  />
                </div>
                <span className="text-right font-mono text-sm font-semibold" title={`Exact: ${fteExact.format(region.fte)} FTE`}>
                  {fteOne.format(region.fte)} <span className="text-xs font-normal text-muted">FTE</span>
                </span>
              </button>

              {expandable && (
                <Collapse open={isOpen}>
                  <div className="space-y-1.5 border-t border-line-soft px-4 pt-2 pb-3 text-xs">
                    <div className="flex justify-between font-mono text-[10px] uppercase tracking-wider text-muted">
                      <span>Open requests in {region.name} · {monthLabel(data.month)}</span>
                      <span>Exact: {fteExact.format(region.fte)} FTE</span>
                    </div>
                    {drivers.map((driver) => (
                      <div key={driver.request_id} className="flex flex-wrap items-center justify-between gap-2 py-1">
                        <span className="font-medium text-ink">
                          {driver.customer_name} <span className="text-muted">·</span> {driver.title}
                        </span>
                        <span className="font-mono font-medium" title={`${fteExact.format(driver.fte)} FTE`}>
                          {fteOne.format(driver.fte)} FTE
                        </span>
                      </div>
                    ))}
                  </div>
                </Collapse>
              )}
            </div>
          );
        })}
      </div>

      <div className="flex flex-wrap items-baseline justify-between gap-3 border-t border-line-soft pt-3 text-xs">
        <div className="flex flex-wrap gap-x-5 gap-y-1">
          <span>
            <strong className="font-mono font-medium">{fteOne.format(data.fte_without_region)} FTE</strong> with no region specified
          </span>
          <span className="text-needs-info">
            ⓘ {countLabel(data.lines_without_volume, "incomplete line")} excluded (missing dates or volume, all months)
          </span>
        </div>
        <Definition>
          For each active line, subtract confirmed bookings from demand each weekday, keeping at least zero. Sum by region and divide by weekdays in the month.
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
  const currentMonth = today.slice(0, 7) + "-01";
  const { asOf, month } = period ?? { asOf: today, month: currentMonth };
  const path = `/kpis?as_of=${asOf}&month=${month}`;
  const { data, loading, error, retry } = useApi<Kpis>(userId, path);

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="page-title">Staffing overview</h1>
          <div className="mt-1.5 flex flex-wrap items-baseline gap-x-3 gap-y-1">
            <p className="text-sm text-muted">Confirmed bookings only · Weekdays, Monday to Friday.</p>
            {(asOf !== today || month !== currentMonth) && (
              <button type="button" className="text-action-link text-xs" onClick={() => setPeriod()}>Reset dates</button>
            )}
          </div>
        </div>
        <div className="grid w-full gap-2.5 sm:w-auto sm:grid-cols-[auto_auto]">
          <CalendarFilter kind="day" value={asOf} onChange={(next) => setPeriod({ asOf: next, month })} />
          <CalendarFilter kind="month" value={month} onChange={(next) => setPeriod({ asOf, month: next })} />
        </div>
      </div>

      {loading ? (
        <p role="status" className="text-sm text-muted">Loading staffing figures…</p>
      ) : error ? (
        <LoadError message={error} retry={retry} />
      ) : data && (
        <div className="flex flex-col gap-4">
          <CopilotPanel<SuggestedPeriod | null | undefined>
            key={userId}
            title="Ask Orchestral about staffing KPIs"
            subtitle="Compare periods, cross-check utilization vs unfilled demand, or break down shortages by skill or customer."
            placeholder="Ask a question in English or French…"
            toolLabel="KPI tool"
            loadingLabel="Querying staffing KPI views with Mistral…"
            tone="accent"
            suggestions={[
              "Compare unfilled demand across the next 3 months by region",
              "Which required skills drive the biggest shortage next month?",
              "Which region is most saturated today vs open demand next month?",
            ]}
            ask={async (messages) => {
              const res = await api<LeadershipAskOut>(userId, "/kpis/ask", {
                as_of: asOf,
                month,
                messages,
              });
              return { answer: res.answer, tools_used: res.tools_used, ai: res.ai, extra: res.suggested_period };
            }}
            renderActions={(turn) => {
              const target = turn.extra;
              if (!target) return null;
              const toolNames = new Set((turn.tools ?? []).map((t) => t.name));
              const usedValue = toolNames.has("get_contract_value_metrics");
              const usedDemand = toolNames.has("get_unfilled_demand");
              const usedDay = toolNames.has("get_headcount_snapshot") || toolNames.has("get_utilization_by_region");

              // Demand card follows the month after `as_of`, while Value card follows `month`.
              if (usedDemand && !usedValue && !usedDay) {
                if (target.month === data.unfilled_demand.month) return null;
                const nextAsOf = previousMonthStart(target.month);
                return (
                  <div className="pt-0.5">
                    <button
                      type="button"
                      onClick={() => setPeriod({ asOf: nextAsOf, month })}
                      className="btn btn-secondary min-h-0 px-3 py-1 text-xs text-action"
                    >
                      Show {monthLabel(target.month)} unfilled demand on dashboard →
                    </button>
                  </div>
                );
              }

              const nextAsOf = usedDay ? target.as_of : asOf;
              const nextMonth = usedValue ? target.month : month;
              if (nextAsOf === asOf && nextMonth === month) return null;
              const parts: string[] = [];
              if (nextAsOf !== asOf) parts.push(`As of ${formatDate(nextAsOf)}`);
              if (nextMonth !== month) parts.push(`Value month · ${monthLabel(nextMonth)}`);
              return (
                <div className="pt-0.5">
                  <button
                    type="button"
                    onClick={() => setPeriod({ asOf: nextAsOf, month: nextMonth })}
                    className="btn btn-secondary min-h-0 px-3 py-1 text-xs text-action"
                  >
                    View {parts.join(" · ")} on dashboard →
                  </button>
                </div>
              );
            }}
          />
          <div className="grid gap-4 lg:grid-cols-2">
            <PeopleCard data={data.people_staffed} asOf={data.as_of} />
            <ValueCard data={data.value_per_fte} />
          </div>
          <DemandCard data={data.unfilled_demand} />
          <p className="text-xs text-muted">
            National public holidays only · Part-time is an average with no weekday pattern · All values in EUR · Contract value spread linearly
          </p>
        </div>
      )}
    </div>
  );
}
