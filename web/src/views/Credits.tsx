/* Credits (W6): the workspace's prepaid balance. The plan includes a monthly allowance; packs top it up when it runs out. */
import * as React from "react";
import { api, when, type Me } from "@/lib/api";
import { Badge, Button, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, PageLoading, Stat, useAsync } from "@/components/ui";
import { creditsChanged, day, fmt, money, useCredits, type Credits as C } from "@/lib/credits";
import { priceText } from "@/lib/billing";
import { OutOfCredits } from "@/components/out-of-credits";

const KIND: Record<string, string> = { tokens: "AI replies (per token)", browser_page: "Page read", media_render: "Image / video render", send: "Send (email, post, message)" };
const ACTION: Record<string, string> = { chat_quick: "Chat answer", coach_answer: "Coach answer", vsl_script: "VSL script", ad_review: "Ad review",
  funnel_review: "Funnel page review", video_review: "Video review", work_review: "Loom link review", footage_ad: "Ad from your footage", funnel_build: "Funnel build",
  webinar_build: "Hosted webinar build", image: "Image", video_1080p: "Video", voice_minute: "Voice", browser_minute: "Web research",
  followup_message: "Follow-up message", report_weekly: "Weekly report", board_pack: "Board pack" };
const USED: [string, string, string][] = [["webinars", "webinar build", "webinar builds"], ["funnels", "funnel build", "funnel builds"], ["ad_packs", "ad pack", "ad packs"],
  ["coaching_answers", "coach answer", "coach answers"], ["chat_answers", "chat answer", "chat answers"], ["reviews", "review", "reviews"], ["images", "image", "images"], ["videos", "video", "videos"]];
/* C16: what the credits were spent on this cycle, counted from the ledger */
function usedLine(u?: Record<string, number>): string {
  return USED.filter(([k]) => (u?.[k] ?? 0) > 0).map(([k, one, many]) => `${u![k]} ${u![k] === 1 ? one : many}`).join(", ");
}
const LEDGER: Record<string, string> = { cycle: "Allowance granted", debit: "Used", topup: "Top-up", expire: "Unused allowance expired", grant: "Adjustment", adjust: "Adjustment", plan: "Plan changed", refund: "Refund (credits removed)" };

// sweep t981u: the payment provider's status word in plain English (was printed raw: "Subscription past_due")
const SUB_STATUS: Record<string, string> = { active: "Subscription active", trialing: "Trial running", past_due: "Payment overdue", unpaid: "Payment overdue",
  canceled: "Subscription cancelled", cancelled: "Subscription cancelled", incomplete: "Payment not finished", incomplete_expired: "Payment not finished", paused: "Subscription paused" };

