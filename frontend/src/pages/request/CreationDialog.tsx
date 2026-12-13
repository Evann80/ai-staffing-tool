import { useState, type FormEvent, type ReactNode } from "react";
import { errorMessage, input, label, primary, secondary } from "./RequestUi";

type Props = {
  onSave: (fields: FormData) => Promise<void>;
  onClose: () => void;
} & (
  | { kind: "contract"; customerName: string }
  | { kind: "customer"; countryOptions: ReactNode }
);

export default function CreationDialog(props: Props) {
  const { kind, onSave, onClose } = props;
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (saving) return;
    setSaving(true);
    setError("");
    try {
      await onSave(new FormData(event.currentTarget));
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
      <form onSubmit={save}>
        <fieldset disabled={saving} className="flex min-w-0 flex-col gap-4">
          <header>
            <h2 className="section-title" id="create-title">New {kind}</h2>
            {props.kind === "contract" && <p className="mt-1 text-sm wrap-anywhere text-muted">{props.customerName}</p>}
          </header>
          <label className={label}>
            {kind === "contract" ? "Contract name" : "Customer name"}
            <input className={input} name="name" required />
          </label>
          {props.kind === "contract" ? <ContractFields /> : (
            <>
              <label className={label}>
                Industry
                <input className={input} name="industry" required />
              </label>
              <label className={label}>
                Country
                <select className={input} name="country_code" defaultValue="" required>
                  <option value="" disabled>Choose a country</option>
                  {props.countryOptions}
                </select>
              </label>
            </>
          )}
          {error && <p role="alert" className="text-sm text-conflict">{error}</p>}
          <div className="flex flex-wrap justify-end gap-2">
            <button type="button" className={secondary} onClick={onClose}>Cancel</button>
            <button type="submit" className={primary}>{saving ? "Saving…" : `Create ${kind}`}</button>
          </div>
        </fieldset>
      </form>
    </dialog>
  );
}

function ContractFields() {
  const [start, setStart] = useState("");

  return (
    <>
      <label className={label}>
        Value (€)
        <input className={input} name="value_eur" type="number" min="0.01" max="9999999999.99" step="0.01" required />
      </label>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className={label}>
          Start date
          <input className={input} name="start_date" type="date" required value={start}
            onChange={(event) => setStart(event.target.value)} />
        </label>
        <label className={label}>
          End date
          <input className={input} name="end_date" type="date" required min={start} />
        </label>
      </div>
    </>
  );
}
