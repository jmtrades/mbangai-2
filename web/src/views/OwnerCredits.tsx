/* Platform owner (W6): client workspaces' credit balances, per-workspace plan and adjustments, and the credits config
   (plans, packs, rates, margin, Stripe price -> plan mapping). Every save is validated and audited server-side. */
import * as React from "react";
import { api, type Me } from "@/lib/api";
import { dashboard } from "@/lib/dashboard";
import { Badge, Button, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, PageLoading, Skeleton, useAsync } from "@/components/ui";
import { Field, Input, Select } from "@/components/form";
import { TestTag, TestToggle, usePageTestFilter as useShowTest, withoutTests } from "@/components/TestFilter";
import { FirstWeek } from "@/components/FirstWeek";
import { LegalDetails } from "@/components/LegalDetails";
import { LaunchGrants } from "@/components/LaunchGrants";
import { SiteVisits } from "@/components/SiteVisits";
import { day, fmt, money, type CreditsConfig, type OwnerCredits as O } from "@/lib/credits";

const th = "py-2 font-medium";
export default function OwnerCredits(_: { me: Me; go: (k: string) => void }) {
  const [showTest, setShowTest] = useShowTest();
  const o = useAsync(() => dashboard<O & { partial?:boolean; truncated_note?:string }>("/api/owner/credits?include_test=" + (showTest ? 1 : 0)), [showTest]);
  if (o.error) return <ErrorBox error={o.error} />;
  if (!o.data) return <PageLoading eyebrow="Control" title="Client credits" />;
  return (
    <div className="grid gap-6">
      {o.data.partial && <p role="status">{o.data.truncated_note}</p>}
      <PageHeader eyebrow="Control" title="Client credits"
        subtitle="Every client plan includes a monthly credit allowance; clients buy packs when they run out, so usage costs are prepaid. Your own workspace is never charged."
        actions={<><Demo title="Example workspaces (practice data)" /><Badge tone={o.data.payments === "live" ? "ok" : "warn"}>Payments: {o.data.payments}</Badge></>} />
      <Workspaces data={o.data} reload={o.reload} showTest={showTest} setShowTest={setShowTest} />
      <LaunchGrants />
      <Metrics />
      <RevShare />
      <FirstWeek />
      <SiteVisits />
      <LegalDetails />
      {o.data.config.billing_v2 && <Allowances cfg={o.data.config} reload={o.reload} />}
      <Config cfg={o.data.config} reload={o.reload} />
    </div>
  );
}

function validAdjustment(value: string) {
  const amount = Number(value);
  return Number.isFinite(amount) && amount !== 0 && Math.abs(amount) < 10_000_000;
}

