/* Shared member controls. Use theme tokens for both colour schemes. */
import * as React from "react";
import { cn } from "@/lib/utils";

const ctl =
  "member-control w-full min-w-0 rounded-xl px-3.5 text-base sm:text-[14px] font-normal tracking-[-0.01em] text-foreground outline-none disabled:cursor-not-allowed disabled:opacity-60";

export function Field({
  label,
  hint,
  children,
  className,
}: {
  label: string;
  hint?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}) {
  // a11y: the control gets the label as its accessible name and the hint as its description (not glued onto the name).
  const id = React.useId();
  const hintId = `${id}-hint`;
  type El = React.ReactElement<Record<string, unknown>>;
  const only = React.Children.count(children) === 1 && React.isValidElement(children) ? (children as El) : null;
  const ctlEl = only && (typeof only.type !== "string" || ["input", "textarea", "select"].includes(only.type)) ? only : null;
  const cid = (ctlEl?.props.id as string | undefined) ?? id;
  // Preserve any validation messages associated with the control.
  const hid = [ctlEl?.props["aria-describedby"], hintId].filter(Boolean).join(" ");
  const kids = ctlEl
    ? React.cloneElement(ctlEl, { id: cid, "aria-label": ctlEl.props["aria-label"] ?? label, ...(hint ? { "aria-describedby": hid } : {}) })
    : children;
  return (
    <div className={cn("grid min-w-0 gap-2 text-[13px] font-medium text-foreground", className)}>
      {ctlEl ? <label htmlFor={cid}>{label}</label> : <span>{label}</span>}
      {kids}
      {hint && <span id={hintId} className="text-xs font-normal leading-relaxed text-muted-foreground">{hint}</span>}
    </div>
  );
}

export const Input = React.forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement>>(
  ({ className, ...p }, ref) => <input ref={ref} className={cn(ctl, "h-11", className)} {...p} />,
);
Input.displayName = "Input";

export const TextArea = React.forwardRef<HTMLTextAreaElement, React.TextareaHTMLAttributes<HTMLTextAreaElement>>(
  ({ className, ...p }, ref) => <textarea ref={ref} className={cn(ctl, "resize-y py-3 leading-[1.55]", className)} {...p} />,
);
TextArea.displayName = "TextArea";

export function Select({ className, children, ...p }: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select className={cn(ctl, "h-11", className)} {...p}>
      {children}
    </select>
  );
}

export function Tabs<T extends string>({
  value,
  onChange,
  items,
  className,
}: {
  value: T;
  onChange: (v: T) => void;
  items: [T, string][];
  className?: string;
}) {
  return (
    <div
      role="tablist"
      // t985u: on a phone the pills stay on ONE row that scrolls sideways (a long set wrapped into a ragged pill three rows tall)
      className={cn("inline-flex max-w-full flex-nowrap gap-0.5 overflow-x-auto rounded-[22px] bg-[var(--color-bg-secondary)] p-1 ring-1 ring-border [scrollbar-width:none] sm:flex-wrap sm:overflow-visible sm:rounded-full", className)}
    >
      {items.map(([k, l]) => (
        <button
          key={k}
          type="button"
          role="tab"
          aria-selected={value === k}
          onClick={() => onChange(k)}
          className={cn(
            "h-7 shrink-0 whitespace-nowrap rounded-full px-3 text-[12.5px] font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring",
            value === k ? "bg-card text-foreground shadow-[var(--shadow-sm)] ring-1 ring-border" : "text-muted-foreground hover:text-foreground",
          )}
        >
          {l}
        </button>
      ))}
    </div>
  );
}

/** "Needs X to go live" marker. */
export function GoLive({ children }: { children: React.ReactNode }) {
  return (
    <span className="inline-flex min-h-5 items-center rounded-md border border-dashed border-border px-1.5 py-0.5 text-[10.5px] leading-snug font-medium text-muted-foreground">
      {children}
    </span>
  );
}

/** Small score bar 0-10. */
export function ScoreBar({ value, max = 10 }: { value: number; max?: number }) {
  const pct = Math.max(0, Math.min(100, (100 * value) / max));
  return (
    <span className="inline-flex h-1.5 w-24 overflow-hidden rounded-full bg-muted" aria-label={`${value} of ${max}`}>
      <span
        className={cn(
          "h-full rounded-full",
          pct >= 60 ? "bg-[var(--ok)]" : pct >= 35 ? "bg-[var(--warn)]" : "bg-[var(--bad)]",
        )}
        style={{ width: `${pct}%` }}
      />
    </span>
  );
}
