/* Credits (W6): shapes of /api/credits and /api/owner/credits*, plus the shared hook the header chip and banner use. */
import * as React from "react";
import { api, creditSignal, sessionSignal, type CreditState } from "@/lib/api";
import { createCreditStore, type CreditEvent } from "@/lib/creditStore";

export interface Pack { label: string; credits: number; price_minor: number | null; currency: string; free_ok?: boolean; price_pending?: boolean }
export interface Ledger { ts: number; kind: string; amount: number; bucket: string; username: string; ref: string; detail: string; label?: string }
export interface Order { id: string; pack: string; credits: number; price_minor: number; currency: string; mode: string; status: string; created: number; paid: number | null }
export interface Credits {
  charged: boolean; message: string; plan?: string; plan_label?: string; allowance?: number; allowance_left?: number; topup_left?: number;
  balance?: number; available?: number; reserved?: number; reserved_note?: string; unlimited?: boolean; low?: boolean; out?: boolean; cycle_start?: number; cycle_end?: number;
  topup?: { packs: Record<string, Pack> }; subscription?: { linked: boolean; status: string; renews: number | null; awaiting_renewal: boolean };
  history?: Ledger[]; orders?: Order[]; payments?: "setup" | "test" | "live" | "blocked"; rates?: Record<string, number>;
  studio_video?: { line: string; included_remaining: number; included_allowance: number; purchased: number; buy_url?: string | null; packs?: { plan_id: string; videos: number; price: number; currency: string; label: string; checkout_url: string }[] } | null;
  whop_credit_packs?: { plan_id: string; credits: number; price: number | null; currency: string; label: string; checkout_url: string }[]; paid_open?: boolean; membership?: { label: string; monthly: number; yearly: number; symbol: string; line: string; included_credits?: number; credits_line?: string; checkout?: WhopCheckout }; currency?: string; answer_cost?: number; answer_max?: number; chat_max?: number; read_max?: number; web_max?: number | null; rollover_pct?: number; rollover_text?: string; currency_note?: string; billing_currency?: string; answers_left?: number; out_message?: string; button?: { label: string; sub?: string; page?: string };   // F-002 / M-1
  launch_grant?: { amount: number; expires_at: number | null; label: string; covers: string } | null; build_needs?: Record<string, string>;   // L-41
  used_for?: Record<string, number>; used_for_all_time?: Record<string, number>;   // C16: counted from the ledger
  actions?: Record<string, { credits: number; unit?: string }>; estimates?: Record<string, { credits: number; unit?: string; basis?: string }>;   // A21
}
export interface Rate { cost_usd?: number; per?: number; credits?: number }
export interface CreditsConfig {
  credit_usd: number; margin: number; low_pct: number; default_plan: string; rates: Record<string, Rate>;
  plans: Record<string, { label: string; monthly_credits: number }>; packs: Record<string, Pack>; plan_prices: Record<string, string | null>;
  rate_credits: Record<string, number>;
}
export interface OwnerCredits {
  workspaces: { tenant: string; name?: string; status?: string; plan?: string; allowance?: number; allowance_left?: number; topup_left?: number; balance?: number; low?: boolean; out?: boolean; cycle_end?: number; error?: string }[];
  config: CreditsConfig; payments: string; clock: string;
}

export const fmt = (n?: number | null) => (n ?? 0).toLocaleString("en-GB", { maximumFractionDigits: n !== undefined && n !== null && Math.abs(n) < 10 ? 2 : 0 });
export const money = (minor: number, cur: string) => (minor / 100).toLocaleString("en-GB", { style: "currency", currency: cur.toUpperCase() });
export const day = (t?: number | null) => (t ? new Date(t * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }) + " (UTC)" : "");

/** P1-7: the one balance store every credits display reads (lib/creditStore.ts). P2-8: closed until setCreditsAllowed(true). */
export const creditStore = createCreditStore<Credits>(() => api<Credits>("/api/credits"));
if (typeof window !== "undefined") {   // installed once: whatever may have moved the balance refetches it for every display at the same time
  sessionSignal.sub(() => creditStore.setAllowed(false));
  addEventListener("credits-changed", () => { void creditStore.refresh(); });
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") void creditStore.refresh(); });   // item 6
  creditSignal.sub(() => { void creditStore.refresh(); });
}
/** P2-8: only a login whose features include "usage" may read GET /api/credits (setter, closer and student get 403). App sets this from me. */
export const setCreditsAllowed = (on: boolean) => creditStore.setAllowed(on);
/** P1-7: a chat or run stream event. A `done` that carries `credits` refetches the shared balance, so every pill and line updates. */
export const noteCreditEvent = (e: CreditEvent | null | undefined) => creditStore.noteEvent(e);

/** Balance for the signed-in workspace, from the shared store. Refetches when the X-Credits/402 signal changes or `reload` is called. */
export function useCredits(enabled: boolean) {
  const [c, set] = React.useState<Credits | null>(creditStore.get());
  const [sig, setSig] = React.useState<CreditState>(creditSignal.get());
  React.useEffect(() => creditSignal.sub(setSig), []);
  React.useEffect(() => {
    if (!enabled) return;
    const off = creditStore.subscribe(set);
    set(creditStore.get());
    void creditStore.ensure();
    return off;
  }, [enabled]);
  const reload = React.useCallback(() => { void creditStore.refresh(); }, []);
  return { credits: enabled ? c : null, signal: sig, reload };
}
export const creditsChanged = () => dispatchEvent(new Event("credits-changed"));

/** 3 Dec 2026: the Whop embedded checkout links for the membership (whop_billing.view). Null urls while it isn't open. */
export interface WhopCheckout { pending?: { credits?: string; video?: string }; provider: string; open: boolean; monthly_url: string | null; yearly_url: string | null; yearly_open: boolean }

/** Follow the header balance without triggering a request for each saved card. */
export function useCreditSnapshot() {
  return React.useSyncExternalStore(creditStore.subscribe, creditStore.get, () => null);
}