export default function Credits({ me }: { me: Me; go: (k: string) => void }) {
  const c = useAsync(() => api<C>("/api/credits"), []);
  const live = useCredits(true);   // P1-7: once loaded, the page shows the same shared balance as the header pill
  const [msg, setMsg] = React.useState<{ text: string; url?: string | null; order?: string; tone: "ok" | "warn" }>();
  const [err, setErr] = React.useState<unknown>(); const [busy, setBusy] = React.useState("");
  const params = new URLSearchParams(location.hash.split("?")[1] ?? "");
  const owner = me.user.role === "owner";
  const [confirming, setConfirming] = React.useState("");
  const [toast, setToast] = React.useState("");
  React.useEffect(() => {   // F-003: back from Stripe Checkout -> ask the server to check this order with Stripe now (no webhook needed)
    const q = new URLSearchParams(location.hash.split("?")[1] ?? "");
    const oid = q.get("order");
    if (!oid || !q.get("paid")) return;
    let live = true, n = 0;
    setConfirming("We're confirming your payment with Stripe. This usually takes a few seconds.");
    const tick = async () => {
      try {
        const r = await api<{ status: string; message: string }>(`/api/credits/orders/${encodeURIComponent(oid)}/reconcile`, {});
        if (!live) return;
        if (r.status === "paid") {
          setConfirming(""); setToast(r.message); c.reload(); creditsChanged(); history.replaceState(null, "", "#/credits");
          setTimeout(() => live && setToast(""), 8000); return;
        }
        if (r.status !== "pending") { setConfirming(""); setMsg({ text: r.message, tone: "warn" }); return; }
      } catch { /* Stripe or the app was slow: try again */ }
      if (!live) return;
      if (++n < 10) setTimeout(tick, 2000);
      else setConfirming("Still waiting for Stripe. Your credits appear here as soon as it confirms; you can leave this page.");
    };
    void tick();
    return () => { live = false; };
  }, []);   // eslint-disable-line react-hooks/exhaustive-deps
  if (c.error) return <ErrorBox error={c.error} />;
  if (!c.data) return <PageLoading eyebrow="Workspace" title="Credits" />;   // G33: the title paints at once
  const d = live.credits ?? c.data;
  if (!d.charged) return <div className="grid gap-6"><PageHeader eyebrow="Workspace" title="Credits" /><Empty title="No credits here" hint={d.message} /></div>;
  const buy = async (pack: string) => {
    if (busy) return;
    let leaving = false;
    setErr(undefined); setBusy(pack);
    try {
      const r = await api<{ order: string; mode: string; checkout_url: string | null; message: string }>("/api/credits/topup", { pack });
      if (r.checkout_url) { leaving = true; location.href = r.checkout_url; window.setTimeout(() => setBusy(""), 8000); return; }   // sweep t981u: buttons stay off while the browser leaves for checkout
      setMsg({ text: r.message, order: r.order, tone: "warn" }); c.reload();
    } catch (e) { setErr(e); } finally { if (!leaving) setBusy(""); }
  };
  const packs = Object.entries(d.topup?.packs ?? {});
  const joinList = async (pack: string) => {   // F-004: while paid plans are closed (recorded in the app, nothing is sent)
    setErr(undefined); setBusy(pack);
    try { const r = await api<{ message: string }>("/api/credits/paid-plan-list", { pack }); setMsg({ text: r.message, tone: "ok" }); }
    catch (e) { setErr(e); } finally { setBusy(""); }
  };
  const sub = d.subscription;
  // Link reviews are capped by the live estimates book, separately from video actions.
  const prices: NonNullable<C["actions"]> = { ...d.actions };
  if (d.estimates?.work_review) prices.work_review = d.estimates.work_review;
  return (
    <div className="grid gap-6">
      <PageHeader eyebrow="Workspace" title="Credits"
        subtitle={d.unlimited ? "Unlimited credits are included with your account." : `Your ${d.plan_label ? d.plan_label + " plan" : "plan"} includes ${fmt(d.allowance)} credits each billing cycle. Paid actions use the allowance first, then any top-ups.`}
        actions={<Demo title="Sample workspace: example data" />} />
      {d.launch_grant && <p role="status" className="border-l-2 border-ok py-1 pl-4 text-[13.5px]"><span className="font-medium">{d.launch_grant.label}</span>{d.launch_grant.covers && <> · {d.launch_grant.covers}</>}</p>}
      {confirming && <p role="status" className="flex items-center gap-2 border-l-2 border-warn py-1 pl-4 text-[13.5px]">
        <span aria-hidden className="inline-block h-3.5 w-3.5 animate-spin rounded-full border-2 border-current border-t-transparent" />{confirming}</p>}
      {toast && <div role="status" className="fixed inset-x-4 top-4 z-50 rounded-[10px] bg-ok px-4 py-3 text-[14px] font-medium text-background shadow-lg sm:left-auto sm:right-4 sm:w-[360px]">{toast}</div>}
      {params.get("cancelled") && <p role="status" className="border-l-2 border-warn py-1 pl-4 text-[13.5px]">Checkout cancelled. Nothing was charged.</p>}
      {d.out ? <OutOfCredits message={d.out_message} button={d.button} />
        : d.low ? <p role="status" className="border-l-2 border-warn py-1 pl-4 text-[13.5px]">{d.message}</p> : null}
      <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
        <Card><Stat label="Credits available" value={d.unlimited ? "Unlimited" : fmt(d.available ?? d.balance)} tone={d.out ? "bad" : d.low ? "warn" : undefined} /></Card>
        <Card><Stat label={`Allowance left of ${fmt(d.allowance)}`} value={fmt(d.allowance_left)} /></Card>
        <Card><Stat label="Top-up credits (roll over)" value={fmt(d.topup_left)} /></Card>
        <Card><Stat label="Reserved by actions in progress" value={fmt(d.reserved)} /></Card>
      </div>
      {d.reserved_note && <p role="status" className="text-sm">Total balance {fmt(d.balance)}. {d.reserved_note}</p>}
      {Object.keys(d.build_needs ?? {}).length > 0 && (
        <div className="grid gap-3 sm:grid-cols-2">
          {Object.entries(d.build_needs ?? {}).map(([key, message]) => (
            <div key={key} className="border-l-2 border-warn pl-4 text-[13px]">
              <p className="font-medium">{ACTION[key] ?? "Build"}</p>
              <p className="mt-1 text-muted-foreground">{message}</p>
            </div>
          ))}
        </div>
      )}
      {!d.unlimited && d.answer_cost !== undefined && <p className="text-[13.5px] text-muted-foreground">
        {(d.chat_max ?? d.actions?.chat_quick?.credits) ? `A chat answer uses up to ${fmt(d.chat_max ?? d.actions?.chat_quick?.credits ?? 0)} credits and never more; a question back to you is free. ` : ""}{d.read_max ? `Reading a page you link uses up to ${fmt(d.read_max)} credits, all in. ` : ""}{d.web_max ? `An answer that searches the live web uses up to ${fmt(d.web_max)}. ` : ""}A coach answer uses up to {fmt(d.answer_max ?? d.answer_cost)} credits{d.answer_max && d.answer_max !== d.answer_cost ? ` (yours average ${fmt(d.answer_cost)})` : ""}. You have about {fmt(d.answers_left ?? 0)} answer{d.answers_left === 1 ? "" : "s"} left.</p>}
      <Card>
        <CardHeader title="Billing cycle" subtitle={sub?.linked
          ? (sub.awaiting_renewal ? `Your subscription period ended${day(sub.renews) ? ` on ${day(sub.renews)}` : ""}. The new allowance arrives when the renewal payment goes through. Top-ups still work.` : `Follows your subscription. ${day(sub.renews) ? `The allowance refreshes when it renews on ${day(sub.renews)}.` : "The allowance refreshes each time it renews."} ${d.rollover_text ?? ""}`.trim())
          : `This cycle: ${day(d.cycle_start)} to ${day(d.cycle_end)}. ${d.rollover_text ?? ""}`.trim()}
          actions={sub?.linked ? <Badge tone={sub.status === "active" || sub.status === "trialing" ? "ok" : "warn"}>{SUB_STATUS[sub.status] || "Subscription needs attention"}</Badge>
            : d.plan === "membership" ? <Badge tone="ok">Membership active</Badge> : <Badge>No subscription</Badge>} />
      </Card>
      {d.membership && <Card data-testid="membership">
        <CardHeader title={d.membership.label} subtitle={`${d.membership.line}.${d.membership.credits_line ? ` ${d.membership.credits_line}.` : ""}${d.membership.checkout?.open || d.paid_open ? "" : " Card payments open shortly: you'll be able to join from here. Nothing is charged until then."}`}
          actions={d.plan === "membership" ? <Badge tone="ok">Your plan</Badge> : undefined} />
        {d.plan !== "membership" && d.membership.checkout?.open && <div className="flex flex-wrap items-center gap-2 px-1 pb-1" data-testid="whop-join">
          {d.membership.checkout.monthly_url && <a className="inline-flex h-8 items-center rounded-md bg-foreground px-3 text-[13px] font-medium text-background" href={d.membership.checkout.monthly_url}>Join monthly · {d.membership.symbol}{d.membership.monthly.toLocaleString("en-US")}</a>}
          {d.membership.checkout.yearly_url
            ? <a className="inline-flex h-8 items-center rounded-md px-3 text-[13px] font-medium ring-1 ring-border" href={d.membership.checkout.yearly_url}>Join yearly · {d.membership.symbol}{d.membership.yearly.toLocaleString("en-US")}</a>
            : <span className="text-[12.5px] text-muted-foreground">Yearly checkout opens shortly.</span>}
          <span className="text-[12px] text-muted-foreground">Secure checkout by {d.membership?.checkout?.provider === "commas" ? "Commas" : "Whop"}.</span>
        </div>}
      </Card>}
      {d.studio_video && <Card data-testid="studio-video-ads">
        <CardHeader title="Video Ads" subtitle={d.studio_video.line} />
        <p className="text-[13.5px] text-muted-foreground">Every paid month includes 3 Video Ads. One Video Ad credit covers up to 15 seconds. Longer ads use more credits. A motion preview uses no Video Ad credit. Standard workspace credits may apply.</p>
        {d.membership?.checkout?.pending?.video && <p><a className="underline" href={d.membership.checkout.pending.video}>Check your last video order</a></p>}
        {(d.studio_video.packs?.length ?? 0) > 0 ? <div className="mt-3 flex flex-wrap gap-2">
          {d.studio_video.packs!.map((p) => (
            <a key={p.plan_id} className="inline-flex h-8 items-center rounded-md bg-foreground px-3 text-[13px] font-medium text-background" href={p.checkout_url}>Top Up Video Ads · {p.label} · ${p.price.toLocaleString("en-US")}</a>
          ))}
        </div> : d.studio_video.buy_url ? <a className="mt-3 inline-flex h-8 items-center rounded-md bg-foreground px-3 text-[13px] font-medium text-background" href={d.studio_video.buy_url}>Top Up Video Ads</a> : null}
      </Card>}
      <Card>
        <CardHeader title="Buy more credits" subtitle={(d.whop_credit_packs?.length ?? 0) > 0 ? "One-off packs, added to your balance once your payment clears." : d.membership?.checkout?.provider === "commas" ? "No extra packs are available right now." : !d.paid_open ? "Paid plans open soon. Join the list and we'll tell you here when you can buy." : owner ? "One-off packs, added straight to your balance." : "Only the workspace owner can buy credits."} />
        {msg && <p role="status" className={`mb-4 border-l-2 py-1 pl-4 text-[13.5px] ${msg.tone === "ok" ? "border-ok" : "border-warn"}`}>{msg.text}</p>}
        {err !== undefined && <div className="mb-4"><ErrorBox error={err} onRetry={() => { setErr(undefined); c.reload(); }} /></div>}
        {d.membership?.checkout?.pending?.credits && <p><a className="underline" href={d.membership.checkout.pending.credits}>Check your last credit order</a></p>}
        {(d.whop_credit_packs?.length ?? 0) > 0 ? <div className="grid gap-3 sm:grid-cols-3" data-testid="whop-credit-packs">
          {d.whop_credit_packs!.map((p) => (
            <div key={p.plan_id} className="grid gap-3 rounded-[14px] p-5 ring-1 ring-[color-mix(in_oklab,var(--foreground)_10%,transparent)]">
              <p className="font-display text-[28px] leading-none tabular-nums">{fmt(p.credits)}</p>
              <p className="text-[13px] text-muted-foreground">credits{p.price == null ? "" : ` · ${p.currency === "usd" ? "$" : p.currency.toUpperCase() + " "}${p.price.toLocaleString("en-US")}`}</p>
              <a className="inline-flex h-8 items-center justify-center rounded-md bg-foreground px-3 text-[13px] font-medium text-background" href={p.checkout_url}>Buy more credits</a>
              <span className="text-[12px] text-muted-foreground">Secure checkout by {d.membership?.checkout?.provider === "commas" ? "Commas" : "Whop"}.</span>
            </div>
          ))}
        </div> : d.membership?.checkout?.provider === "commas" ? null : <div className="grid gap-3 sm:grid-cols-3">
          {packs.map(([id, p]) => (
            <div key={id} className="grid gap-3 rounded-[14px] p-5 ring-1 ring-[color-mix(in_oklab,var(--foreground)_10%,transparent)]">
              <p className="font-display text-[28px] leading-none tabular-nums">{fmt(p.credits)}</p>
              <p className="text-[13px] text-muted-foreground">credits · {p.price_minor == null ? "Price coming soon" : money(p.price_minor, p.currency)}</p>
              {d.answer_cost && p.price_minor != null ? <p className="text-[12.5px] text-muted-foreground">per answer ≈ {money(Math.round(p.price_minor * d.answer_cost / p.credits), p.currency)}</p> : null}
              {p.free_ok === false && d.plan === "free" ? <p className="text-[13px] text-muted-foreground">Needs a paid plan</p>
                : !d.paid_open ? <Button size="sm" disabled={!!busy} onClick={() => joinList(id)}>{busy === id ? "Adding you…" : "Join the paid-plan list"}</Button>
                : p.price_minor == null ? <p className="text-[13px] text-muted-foreground" data-testid="pack-not-on-sale">Not on sale yet</p>
                : <Button variant="primary" size="sm" disabled={!owner || !!busy} onClick={() => buy(id)}>{busy === id ? "Starting…" : `Buy ${p.label}`}</Button>}
            </div>
          ))}
        </div>}
        {/* addendum c87a9f85 P0-9: the same price book as /pricing (Image 140, not the old per-render rate) */}
        {Object.keys(prices).length ? (
          <div className="mt-6 text-[13px]">
            <h3 className="font-medium">Credit costs by action</h3>
            <dl className="mt-2 grid gap-x-8 lg:grid-cols-2">
              {Object.entries(prices).filter(([k, v]) => v.credits > 0 && ACTION[k]).map(([k, v]) => (
                <div key={k} className="flex justify-between gap-3 border-t border-rule py-2">
                  <dt>{ACTION[k]}</dt>
                  <dd className="shrink-0 text-right tabular-nums text-muted-foreground">
                    {k === "coach_answer" ? `up to ${fmt(d.answer_max ?? v.credits)}`
                      : k === "work_review" ? `up to ${fmt(v.credits)}` : priceText(v)}
                    {v.unit && !["build", "answer", "reply", "image", "review", "script", "report"].includes(v.unit) ? ` per ${v.unit}` : ""}
                  </dd>
                </div>
              ))}
            </dl>
            <p className="mt-3 text-muted-foreground">Settings are free.{d.currency_note ? ` ${d.currency_note}` : ""}</p>
          </div>
        )
          : d.rates && <p className="mt-5 text-[12.5px] leading-[1.6] text-muted-foreground">What things cost: {Object.entries(d.rates).filter(([, v]) => v > 0).map(([k, v]) => `${KIND[k] ?? k} ${k === "tokens" ? `${fmt(v * 1000)} per 1,000` : fmt(v)}`).join(" · ")}. Chat messages, tool calls and settings are free.</p>}
      </Card>
      {(d.orders?.length ?? 0) > 0 && <Card>
        <CardHeader title="Orders" />
        <div className="overflow-x-auto" role="region" tabIndex={0} aria-label="Orders"><table className="w-full text-left text-[13px]"><thead className="text-muted-foreground"><tr><th className="py-2 font-medium">Placed</th><th className="font-medium">Pack</th><th className="font-medium">Price</th><th className="font-medium">Status</th><th /></tr></thead>
          <tbody>{d.orders!.map((o) => (
            <tr key={o.id} className="border-t border-rule">
              <td className="py-2.5">{when(o.created)}</td><td>{fmt(o.credits)} credits</td><td>{money(o.price_minor, o.currency)}</td>
              <td><Badge tone={o.status === "paid" ? "ok" : o.status.includes("refund") ? "bad" : "neutral"}>{o.status.replace("_", " ")}</Badge></td>
              <td />
            </tr>))}</tbody></table></div>
      </Card>}
      <Card>
        <CardHeader title="Usage history" subtitle="Most recent first. Times are in your browser's time zone." />
        {usedLine(d.used_for) && <p className="mb-3 text-[13px] text-muted-foreground">This cycle: {usedLine(d.used_for)}.</p>}
        {!d.history?.length ? <Empty title="Nothing used yet" hint="Ask the coach a question or start a build from Home. Each one shows up here, so you can see what your credits bought." action={<Button size="sm" onClick={() => { location.hash = "#/agent"; }}>Ask the coach now</Button>} /> :
          <div className="overflow-x-auto" role="region" tabIndex={0} aria-label="Usage history"><table className="w-full text-left text-[13px]"><thead className="text-muted-foreground"><tr><th className="hidden py-2 font-medium sm:table-cell">When</th><th className="py-2 font-medium">What</th><th className="hidden font-medium sm:table-cell">Detail</th><th className="text-right font-medium">Credits</th></tr></thead>
            <tbody>{d.history.map((h, i) => (
              <tr key={i} className="border-t border-rule">
                <td className="hidden whitespace-nowrap py-2.5 sm:table-cell">{when(h.ts)}</td>
                <td className="py-2.5 pr-3 [overflow-wrap:anywhere]">
                  {h.label || (LEDGER[h.kind] ?? h.kind)}
                  <div className="mt-1 text-xs text-muted-foreground sm:hidden">
                    {when(h.ts)}
                    {(h.detail || h.ref) !== h.label && <div>{h.detail || h.ref}</div>}
                  </div>
                </td>
                <td className="hidden max-w-[44ch] truncate text-muted-foreground sm:table-cell" title={h.detail}>{h.detail || h.ref}</td>
                <td className={`text-right tabular-nums ${h.amount < 0 ? "" : "text-ok"}`}>{h.amount > 0 ? "+" : ""}{fmt(h.amount)}</td>
              </tr>))}</tbody></table></div>}
      </Card>
    </div>
  );
}
