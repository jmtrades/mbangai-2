/* Credits chip (header) and low / out-of-credits banner (W6). Both are fed by the X-Credits header and 402 bodies (lib/api.ts). */
import * as React from "react";
import { Coins } from "lucide-react";
import { Button } from "@/components/ui";
import { cn } from "@/lib/utils";
import { fmt, day, type Credits } from "@/lib/credits";
import { costConfirm, type CreditState, type CostQuote } from "@/lib/api";
import { canConfirm, confirmTier } from "@/lib/billing";
import { useDialog } from "@/lib/a11y";

export function CreditsChip({ credits, onOpen }: { credits: Credits | null; onOpen: () => void }) {
  if (!credits?.charged) return null;
  const tone = credits.out ? "text-bad ring-[color-mix(in_oklab,var(--bad)_35%,transparent)]" : credits.low ? "text-warn ring-[color-mix(in_oklab,var(--warn)_40%,transparent)]" : "text-muted-foreground ring-[color-mix(in_oklab,var(--foreground)_12%,transparent)]";
  return (
    <button type="button" onClick={onOpen} title="Credits: open balance, usage and top-ups"
      className={cn("inline-flex h-8 shrink-0 items-center gap-1.5 rounded-full px-3 text-[13px] tabular-nums ring-1 transition-colors hover:text-foreground", tone)}>
      <Coins size={13} aria-hidden /><span>{fmt(credits.balance)}</span><span className="hidden sm:inline">credits</span>
    </button>
  );
}

export function CreditsBanner({ credits, signal, onTopUp }: { credits: Credits | null; signal: CreditState; onTopUp: () => void }) {
  const out = credits?.charged ? !!credits.out : signal === "out";
  const low = !out && (credits?.charged ? !!credits.low : signal === "low");
  if (!out && !low) return null;
  return (
    <div role={out ? "alert" : "status"} className={cn("mb-8 flex flex-wrap items-center justify-between gap-3 border-l-2 py-2 pl-4 text-[13.5px]", out ? "border-bad" : "border-warn")}>
      <p className="min-w-0 max-w-[70ch]">
        <span className={cn("font-medium", out ? "text-bad" : "text-warn")}>{out ? "Out of credits." : "Credits running low."}</span>{" "}
        <span className="text-muted-foreground">
          {out
            ? `Paid actions (AI replies, page reads, renders, sends) are paused until you top up${credits?.cycle_end ? ` or your allowance refreshes on ${day(credits.cycle_end)}` : ""}. Free actions keep working.`
            : `${fmt(credits?.balance)} credits left this cycle.`}
        </span>
      </p>
      <Button size="sm" variant={out ? "primary" : "default"} onClick={onTopUp}>Top up credits</Button>
    </div>
  );
}

/** Billing v2 B12: cost preview before an action of 100 credits or more. From 1,000 credits the member ticks "I understand" first
 *  (never pre-ticked). Under 100 credits nothing is shown and onConfirm runs straight away. */
export function CostPreview({ cost, what, balance, balanceAfter, upto, onConfirm, onCancel }: { cost: number; what: string; balance?: number; balanceAfter?: number; upto?: boolean; onConfirm: () => void; onCancel: () => void }) {
  const tier = confirmTier(cost);
  const [ticked, setTicked] = React.useState(false);
  const box = React.useRef<HTMLDivElement>(null);
  useDialog(box, onCancel, tier !== "none");   // Escape closes; Tab stays inside; focus returns to the opener
  React.useEffect(() => { if (tier === "none") onConfirm(); }, [tier]);   // eslint-disable-line react-hooks/exhaustive-deps
  if (tier === "none") return null;
  return (
    <div role="dialog" aria-modal="true" aria-labelledby="cost-preview-title" className="fixed inset-0 z-50 grid place-items-center bg-black/40 p-4">
      <div ref={box} className="w-full max-w-md rounded-xl bg-background p-5 ring-1 ring-border">
        <h2 id="cost-preview-title" className="text-[16px] font-medium">This uses {upto ? "up to" : "about"} {fmt(cost)} credits</h2>
        <p className="mt-2 text-[13.5px] text-muted-foreground">{what} If it fails for a technical reason, the credits come back.</p>
        {balance !== undefined && (
          <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1 text-[13.5px] tabular-nums">
            <dt className="text-muted-foreground">Your balance</dt><dd className="text-right">{fmt(balance)}</dd>
            <dt className="text-muted-foreground">Balance after</dt>
            <dd className={cn("text-right", (balanceAfter ?? balance - cost) < 0 && "text-warn")}>{fmt(Math.max(0, balanceAfter ?? balance - cost))}</dd>
          </dl>)}
        {balance !== undefined && (balanceAfter ?? balance - cost) < 0 && (
          <p className="mt-2 text-[13px] text-warn">{upto ? "It runs until your credits run out, then pauses. Nothing found so far is lost." : "You don't have enough yet: it pauses with nothing lost and builds by itself after a top-up."}</p>)}
        {tier === "understand" && (
          <label className="mt-3 inline-flex items-start gap-2 text-[13.5px]"><input type="checkbox" checked={ticked} onChange={(e) => setTicked(e.target.checked)} />
            <span>I understand this uses {fmt(cost)} credits</span></label>)}
        <div className="mt-4 flex justify-end gap-2">
          <Button variant="ghost" onClick={onCancel}>Cancel</Button>
          <Button variant="primary" onClick={onConfirm} disabled={!canConfirm(tier, ticked)}>Go ahead</Button>
        </div>
      </div>
    </div>
  );
}

/** Phase 2: mounted once in the app shell. Any api() write answered with 409 confirm_cost opens CostPreview here (credits, balance
 *  after, Cancel); "Go ahead" resends the same request with X-Confirm-Credits, Cancel sends nothing. */
export function CostConfirmHost() {
  const [q, setQ] = React.useState<{ quote: CostQuote; done: (ok: boolean) => void } | null>(null);
  React.useEffect(() => {
    costConfirm.set((quote) => new Promise<boolean>((done) => setQ({ quote, done })));
    return () => costConfirm.set(null);
  }, []);
  if (!q) return null;
  const close = (ok: boolean) => { q.done(ok); setQ(null); };
  return <CostPreview cost={q.quote.credits} what={q.quote.what} balance={q.quote.balance} balanceAfter={q.quote.balance_after} upto={q.quote.upto}
    onConfirm={() => close(true)} onCancel={() => close(false)} />;
}
