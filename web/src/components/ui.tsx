/* Apple / macOS primitives (v3, 23 Oct). Shared by every screen — keep radii, type and tone here. */
import * as React from "react";
import { cn } from "@/lib/utils";

export function Card({ className, children, ...rest }: React.HTMLAttributes<HTMLElement>) {
  return (
    <section
      className={cn(
        "rounded-[16px] bg-card p-6 text-card-foreground shadow-[var(--shadow-card)] ring-1 ring-border/80",
        className,
      )}
      {...rest}
    >
      {children}
    </section>
  );
}

export function CardHeader({
  title,
  subtitle,
  actions,
}: {
  title: React.ReactNode;
  subtitle?: React.ReactNode;
  actions?: React.ReactNode;
}) {
  return (
    <header className="mb-5 flex flex-wrap items-start justify-between gap-4">
      <div className="grid min-w-[12rem] flex-1 gap-1">
        <h2 className="text-[17px] font-semibold tracking-[-0.022em] text-foreground">{title}</h2>
        {subtitle && <p className="max-w-[62ch] text-[13px] leading-[1.45] text-muted-foreground">{subtitle}</p>}
      </div>
      {actions && <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

export function PageHeader({
  title,
  subtitle,
  actions,
  eyebrow,
}: {
  title: string;
  subtitle?: React.ReactNode;
  actions?: React.ReactNode;
  eyebrow?: React.ReactNode;
}) {
  return (
    <div className="mb-10 flex flex-wrap items-end justify-between gap-5 pb-1">
      <div className="min-w-0 max-w-[52rem]">
        {eyebrow && (
          <p className="mb-2 text-[12px] font-medium tracking-[0.02em] text-muted-foreground">{eyebrow}</p>
        )}
        <h1 className="font-display text-[34px] leading-[1.1] font-semibold tracking-[-0.025em] text-balance sm:text-[40px]">
          {title}
        </h1>
        {subtitle && (
          <p className="mt-3 max-w-[60ch] text-[15px] leading-[1.5] text-muted-foreground text-pretty">{subtitle}</p>
        )}
      </div>
      {actions && <div className="flex shrink-0 flex-wrap items-center gap-2 pb-1">{actions}</div>}
    </div>
  );
}

/** True in the pitch demo workspace; false for the real owner. Set once in App from /api/me. */
export const DemoContext = React.createContext(true);
export const useIsDemo = () => React.useContext(DemoContext);
/** True in a buyer (client) workspace: copy says "your material", never "the course". */
export const WorkspaceContext = React.createContext(false);
export const useMaterial = () => (React.useContext(WorkspaceContext) ? { src: "your material", Src: "Your material" } : { src: "the course", Src: "The course" });

/** DEMO label. Renders nothing outside the pitch demo. */
export function Demo({
  children = "DEMO",
  className,
  title,
}: {
  children?: React.ReactNode;
  className?: string;
  title?: string;
}) {
  if (!React.useContext(DemoContext)) return null;
  return (
    <span
      title={title ?? "Fictional demo data, not real results"}
      className={cn(
        "inline-flex h-5 items-center rounded-md border border-[color-mix(in_oklab,var(--warn)_40%,var(--border))] bg-[color-mix(in_oklab,var(--warn)_8%,transparent)] px-1.5 text-[10px] font-semibold tracking-[0.04em] text-warn uppercase",
        className,
      )}
    >
      {children}
    </span>
  );
}

type Tone = "neutral" | "ok" | "warn" | "bad";

/** Marks the owner-only 'Live (owner)' workspace. */
export function LiveBadge({ className }: { className?: string }) {
  return (
    <span
      title="Real data, owner only"
      className={cn(
        "inline-flex h-5 items-center rounded-md border border-[var(--bad)] px-1.5 text-[10px] font-semibold tracking-[0.04em] text-bad",
        className,
      )}
    >
      LIVE · OWNER ONLY
    </span>
  );
}

export function Badge({
  tone = "neutral",
  children,
  className,
}: {
  tone?: Tone;
  children: React.ReactNode;
  className?: string;
}) {
  const t = {
    neutral: "text-muted-foreground border-border bg-[var(--color-bg-secondary)]",
    ok: "text-ok border-[color-mix(in_oklab,var(--ok)_30%,var(--border))] bg-[color-mix(in_oklab,var(--ok)_8%,transparent)]",
    warn: "text-warn border-[color-mix(in_oklab,var(--warn)_30%,var(--border))] bg-[color-mix(in_oklab,var(--warn)_8%,transparent)]",
    bad: "text-bad border-[color-mix(in_oklab,var(--bad)_30%,var(--border))] bg-[color-mix(in_oklab,var(--bad)_7%,transparent)]",
  }[tone];
  return (
    <span
      className={cn(
        "inline-flex h-5 items-center gap-1 rounded-md border px-1.5 text-[11px] font-medium whitespace-nowrap",
        t,
        className,
      )}
    >
      {children}
    </span>
  );
}

export function Button({
  variant = "default",
  size = "md",
  className,
  ...rest
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "default" | "primary" | "ghost" | "danger";
  size?: "sm" | "md";
}) {
  const v = {
    default:
      "bg-card text-foreground shadow-[var(--shadow-sm)] ring-1 ring-border hover:bg-[var(--color-bg-secondary)]",
    primary: "bg-primary text-primary-foreground hover:brightness-[1.05] active:brightness-[0.96]",
    ghost: "text-foreground hover:bg-[var(--color-bg-secondary)]",
    danger:
      "bg-card text-bad ring-1 ring-border hover:bg-[color-mix(in_oklab,var(--bad)_7%,transparent)]",
  }[variant];
  return (
    <button
      className={cn(
        "inline-flex items-center justify-center gap-1.5 rounded-[980px] font-medium transition-[background-color,filter,box-shadow,color] duration-150 outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:cursor-not-allowed disabled:opacity-40",
        size === "sm" ? "h-8 px-3.5 text-[13px]" : "h-9 px-4 text-[14px]",
        v,
        className,
      )}
      {...rest}
    />
  );
}

export function Empty({ title, hint, art }: { title: string; hint?: string; art?: boolean }) {
  return (
    <div className="grid place-items-center rounded-[14px] border border-dashed border-border px-6 py-12 text-center">
      {art && (
        <picture className="mb-4 block h-14 w-14 overflow-hidden rounded-[14px] ring-1 ring-border">
          <source srcSet={`${import.meta.env.BASE_URL}media/empty-stone.avif`} type="image/avif" />
          <img
            src={`${import.meta.env.BASE_URL}media/empty-stone.webp`}
            alt=""
            aria-hidden
            loading="lazy"
            decoding="async"
            width={56}
            height={56}
            className="h-full w-full object-cover"
          />
        </picture>
      )}
      <p className="text-[15px] font-semibold tracking-[-0.015em]">{title}</p>
      {hint && <p className="mt-1.5 max-w-[36ch] text-[13px] leading-[1.45] text-muted-foreground">{hint}</p>}
    </div>
  );
}

export function ErrorBox({ error }: { error: unknown }) {
  return (
    <div
      role="alert"
      className="rounded-[14px] border border-[color-mix(in_oklab,var(--bad)_30%,var(--border))] bg-[color-mix(in_oklab,var(--bad)_6%,transparent)] px-4 py-3 text-[14px] text-bad"
    >
      {error instanceof Error ? error.message : String(error)}
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={cn("animate-pulse rounded-[12px] bg-muted", className)} />;
}

export function Stat({ label, value, tone }: { label: string; value: React.ReactNode; tone?: Tone }) {
  return (
    <div className="grid gap-1">
      <span
        className={cn(
          "font-display text-[28px] leading-none font-semibold tracking-[-0.03em] tabular-nums",
          tone === "bad" && "text-bad",
          tone === "warn" && "text-warn",
          tone === "ok" && "text-ok",
        )}
      >
        {value}
      </span>
      <span className="text-[12px] text-muted-foreground">{label}</span>
    </div>
  );
}

export function useAsync<T>(fn: () => Promise<T>, deps: React.DependencyList = []) {
  const [state, set] = React.useState<{ data?: T; error?: unknown; loading: boolean }>({ loading: true });
  const run = React.useCallback(() => {
    set((s) => ({ ...s, loading: true }));
    fn().then(
      (data) => set({ data, loading: false }),
      (error) => set({ error, loading: false }),
    );
  }, deps); // eslint-disable-line
  React.useEffect(() => {
    run();
  }, [run]);
  return { ...state, reload: run };
}