function Workspaces({ data, reload, showTest, setShowTest }: { data: O; reload: () => void; showTest: boolean; setShowTest: (v: boolean) => void }) {
  const [err, setErr] = React.useState<unknown>(); const [note, setNote] = React.useState("");
  const [grant, setGrant] = React.useState<Record<string, { amount: string; why: string }>>({});
  const plans = Object.entries(data.config.plans);
  const rows = withoutTests(data.workspaces, (w) => !!w.test, showTest);
  const nTest = data.test_total ?? 0;
  const [busy, setBusy] = React.useState("");   // sweep t981u: a second tap on Apply used to adjust the balance twice
  const setPlan = async (tid: string, plan: string) => { if (busy) return; setErr(undefined); setBusy(tid); try { await api(`/api/owner/credits/${tid}/plan`, { plan }); setNote(`Plan changed for ${tid}. This cycle's usage carries over.`); reload(); } catch (e) { setErr(e); } finally { setBusy(""); } };
  const doGrant = async (tid: string) => {
    const g = grant[tid]; if (busy || !g || !validAdjustment(g.amount)) return; setErr(undefined); setBusy(tid);
    try { await api(`/api/owner/credits/${tid}/grant`, { amount: Number(g?.amount), why: g?.why || "owner adjustment" }); setNote(`Adjusted ${tid} by ${g?.amount} credits.`); setGrant((x) => ({ ...x, [tid]: { amount: "", why: "" } })); reload(); }
    catch (e) { setErr(e); } finally { setBusy(""); }
  };
  return (
    <Card>
      <CardHeader title="Client workspaces" subtitle="Balances right now. Cycle dates are UTC. A negative adjustment removes credits (for example after a chargeback). Test workspaces are hidden unless you choose to show them." actions={<TestToggle count={nTest} show={showTest} onChange={setShowTest} />} />
      {note && <p role="status" className="mb-4 border-l-2 border-ok py-1 pl-4 text-[13.5px]">{note}</p>}
      {err !== undefined && <div className="mb-4"><ErrorBox error={err} /></div>}
      {!rows.length ? <Empty title={nTest && !showTest ? "Only test workspaces so far (hidden)" : "No client workspaces yet"} /> :
        <table className="w-full text-left text-[13px] [&_td]:px-2 [&_th]:px-2"><thead className="text-muted-foreground"><tr><th className={th}>Workspace</th><th className={th}>Plan</th><th className={`${th} text-right`}>Allowance left</th><th className={`${th} text-right`}>Top-ups</th><th className={`${th} text-right`}>Balance</th><th className={th}>Cycle ends</th><th className={th}>Adjust</th></tr></thead>
          <tbody>{rows.map((w) => (
            <tr key={w.tenant} className="border-t border-rule align-middle">
              <td className="py-2.5"><p className="font-medium">{w.name ?? w.tenant}{w.test && <> <TestTag /></>}</p><p className="text-[11.5px] text-muted-foreground">{w.tenant}{w.status !== "active" && ` · ${w.status ?? w.error}`}</p></td>
              <td>{w.status === "active" && <Select aria-label={`Plan for ${w.tenant}`} className="h-8 w-[130px]" value={w.plan} onChange={(e) => setPlan(w.tenant, e.target.value)}>{plans.map(([id, p]) => <option key={id} value={id}>{p.label}</option>)}</Select>}</td>
              <td className="text-right tabular-nums">{fmt(w.allowance_left)} of {fmt(w.allowance)} left</td>
              <td className="text-right tabular-nums">{fmt(w.topup_left)}</td>
              <td className="text-right tabular-nums">{w.out ? <Badge tone="bad">Out of credits</Badge> : w.low ? <Badge tone="warn">Running low: {fmt(w.balance)}</Badge> : fmt(w.balance)}</td>
              <td className="whitespace-nowrap">{day(w.cycle_end)}</td>
              <td>{w.status === "active" && <div className="flex gap-1.5">
                <Input aria-label="Credits (+/-)" className="h-8 w-[84px]" inputMode="decimal" placeholder="+/-" value={grant[w.tenant]?.amount ?? ""} onChange={(e) => setGrant((x) => ({ ...x, [w.tenant]: { ...x[w.tenant], amount: e.target.value } }))} />
                <Input aria-label="Reason" className="h-8 w-[130px]" placeholder="Reason" value={grant[w.tenant]?.why ?? ""} onChange={(e) => setGrant((x) => ({ ...x, [w.tenant]: { ...x[w.tenant], why: e.target.value } }))} />
                <Button size="sm" disabled={!!busy || !grant[w.tenant]?.amount?.trim() || !validAdjustment(grant[w.tenant].amount)} onClick={() => doGrant(w.tenant)}>{busy === w.tenant ? "Applying…" : "Apply"}</Button></div>}</td>
            </tr>))}</tbody></table>}
    </Card>
  );
}

