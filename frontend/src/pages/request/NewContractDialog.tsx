import { useState, type FormEvent } from "react";
import { errorMessage, input, label, primary, secondary } from "./RequestUi";

type Props = {
  customerName: string;
  onSave: (fields: FormData) => Promise<void>;
  onClose: () => void;
};

export default function NewContractDialog({ customerName, onSave, onClose }: Props) {
  const [start, setStart] = useState("");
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
            <h2 className="section-title" id="create-title">New contract</h2>
            <p className="mt-1 text-sm wrap-anywhere text-muted">{customerName}</p>
          </header>
          <label className={label}>
            Contract name
            <input className={input} name="name" required />
          </label>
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
          {error && <p role="alert" className="text-sm text-conflict">{error}</p>}
          <div className="flex flex-wrap justify-end gap-2">
            <button type="button" className={secondary} onClick={onClose}>Cancel</button>
            <button type="submit" className={primary}>{saving ? "Saving…" : "Create contract"}</button>
          </div>
        </fieldset>
      </form>
    </dialog>
  );
}
