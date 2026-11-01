/* Credits (W6): the workspace's prepaid balance. The plan includes a monthly allowance; packs top it up when it runs out. */
import * as React from "react";
import { api, when, type Me } from "@/lib/api";
import { Badge, Button, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, Skeleton, Stat, useAsync } from "@/components/ui";
import { creditsChanged, day, fmt, money, type Credits as C } from "@/lib/credits";

const KIND: Record<string, string> = { tokens: "AI replies (per token)", browser_page: "Page read", media_render: "Image / video render", send: "Send (email, post, message)" };
const LEDGER: Record<string, string> = { cycle: "Allowance granted", debit: "Used", topup: "Top-up", expire: "Unused allowance expired", grant: "Adjustment", adjust: "Adjustment", plan: "Plan changed", refund: "Refund (credits removed)" };

export default function Credits({ me }: { me: Me; go: (k: string) => void }) {
  const c = useAsync(() => api<C>("/api/credits"), []);
  const [msg, setMsg] = React.useState<{ text: string; url?: string | null; order?: string; tone: "ok" | "warn" }>();
  const [err, setErr] = React.useState<unknown>(); const [busy, setBusy] = React.useState("");
  const params = new URLSearchParams(location.hash.split("?")[1] ?? "");
  const owner = me.user.role === "owner";
  if (c.error) return <ErrorBox error={c.error} />;
  if (!c.data) return <Skeleton className="h-64" />;
  const d = c.data;
  if (!d.charged) return <div className="grid gap-6"><PageHeader eyebrow="Workspace" title="Credits" /><Empty title="No credits here" hint={d.message} /></div>;
  const refresh = () => { c.reload(); creditsChanged(); };
  const buy = async (pack: string) => {
    setErr(undefined); setBusy(pack);
    try {
      const r = await api<{ order: string; mode: string; checkout_url: string | null; message: string }>("/api/credits/topup", { pack });
      if (r.checkout_url) { location.href = r.checkout_url; return; }
      setMsg({ text: r.message, order: r.order, tone: "warn" }); c.reload();
    } catch (e) { setErr(e); } finally { setBusy(""); }
  };
  const testComplete = async (oid: string) => {
    setErr(undefined); setBusy(oid);
    try { await api(`/api/credits/orders/${oid}/test-complete`, {}); setMsg({ text: "TEST order completed. Credits added; nothing was charged.", tone: "ok" }); refresh(); }
    catch (e) { setErr(e); } finally { setBusy(""); }
  };
  const testMode = d.payments !== "live";
  const packs = Object.entries(d.topup?.packs ?? {});
  const sub = d.subscription;
  return (
    <div className="grid gap-6">
      <PageHeader eyebrow="Workspace" title="Credits"
        subtitle={`Your ${d.plan_label} plan includes ${fmt(d.allowance)} credits each billing cycle. Paid actions use the allowance first, then any top-ups. Top-ups don't expire.`}
        actions={<><Demo title="Sample workspace: example data" />{d.payments !== "live" && <Badge tone="warn">Payments: {d.payments === "test" ? "TEST mode" : d.payments === "blocked" ? "live sales off" : "not connected"}</Badge>}</>} />
      {params.get("paid") && <p role="status" className="border-l-2 border-ok py-1 pl-4 text-[13.5px]">Payment received. Credits appear as soon as Stripe confirms it, usually within a minute.</p>}
      {params.get("cancelled") && <p role="status" className="border-l-2 border-warn py-1 pl-4 text-[13.5px]">Checkout cancelled. Nothing was charged.</p>}
      {(d.out || d.low) && <p role="alert" className={`border-l-2 py-1 pl-4 text-[13.5px] ${d.out ? "border-bad text-bad" : "border-warn text-warn"}`}>{d.message}</p>}
      <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
        <Card><Stat label="Credits available" value={fmt(d.balance)} tone={d.out ? "bad" : d.low ? "warn" : undefined} /></Card>
        <Card><Stat label={`Allowance left of ${fmt(d.allowance)}`} value={fmt(d.allowance_left)} /></Card>
        <Card><Stat label="Top-up credits (roll over)" value={fmt(d.topup_left)} /></Card>
        <Card><Stat label="Reserved by actions in progress" value={fmt(d.reserved)} /></Card>
      </div>
      <Card>
        <CardHeader title="Billing cycle" subtitle={sub?.linked
          ? (sub.awaiting_renewal ? `Your subscription period ended on ${day(sub.renews)}. The new allowance arrives when the renewal payment goes through. Top-ups still work.` : `Follows your subscription. The allowance refreshes when it renews on ${day(sub.renews)}; unused allowance doesn't carry over.`)
          : `This cycle: ${day(d.cycle_start)} to ${day(d.cycle_end)}. Unused allowance doesn't carry over.`}
          actions={sub?.linked ? <Badge tone={sub.status === "active" || sub.status === "trialing" ? "ok" : "warn"}>Subscription {sub.status}</Badge> : <Badge>No subscription linked</Badge>} />
      </Card>
      <Card>
        <CardHeader title="Buy more credits" subtitle={owner ? "One-off packs, added straight to your balance." : "Only the workspace owner can buy credits."} />
        {msg && <p role="status" className={`mb-4 border-l-2 py-1 pl-4 text-[13.5px] ${msg.tone === "ok" ? "border-ok" : "border-warn"}`}>{msg.text}</p>}
        {err !== undefined && <div className="mb-4"><ErrorBox error={err} /></div>}
        <div className="grid gap-3 sm:grid-cols-3">
          {packs.map(([id, p]) => (
            <div key={id} className="grid gap-3 rounded-[14px] p-5 ring-1 ring-[color-mix(in_oklab,var(--foreground)_10%,transparent)]">
              <p className="font-display text-[28px] leading-none tabular-nums">{fmt(p.credits)}</p>
              <p className="text-[13px] text-muted-foreground">credits · {money(p.price_minor, p.currency)}</p>
              <Button variant="primary" size="sm" disabled={!owner || !!busy} onClick={() => buy(id)}>{busy === id ? "Starting…" : `Buy ${p.label}`}</Button>
            </div>
          ))}
        </div>
        {d.rates && <p className="mt-5 text-[12.5px] leading-[1.6] text-muted-foreground">What things cost: {Object.entries(d.rates).filter(([, v]) => v > 0).map(([k, v]) => `${KIND[k] ?? k} ${k === "tokens" ? `${fmt(v * 1000)} per 1,000` : fmt(v)}`).join(" · ")}. Chat messages, tool calls and settings are free.</p>}
      </Card>
      {(d.orders?.length ?? 0) > 0 && <Card>
        <CardHeader title="Orders" />
        <table className="w-full text-left text-[13px]"><thead className="text-muted-foreground"><tr><th className="py-2 font-medium">Placed</th><th className="font-medium">Pack</th><th className="font-medium">Price</th><th className="font-medium">Status</th><th /></tr></thead>
          <tbody>{d.orders!.map((o) => (
            <tr key={o.id} className="border-t border-rule">
              <td className="py-2.5">{when(o.created)}</td><td>{fmt(o.credits)} credits</td><td>{money(o.price_minor, o.currency)}{o.mode !== "live" && <Badge tone="warn" className="ml-2">TEST</Badge>}</td>
              <td><Badge tone={o.status === "paid" ? "ok" : o.status.includes("refund") ? "bad" : "neutral"}>{o.status.replace("_", " ")}</Badge></td>
              <td className="text-right">{testMode && owner && (o.status === "created" || o.status === "open") && <Button size="sm" disabled={!!busy} onClick={() => testComplete(o.id)}>Complete as TEST (no charge)</Button>}</td>
            </tr>))}</tbody></table>
      </Card>}
      <Card>
        <CardHeader title="Usage history" subtitle="Most recent first. Times are in your browser's time zone." />
        {!d.history?.length ? <Empty title="Nothing used yet" /> :
          <table className="w-full text-left text-[13px]"><thead className="text-muted-foreground"><tr><th className="py-2 font-medium">When</th><th className="font-medium">What</th><th className="font-medium">Detail</th><th className="text-right font-medium">Credits</th></tr></thead>
            <tbody>{d.history.map((h, i) => (
              <tr key={i} className="border-t border-rule">
                <td className="py-2.5 whitespace-nowrap">{when(h.ts)}</td><td>{LEDGER[h.kind] ?? h.kind}</td>
                <td className="max-w-[44ch] truncate text-muted-foreground" title={h.detail}>{h.detail || h.ref}</td>
                <td className={`text-right tabular-nums ${h.amount < 0 ? "" : "text-ok"}`}>{h.amount > 0 ? "+" : ""}{fmt(h.amount)}</td>
              </tr>))}</tbody></table>}
      </Card>
    </div>
  );
}