function Allowances({ cfg, reload }: { cfg: CreditsConfig; reload: () => void }) {
  const [changes, setChanges] = React.useState<Record<string, string>>({});
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<unknown>();
  const [saved, setSaved] = React.useState(false);
  React.useEffect(() => { setChanges({}); }, [cfg.price_book_version]);
  const fields = Object.entries(cfg.plans).map(([id, p]) => ({
    key: id + "_monthly_credits", label: id === "free" ? "Free with invitation" : p.label, value: p.monthly_credits,
  }));
  fields.push({ key: "open_signup_monthly", label: "Free with open sign-up", value: cfg.open_signup_monthly ?? cfg.plans.free.monthly_credits });
  const patch = Object.fromEntries(fields.filter(f => changes[f.key] !== undefined && Number(changes[f.key]) !== f.value)
    .map(f => [f.key, Number(changes[f.key])]));
  const invalid = Object.values(patch).some(v => !Number.isSafeInteger(v) || v < 1 || v > 10_000_000);
  const publish = async () => {
    if (busy || invalid || !Object.keys(patch).length) return;
    setBusy(true); setError(undefined);
    try {
      await api("/api/owner/credits/price-book/publish", { ...patch, expected_version: cfg.price_book_version });
      setSaved(true); reload();
    } catch (e) { setError(e); } finally { setBusy(false); }
  };
  return <Card>
    <CardHeader title="Monthly allowances" subtitle="Free increases apply when the wallet next loads. Other changes take effect at renewal. Purchased credits stay intact."
      actions={<Button variant="primary" disabled={busy || invalid || saved || !Object.keys(patch).length} onClick={publish}>
        {busy ? "Publishing…" : "Publish allowances"}</Button>} />
    <div className="grid gap-4 sm:grid-cols-3">
      {fields.map(f => <Field key={f.key} label={f.label}>
        <Input type="number" min={1} max={10000000} step={1} disabled={busy} aria-label={f.label + " monthly credits"}
          value={changes[f.key] ?? f.value} onChange={e => { setSaved(false); setChanges({ ...changes, [f.key]: e.target.value }); }} />
      </Field>)}
    </div>
    {invalid && <p role="alert">Enter whole credits from 1 to 10,000,000.</p>}
    {error !== undefined && <ErrorBox error={error} />}
    {saved && <p role="status">Monthly allowances published.</p>}
  </Card>;
}

