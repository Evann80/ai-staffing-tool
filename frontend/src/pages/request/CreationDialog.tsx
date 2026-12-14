import { useState, type FormEvent } from "react";
import { api } from "../../api";
import { useApi } from "../../layout/useApi";
import type { Contract, Country, Customer, NewContractIn, NewCustomerIn } from "../../types";
import { DateField } from "../CalendarFilter";
import { SearchMenu } from "../SearchMenu";
import { errorMessage, input, label, LoadError, primary, secondary } from "./RequestUi";

type Props = {
  userId: number;
  onCreated: (id: number) => void;
  onClose: () => void;
} & (
  | { kind: "contract"; customer: Customer }
  | { kind: "customer" }
);

export default function CreationDialog(props: Props) {
  const { kind, userId, onCreated, onClose } = props;
  const countries = useApi<Country[]>(userId, kind === "customer" ? "/countries" : null);
  const [countryCode, setCountryCode] = useState("");
  const [startDate, setStartDate] = useState<string | null>(null);
  const [endDate, setEndDate] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const canSave = !saving && (
    kind === "contract"
      ? Boolean(startDate && endDate)
      : Boolean(countries.data?.length && countryCode)
  );

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canSave) return;
    const fields = new FormData(event.currentTarget);
    const name = String(fields.get("name"));
    setSaving(true);
    setError("");
    try {
      if (props.kind === "contract") {
        if (!startDate || !endDate) {
          setError("Choose both a start date and an end date.");
          setSaving(false);
          return;
        }
        const body: NewContractIn = {
          name,
          value_eur: String(fields.get("value_eur")),
          start_date: startDate,
          end_date: endDate,
        };
        const path = `/customers/${props.customer.customer_id}/contracts`;
        const contract = await api<Contract>(userId, path, body);
        onCreated(contract.contract_id);
      } else {
        const body: NewCustomerIn = {
          name,
          industry: String(fields.get("industry")),
          country_code: countryCode,
        };
        const customer = await api<Customer>(userId, "/customers", body);
        onCreated(customer.customer_id);
      }
      onClose();
    } catch (reason) {
      setError(errorMessage(reason));
      setSaving(false);
    }
  }

  return (
    <dialog
      ref={(dialog) => { if (dialog && !dialog.open) dialog.showModal(); }}
      aria-labelledby="create-title"
      onCancel={(event) => { if (saving) event.preventDefault(); }}
      onClose={onClose}
      className="m-auto w-[min(460px,92vw)] overflow-visible rounded-2xl border border-line bg-surface p-6 text-ink shadow-2xl backdrop:bg-ink/30 backdrop:backdrop-blur-[2px]"
    >
      <form onSubmit={save} onInput={() => setError("")}>
        <fieldset disabled={saving} className="flex min-w-0 flex-col gap-4">
          <header>
            <h2 className="section-title" id="create-title">New {kind}</h2>
            {props.kind === "contract" && <p className="mt-1 text-sm wrap-anywhere text-muted">{props.customer.name}</p>}
          </header>
          <label className={label}>
            <span className="text-xs">{kind === "contract" ? "Contract name" : "Customer name"}</span>
            <input className={input} name="name" maxLength={200} required />
          </label>
          {props.kind === "contract" ? (
            <>
              <label className={label}>
                <span className="text-xs">Value (€)</span>
                <input className={input} name="value_eur" type="number" min="0.01" max="9999999999.99" step="0.01" required />
              </label>
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="flex flex-col gap-1.5 text-xs font-medium text-ink-soft">
                  <span>Start date</span>
                  <DateField
                    label="Contract start date"
                    value={startDate}
                    onChange={(iso) => {
                      setStartDate(iso);
                      if (iso && endDate && endDate < iso) setEndDate(null);
                    }}
                  />
                </div>
                <div className="flex flex-col gap-1.5 text-xs font-medium text-ink-soft">
                  <span>End date</span>
                  <DateField
                    label="Contract end date"
                    value={endDate}
                    min={startDate ?? undefined}
                    fallback={startDate ?? "2027-03-01"}
                    onChange={setEndDate}
                  />
                </div>
              </div>
            </>
          ) : (
            <>
              <label className={label}>
                <span className="text-xs">Industry</span>
                <input className={input} name="industry" maxLength={200} required />
              </label>
              <div className="flex flex-col gap-1.5 text-xs font-medium text-ink-soft">
                <span>Country</span>
                <SearchMenu
                  label="Country"
                  placeholder={countries.loading ? "Loading…" : "Choose a country"}
                  value={countryCode}
                  options={(countries.data ?? []).map((country) => ({
                    value: country.country_code,
                    label: country.name,
                    code: country.country_code,
                  }))}
                  onSelect={setCountryCode}
                />
              </div>
              {countries.error && <LoadError message={countries.error} retry={countries.retry} />}
            </>
          )}
          {error && <p role="alert" className="text-xs text-conflict">{error}</p>}
          <div className="flex flex-wrap justify-end gap-2 pt-1">
            <button type="button" className={secondary} onClick={(event) => event.currentTarget.closest("dialog")?.close()}>
              Cancel
            </button>
            <button type="submit" className={primary} disabled={!canSave}>
              {saving ? "Saving…" : `Create ${kind}`}
            </button>
          </div>
        </fieldset>
      </form>
    </dialog>
  );
}
