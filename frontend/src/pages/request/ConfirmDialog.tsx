import { useId } from "react";
import { secondary } from "./RequestUi";

type Props = {
  title: string;
  detail: string;
  action: string;
  onConfirm: () => void;
  onClose: () => void;
};

export function ConfirmDialog({ title, detail, action, onConfirm, onClose }: Props) {
  const id = useId();
  return (
    <dialog ref={(dialog) => dialog?.showModal()} aria-labelledby={id} aria-describedby={id + "-detail"}
      className="m-auto w-[min(430px,92vw)] space-y-4 rounded-[15px] border border-line bg-surface p-6 text-ink shadow-xl backdrop:bg-ink/25"
      onClose={(event) => {
        onClose();
        if (event.currentTarget.returnValue === "confirm") onConfirm();
      }}>
      <h2 className="section-title" id={id}>{title}</h2>
      <p className="text-sm leading-relaxed text-muted" id={id + "-detail"}>{detail}</p>
      <form method="dialog" className="flex flex-wrap justify-end gap-2">
        <button className={secondary} value="back">Go back</button>
        <button className="btn bg-conflict text-white hover:bg-[#8e140c]" value="confirm">{action}</button>
      </form>
    </dialog>
  );
}
