/* Billing v2 B12: the pure maths behind the Billing view. No imports, so web/scripts/billing.test.mjs can run it under plain Node. */

export interface ActionPrice { credits: number; unit: string }

/** RESUME_f630ce8f 1g (F-06): the ONE way a price is written, on Billing and on Credits: "Free", "up to N" (metered) or "N".
 *  withUnit adds " credits" (Billing's list). The API's mode (credits.action_costs / usage.charge_rule) decides which. */
export function priceText(r: { mode?: string; credits?: number | null }, withUnit = false): string {
  if (r.mode === "free") return "Free";
  const n = (r.credits ?? 0).toLocaleString("en-GB", { maximumFractionDigits: 0 });
  return `${r.mode === "up_to" ? "up to " : ""}${n}${withUnit ? " credits" : ""}`;
}

/** Outcome lines shown before the raw credit number: "about 38 funnel builds, or 1,520 coaching answers". */
export const OUTCOME_ACTIONS: { key: string; one: string; many: string }[] = [
  { key: "funnel_build", one: "funnel build", many: "funnel builds" },
  { key: "coach_answer", one: "coaching answer", many: "coaching answers" },
  { key: "image", one: "image", many: "images" },
  { key: "video_1080p", one: "second of 1080p video", many: "seconds of 1080p video" },
];

export function outcomes(balance: number, actions: Record<string, ActionPrice>, max = 2): { key: string; count: number; label: string }[] {
  const out: { key: string; count: number; label: string }[] = [];
  for (const a of OUTCOME_ACTIONS) {
    const p = actions[a.key];
    if (!p || !(p.credits > 0)) continue;
    const count = Math.floor(Math.max(0, balance) / p.credits);
    out.push({ key: a.key, count, label: `${count.toLocaleString("en-GB")} ${count === 1 ? a.one : a.many}` });
    if (out.length >= max) break;
  }
  return out;
}

export function outcomeSentence(balance: number, actions: Record<string, ActionPrice>): string {
  const all = outcomes(balance, actions, OUTCOME_ACTIONS.length);
  if (!all.length) return "";
  const o = all.filter((x) => x.count > 0).slice(0, 2);   // A20: never "About 0 funnel builds"
  if (!o.length) { const a = OUTCOME_ACTIONS.find((x) => x.key === "coach_answer") ?? OUTCOME_ACTIONS[0]; return `Not enough for one ${a.one} yet`; }
  return "About " + o.map((x) => x.label).join(", or ");
}

/** A21: how many more credits an action needs than the balance holds (0 when it's covered). Never a "Balance after 0". */
export function shortfall(cost: number, balance: number): number {
  const c = Number(cost) || 0, b = Number(balance) || 0;
  return c > b ? Math.ceil(c - b) : 0;
}

/** Confirm tiers before an action: none under 100 credits, a cost preview from 100, and an "I understand" step from 1,000. */
export type ConfirmTier = "none" | "preview" | "understand";
export function confirmTier(cost: number): ConfirmTier {
  if (cost >= 1000) return "understand";
  if (cost >= 100) return "preview";
  return "none";
}

/** The confirm button is enabled only after an explicit tick for the 1,000+ tier. Nothing is pre-ticked. */
export function canConfirm(tier: ConfirmTier, ticked: boolean): boolean {
  return tier !== "understand" || ticked === true;
}

/** Per-credit price shown for a plan: monthly price / monthly credits. */
export function perCredit(priceMajor: number, credits: number): number {
  return credits > 0 ? priceMajor / credits : 0;
}

/** Annual plan price per month, for the monthly/annual toggle. */
export function monthlyEquivalent(annualMajor: number): number {
  return Math.round((annualMajor / 12) * 100) / 100;
}

/** The member-price of a pack for plan members (pack_member_discount pct), rounded to the cent. */
export function memberPrice(priceMajor: number, discountPct: number | null | undefined, onPaidPlan: boolean): number {
  if (!onPaidPlan || !discountPct) return priceMajor;
  return Math.round(priceMajor * (100 - discountPct)) / 100;
}

/** GBP for UK billing countries, USD otherwise (the member can switch). */
export function defaultCurrency(country: string | null | undefined): "usd" | "gbp" {
  return ["GB", "UK", "IM", "JE", "GG"].includes(String(country || "").toUpperCase()) ? "gbp" : "usd";
}

export const LOT_LABEL: Record<string, string> = {
  allowance: "Left from this cycle's allowance", rollover: "Rolled over", topup: "Top-up", welcome: "Welcome credits", promo: "Code",
  comp: "Added by support", dispute_won: "Restored", overdraft: "Owed",
};

/** QA audit 8 Dec: two grants in one cycle (the monthly allowance and a plan change) read as a duplicated line. Lots with the same label
    and the same use-by day are shown as one summed row. */
export function mergeLots<T extends { source: string; remaining: number; expires_at: number }>(lots: T[]): T[] {
  const out: T[] = []; const at = new Map<string, number>();
  for (const l of lots) {
    const k = `${LOT_LABEL[l.source] ?? l.source}|${l.expires_at ? new Date(l.expires_at * 1000).toISOString().slice(0, 10) : ""}`;
    const i = at.get(k);
    if (i === undefined) { at.set(k, out.length); out.push({ ...l }); } else out[i].remaining += l.remaining;
  }
  return out;
}
