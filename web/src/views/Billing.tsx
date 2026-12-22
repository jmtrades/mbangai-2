/* Billing (billing v2 B12): balance as outcomes first, the lot breakdown, plan card, plans grid, packs with the opt-in automatic top-up,
   history with CSV export, the member's own monthly spend cap, and plain pause / cancel. No countdowns, no "only N left". */
import * as React from "react";
import { api, type Me } from "@/lib/api";
import { Badge, Button, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, PageLoading, Stat, useAsync } from "@/components/ui";
import { day, fmt, type WhopCheckout } from "@/lib/credits";
import { currencyCode } from "@/lib/currency";
import { LOT_LABEL, mergeLots, defaultCurrency, memberPrice, monthlyEquivalent, outcomeSentence, priceText, shortfall, type ActionPrice } from "@/lib/billing";

interface Plan { id: string; label: string; credits: number; highlight: boolean; prices: Record<string, { m?: number; y?: number; founding_m?: number }> }
interface PackBook { credits: number; prices: Record<string, number>; free_ok?: boolean }
interface AutoRefill { enabled: number; pack_id: string; threshold: number; monthly_cap: number; used_this_month: number }
interface Summary {
  charged: boolean; message?: string; plan?: string; plan_label?: string; balance?: number; available?: number; reserved_note?: string; allowance?: number; cycle_end?: number;
  state?: string | null; frozen?: boolean; interval?: string; term_end?: number | null; founding?: boolean;
  lots: { source: string; remaining: number; expires_at: number }[]; plans: Plan[]; actions: Record<string, ActionPrice>;
  packs_book: Record<string, PackBook>; pack_prices?: Record<string, { currency: string; price_minor: number | null; price_pending: boolean }>; member_discount_pct?: number | null; auto_refill: AutoRefill | null;
  spend_cap_minor: number | null; spent_this_month_minor: number; upgrade_hint: { plan: string; label: string; saved_usd: number } | null;
  paused_jobs: { id: string; kind: string; title?: string; status?: string; need_credits?: number; message?: string | null }[]; roi: Record<string, number>; payments?: string;
  subscription?: { linked: boolean; status: string; renews: number | null };
  trial?: { ends: number; monthly: number; line: string };
  paid_open?: boolean; membership?: { label: string; line: string; credits_line?: string; checkout?: WhopCheckout }; currency?: string; charges?: Record<string, Charge>; rollover_text?: string; currency_note?: string;
}
const STATE: Record<string, string> = { past_due: "Payment didn't go through", grace: "Payment overdue", downgraded: "Moved to Free", paused: "Pages paused",
  canceled_pending: "Ends at the period end", active: "Active", free: "Free", included: "Included in your plan" };
const cur = (c: string, n: number) => n.toLocaleString("en-GB", { style: "currency", currency: c.toUpperCase() });
/** A21: the price list shown on Billing, in plain words. Anything the balance doesn't cover says how many more credits it needs. */
/** fix-all P0-9: each row shows the rule the action is really charged by (usage.charge_rule): a fixed price, or "up to N" for metered work. */
interface Charge { mode: "fixed" | "up_to" | "free"; credits: number; unit?: string }
const chargeOf = (d: Summary, k: string): Charge => d.charges?.[k] ?? { mode: "fixed", credits: d.actions[k]?.credits ?? 0 };
const PRICE_ROWS: [string, string][] = [["coach_answer", "Coaching answer"], ["chat_quick", "Quick chat reply"], ["ad_review", "Ad review"], ["funnel_review", "Funnel page review"],
  ["vsl_script", "VSL script"], ["image", "Image"], ["funnel_build", "Hosted funnel build"], ["webinar_build", "Hosted webinar build (pages, room, slides and reminders)"]];

