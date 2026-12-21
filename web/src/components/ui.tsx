/* MBang AI primitives (v5 precision, 3 Dec 2026). Shared by every screen: hairline panels, tight Geist display, mono labels, quiet
   precise controls (8px radius), one signal accent. Tokens live in index.css. */
import * as React from "react";
import { QueryClient, useQuery } from "@tanstack/react-query";
import { sessionSignal } from "@/lib/api";
import { cn } from "@/lib/utils";

/** C10: the shared wrapper for a wide table. The table scrolls sideways inside it, so the page never gets wider than the screen. */
export function TableScroll({ className, children }: { className?: string; children: React.ReactNode }) {
  return <div className={cn("max-w-full overflow-x-auto", className)}>{children}</div>;
}

export function Card({ className, children, ...rest }: React.HTMLAttributes<HTMLElement>) {
  return (
    <section
      className={cn(
        "panel min-w-0 px-5 pt-5 pb-3 text-card-foreground sm:px-6 sm:pt-6",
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
        <h2 className="text-[15px] font-semibold tracking-[-0.018em] text-foreground">{title}</h2>
        {subtitle && <p className="max-w-[62ch] text-[13px] leading-[1.5] text-muted-foreground text-pretty">{subtitle}</p>}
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
    <div className="mb-8 flex flex-wrap items-end justify-between gap-5 border-b border-border pb-6">
      <div className="min-w-0 max-w-[54rem]">
        {eyebrow && <p className="eyebrow mb-3 flex items-center gap-2"><span aria-hidden className="h-1.5 w-1.5 rounded-[2px] bg-signal" />{eyebrow}</p>}
        <h1 className="font-display text-[24px] leading-[1.15] text-balance sm:text-[30px]">
          {title}
        </h1>
        {subtitle && (
          <p className="mt-2.5 max-w-[62ch] text-[14.5px] leading-[1.55] text-muted-foreground text-pretty">{subtitle}</p>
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
/** True only for the programme owner or a coach on the owner instance. Members never see lesson, SOP or citation chips. */
export const StaffSourcesContext = React.createContext(false);
export const useStaffSources = () => React.useContext(StaffSourcesContext);
/** True only in a buyer / white-label workspace: neutral brand, never the owner's name. Programme members (community code) and the
 *  owner see the MBang AI brand (t216u/t217u). Feature gating stays on WorkspaceContext. */
export const NeutralContext = React.createContext(false);
/** Product name: "MBang AI" in every workspace (addendum section 1); a member's own business name is shown separately as theirs. */
import { NEUTRAL_BRAND, OWNER_BRAND } from "@/lib/brand";
import { OutOfCredits, outOfCreditsBody } from "@/components/out-of-credits";
export { NEUTRAL_BRAND, OWNER_BRAND };
export const useBrand = () => (React.useContext(NeutralContext) ? NEUTRAL_BRAND : OWNER_BRAND);
/** Brand mark: a signal tile with the product initial, set tight in Geist. Neutral workspaces get the neutral initial. */
export function BrandMark({ size = 28, letter, className }: { size?: number; letter?: string; className?: string }) {
  const l = letter ?? "M";   // the product mark for MBang AI, the same in every workspace (lib/brand.ts)
  return (
    <span aria-hidden className={cn("metal-fill relative inline-grid shrink-0 place-items-center rounded-full font-display font-medium tracking-[-0.04em] select-none", className)}
      style={{ width: size, height: size, fontSize: Math.round(size * 0.42), lineHeight: 1 }}>
      <span>{l}</span>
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
        "inline-flex h-5 items-center rounded-[4px] bg-[color-mix(in_oklab,var(--warn)_12%,transparent)] px-1.5 font-mono text-[10px] font-medium tracking-[0.06em] text-warn uppercase ring-1 ring-inset ring-[color-mix(in_oklab,var(--warn)_28%,transparent)]",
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
        "inline-flex h-5 items-center rounded-[4px] bg-[color-mix(in_oklab,var(--bad)_12%,transparent)] px-1.5 font-mono text-[10px] font-medium tracking-[0.06em] text-bad",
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
        "inline-flex h-[22px] items-center gap-1 rounded-[6px] px-2 text-[11.5px] font-medium whitespace-nowrap",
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
      "bg-[color-mix(in_oklab,var(--foreground)_3%,transparent)] text-foreground ring-1 ring-inset ring-[color-mix(in_oklab,var(--foreground)_13%,transparent)] hover:bg-[color-mix(in_oklab,var(--foreground)_7%,transparent)] hover:ring-[color-mix(in_oklab,var(--foreground)_22%,transparent)]",
    primary: "metal-fill font-semibold active:translate-y-px",   // v6: the one brushed-metal button
    ghost: "text-foreground hover:bg-[color-mix(in_oklab,var(--foreground)_6%,transparent)]",
    danger:
      "bg-transparent text-bad ring-1 ring-[color-mix(in_oklab,var(--bad)_30%,transparent)] hover:bg-[color-mix(in_oklab,var(--bad)_8%,transparent)]",
  }[variant];
  return (
    <button
      className={cn(
        "inline-flex items-center justify-center gap-1.5 rounded-[8px] font-medium tracking-[-0.01em] transition-[background-color,box-shadow,color,transform] duration-150 outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:cursor-not-allowed disabled:opacity-40",
        size === "sm" ? "h-8 px-3 text-[13px]" : "h-9 px-4 text-[13.5px]",
        v,
        className,
      )}
      {...rest}
    />
  );
}

export function Empty({ title, hint, art, action }: { title: string; hint?: string; art?: boolean; action?: React.ReactNode }) {
  return (
    <div className="tech-grid grid place-items-center rounded-[12px] border border-dashed border-border px-6 py-14 text-center">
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
      <p className="text-[16px] font-semibold tracking-[-0.02em] leading-[1.3]">{title}</p>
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
      className="rounded-[8px] border border-[color-mix(in_oklab,var(--bad)_30%,transparent)] bg-[color-mix(in_oklab,var(--bad)_7%,transparent)] px-4 py-3 text-[13.5px] text-bad"
    >
      <p>{error instanceof Error ? error.message : String(error)}</p>
      {onRetry && <button type="button" onClick={onRetry} className="mt-2 text-[13px] font-medium underline decoration-current/40 underline-offset-2 hover:decoration-current">Try again</button>}
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={cn("animate-pulse rounded-[8px] bg-[color-mix(in_oklab,var(--foreground)_5%,transparent)] ring-1 ring-inset ring-[color-mix(in_oklab,var(--foreground)_4%,transparent)]", className)} />;
}

/** t984u: an in-page panel that is still loading says so (a bare grey box read as broken for 3-6 seconds). */
export function LoadingBlock({ label = "Loading…", className = "h-40" }: { label?: string; className?: string }) {
  return (
    <div aria-busy="true" className="grid gap-3">
      <p role="status" className="flex items-center gap-2 text-[13px] text-muted-foreground"><span aria-hidden className="live-dot" />{label}</p>
      <Skeleton className={className} />
    </div>
  );
}

/** t985u: true once `active` has stayed true for `ms`. A read that is slow (or never comes back) must not leave a bare spinner forever. */
export function useSlow(active: boolean, ms = 12000) {
  const [slow, setSlow] = React.useState(false);
  React.useEffect(() => {
    if (!active) { setSlow(false); return; }
    const t = setTimeout(() => setSlow(true), ms);
    return () => clearTimeout(t);
  }, [active, ms]);
  return slow;
}
/** t985u: the loading state for a panel: a label and a skeleton, then after 3 seconds a plain line and a "Try again" button. */
export function LoadingOrSlow({ label = "Loading…", className = "h-40", onRetry }: { label?: string; className?: string; onRetry?: () => void }) {
  const slow = useSlow(true, 3000);
  return (
    <div aria-busy="true" className="grid gap-3" data-testid="loading-or-slow">
      <p role="status" className="flex items-center gap-2 text-[13px] text-muted-foreground"><span aria-hidden className="live-dot" />{label}</p>
      {slow ? (
        <div className="flex flex-wrap items-center gap-3 rounded-[10px] border border-border p-3 text-[13px]" data-testid="loading-slow">
          <span>This is taking longer than usual. It's still trying; you can wait, or try again.</span>
          {onRetry && <Button size="sm" onClick={onRetry}>Try again</Button>}
        </div>
      ) : <Skeleton className={className} />}
    </div>
  );
}

/** G33: while a page's data loads, its title paints at once with a labelled skeleton under it (never a blank or a bare grey box). */
export function PageLoading({ title, eyebrow, rows = 2 }: { title: string; eyebrow?: string; rows?: number }) {
  return (
    <div className="grid gap-6" aria-busy="true">
      <PageHeader eyebrow={eyebrow} title={title} />
      <p role="status" className="flex items-center gap-2 font-mono text-[12px] uppercase tracking-[0.06em] text-muted-foreground"><span aria-hidden className="live-dot" />Loading your dashboard…</p>
      {Array.from({ length: rows }, (_, i) => <Skeleton key={i} className={i ? "h-28" : "h-44"} />)}
    </div>
  );
}

export function Stat({ label, value, tone }: { label: string; value: React.ReactNode; tone?: Tone }) {
  return (
    <div className="grid gap-1">
      <span
        className={cn(
          "font-display text-[30px] leading-[1] tabular-nums",
          tone === "bad" && "text-bad",
          tone === "warn" && "text-warn",
          tone === "ok" && "text-ok",
        )}
      >
        {value}
      </span>
      <span className="font-mono text-[11px] uppercase tracking-[0.06em] text-muted-foreground">{label}</span>
    </div>
  );
}

// Only explicit resource keys share cached data. A closure with no key is private to its component.
const queries = new QueryClient({defaultOptions:{queries:{
  retry: false, staleTime: 8000, gcTime: 30000, refetchOnWindowFocus: false, networkMode: "always",
}}});
export function clearWorkspaceQueries() { queries.clear(); }
if (typeof window !== "undefined") {
  sessionSignal.sub(clearWorkspaceQueries);
  window.addEventListener("profile-saved", () => { void queries.invalidateQueries(); });
}

class ReadDeadline extends Error {}

type ReadOptions = { retryReadTimeout?: boolean; initialView?: boolean };

function readOptions<T>(fn: (signal: AbortSignal) => Promise<T>, queryKey: readonly unknown[], options?: ReadOptions) {
  return {
    queryKey,
    gcTime: queryKey[0] === "read" ? 30000 : 0,
    // A preloaded denial is a settled result, not a reason to repeat the request on mount.
    retryOnMount: !options?.initialView,
    // Opt-in for idempotent reads only. A late response from the cancelled
    // attempt cannot update the form. Auth errors and writes are never retried.
    retry: (count: number, error: Error) => !!options?.retryReadTimeout && count === 0 && error instanceof ReadDeadline,
    queryFn: async ({ signal }: { signal: AbortSignal }) => {
      const controller = new AbortController();
      const cancel = () => controller.abort();
      signal.addEventListener("abort", cancel, {once:true});
      let timer: ReturnType<typeof setTimeout> | undefined;
      try {
        const timeout = new Promise<never>((_, reject) => {
          timer = setTimeout(() => {
            reject(new ReadDeadline("This is taking longer than expected. Check your connection and try again."));
            cancel();
          }, 8000);
        });
        return { value: await Promise.race([fn(controller.signal), timeout]) };
      } finally {
        clearTimeout(timer);
        signal.removeEventListener("abort", cancel);
      }
    },
  };
}

// Share the exact request, deadline and auth handling with the first mounted view.
// Only start these reads after the current session and its permissions are known.
export function preloadViewRead<T>(resource: string, fn: (signal: AbortSignal) => Promise<T>) {
  void queries.prefetchQuery(readOptions(fn, ["read", resource], { retryReadTimeout: true, initialView: true }));
}

export function useAsync<T>(fn: (signal: AbortSignal) => Promise<T>, deps: React.DependencyList = [], resource?: string, options?: ReadOptions) {
  const instance = React.useId();
  const queryKey = resource ? ["read", resource, ...deps] : ["private", instance, ...deps];
  const query = useQuery(readOptions(fn, queryKey, options), queries);
  const initialResource = options?.initialView ? resource : undefined;
  React.useEffect(() => () => {
    // Never replay a previous visit's approval state when returning from another screen.
    if (initialResource) queries.removeQueries({queryKey: ["read", initialResource], exact: true, type: "inactive"});
  }, [initialResource]);
  const cancelRead = () => queries.cancelQueries({queryKey, exact: true});
  const {refetch} = query;
  const reload = React.useCallback(() => { void refetch(); }, [refetch]);
  // A successful write may return the full read model. Update only the entry
  // that originated the edit. Never repopulate a cleared or replaced workspace.
  const acceptSaved = (value: T) => {
    if (!query.data || queries.getQueryData(queryKey) !== query.data) return false;
    queries.setQueryData(queryKey, { value });
    return true;
  };
  return { data: query.data?.value as T | undefined, error: query.error ?? undefined, loading: query.isFetching, reload, cancelRead, acceptSaved };
}