type Draft = Omit<CreditsConfig, "rate_credits" | "plan_prices"> & { plan_prices: [string, string][] };
const num = (v: string) => (v.trim() === "" ? NaN : Number(v));
function Config({ cfg, reload }: { cfg: CreditsConfig; reload: () => void }) {
  const init = (): Draft => ({ ...JSON.parse(JSON.stringify(cfg)), plan_prices: Object.entries(cfg.plan_prices ?? {}).filter(([, v]) => v).map(([k, v]) => [k, v as string]) });
  const [d, setD] = React.useState<Draft>(init);
  React.useEffect(() => setD(init()), [cfg]); // eslint-disable-line react-hooks/exhaustive-deps
  const [err, setErr] = React.useState<unknown>(); const [ok, setOk] = React.useState(false); const [busy, setBusy] = React.useState(false);
  const up = (f: (x: Draft) => void) => setD((x) => { const y: Draft = JSON.parse(JSON.stringify(x)); f(y); setOk(false); return y; });
  const save = async () => {
    setErr(undefined); setBusy(true);
    const removed = Object.keys(cfg.plan_prices ?? {}).filter((k) => !d.plan_prices.some(([p]) => p === k));
    const patch = {
      credit_usd: d.credit_usd, margin: d.margin, low_pct: d.low_pct, default_plan: d.default_plan, plans: d.plans, packs: d.packs,
      rates: Object.fromEntries(Object.entries(d.rates).map(([k, r]) => [k, "credits" in r ? { credits: r.credits } : { cost_usd: r.cost_usd, per: r.per }])),
      plan_prices: { ...Object.fromEntries(removed.map((k) => [k, null])), ...Object.fromEntries(d.plan_prices.filter(([p, v]) => p && v)) },
    };
    try { await api("/api/owner/credits/config", cfg.billing_v2 ? { low_pct: patch.low_pct, plan_prices: patch.plan_prices } : patch); setOk(true); reload(); } catch (e) { setErr(e); } finally { setBusy(false); }
  };
  const n = (v: number | undefined, f: (x: Draft, n: number) => void, label: string, step = "any") =>
    <Input aria-label={label} type="number" step={step} min={0} className="h-9" value={Number.isFinite(v as number) ? String(v) : ""} onChange={(e) => up((x) => f(x, num(e.target.value)))} />;
  return (
    <Card>
      <CardHeader title="Credits settings" subtitle="Applies to every client workspace from the next action. Provider costs are estimates until you replace them with real invoice figures."
        actions={<><Button onClick={() => { setD(init()); setOk(false); }}>Reset</Button><Button variant="primary" disabled={busy} onClick={save}>{busy ? "Saving…" : "Save settings"}</Button></>} />
      {ok && <p role="status" className="mb-4 border-l-2 border-ok py-1 pl-4 text-[13.5px]">Saved and audited.</p>}
      {err !== undefined && <div className="mb-4"><ErrorBox error={err} /></div>}
      <div className="grid gap-4 sm:grid-cols-4">
        {!cfg.billing_v2 && <><Field label="Margin over provider cost" hint={`${Math.round(d.margin * 100)}%`}>{n(d.margin, (x, v) => { x.margin = v; }, "Margin")}</Field>
        <Field label="1 credit = USD of cost" hint="after margin">{n(d.credit_usd, (x, v) => { x.credit_usd = v; }, "Credit value")}</Field></>}
        <Field label="Low-balance warning" hint={`below ${Math.round(d.low_pct * 100)}% of the allowance`}>{n(d.low_pct, (x, v) => { x.low_pct = v; }, "Low balance share")}</Field>
        {!cfg.billing_v2 && <Field label="Default plan"><Select aria-label="Default plan" className="h-9" value={d.default_plan} onChange={(e) => up((x) => { x.default_plan = e.target.value; })}>{Object.entries(d.plans).map(([id, p]) => <option key={id} value={id}>{p.label}</option>)}</Select></Field>}
      </div>
      {!cfg.billing_v2 && <><Sub title="Plans (monthly allowance)">
        {Object.entries(d.plans).map(([id, p]) => (
          <div key={id} className="grid grid-cols-[120px_1fr_1fr] items-center gap-3"><code className="text-[12px] text-muted-foreground">{id}</code>
            <Input aria-label={`${id} label`} className="h-9" value={p.label} onChange={(e) => up((x) => { x.plans[id].label = e.target.value; })} />
            {n(p.monthly_credits, (x, v) => { x.plans[id].monthly_credits = v; }, `${id} monthly credits`, "1")}</div>))}
      </Sub>
      <Sub title="Top-up packs">
        {Object.entries(d.packs).map(([id, p]) => (
          <div key={id} className="grid grid-cols-2 items-center gap-3 sm:grid-cols-[120px_1fr_120px_120px_90px]"><code className="text-[12px] text-muted-foreground">{id}</code>
            <Input aria-label={`${id} label`} className="h-9" value={p.label} onChange={(e) => up((x) => { x.packs[id].label = e.target.value; })} />
            {n(p.credits, (x, v) => { x.packs[id].credits = v; }, `${id} credits`, "1")}
            {n((p.price_minor ?? 0) / 100, (x, v) => { x.packs[id].price_minor = Math.round(v * 100); }, `${id} price`, "0.01")}
            <span className="text-[12.5px] text-muted-foreground">{money(p.price_minor || 0, p.currency)}</span></div>))}
      </Sub>
      <Sub title="Rates (credits per action)">
        {Object.entries(d.rates).map(([k, r]) => (
          <div key={k} className="grid grid-cols-[120px_1fr_1fr_140px] items-center gap-3"><code className="text-[12px] text-muted-foreground">{k}</code>
            {"credits" in r ? <>{n(r.credits, (x, v) => { x.rates[k] = { credits: v }; }, `${k} flat credits`)}<span className="text-[12.5px] text-muted-foreground">flat credits</span></>
              : <>{n(r.cost_usd, (x, v) => { x.rates[k].cost_usd = v; }, `${k} cost USD`)}{n(r.per, (x, v) => { x.rates[k].per = v; }, `${k} per units`, "1")}</>}
            <span className="text-right text-[12.5px] tabular-nums text-muted-foreground">now {k === "tokens" ? `${fmt((cfg.rate_credits[k] ?? 0) * 1000)} cr per 1,000` : `${fmt(cfg.rate_credits[k])} cr each`}</span></div>))}
      </Sub></>}
      <Sub title="Stripe subscription prices → plan" hint="When a client's subscription renews or changes tier, the price id (or lookup key) decides their plan. Leave empty until the Stripe products exist.">
        {d.plan_prices.map(([price, plan], i) => (
          <div key={i} className="grid grid-cols-[1fr_180px_90px] items-center gap-3">
            <Input aria-label="Stripe price id or lookup key" className="h-9" placeholder="price_… or lookup key" value={price} onChange={(e) => up((x) => { x.plan_prices[i][0] = e.target.value.trim(); })} />
            <Select aria-label="Plan" className="h-9" value={plan} onChange={(e) => up((x) => { x.plan_prices[i][1] = e.target.value; })}>{Object.entries(d.plans).map(([id, p]) => <option key={id} value={id}>{p.label}</option>)}</Select>
            <Button size="sm" variant="ghost" onClick={() => up((x) => { x.plan_prices.splice(i, 1); })}>Remove</Button></div>))}
        <div><Button size="sm" onClick={() => up((x) => { x.plan_prices.push(["", x.default_plan]); })}>Add a price</Button></div>
      </Sub>
    </Card>
  );
}
/* Billing v2 B4: revenue, margin by action, cohort NRR, deferred revenue and the alerts list (read-only). */
interface ActionRow { credits: number; revenue: number; provider_cost: number; margin: number; margin_pct: number | null }
interface MetricsResp {
  platform: { mrr: number; arr: number; arpu: number; paying: number; collected_subscriptions: number; collected_packs: number; refunds: number; chargebacks: number;
    breakage_credits: number; deferred_revenue: number; auto_refill_opted_in: number; auto_refill_rate_pct: number; auto_refills: number;
    free_to_paid_60d_pct: number | null; churned: number; nrr_cohorts: Record<string, number | null> };
  by_action: Record<string, ActionRow>; alerts: { kind: string; text: string }[];
}
const usd = (n: number) => n.toLocaleString("en-GB", { style: "currency", currency: "USD" });
function Metrics() {
  const m = useAsync(() => api<MetricsResp>("/api/owner/billing/metrics"), []);
  if (m.error) return <ErrorBox error={m.error} />;
  if (!m.data) return <Skeleton className="h-40" />;
  const p = m.data.platform; const acts = Object.entries(m.data.by_action).filter(([k, a]) => k !== "tokens" && a.revenue > 0).sort((a, b) => b[1].revenue - a[1].revenue);   // c87 P2-2: no token counts, no $0.00 rows
  const tiles: [string, string][] = [["MRR", usd(p.mrr)], ["ARR", usd(p.arr)], ["ARPU", usd(p.arpu)], ["Paying workspaces", fmt(p.paying)],
    ["Deferred revenue", usd(p.deferred_revenue)], ["Refunds (30 days)", usd(p.refunds)], ["Chargebacks (30 days)", usd(p.chargebacks)],
    ["Expired credits (30 days)", fmt(p.breakage_credits)], ["Automatic top-up on", `${fmt(p.auto_refill_opted_in)} (${p.auto_refill_rate_pct}%)`],
    ["Free to paid (60 days)", p.free_to_paid_60d_pct === null ? "-" : `${p.free_to_paid_60d_pct}%`], ["Moved to Free (unpaid)", fmt(p.churned)]];
  return (
    <Card>
      <CardHeader title="Revenue and margin" subtitle="Last 30 days. Revenue is recognised as credits are used, at the price the member actually paid for them." />
      {m.data.alerts.length > 0 && <ul role="status" className="mb-4 grid gap-1 border-l-2 border-warn pl-3 text-[13px]">{m.data.alerts.map((a, i) => <li key={i}>{a.text}</li>)}</ul>}
      <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-4">{tiles.map(([k, v]) => <div key={k}><p className="text-[12.5px] text-muted-foreground">{k}</p><p className="tabular-nums">{v}</p></div>)}</div>
      <Sub title="Margin by action">
        {acts.length === 0 ? <p className="text-[13px] text-muted-foreground">No paid usage in this period yet.</p> : (
          <table className="w-full text-left text-[13px]"><thead><tr className="text-muted-foreground"><th className={th}>Action</th><th className={th}>Credits</th><th className={th}>Revenue</th><th className={th}>Provider cost</th><th className={th}>Margin</th></tr></thead>
            <tbody>{acts.map(([k, a]) => <tr key={k}><td className="py-1">{k}</td><td className="tabular-nums">{fmt(a.credits)}</td><td className="tabular-nums">{usd(a.revenue)}</td><td className="tabular-nums">{usd(a.provider_cost)}</td>
              <td className={"tabular-nums " + (a.margin_pct !== null && a.margin_pct < 80 ? "text-bad" : "")}>{a.margin_pct === null ? "-" : `${a.margin_pct}%`}</td></tr>)}</tbody></table>)}
      </Sub>
      <Sub title="Net revenue retention by cohort" hint="This month's collected revenue from each sign-up month's paying workspaces, against that cohort's first paying month.">
        <div className="flex flex-wrap gap-4 text-[13px]">{Object.entries(p.nrr_cohorts).map(([c, v]) => <span key={c} className="tabular-nums">{c}: {v === null ? "-" : `${v}%`}</span>)}</div>
      </Sub>
    </Card>
  );
}

