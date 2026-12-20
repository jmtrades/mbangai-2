/* Credits chip (header) and low / out-of-credits banner (W6). Both are fed by the X-Credits header and 402 bodies (lib/api.ts). */
import * as React from "react";
import { Coins } from "lucide-react";
import { Button } from "@/components/ui";
import { cn } from "@/lib/utils";
import { fmt, useCredits, type Credits } from "@/lib/credits";
import { costConfirm, type CreditState, type CostQuote } from "@/lib/api";
import { canConfirm, confirmTier, shortfall } from "@/lib/billing";
import { useDialog } from "@/lib/a11y";
import { OutOfCredits } from "@/components/out-of-credits";

export function CreditsChip({ credits, onOpen }: { credits: Credits | null; onOpen: () => void }) {
  if (!credits?.charged) return null;
  const amount = fmt(credits.available ?? credits.balance);
  const detail = ` available${credits.reserved ? `, ${fmt(credits.reserved)} reserved for work in progress` : ""}. Open credits`;
  const tone = credits.out ? "text-bad ring-[color-mix(in_oklab,var(--bad)_35%,transparent)]" : credits.low ? "text-warn ring-[color-mix(in_oklab,var(--warn)_40%,transparent)]" : "text-muted-foreground ring-[color-mix(in_oklab,var(--foreground)_12%,transparent)]";
  return (
    <button type="button" onClick={onOpen} title={`${amount} credits${detail}`} data-testid="credits-pill"
      className={cn("inline-flex h-8 shrink-0 items-center gap-1.5 rounded-full px-2 sm:px-3 text-[13px] tabular-nums ring-1 transition-colors hover:text-foreground", tone)}>
      <Coins size={13} aria-hidden /><span>{amount}<span className="sr-only sm:not-sr-only"> credits</span><span className="sr-only">{detail}</span></span>
    </button>
  );
}

export function CreditsBanner({ credits, signal, onTopUp }: { credits: Credits | null; signal: CreditState; onTopUp: () => void }) {
  const out = credits?.charged ? !!credits.out : signal === "out";
  const low = !out && (credits?.charged ? !!credits.low : signal === "low");
  const [hidden, setHidden] = React.useState(false);
  if (!out && !low) return null;
  if (out) return <OutOfCredits className="mb-8" message={credits?.out_message} button={credits?.button} />;   // F-002 / M-1
  if (hidden) return null;
  const n = credits?.answers_left;
  return (   // F-002 / M-1: below 20% of the allowance, a calm line with the answers left; dismissable
    <div role="status" className="mb-8 flex items-center justify-between gap-3 border-l-2 border-warn py-1 pl-4 text-[13.5px]">
      <p className="min-w-0 max-w-[70ch]">
        {n !== undefined ? `You've used most of this month's credits: about ${fmt(n)} answer${n === 1 ? "" : "s"} left.` : `${fmt(credits?.balance)} credits left this cycle.`}{" "}
        <button type="button" className="underline underline-offset-2" onClick={onTopUp}>See credits</button>
      </p>
      <button type="button" aria-label="Hide this notice" onClick={() => setHidden(true)} className="grid h-11 w-11 shrink-0 place-items-center rounded-full text-muted-foreground hover:text-foreground">×</button>
    </div>
  );
}

/** A21 (retest 29b01706 item 8): what an action costs against the live balance, shown BEFORE it starts. `key` is a price-book action
 *  (webinar_build) or a measured estimate (webinar_script) from GET /api/credits. When the balance is short it says "You need N more",
 *  never "Balance after 0". Hidden in a workspace that isn't charged credits. */
export function CostLines({ items, className }: { items: { key: string; label: string; note?: string }[]; className?: string }) {
  const { credits: c } = useCredits(true);
  if (!c?.charged) return null;
  const bal = c.balance ?? 0;
  const available = c.available ?? bal;
  const rows = items.map((i) => ({ ...i, credits: c.actions?.[i.key]?.credits ?? c.estimates?.[i.key]?.credits })).filter((i) => (i.credits ?? 0) > 0);
  if (!rows.length) return null;
  return (
    <div data-testid="cost-lines" className={cn("grid gap-1 text-[13px]", className)}>
      {rows.map((i) => { const need = c.unlimited ? 0 : shortfall(i.credits!, available); return (
        <p key={i.key} data-testid={`cost-${i.key}`}><span className="font-medium">{i.label}</span>: about {fmt(i.credits)} credits{i.note ? ` (${i.note})` : ""}.{" "}
          {need > 0 ? <span className="text-warn">You need {fmt(need)} more credits. <a href="#/credits" className="font-medium underline underline-offset-2">Top up</a></span>
            : <span className="text-muted-foreground">Your balance covers it.</span>}</p>); })}
      <p className="text-muted-foreground" data-testid="cost-balance">Your balance: {fmt(bal)} credits.{!!c.reserved && ` ${fmt(available)} available now.`}</p>{/* P1-7: the header pill's store */}
    </div>
  );
}

/** Billing v2 B12: cost preview before an action of 100 credits or more. From 1,000 credits the member ticks "I understand" first
 *  (never pre-ticked). Under 100 credits nothing is shown and onConfirm runs straight away. */
export function CostPreview({ cost, what, balance, balanceAfter, upto, paidOpen, shortText, onConfirm, onCancel }: { cost: number; what: string; balance?: number; balanceAfter?: number; upto?: boolean; paidOpen?: boolean; shortText?: string; onConfirm: () => void; onCancel: () => void }) {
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
            {(balanceAfter ?? balance - cost) < 0 ? <><dt className="text-muted-foreground">You need</dt><dd className="text-right text-warn">{fmt(-(balanceAfter ?? balance - cost))} more</dd></>
              : <><dt className="text-muted-foreground">Balance after</dt><dd className="text-right">{fmt(balanceAfter ?? balance - cost)}</dd></>}
          </dl>)}
        {balance !== undefined && (balanceAfter ?? balance - cost) >= 0 && (
          <p className="mt-2 text-[13px] text-muted-foreground">Included in your credits.</p>)}
        {balance !== undefined && (balanceAfter ?? balance - cost) < 0 && (
          <p className="mt-2 text-[13px] text-warn">{shortText ? shortText : upto ? "It runs until your credits run out, then pauses. Nothing found so far is lost."
            : paidOpen ? `You need ${fmt(-(balanceAfter ?? balance - cost))} more credits for this. Top up first, or pick a smaller build.`
            : "Your credits don't cover this yet. Builds this size need a paid plan, and paid plans open soon. Nothing has been charged."}</p>)}
        {tier === "understand" && (
          <label className="mt-3 inline-flex items-start gap-2 text-[13.5px]"><input type="checkbox" checked={ticked} onChange={(e) => setTicked(e.target.checked)} />
            <span>I understand this uses {fmt(cost)} credits</span></label>)}
        <div className="mt-4 flex justify-end gap-2">
          <Button variant="ghost" onClick={onCancel}>Cancel</Button>
          <Button variant="primary" onClick={onConfirm} disabled={!canConfirm(tier, ticked) || (!upto && balance !== undefined && (balanceAfter ?? balance - cost) < 0)}>Go ahead</Button>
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
  return <CostPreview cost={q.quote.credits} what={q.quote.what} balance={q.quote.balance} balanceAfter={q.quote.balance_after} upto={q.quote.upto} paidOpen={q.quote.paid_open} shortText={q.quote.short_text}
    onConfirm={() => close(true)} onCancel={() => close(false)} />;
}
