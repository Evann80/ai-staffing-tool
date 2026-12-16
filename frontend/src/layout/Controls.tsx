import { type ReactNode, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

export type SegmentOption<T extends string> = {
  value: T;
  label: ReactNode;
  badge?: ReactNode;
  disabled?: boolean;
};

type SegmentedProps<T extends string> = {
  ariaLabel: string;
  options: SegmentOption<T>[];
  value: T;
  onChange: (value: T) => void;
  size?: "sm" | "md";
  fullWidth?: boolean;
  tone?: "ink" | "action";
  className?: string;
};

/** Smooth sliding-pill segmented control used across roles, modes, tabs and skill pickers. */
export function SegmentedControl<T extends string>({
  ariaLabel,
  options,
  value,
  onChange,
  size = "md",
  fullWidth = false,
  tone = "ink",
  className = "",
}: SegmentedProps<T>) {
  const trackRef = useRef<HTMLDivElement>(null);
  const itemsRef = useRef<Map<string, HTMLButtonElement>>(new Map());
  const readyRef = useRef(false);
  const [slider, setSlider] = useState<{ left: number; top: number; width: number; height: number; ready: boolean }>({
    left: 0, top: 0, width: 0, height: 0, ready: false,
  });

  const measure = useCallback(() => {
    const active = itemsRef.current.get(value);
    if (!active) return;
    setSlider({
      left: active.offsetLeft,
      top: active.offsetTop,
      width: active.offsetWidth,
      height: active.offsetHeight,
      ready: readyRef.current,
    });
    readyRef.current = true;
  }, [value]);

  useLayoutEffect(() => {
    measure();
  }, [measure, options.length]);

  useEffect(() => {
    const el = trackRef.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => measure());
    observer.observe(el);
    return () => observer.disconnect();
  }, [measure]);

  const pad = size === "sm" ? "px-2.5 py-1 text-xs" : "px-3 py-1.5 text-[13px]";
  const activeColor = tone === "action" ? "text-action" : "text-ink";

  return (
    <div
      ref={trackRef}
      role="group"
      aria-label={ariaLabel}
      className={`st-pill-track ${fullWidth ? "grid w-full" : "inline-flex"} ${size === "md" ? "min-h-[40px]" : ""} items-center gap-0.5 rounded-[10px] bg-subtle p-1 ${className}`}
      style={fullWidth ? { gridTemplateColumns: `repeat(${options.length}, minmax(0, 1fr))` } : undefined}
    >
      <span
        aria-hidden="true"
        className="st-pill-slider bg-surface shadow-xs ring-1 ring-line/70"
        style={{
          width: slider.width,
          height: slider.height,
          transform: `translate(${slider.left}px, ${slider.top}px)`,
          opacity: slider.width > 0 ? 1 : 0,
          transition: slider.ready ? undefined : "none",
        }}
      />
      {options.map((opt) => {
        const selected = opt.value === value;
        return (
          <button
            key={opt.value}
            ref={(node) => {
              if (node) itemsRef.current.set(opt.value, node);
              else itemsRef.current.delete(opt.value);
            }}
            type="button"
            disabled={opt.disabled}
            aria-pressed={selected}
            onClick={() => onChange(opt.value)}
            className={`relative z-10 inline-flex h-full items-center justify-center gap-1.5 rounded-lg font-semibold whitespace-nowrap transition-colors ${fullWidth ? "w-full" : ""} ${pad} ${selected ? activeColor : "text-muted hover:text-ink"} disabled:opacity-50`}
          >
            {opt.label}
            {opt.badge}
          </button>
        );
      })}
    </div>
  );
}

type SwitchProps = {
  checked: boolean;
  onChange: (checked: boolean) => void;
  label: string;
  disabled?: boolean;
};

/** Custom Mistral pill toggle switch — replaces raw HTML checkboxes everywhere. */
export function ToggleSwitch({ checked, onChange, label, disabled }: SwitchProps) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className="group inline-flex items-center gap-2 text-xs font-medium text-ink-soft hover:text-ink disabled:opacity-50"
    >
      <span
        aria-hidden="true"
        className={`relative inline-flex h-[18px] w-8 shrink-0 items-center rounded-full transition-colors duration-200 ${checked ? "bg-action" : "bg-[#c7c1b5]"}`}
      >
        <span
          className="inline-block size-3.5 rounded-full bg-white shadow-xs transition-transform duration-200"
          style={{ transform: checked ? "translateX(16px)" : "translateX(2px)" }}
        />
      </span>
      <span>{label}</span>
    </button>
  );
}

/** True 60fps CSS grid accordion (0fr <-> 1fr). Keeps children mounted for smooth height animation. */
export function Collapse({ open, children, className = "" }: { open: boolean; children: ReactNode; className?: string }) {
  return (
    <div className={`st-collapse ${open ? "is-open" : ""} ${className}`} aria-hidden={!open}>
      <div className="st-collapse-inner">
        {children}
      </div>
    </div>
  );
}

type ConfirmProps = {
  title: string;
  detail: ReactNode;
  action: string;
  destructive?: boolean;
  /** Recommend going back instead: this button becomes the main one. */
  stay?: { label: string; onStay: () => void };
  onConfirm: () => void;
  onClose: () => void;
};

/** Accessible modal confirmation dialog styled in the Mistral palette. */
export function ConfirmDialog({ title, detail, action, destructive = false, stay, onConfirm, onClose }: ConfirmProps) {
  return (
    <dialog
      ref={(node) => { if (node && !node.open) node.showModal(); }}
      onClose={onClose}
      aria-labelledby="confirm-dialog-title"
      className="m-auto w-[min(440px,92vw)] rounded-2xl border border-line bg-surface p-6 text-left text-ink shadow-2xl backdrop:bg-ink/30 backdrop:backdrop-blur-[2px]"
    >
      <h2 id="confirm-dialog-title" className="text-lg font-semibold tracking-tight">{title}</h2>
      <div className="mt-2 text-sm leading-relaxed text-ink-soft">{detail}</div>
      <div className={`mt-5 flex flex-wrap gap-2 ${stay ? "flex-row-reverse" : "justify-end"}`}>
        <button type="button" className={stay ? "btn btn-primary" : "btn btn-secondary"}
          onClick={(event) => {
            event.currentTarget.closest("dialog")?.close();
            stay?.onStay();
          }}>
          {stay?.label ?? "Keep current"}
        </button>
        <button
          type="button"
          className={destructive ? "btn bg-conflict text-white hover:bg-[#911106]" : stay ? "btn btn-secondary" : "btn btn-primary"}
          onClick={() => { onClose(); onConfirm(); }}
        >
          {action}
        </button>
      </div>
    </dialog>
  );
}