/* Billing v2 B13: the partner revenue-share statement. Reporting only: owner approval required, nothing is executed or sent. */
function RevShare() {
  const now = new Date(); const last = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - 1, 1));
  const [period, setPeriod] = React.useState(`${last.getUTCFullYear()}-${String(last.getUTCMonth() + 1).padStart(2, "0")}`);
  // D11: only ask the server for a whole YYYY-MM month. Typing in the box used to send one request per keystroke ("2026-1", "2026-",
  // "", ...), each refused with 400/422, which filled the console with errors while the owner edited the period.
  const ok = /^\d{4}-(0[1-9]|1[0-2])$/.test(period);
  const [asked, setAsked] = React.useState(period);
  React.useEffect(() => { if (!ok) return; const t = window.setTimeout(() => setAsked(period), 400); return () => window.clearTimeout(t); }, [period, ok]);
  const r = useAsync(() => api<{ partner: string; partner_total: number; statements: Record<string, { partner_pct: number; net_revenue: number; partner_share: number }> }>(`/api/owner/billing/revshare?period=${asked}`), [asked]);
  return (
    <Card>
      <CardHeader title={`${r.data?.partner ?? "Partner"} revenue share`} subtitle="Statement only: it needs your approval and nothing is paid or invoiced automatically." actions={
        <div className="flex items-center gap-2"><Input aria-label="Period (YYYY-MM)" className="h-9 w-28" value={period} onChange={(e) => setPeriod(e.target.value.trim())} />
          <a className="text-[13px] underline" href={`/api/owner/billing/revshare?period=${asked}&format=csv`}>CSV</a></div>} />
      {!ok && <p className="mb-2 text-[12.5px] text-muted-foreground">Type a month as YYYY-MM, for example {asked}.</p>}
      {r.error ? <ErrorBox error={r.error} /> : !r.data ? <Skeleton className="h-20" /> : (
        <div className="grid gap-2 text-[13.5px]">
          {Object.entries(r.data.statements).map(([k, s]) => <p key={k} className="tabular-nums">{k === "dfy" ? "Done-for-you" : "Member net revenue"}: {usd(s.net_revenue)} × {s.partner_pct}% = {usd(s.partner_share)}</p>)}
          <p className="font-medium tabular-nums">Total for {asked}: {usd(r.data.partner_total)}</p>
        </div>)}
    </Card>
  );
}

function Sub({ title, hint, children }: { title: string; hint?: string; children: React.ReactNode }) {
  return <div className="mt-8 grid gap-2.5"><p className="text-[13px] font-medium">{title}</p>{hint && <p className="-mt-1 max-w-[70ch] text-[12.5px] text-muted-foreground">{hint}</p>}{children}</div>;
}
