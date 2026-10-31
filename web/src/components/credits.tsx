/* Credits chip (header) and low / out-of-credits banner (W6). Both are fed by the X-Credits header and 402 bodies (lib/api.ts). */
import { Coins } from "lucide-react";
import { Button } from "@/components/ui";
import { cn } from "@/lib/utils";
import { fmt, day, type Credits } from "@/lib/credits";
import type { CreditState } from "@/lib/api";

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
