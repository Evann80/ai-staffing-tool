import { useState, type FormEvent } from "react";
import CalendarFilter from "../CalendarFilter";
import { SearchMenu } from "../SearchMenu";
import { api } from "../../api";
import { useApi } from "../../layout/useApi";
import type { Contract, Country, Customer, NewContractIn, NewCustomerIn } from "../../types";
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
  const [country, setCountry] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const canSave = !saving && (kind === "contract" ? !!start && !!end : !!country);

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canSave) return;
    const fields = new FormData(event.currentTarget);
    const name = String(fields.get("name"));
    setSaving(true);
    setError("");
    try {
      if (props.kind === "contract") {
        const body: NewContractIn = {
          name, value_eur: String(fields.get("value_eur")),
          start_date: start, end_date: end,
        };
        const path = `/customers/${props.customer.customer_id}/contracts`;
        const contract = await api<Contract>(userId, path, body);
        onCreated(contract.contract_id);
      } else {
        const body: NewCustomerIn = {
          name, industry: String(fields.get("industry")), country_code: country,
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
      ref={(dialog) => dialog?.showModal()}
      aria-labelledby="create-title"
      onCancel={(event) => { if (saving) event.preventDefault(); }}
      onClose={onClose}
      className="m-auto w-[min(460px,92vw)] rounded-[15px] border border-line bg-surface p-6 text-ink shadow-xl backdrop:bg-ink/25"
    >
      <form onSubmit={save} onInput={() => setError("")}>
        <fieldset disabled={saving} className="flex min-w-0 flex-col gap-4">
          <header>
            <h2 className="section-title" id="create-title">New {kind}</h2>
            {props.kind === "contract" && <p className="mt-1 text-sm wrap-anywhere text-muted">{props.customer.name}</p>}
          </header>
          <label className={label}>
            {kind === "contract" ? "Contract name" : "Customer name"}
            <input className={input} name="name" maxLength={200} required />
          </label>
          {props.kind === "contract" ? (
            <>
              <label className={label}>
                Value (€)
                <input className={input} name="value_eur" type="number" min="0.01" max="9999999999.99" step="0.01" required />
              </label>
              <div className="grid gap-3 sm:grid-cols-2">
                <CalendarFilter kind="day" field="Start date" required value={start} onChange={setStart} />
                <CalendarFilter kind="day" field="End date" required value={end} min={start} onChange={setEnd} />
              </div>
            </>
          ) : (
            <>
              <label className={label}>
                Industry
                <input className={input} name="industry" maxLength={200} required />
              </label>
              <div className={label}>
                Country
                <SearchMenu label="Country" searchLabel="Search countries" value={country} onSelect={setCountry}
                  placeholder={countries.loading ? "Loading…" : "Choose a country"}
                  options={(countries.data ?? []).map((item) => ({ value: item.country_code, label: item.name, code: item.country_code }))} />
              </div>
              {countries.error && <LoadError message={countries.error} retry={countries.retry} />}
            </>
          )}
          {error && <p role="alert" className="text-sm text-conflict">{error}</p>}
          <div className="flex flex-wrap justify-end gap-2">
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
