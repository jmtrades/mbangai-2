/* Hand-built primitives in the same design language as the 21st components (ring-1 borders, 14-18px radii, muted text). */
import * as React from "react";
import { cn } from "@/lib/utils";

export function Card({ className, children, ...rest }: React.HTMLAttributes<HTMLElement>) {
  return <section className={cn("rounded-[14px] bg-card p-5 text-card-foreground shadow-[var(--shadow-card)] ring-1 ring-border", className)} {...rest}>{children}</section>;
}
export function CardHeader({ title, subtitle, actions }: { title: React.ReactNode; subtitle?: React.ReactNode; actions?: React.ReactNode }) {
  return (
    <header className="mb-4 flex flex-wrap items-start justify-between gap-3">
      <div className="grid min-w-[12rem] flex-1 gap-0.5">
        <h2 className="text-[14px] font-semibold tracking-[-0.011em] text-foreground">{title}</h2>
        {subtitle && <p className="text-[12px] text-muted-foreground">{subtitle}</p>}
      </div>
      {actions && <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}
export function PageHeader({ title, subtitle, actions, eyebrow }: { title: string; subtitle?: React.ReactNode; actions?: React.ReactNode; eyebrow?: React.ReactNode }) {
  return (
    <div className="mb-7 flex flex-wrap items-end justify-between gap-4 border-b border-border pb-5">
      <div className="min-w-0">
        {eyebrow && <p className="mb-1.5 text-[11.5px] font-medium tracking-[0.06em] text-primary uppercase">{eyebrow}</p>}
        <h1 className="font-display text-[28px] leading-[1.15] font-semibold tracking-[-0.02em] text-balance">{title}</h1>
        {subtitle && <p className="mt-2 max-w-[72ch] text-[13.5px] leading-[1.55] text-muted-foreground text-pretty">{subtitle}</p>}
      </div>
      {actions}
    </div>
  );
}
/** True in the pitch demo workspace; false for the real owner. Set once in App from /api/me. */
export const DemoContext = React.createContext(true);
export const useIsDemo = () => React.useContext(DemoContext);
/** DEMO label: square-ish, outlined, uppercase. Used wherever data is fictional. Renders nothing outside the pitch demo
 *  (the real owner's workspace holds no demo data, so there is nothing to label). */
export function Demo({ children = "DEMO", className, title }: { children?: React.ReactNode; className?: string; title?: string }) {
  if (!React.useContext(DemoContext)) return null;
  return <span title={title ?? "Fictional demo data, not real results"} className={cn("inline-flex h-5 items-center rounded-[5px] border border-[color-mix(in_oklab,var(--warn)_45%,var(--border))] bg-[color-mix(in_oklab,var(--warn)_8%,transparent)] px-1.5 text-[10.5px] font-semibold tracking-wide text-warn uppercase", className)}>{children}</span>;
}
type Tone = "neutral" | "ok" | "warn" | "bad";
/** Marks the owner-only 'Live (owner)' workspace: real people's data, never for the pitch or screenshots. */
export function LiveBadge({ className }: { className?: string }) {
  return <span title="Real data, owner only" className={cn("inline-flex h-5 items-center rounded-[5px] border border-[var(--bad)] px-1.5 text-[10.5px] font-semibold tracking-[0.04em] text-bad", className)}>LIVE · OWNER ONLY</span>;
}
export function Badge({ tone = "neutral", children, className }: { tone?: Tone; children: React.ReactNode; className?: string }) {
  const t = { neutral: "text-muted-foreground border-border bg-[var(--color-bg-secondary)]", ok: "text-ok border-[color-mix(in_oklab,var(--ok)_35%,var(--border))] bg-[color-mix(in_oklab,var(--ok)_7%,transparent)]",
    warn: "text-warn border-[color-mix(in_oklab,var(--warn)_35%,var(--border))] bg-[color-mix(in_oklab,var(--warn)_7%,transparent)]", bad: "text-bad border-[color-mix(in_oklab,var(--bad)_35%,var(--border))] bg-[color-mix(in_oklab,var(--bad)_6%,transparent)]" }[tone];
  return <span className={cn("inline-flex h-5 items-center gap-1 rounded-[5px] border px-1.5 text-[11px] font-medium whitespace-nowrap", t, className)}>{children}</span>;
}
export function Button({ variant = "default", size = "md", className, ...rest }: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "default" | "primary" | "ghost" | "danger"; size?: "sm" | "md" }) {
  const v = { default: "bg-card shadow-[var(--shadow-sm)] ring-1 ring-border hover:bg-[var(--color-bg-secondary)]", primary: "bg-primary text-primary-foreground shadow-[var(--shadow-sm)] hover:bg-[color-mix(in_oklab,var(--primary)_88%,var(--foreground))]",
    ghost: "hover:bg-[var(--color-bg-secondary)]", danger: "bg-card ring-1 ring-border text-bad hover:bg-[color-mix(in_oklab,var(--bad)_6%,transparent)]" }[variant];
  return <button className={cn("inline-flex items-center justify-center gap-1.5 rounded-[9px] font-medium transition-[background-color,box-shadow,color] duration-150 active:translate-y-px outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:cursor-not-allowed disabled:opacity-45", size === "sm" ? "h-8 px-3 text-[12.5px]" : "h-9 px-3.5 text-[13px]", v, className)} {...rest} />;
}
export function Empty({ title, hint, art }: { title: string; hint?: string; art?: boolean }) {
  return <div className="grid place-items-center rounded-[10px] border border-dashed border-border px-4 py-8 text-center">{art && <picture className="mb-3 block h-16 w-16 overflow-hidden rounded-[10px] ring-1 ring-border"><source srcSet={`${import.meta.env.BASE_URL}media/empty-stone.avif`} type="image/avif" /><img src={`${import.meta.env.BASE_URL}media/empty-stone.webp`} alt="" aria-hidden loading="lazy" decoding="async" width={64} height={64} className="h-full w-full object-cover" /></picture>}<p className="text-[13px] font-medium">{title}</p>{hint && <p className="mt-1 text-[12px] text-muted-foreground">{hint}</p>}</div>;
}
export function ErrorBox({ error }: { error: unknown }) {
  return <div role="alert" className="rounded-[10px] border border-[color-mix(in_oklab,var(--bad)_35%,var(--border))] bg-[color-mix(in_oklab,var(--bad)_5%,transparent)] px-3 py-2.5 text-[13px] text-bad">{error instanceof Error ? error.message : String(error)}</div>;
}
export function Skeleton({ className }: { className?: string }) { return <div aria-hidden className={cn("animate-pulse rounded-[8px] bg-muted", className)} />; }
export function Stat({ label, value, tone }: { label: string; value: React.ReactNode; tone?: Tone }) {
  return <div className="grid gap-0.5"><span className={cn("font-display text-[24px] leading-none font-semibold tracking-[-0.02em] tabular-nums", tone === "bad" && "text-bad", tone === "warn" && "text-warn", tone === "ok" && "text-ok")}>{value}</span><span className="mt-1 text-[12px] text-muted-foreground">{label}</span></div>;
}
export function useAsync<T>(fn: () => Promise<T>, deps: React.DependencyList = []) {
  const [state, set] = React.useState<{ data?: T; error?: unknown; loading: boolean }>({ loading: true });
  const run = React.useCallback(() => { set((s) => ({ ...s, loading: true })); fn().then((data) => set({ data, loading: false }), (error) => set({ error, loading: false })); }, deps); // eslint-disable-line
  React.useEffect(() => { run(); }, [run]);
  return { ...state, reload: run };
}