export default function Billing(_: { me: Me; go: (k: string) => void }) {
  const s = useAsync(() => api<Summary>("/api/credits/billing"), []);
  const [annual, setAnnual] = React.useState(false);
  const [msg, setMsg] = React.useState(""); const [err, setErr] = React.useState<unknown>(); const [busy, setBusy] = React.useState("");
  const [arOn, setArOn] = React.useState(false); const [arPack, setArPack] = React.useState("pack_1k"); const [consent, setConsent] = React.useState("");
  const [confirmCancel, setConfirmCancel] = React.useState(false); const [cap, setCap] = React.useState("");
  const leaving = React.useRef(false);   // sweep t981u: once the browser is on its way to checkout the buttons stay off (a second tap started a second checkout)
  if (s.error) return <ErrorBox error={s.error} />;
  if (!s.data) return <PageLoading eyebrow="Workspace" title="Plan and billing" />;   // G33: the title paints at once
  // Quotes and resume decisions need the amount that is still spendable.
  const d = s.data;
  const available = d.available ?? d.balance ?? 0;
  // C3/B7 (248be6d9 retest): one currency per workspace (the workspace's billing currency, GBP unless the owner set USD), never the browser locale
  const wsCcy = currencyCode().toLowerCase();   // QA audit 8 Dec: no stored billing currency yet -> the workspace's own currency, never a guessed pound sign
  const ccy: "usd" | "gbp" = d.currency === "usd" ? "usd" : d.currency === "gbp" ? "gbp" : wsCcy === "usd" || wsCcy === "gbp" ? wsCcy : defaultCurrency("GB");
  const closed = d.paid_open === false;   // C3: while paid plans are closed, no Choose/Buy reaches checkout (same as Credits and /pricing)
  const joinList = (pack: string) => run(pack, async () => { const r = await api<{ message: string }>("/api/credits/paid-plan-list", { pack }); setMsg(r.message); });
  if (!d.charged) return <div className="grid gap-6"><PageHeader eyebrow="Workspace" title="Plan and billing" actions={<Demo title="Sample workspace: example data" />} /><Empty title="No billing here" hint={d.message} /></div>;
  const leave = (url: string) => { leaving.current = true; location.href = url; window.setTimeout(() => { leaving.current = false; setBusy(""); }, 8000); };
  const run = async (key: string, fn: () => Promise<void>) => { if (leaving.current) return; setErr(undefined); setBusy(key); try { await fn(); } catch (e) { setErr(e); } finally { if (!leaving.current) setBusy(""); } };
  const portal = () => run("portal", async () => { const r = await api<{ url: string }>("/api/credits/portal", {}); leave(r.url); });
  const subscribe = (plan: string) => run(plan, async () => {
    const r = await api<{ checkout_url?: string | null; message?: string }>("/api/credits/subscribe", { plan, interval: annual ? "y" : "m", currency: ccy });
    if (r.checkout_url) leave(r.checkout_url); else setMsg(r.message || "Saved. Card payments aren't switched on yet, so nothing was charged.");
  });
  const buy = (pack: string) => run(pack, async () => {
    const r = await api<{ checkout_url: string | null; message: string }>("/api/credits/topup", { pack });
    if (r.checkout_url) leave(r.checkout_url); else { setMsg(r.message); s.reload(); }
  });
  const loadConsent = (pack: string, on: boolean) => run("consent", async () => {
    setArOn(on); setArPack(pack);
    if (!on) { setConsent(""); return; }
    const r = await api<{ text: string; threshold: number; cap: number }>(`/api/credits/auto-refill/consent?pack=${encodeURIComponent(pack)}`);
    setConsent(r.text);
  });
  const enableAr = () => run("ar", async () => { await api("/api/credits/auto-refill", { pack: arPack, consent_text: consent, enabled: true }); setMsg("Automatic top-up is on."); setConsent(""); s.reload(); });
  const disableAr = () => run("ar", async () => { await api("/api/credits/auto-refill", { enabled: false }); setMsg("Automatic top-up is off."); setArOn(false); s.reload(); });
  const saveCap = () => run("cap", async () => {
    const n = Number(String(cap || "0").replace(/[,$£\s]/g, ""));
    if (!Number.isFinite(n) || n < 0) throw new Error("Enter the cap as a number, for example 200. Leave it empty for no cap.");
    await api("/api/credits/spend-cap", { monthly_cap_minor: Math.round(n * 100) }); setMsg(cap ? "Monthly spend cap saved." : "Monthly spend cap removed."); s.reload(); });
  const onPaid = d.plan !== "free";
  // sweep t981u: a pack with no price yet ("Price coming soon") has no Buy button; nobody is sent to a checkout for an unpriced item
  const noPrice = (id: string) => { const pp = d.pack_prices?.[id]; return !pp || pp.price_minor == null; };
  // t980u: a membership with no subscription behind it (a comped or invited workspace) is "Included", not "Free": it has the paid plan's credits
  const included = d.plan !== "free" && !d.subscription?.linked && (!d.state || d.state === "free");
  const stateKey = included ? "included" : (d.state || "");
  const commas = d.membership?.checkout?.provider === "commas";
  const ar = d.auto_refill && d.auto_refill.enabled ? d.auto_refill : null;
  const roi = Object.entries(d.roi || {});
  return (
    <div className="grid gap-6">
      <PageHeader eyebrow="Workspace" title="Plan and billing" actions={<Demo title="Sample workspace: example data" />} />
      {msg && <p role="status" className="text-[13.5px]">{msg}</p>}
      {err ? <ErrorBox error={err} /> : null}
      {!commas && d.state && ["past_due", "grace", "downgraded", "paused"].includes(d.state) && (
        <Card><CardHeader title={STATE[d.state]} /><p className="text-[13.5px] text-muted-foreground">Your credits and data are safe. Update your card in Manage billing and everything comes straight back.</p>
          <div className="mt-3"><Button onClick={portal} disabled={!!busy}>Manage billing</Button></div></Card>)}

      {d.trial && <Card data-testid="trial-note"><CardHeader title="Free trial" />
        <p className="text-[13.5px]">{d.trial.line}. Cancel anytime before then and nothing is charged.</p></Card>}

      <Card>
        <CardHeader title="Your balance" />
        <p className="text-[20px] font-medium">{outcomeSentence(available, d.actions) || `${fmt(available)} credits`}</p>
        <p className="mt-1 text-[13.5px] text-muted-foreground">{fmt(available)} credits available{d.cycle_end ? ` · allowance refreshes ${day(d.cycle_end)}` : ""}</p>
        {d.reserved_note && <p className="mt-2 text-[13px]">{d.reserved_note}</p>}
        {d.allowance !== undefined && <p data-testid="monthly-allowance" className="mt-1 text-[13.5px] text-muted-foreground">Your {d.plan_label} plan's monthly allowance: {fmt(d.allowance)} credits each cycle.</p>}
        {d.lots.length > 0 && (
          <div className="overflow-x-auto" role="region" tabIndex={0} aria-label="Credit expiry"><table className="mt-4 w-full text-[13.5px]"><caption className="sr-only">Where your credits come from</caption>
            <thead><tr className="text-left text-muted-foreground"><th className="py-1 font-normal">From</th><th className="font-normal">Credits</th><th className="font-normal">Use by</th></tr></thead>
            <tbody>{mergeLots(d.lots).map((l, i) => <tr key={i}><td className="py-1">{LOT_LABEL[l.source] ?? l.source}</td><td className="tabular-nums">{fmt(l.remaining)}</td><td>{day(l.expires_at)}</td></tr>)}</tbody>
          </table></div>)}
      </Card>

      {d.membership?.checkout?.provider === "commas" ? (
        <Card data-testid="manage-payment-method">
          <CardHeader title="Manage your payments" subtitle="Commas processes new payments. Use your receipt to manage your subscription." />
          <a href="/support" className="underline">Get billing support</a>
          <p className="mt-2 text-[13px]">For earlier subscriptions, use the management link on your original receipt.</p>
        </Card>
      ) : <Card data-testid="manage-payment-method">
        <CardHeader title="Manage billing & payment method" subtitle="Update your card, add a new payment method, download invoices, or manage your subscription directly in Whop." />
        <div className="flex flex-wrap items-center gap-2">
          <a href="https://whop.com/@me/settings/orders/" target="_blank" rel="noopener noreferrer"
            className="inline-flex h-9 items-center justify-center rounded-full bg-foreground px-4 text-[13.5px] font-medium text-background hover:opacity-90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">Manage billing & payment method</a>
          {d.subscription?.linked ? <Button variant="ghost" size="sm" onClick={portal} disabled={!!busy}>Open billing portal</Button> : null}
        </div>
        <p className="mt-2 text-[12.5px] text-muted-foreground">Opens Whop in a new tab. Sign in with the email you paid with.</p>
      </Card>}

      <Card>
        <CardHeader title="What things cost" subtitle="What each one is charged. “Up to” means it's charged for the AI work it uses, never more than that." />
        <ul className="grid gap-1 text-[13.5px]">{PRICE_ROWS.map(([k, label]) => [k, label, chargeOf(d, k)] as const).filter(([, , r]) => r.mode === "free" || r.credits > 0).map(([k, label, r]) => { const need = r.mode === "fixed" ? shortfall(r.credits, available) : 0; return (
          <li key={k} data-testid={`price-${k}`} className="flex flex-wrap items-baseline justify-between gap-x-3"><span>{label}</span>
            <span className="tabular-nums">{priceText(r, true)}{need > 0 ? <span className="ml-2 text-warn">You need {fmt(need)} more</span> : null}</span></li>); })}</ul>
        {d.rollover_text ? <p data-testid="rollover-text" className="mt-3 text-[12.5px] text-muted-foreground">{d.rollover_text}</p> : null}
      </Card>

      {d.paused_jobs.length > 0 && <Card><CardHeader title="Waiting" />
        <ul className="grid gap-2 text-[13.5px]">{d.paused_jobs.map((j) => j.status === "awaiting_confirm"
          ? <li key={j.id} className="flex flex-wrap items-center justify-between gap-3"><span>Your {j.title || j.kind} uses about {fmt(j.need_credits)} credits. {shortfall(j.need_credits ?? 0, available) > 0
                ? <span className="text-warn">You need {fmt(shortfall(j.need_credits ?? 0, available))} more credits for this. Top up first{j.kind === "webinar" ? ", or ask in the AI chat for the script and slides only (a much smaller build)" : ""}.</span>
                : "Waiting for your OK; nothing used yet."}</span>
              <span className="flex gap-2"><Button size="sm" variant="primary" disabled={shortfall(j.need_credits ?? 0, available) > 0 || !!busy} onClick={() => run("b" + j.id, async () => { await api(`/api/assistant/builds/${j.id}/confirm`, {}); setMsg(`Building your ${j.kind}.`); s.reload(); })}>Go ahead</Button>
                <Button size="sm" variant="ghost" disabled={!!busy} onClick={() => run("b" + j.id, async () => { await api(`/api/assistant/builds/${j.id}/cancel`, {}); setMsg("Cancelled. Nothing was used."); s.reload(); })}>Cancel</Button></span></li>
          : <li key={j.id} className="flex items-center justify-between gap-3"><span>{j.kind}: paused, nothing lost</span>{closed || noPrice("pack_1k") ? <span className="text-[13px] text-muted-foreground">Top-ups aren't on sale yet. It resumes when your allowance refreshes.</span> : <Button size="sm" disabled={!!busy} onClick={() => buy("pack_1k")}>Top up & resume</Button>}</li>)}</ul></Card>}

      <div className="grid gap-4 sm:grid-cols-3">
        <Card><Stat label="Plan" value={<>{d.plan_label}{d.founding && <Badge tone="ok" className="ml-2">Founding</Badge>}</>} /></Card>
        <Card><Stat label={included ? "Credits refresh" : d.interval === "y" ? "Annual term ends" : "Renews"} value={d.interval === "y" ? day(d.term_end) || "-" : day(d.subscription?.renews ?? d.cycle_end) || "-"} /></Card>
        <Card><Stat label="Status" value={d.trial ? "Free trial" : STATE[stateKey] || "-"} /></Card>
      </div>
      {!commas && d.subscription?.linked && <div><Button onClick={portal} disabled={!!busy}>Manage billing</Button></div>}

      {d.upgrade_hint && <Card><p className="text-[13.5px]">{d.upgrade_hint.label} would have saved you {cur("usd", d.upgrade_hint.saved_usd)} this month, based on your top-ups.</p></Card>}

      <Card>
        <CardHeader title="Plans" actions={!d.membership ? <div className="flex items-center gap-2 text-[13px]">
          <label className="inline-flex items-center gap-1"><input type="checkbox" checked={annual} onChange={(e) => setAnnual(e.target.checked)} /> Annual</label>
          <span className="text-muted-foreground">Prices in {ccy.toUpperCase()}</span></div> : undefined} />
        {d.currency_note ? <p data-testid="currency-note" className="mb-3 text-[13px] text-muted-foreground">{d.currency_note}</p> : null}
        {closed && d.membership?.checkout?.provider !== "commas" && !d.membership?.checkout?.open && <p className="mb-3 text-[13px] text-muted-foreground">Membership checkout runs through Whop. Use Manage billing & payment method above to update your card, add a new one, or download invoices.</p>}
        {d.membership ? (
          <div className="rounded-lg p-5 ring-1 ring-border" data-testid="membership">
            <h3 className="font-medium">{d.membership.label}</h3>
            <p className="mt-2 text-[20px] tabular-nums">{d.membership.line}.</p>
            {d.membership.credits_line && <p className="mt-1 text-[13px] text-muted-foreground">{d.membership.credits_line}.</p>}
            <div className="mt-3">{d.plan === "membership" ? <Badge tone="ok">Your plan</Badge> : d.membership.checkout?.open ? <span className="flex flex-wrap items-center gap-2" data-testid="whop-join">
              {d.membership.checkout.monthly_url && <a className="inline-flex h-8 items-center rounded-md bg-foreground px-3 text-[13px] font-medium text-background" href={d.membership.checkout.monthly_url}>Join monthly</a>}
              {d.membership.checkout.yearly_url ? <a className="inline-flex h-8 items-center rounded-md px-3 text-[13px] font-medium ring-1 ring-border" href={d.membership.checkout.yearly_url}>Join yearly</a> : <span className="text-[12.5px] text-muted-foreground">Yearly checkout opens shortly.</span>}
            </span> : closed ? <Button size="sm" onClick={() => joinList("membership")} disabled={!!busy}>Join the paid-plan list</Button> : <Button size="sm" onClick={() => subscribe("membership")} disabled={!!busy}>Choose {d.membership.label}</Button>}</div>
          </div>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {d.plans.filter((p) => p.id !== "free").map((p) => {
              const pr = p.prices[ccy] || {}; const price = annual ? monthlyEquivalent(pr.y ?? 0) : pr.m ?? 0;
              return (
                <div key={p.id} className={"rounded-lg p-4 ring-1 " + (p.highlight ? "ring-2 ring-foreground" : "ring-border")}>
                  <div className="flex items-center justify-between"><h3 className="font-medium">{p.label}</h3>{p.highlight && <Badge>Most chosen</Badge>}</div>
                  <p className="mt-2 text-[20px] tabular-nums">{cur(ccy, price)}<span className="text-[13px] text-muted-foreground"> / month{annual ? ", billed yearly" : ""}</span></p>
                  <p className="mt-1 text-[13px] text-muted-foreground">{fmt(p.credits)} credits a month · {outcomeSentence(p.credits, d.actions)}</p>
                  <div className="mt-3">{d.plan === p.id ? <Badge tone="ok">Your plan</Badge> : closed ? <Button size="sm" onClick={() => joinList(p.id)} disabled={!!busy}>Join the paid-plan list</Button> : <Button size="sm" onClick={() => subscribe(p.id)} disabled={!!busy}>Choose {p.label}</Button>}</div>
                </div>);
            })}
          </div>
        )}
      </Card>

      {commas ? <Card>
        <CardHeader title="Extra credits" subtitle="Video ads use the same workspace credits. See packs on the Credits page." />
        <a className="underline" href="#/credits">Open Credits</a>
      </Card> : <Card>
        <CardHeader title="Credit packs" />
        <div className="grid gap-3 sm:grid-cols-3">
          {Object.entries(d.packs_book).filter(([, p]) => onPaid || p.free_ok).map(([id, p]) => (
            <div key={id} className="rounded-lg p-4 ring-1 ring-border">
              <p className="font-medium">{fmt(p.credits)} credits</p>
              {(() => { const pp = d.pack_prices?.[id]; return !pp || pp.price_minor == null   /* master 3 Dec item 5: packs are in dollars; no pound price */
                ? <p className="text-[13.5px] text-muted-foreground" data-testid="pack-price-pending">Price coming soon</p>
                : <p className="text-[13.5px] tabular-nums">{cur("usd", memberPrice(pp.price_minor / 100, d.member_discount_pct, onPaid))}{onPaid && d.member_discount_pct ? <span className="text-muted-foreground"> plan member price</span> : null}</p>; })()}
              <div className="mt-2">{closed ? <Button size="sm" onClick={() => joinList(id)} disabled={!!busy}>Join the paid-plan list</Button> : noPrice(id) ? <span className="text-[13px] text-muted-foreground" data-testid="pack-not-on-sale">Not on sale yet</span> : <Button size="sm" onClick={() => buy(id)} disabled={!!busy}>{busy === id ? "Starting…" : "Buy"}</Button>}</div>
            </div>))}
        </div>
        <div className="mt-4 grid gap-2 text-[13.5px]">
          {ar ? (<p>Automatic top-up is on: {ar.pack_id} when you drop below {fmt(ar.threshold)} credits, at most {ar.monthly_cap} times a month ({ar.used_this_month} used). <Button size="sm" variant="ghost" onClick={disableAr} disabled={!!busy}>Turn off</Button></p>) : (
            <label className="inline-flex items-start gap-2"><input type="checkbox" checked={arOn} onChange={(e) => loadConsent(arPack, e.target.checked)} />
              <span>Top up automatically when I run low (recommended, optional)</span></label>)}
          {!ar && arOn && consent && (<div className="grid gap-2 rounded-lg p-3 ring-1 ring-border"><p>{consent}</p>
            <div className="flex gap-2"><Button size="sm" onClick={enableAr} disabled={!!busy}>Turn on</Button><Button size="sm" variant="ghost" onClick={() => loadConsent(arPack, false)}>Not now</Button></div></div>)}
        </div>
      </Card>}

      <Card>
        <CardHeader title="Monthly spend cap" />
        <p className="text-[13.5px] text-muted-foreground">Packs and automatic top-ups stop at this amount each month. Spent this month: {cur(ccy, (d.spent_this_month_minor || 0) / 100)}{d.spend_cap_minor ? ` of ${cur(ccy, d.spend_cap_minor / 100)}` : ""}.</p>
        <div className="mt-2 flex items-center gap-2"><label className="text-[13.5px]" htmlFor="cap">Cap</label>
          <input id="cap" inputMode="decimal" className="h-8 w-28 rounded-md px-2 ring-1 ring-border" placeholder="No cap" value={cap} onChange={(e) => setCap(e.target.value)} />
          <Button size="sm" onClick={saveCap} disabled={!!busy}>Save</Button></div>
      </Card>

      {roi.length > 0 && <Card><CardHeader title="What your workspace has done" />
        <div className="grid gap-4 sm:grid-cols-3">{roi.map(([k, v]) => <Stat key={k} label={k.replace(/_/g, " ")} value={fmt(v)} />)}</div></Card>}

      <Card>
        <CardHeader title="History" actions={<a className="text-[13.5px] underline" href="/api/credits/history.csv">Download CSV</a>} />
        <p className="text-[13.5px] text-muted-foreground">Every credit in and out, in plain words, is in the CSV and on the Credits page. Invoices are in Manage billing.</p>
      </Card>

      {onPaid && d.subscription?.linked && (
        <Card>
          <CardHeader title="Pause or cancel" />
          <p className="text-[13.5px] text-muted-foreground">Pausing keeps your data and pages for a small monthly fee. Cancelling keeps your plan until the end of the period you've paid for.</p>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button size="sm" variant="ghost" onClick={portal} disabled={!!busy}>Pause plan</Button>
            {!confirmCancel ? <Button size="sm" variant="ghost" onClick={() => setConfirmCancel(true)}>Cancel plan</Button>
              : <><span className="text-[13.5px]">Cancel at the end of this period?</span><Button size="sm" onClick={portal} disabled={!!busy}>Yes, cancel</Button><Button size="sm" variant="ghost" onClick={() => setConfirmCancel(false)}>Keep my plan</Button></>}
          </div>
        </Card>)}
    </div>
  );
}
