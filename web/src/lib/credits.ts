/* Credits (W6): shapes of /api/credits and /api/owner/credits*, plus the shared hook the header chip and banner use. */
import * as React from "react";
import { api, creditSignal, type CreditState } from "@/lib/api";

export interface Pack { label: string; credits: number; price_minor: number; currency: string; free_ok?: boolean }
export interface Ledger { ts: number; kind: string; amount: number; bucket: string; username: string; ref: string; detail: string; label?: string }
export interface Order { id: string; pack: string; credits: number; price_minor: number; currency: string; mode: string; status: string; created: number; paid: number | null }
export interface Credits {
  charged: boolean; message: string; plan?: string; plan_label?: string; allowance?: number; allowance_left?: number; topup_left?: number;
  balance?: number; reserved?: number; low?: boolean; out?: boolean; cycle_start?: number; cycle_end?: number;
  topup?: { packs: Record<string, Pack> }; subscription?: { linked: boolean; status: string; renews: number | null; awaiting_renewal: boolean };
  history?: Ledger[]; orders?: Order[]; payments?: "setup" | "test" | "live" | "blocked"; rates?: Record<string, number>;
  paid_open?: boolean; currency?: string; answer_cost?: number; answers_left?: number; out_message?: string; button?: { label: string; sub?: string; page?: string };   // F-002 / M-1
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

/** Balance for the signed-in workspace. Refetches when the X-Credits/402 signal changes or `bump` is called. */
export function useCredits(enabled: boolean) {
  const [c, set] = React.useState<Credits | null>(null);
  const [sig, setSig] = React.useState<CreditState>(creditSignal.get());
  const [n, bump] = React.useReducer((x: number) => x + 1, 0);
  React.useEffect(() => creditSignal.sub(setSig), []);
  React.useEffect(() => { addEventListener("credits-changed", bump); return () => removeEventListener("credits-changed", bump); }, []);
  React.useEffect(() => {   // item 6: back on the tab (a job may have finished meanwhile) also refetches
    const v = () => { if (document.visibilityState === "visible") bump(); };
    document.addEventListener("visibilitychange", v); return () => document.removeEventListener("visibilitychange", v);
  }, []);
  React.useEffect(() => {
    if (!enabled) return;
    let live = true;
    api<Credits>("/api/credits").then((j) => live && set(j), () => live && set(null));
    return () => { live = false; };
  }, [enabled, sig, n]);
  return { credits: c, signal: sig, reload: bump };
}
export const creditsChanged = () => dispatchEvent(new Event("credits-changed"));
