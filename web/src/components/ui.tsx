/* MBang AI primitives (v4 editorial, 29 Oct). Shared by every screen: hairline sections, serif display, quiet controls. */
import * as React from "react";
import { cn } from "@/lib/utils";

/** C10: the shared wrapper for a wide table. The table scrolls sideways inside it, so the page never gets wider than the screen. */
export function TableScroll({ className, children }: { className?: string; children: React.ReactNode }) {
  return <div className={cn("max-w-full overflow-x-auto", className)}>{children}</div>;
}

export function Card({ className, children, ...rest }: React.HTMLAttributes<HTMLElement>) {
  return (
    <section
      className={cn(
        "min-w-0 border-t border-rule pt-6 pb-2 text-card-foreground",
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
      <div className="grid min-w-[12rem] flex-1 gap-1.5">
        <h2 className="text-[16px] font-semibold tracking-[-0.015em] text-foreground">{title}</h2>
        {subtitle && <p className="max-w-[62ch] text-[13.5px] leading-[1.5] text-muted-foreground text-pretty">{subtitle}</p>}
      </div>
      {actions && <div className="flex max-w-full flex-wrap items-center gap-2">{actions}</div>}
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
    <div className="mb-12 flex flex-wrap items-end justify-between gap-6">
      <div className="min-w-0 max-w-[54rem]">
        {eyebrow && <p className="eyebrow mb-4 flex items-center gap-2"><span aria-hidden className="h-1.5 w-1.5 rounded-full bg-signal" />{eyebrow}</p>}
        <h1 className="font-display text-[44px] leading-[1.02] text-balance sm:text-[56px]">
          {title}
        </h1>
        {subtitle && (
          <p className="mt-4 max-w-[58ch] text-[16px] leading-[1.55] text-muted-foreground text-pretty">{subtitle}</p>
        )}
      </div>
      {actions && <div className="flex max-w-full flex-wrap items-center gap-2 pb-1">{actions}</div>}
    </div>
  );
}

/** True in the pitch demo workspace; false for the real owner. Set once in App from /api/me. */
export const DemoContext = React.createContext(true);
export const useIsDemo = () => React.useContext(DemoContext);
/** True in a buyer (client) workspace: copy says "your material", never "the course". */
export const WorkspaceContext = React.createContext(false);
/** True only in a buyer / white-label workspace: neutral brand, never the owner's name. Programme members (community code) and the
 *  owner see the MBang AI brand (t216u/t217u). Feature gating stays on WorkspaceContext. */
export const NeutralContext = React.createContext(false);
/** Product name: "MBang AI" in every workspace (addendum section 1); a member's own business name is shown separately as theirs. */
import { NEUTRAL_BRAND, OWNER_BRAND } from "@/lib/brand";
import { OutOfCredits, outOfCreditsBody } from "@/components/out-of-credits";
export { NEUTRAL_BRAND, OWNER_BRAND };
export const useBrand = () => (React.useContext(NeutralContext) ? NEUTRAL_BRAND : OWNER_BRAND);
/** Brand mark: a signal tile with the product initial in the display italic. Neutral workspaces get the neutral initial. */
export function BrandMark({ size = 28, letter, className }: { size?: number; letter?: string; className?: string }) {
  const l = letter ?? "M";   // the product mark for MBang AI, the same in every workspace (lib/brand.ts)
  return (
    <span aria-hidden className={cn("relative inline-grid shrink-0 place-items-center rounded-[30%] bg-signal font-display text-white select-none", className)}
      style={{ width: size, height: size, fontSize: Math.round(size * 0.56), lineHeight: 1 }}>
      <span className="translate-y-[3%] italic">{l}</span>
    </span>
  );
}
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
        "inline-flex h-5 items-center rounded-full bg-[color-mix(in_oklab,var(--warn)_12%,transparent)] px-2 text-[10px] font-semibold tracking-[0.08em] text-warn uppercase",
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
        "inline-flex h-5 items-center rounded-full bg-[color-mix(in_oklab,var(--bad)_12%,transparent)] px-2 text-[10px] font-semibold tracking-[0.08em] text-bad",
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
    neutral: "text-muted-foreground bg-[color-mix(in_oklab,var(--foreground)_6%,transparent)]",
    ok: "text-ok bg-[color-mix(in_oklab,var(--ok)_12%,transparent)]",
    warn: "text-warn bg-[color-mix(in_oklab,var(--warn)_13%,transparent)]",
    bad: "text-[color-mix(in_oklab,var(--bad)_76%,var(--foreground))] bg-[color-mix(in_oklab,var(--bad)_11%,transparent)]",   // F-097: text-bad on its own tint was just under 4.5:1 at 11.5 px
  }[tone];
  return (
    <span
      className={cn(
        "inline-flex h-[22px] items-center gap-1 rounded-full px-2 text-[11.5px] font-medium whitespace-nowrap",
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
      "bg-transparent text-foreground ring-1 ring-[color-mix(in_oklab,var(--foreground)_16%,transparent)] hover:bg-[color-mix(in_oklab,var(--foreground)_5%,transparent)] hover:ring-[color-mix(in_oklab,var(--foreground)_28%,transparent)]",
    primary: "bg-primary text-primary-foreground hover:bg-[color-mix(in_oklab,var(--primary)_86%,var(--signal))] active:translate-y-px",
    ghost: "text-foreground hover:bg-[color-mix(in_oklab,var(--foreground)_6%,transparent)]",
    danger:
      "bg-transparent text-bad ring-1 ring-[color-mix(in_oklab,var(--bad)_30%,transparent)] hover:bg-[color-mix(in_oklab,var(--bad)_8%,transparent)]",
  }[variant];
  return (
    <button
      className={cn(
        "inline-flex items-center justify-center gap-1.5 rounded-full font-medium tracking-[-0.005em] transition-[background-color,box-shadow,color,transform] duration-150 outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:cursor-not-allowed disabled:opacity-40",
        size === "sm" ? "h-8 px-3.5 text-[13px]" : "h-10 px-5 text-[14px]",
        v,
        className,
      )}
      {...rest}
    />
  );
}

export function Empty({ title, hint, art, action }: { title: string; hint?: string; art?: boolean; action?: React.ReactNode }) {
  return (
    <div className="grid place-items-center px-6 py-14 text-center">
      {art && (
        <picture className="mb-5 block h-14 w-14 overflow-hidden rounded-full opacity-90">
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
      <p className="font-display text-[24px] leading-[1.15]">{title}</p>
      {hint && <p className="mt-2 max-w-[40ch] text-[13.5px] leading-[1.5] text-muted-foreground text-pretty">{hint}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const out = outOfCreditsBody(error);   // F-002: a paid action at 0 credits shows the one out-of-credits card, button included
  if (out) return <OutOfCredits message={out.message} button={out.button} />;
  return (
    <div
      role="alert"
      className="border-l-2 border-bad bg-[color-mix(in_oklab,var(--bad)_6%,transparent)] px-4 py-3 text-[14px] text-bad"
    >
      <p>{error instanceof Error ? error.message : String(error)}</p>
      {onRetry && <button type="button" onClick={onRetry} className="mt-2 text-[13px] font-medium underline decoration-current/40 underline-offset-2 hover:decoration-current">Try again</button>}
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={cn("animate-pulse rounded-[8px] bg-[color-mix(in_oklab,var(--foreground)_6%,transparent)]", className)} />;
}

/** G33: while a page's data loads, its title paints at once with a labelled skeleton under it (never a blank or a bare grey box). */
export function PageLoading({ title, eyebrow, rows = 2 }: { title: string; eyebrow?: string; rows?: number }) {
  return (
    <div className="grid gap-6" aria-busy="true">
      <PageHeader eyebrow={eyebrow} title={title} />
      <p role="status" className="text-[14px] text-muted-foreground">Loading your dashboard…</p>
      {Array.from({ length: rows }, (_, i) => <Skeleton key={i} className={i ? "h-28" : "h-44"} />)}
    </div>
  );
}

export function Stat({ label, value, tone }: { label: string; value: React.ReactNode; tone?: Tone }) {
  return (
    <div className="grid gap-1">
      <span
        className={cn(
          "font-display text-[40px] leading-[0.95] tabular-nums",
          tone === "bad" && "text-bad",
          tone === "warn" && "text-warn",
          tone === "ok" && "text-ok",
        )}
      >
        {value}
      </span>
      <span className="text-[12.5px] text-muted-foreground">{label}</span>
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
  // A22 read-after-write: a profile save (onboarding wizard, Profile page) refreshes every screen's data, so Get started shows it at once
  React.useEffect(() => { const h = () => run(); window.addEventListener("profile-saved", h); return () => window.removeEventListener("profile-saved", h); }, [run]);
  return { ...state, reload: run };
}
