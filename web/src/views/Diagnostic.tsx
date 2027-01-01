import { ClientScope, useClientScope } from "@/components/ClientScope";
import * as React from "react";
import { api, type Me } from "@/lib/api";
import { Badge, Button, Card, CardHeader, Demo, ErrorBox, PageHeader, Skeleton, useStaffSources } from "@/components/ui";
import { Funnel } from "@/components/ui/funnel";
import { n } from "@/lib/format";
import { DiagnosticRate, percent, rateOf } from "@/lib/viewFormat";
import { neutral } from "@/lib/scrub";
import { cn } from "@/lib/utils";

interface Cite { file?: string; line?: number; lines?: string; quote?: string; title?: string; at?: string; kind?: string; ref?: string }
interface Bench { min_pct: number; good_pct: number | null; context: string; cite: Cite[] }
interface Stage {
  key: string; funnel: "outbound" | "webinar" | "ads"; label: string; numerator: number; denominator: number; rate_pct: number | null; channel: string | null;
  display_pct?: number | null; range_pct?: [number,number]; tentative?: boolean;
  benchmark: Bench | string; status: string; note?: string; see?: Cite[]; uplift_factor?: number; if_fixed?: { extra_closes_at_benchmark_min: number; assumes: string };
}
interface AdCost { label: string; value: number; benchmark?: string; note?: string; reading?: string; see?: Cite[]; cite?: Cite[]; your_target?: number; vs_target?: string }
interface Result {
  currency?: string;
  stages: Stage[]; ads: Record<string, AdCost>; bottleneck: Stage | null; others_below: string[]; demo: boolean;
  method: { rule: string; cite: Cite[] };
  prescription: { rules_only_fix: string; fix_cite: Cite[]; evidence: Cite[]; ai_prescription: { status: string; reason: string } } | null;
}
type Input = Record<string, unknown> & { demo?: boolean; label?: string };

const FIELDS = {
  outbound: ["sent", "opened", "quality_conversation", "link_sent", "booked", "showed", "closed"],
  webinar: ["page_visitors", "registrations", "attendees", "sales"],
  ads: ["impressions", "clicks", "spend", "leads", "booked_calls", "purchases", "cash_collected", "target_cpl", "target_cpa"],
} as const;
const FUNNEL = { outbound: "Outbound", webinar: "Webinar", ads: "Paid ads" } as const;
const STATUS: Record<string, [string, "neutral" | "ok" | "warn" | "bad"]> = {
  below: ["Below minimum", "bad"], ok: ["Meets minimum", "ok"], good: ["Good", "ok"], no_benchmark: ["No benchmark", "neutral"],
  too_few_to_judge: ["Too few to judge", "warn"], below_but_profitable: ["Below, but profitable", "warn"], no_data: ["No data", "neutral"],
};
const label = (k: string) => { const s = k.replace(/_/g, " ").replace(/\bcpl\b/i, "CPL").replace(/\bcpa\b/i, "CPA"); return s.charAt(0).toUpperCase() + s.slice(1); };
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const money = (v: number, currency: string) => currency + `${v.toLocaleString("en-GB", { maximumFractionDigits: v < 100 ? 2 : 0, minimumFractionDigits: v < 100 ? 2 : 0 })}`;

const diagnosticCurrency = (code?: unknown) => ({GBP: "£", EUR: "€", AUD: "A$", CAD: "C$", NZD: "NZ$", "A$": "A$", "C$": "C$", "NZ$": "NZ$", "£": "£", "€": "€"}[String(code).toUpperCase()] ?? "$");

export default function Diagnostic(props: {me: Me; go: (k: string) => void}) {
  const scope = useClientScope();
  return <><ClientScope {...scope} /><DiagnosticPanel key={scope.client} {...props} client={scope.client} /></>;
}
function DiagnosticPanel({ me, client }: {me: Me; go: (k: string) => void; client: string}) {
  const showSources = useStaffSources();
  const [currency, setCurrency] = React.useState(() => diagnosticCurrency(me.currency));
  const [input, setInput] = React.useState<Input | null>(null);
  const [result, setResult] = React.useState<Result | null>(null);
  const [busy, setBusy] = React.useState(false);
  const [err, setErr] = React.useState<unknown>();
  const [editing, setEditing] = React.useState(false);

  const run = React.useCallback(async (body: Input) => {
    setBusy(true); setErr(undefined); setResult(null);
    try {
      const response = await api<Result>("/api/diagnostic", { ...body, for_client: client });
      setCurrency(diagnosticCurrency(response.currency || body.currency || me.currency));
      setResult(response);
    } catch (e) { setErr(e); } finally { setBusy(false); }
  }, []);
  const loadDemo = React.useCallback(async () => {
    try { await api<Input>("/api/diagnostic/demo").then(async d => { setInput(d); setResult(null); if (d.demo || Object.keys(d.outbound ?? {}).length) await run(d); }); } catch (e) { setErr(e); }
  }, [run]);

  // The example is opt-in. Load real measurements once, before mounting the editable form.
  React.useEffect(() => {
    let live = true;
    api<Input>("/api/diagnostic/prefill?client=" + encodeURIComponent(client)).catch(() => ({ demo: false, label: "Start with your own numbers." }))
      .then(data => { if (live) { setInput(data); setEditing(true); } });
    return () => { live = false; };
  }, []);

  return (
    <>
      <PageHeader title="Funnel diagnostic"
        subtitle={showSources ? "Plain maths against the benchmarks in your own SOPs and lessons. It names one bottleneck at a time, the suggested fix, and the line every number comes from. No AI involved." : "Plain maths against your numbers. It names one bottleneck at a time and the next move. No AI involved."}
        actions={<Button size="sm" onClick={() => setEditing((v) => !v)} aria-expanded={editing}>{editing ? "Hide numbers" : "Enter your numbers"}</Button>} />

      {input?.demo && (
        <div className="border-l-2 border-rule pl-4 mb-4 flex flex-wrap items-center gap-2 py-2.5 text-[13px]">
          <Demo /> <span className="text-muted-foreground">Fictional numbers, not a real student or client. Enter your own to replace them.</span>
        </div>
      )}
      {!input && <p role="status" className="mb-4 text-sm text-muted-foreground">Checking saved measurements…</p>}
      {input?.label && !input.demo && <p className="mb-4 text-sm text-muted-foreground">{input.label}</p>}
      {editing && input && <NumbersForm currency={currency} key={String(input.demo)} input={input} busy={busy} onRun={(b) => { setInput(b); run(b); }} onDemo={loadDemo} />}
      {err !== undefined && <div className="mb-4"><ErrorBox error={err} /></div>}

      {!result ? (
        busy ? <div className="grid gap-4"><Skeleton className="h-44" /><Skeleton className="h-72" /></div>
          : <p className="text-[13.5px] text-muted-foreground">Enter your numbers above and run it, or run the example to see how it reads.</p>
      ) : (
        <div className={cn("grid gap-4 transition-opacity", busy && "opacity-60")}>
          <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
            <BottleneckCard r={result} />
            <FixCard r={result} />
          </div>
          <StagesCard r={result} />
          {Object.keys(result.ads).length > 0 && <AdsCard currency={currency} ads={result.ads} />}
          <p className="text-[12px] text-muted-foreground">Method: {neutral(result.method.rule)}. <Cites list={result.method.cite} inline /></p>
        </div>
      )}
    </>
  );
}

function BottleneckCard({ r }: { r: Result }) {
  const b = r.bottleneck;
  const over = Object.values(r.ads).filter(cost => cost.vs_target === "above target");
  if (!b || typeof b.benchmark === "string") return (
    <Card><CardHeader title="Bottleneck" actions={r.demo ? <Demo /> : undefined} />
      <p className="text-[14px]">{over.length ? over.map(c => c.label).join(", ") + " above target. Review lead quality and booking conversion." : r.stages.some(s => ["ok","good","below_but_profitable"].includes(s.status)) ? "No clear shortfall in the measured steps. Check any steps with missing data separately." : "There isn’t enough evidence to pick a bottleneck. Use counts from the same group, with at least 20 starting events for a benchmarked step."}</p>
    </Card>
  );
  const others = r.others_below.map((k) => r.stages.find((s) => s.key === k)?.label).filter(Boolean);
  return (
    <Card>
      <CardHeader title={b.tentative ? "Check with more data" : "Check this first"} subtitle={`${FUNNEL[b.funnel]}${b.channel ? ` · ${b.channel}` : ""}`} actions={r.demo ? <Demo /> : undefined} />
      <p className="text-[18px] font-semibold tracking-[-0.015em]">{b.label}</p>
      <div className="mt-3 flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <span className="text-[34px] leading-none font-semibold tabular-nums tracking-[-0.02em] text-bad"><DiagnosticRate stage={b} /></span>
        <span className="text-[13px] text-muted-foreground">vs a {b.benchmark.min_pct}% minimum{b.benchmark.good_pct ? `, ${b.benchmark.good_pct}% good` : ""} · {n(b.numerator)} of {n(b.denominator)}</span>
      </div>
      <Meter className="mt-4" rate={rateOf(b) ?? 0} bench={b.benchmark} status={b.status} big />
      {b.range_pct && <p className="mt-3 text-[13px] text-muted-foreground">
        The approximate 95% confidence interval runs from {percent(b.range_pct[0])}% to {percent(b.range_pct[1])}%.
        {b.tentative && " This includes the reference rate."}
      </p>}
      <p className="mt-3 text-[13px] text-muted-foreground">{b.key==="ctr"
        ? "Check your margin before changing profitable ads. A lower click rate can still bring in good customers."
        : cap(neutral(b.benchmark.context))+"."}</p>
      {!b.tentative && b.if_fixed && (
        <p className="border-l-2 border-rule pl-4 mt-3 py-2 text-[13px]">
          At the minimum this is about <span className="font-semibold tabular-nums">{b.if_fixed.extra_closes_at_benchmark_min}</span> more close{b.if_fixed.extra_closes_at_benchmark_min === 1 ? "" : "s"} on the same volume
          <span className="text-muted-foreground"> ({neutral(b.if_fixed.assumes)})</span>.
        </p>
      )}
      {others.length > 0 && <p className="mt-3 text-[12.5px] text-muted-foreground">Also below its minimum, for after this one: {others.join(", ")}.</p>}
      <Cites list={b.benchmark.cite} className="mt-4" />
    </Card>
  );
}

function FixCard({ r }: { r: Result }) {
  const p = r.prescription;
  if (r.bottleneck?.tentative) return <Card><CardHeader title="What to measure next" />
    <p className="text-[14px] leading-[1.65]">The observed rate is low, but this sample is consistent with the reference rate too.
      Keep the setup unchanged. Record the same step for a larger group over one complete period before moving spend or changing the offer.</p></Card>;
  if (!p) return <Card><CardHeader title="Next check" /><p className="text-[13px] text-muted-foreground">
    Compare two counts from the same period. Each benchmark needs at least 20 starting events. Missing counts stay unknown.
  </p></Card>;
  return (
    <Card>
      <CardHeader title="The fix" subtitle="From these numbers, this is the next move" />
      <p className="text-[14px] leading-[1.65]">{neutral(p.rules_only_fix)}</p>
      {/* t963u: members never see lesson/SOP citations or a Related lessons panel */}
      {p.ai_prescription.status !== "inactive" && <p className="mt-4 text-[12px] text-muted-foreground">{neutral(p.ai_prescription.reason)}</p>}
    </Card>
  );
}

function OutboundFunnel({ r }: { r: Result }) {
  const st = r.stages.filter((s) => s.funnel === "outbound");
  if (st.length < 2 || !st[0].denominator) return null;
  const name = (l: string) => l.split("→").pop()!.trim();
  const data = [{ category: st[0].label.split("→")[0].trim(), value: st[0].denominator }, ...st.map((s) => ({ category: name(s.label), value: s.numerator }))];
  const hi = st.findIndex((s) => s.key === r.bottleneck?.key);
  return <div className="px-5 pb-4"><Funnel config={{ data, title: "Outbound, step by step" }} highlight={hi >= 0 ? hi + 1 : undefined} /></div>;
}

function StagesCard({ r }: { r: Result }) {
  const funnels = (["outbound", "webinar", "ads"] as const).filter((f) => r.stages.some((s) => s.funnel === f));
  return (
    <Card className="p-0">
      <div className="px-5 pt-5"><CardHeader title="Every stage" subtitle="Rate at each step, against the minimum where there is one" actions={r.demo ? <Demo /> : undefined} /></div>
      <OutboundFunnel r={r} />
      {funnels.map((f) => (
        <section key={f} className="border-t border-border">
          <h3 className="bg-[var(--color-bg-secondary)] px-5 py-1.5 text-[11.5px] font-medium text-muted-foreground">
            {FUNNEL[f]}{f === "outbound" && r.stages.find((s) => s.funnel === f)?.channel ? ` · ${r.stages.find((s) => s.funnel === f)!.channel}` : ""}
          </h3>
          <ul>
            {r.stages.filter((s) => s.funnel === f).map((s) => {
              const isB = r.bottleneck?.key === s.key; const bench = typeof s.benchmark === "string" ? null : s.benchmark;
              return (
                <li key={s.key} className={cn("grid grid-cols-1 gap-x-6 gap-y-2 border-t border-border px-5 py-3 first:border-t-0 md:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)_9.5rem]", isB && "bg-[color-mix(in_oklab,var(--bad)_4%,transparent)]")}>
                  <div className="min-w-0">
                    <p className="text-[13.5px] font-medium">{s.label}{isB && <span className="ml-2 align-middle text-[11px] font-semibold tracking-wide text-bad uppercase">Bottleneck</span>}</p>
                    <p className="text-[12px] text-muted-foreground tabular-nums">{n(s.numerator)} of {n(s.denominator)}</p>
                    {s.note && <p className="mt-1 text-[12px] text-muted-foreground">{neutral(s.note)}</p>}
                    {(bench?.cite?.length || s.see?.length) ? <Cites list={[...(bench?.cite ?? []), ...(s.see ?? [])]} className="mt-1.5" compact /> : null}
                  </div>
                  <div className="grid content-start gap-1.5">
                    <div className="flex items-baseline justify-between gap-3 text-[13px]">
                      <span className="font-semibold tabular-nums"><DiagnosticRate stage={s} /></span>
                      <span className="text-[12px] text-muted-foreground">{bench ? `min ${bench.min_pct}%${bench.good_pct ? ` · good ${bench.good_pct}%` : ""}` : "No fixed benchmark"}</span>
                    </div>
                    <Meter rate={rateOf(s) ?? 0} bench={bench} status={s.status} />
                  </div>
                  <div className={cn("md:text-right", s.status === "no_benchmark" && "hidden md:block")}><Badge tone={(STATUS[s.status] ?? ["", "neutral"])[1]}>{(STATUS[s.status] ?? [label(s.status)])[0]}</Badge></div>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
    </Card>
  );
}

function AdsCard({ ads, currency }: { currency: string; ads: Record<string, AdCost> }) {
  return (
    <Card>
      <CardHeader title="Ad costs" subtitle="No fixed cost targets. Compare each with your own history" />
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {Object.entries(ads).map(([k, a]) => (
          <div key={k} className="border-t border-rule py-3">
            <p className="text-[12px] text-muted-foreground">{neutral(a.label)}</p>
            <p className="mt-1 text-[20px] font-semibold tabular-nums tracking-[-0.015em]">{k.includes("ratio") ? `${a.value}×` : money(a.value, currency)}</p>
            <p className="mt-1 text-[12px] text-muted-foreground">
              {a.reading ? <>Reading: <span className="font-medium text-foreground">{label(a.reading)}</span></> : "Judge against your own average"}
              {a.your_target ? ` · your target ${money(a.your_target, currency)}: ${neutral(a.vs_target)}` : ""}
            </p>
            <Cites list={(a.cite ?? a.see ?? []).slice(0, 1)} className="mt-2" compact />
          </div>
        ))}
      </div>
    </Card>
  );
}

/** Horizontal meter: the rate as a bar, the minimum as a tick, the "good" range as a lighter band. */
function Meter({ rate, bench, status, big, className }: { rate: number; bench: Bench | null; status: string; big?: boolean; className?: string }) {
  const max = Math.max(100, rate);
  const tone = status === "below" ? "bg-bad" : status === "ok" || status === "good" ? "bg-ok" : status === "too_few_to_judge" || status === "below_but_profitable" ? "bg-warn" : "bg-foreground/45";
  // Small rates (e.g. a 1.7% CTR) are still readable: the scale zooms to 4x the minimum when that is under 100.
  const scale = bench && bench.min_pct * 4 < 100 && rate < bench.min_pct * 4 ? bench.min_pct * 4 : max;
  const p = (v: number) => `${Math.min(100, (v / scale) * 100)}%`;
  return (
    <div className={cn("relative w-full rounded-full bg-muted", big ? "h-2.5" : "h-1.5", className)} role="img"
      aria-label={`${rate}%${bench ? `, minimum ${bench.min_pct}%` : ""}`}>
      {bench?.good_pct ? <div className="absolute inset-y-0 rounded-full bg-[color-mix(in_oklab,var(--ok)_14%,transparent)]" style={{ left: p(bench.good_pct), right: 0 }} /> : null}
      <div className={cn("absolute inset-y-0 left-0 rounded-full", tone)} style={{ width: p(rate) }} />
      {bench && <div className={cn("absolute w-0.5 rounded-full bg-foreground", big ? "-top-1 -bottom-1" : "-top-0.5 -bottom-0.5")} style={{ left: `calc(${p(bench.min_pct)} - 1px)` }} title={`Minimum ${bench.min_pct}%`} />}
      {scale !== max && <span className="sr-only">Scale zoomed to {scale}%</span>}
    </div>
  );
}

function Cites(_props: { list?: Cite[]; className?: string; compact?: boolean; inline?: boolean }) {
  return null; // t963u: no lesson/SOP citation chips in the member diagnostic
}

function NumbersForm({ currency, input, busy, onRun, onDemo }: { currency: string; input: Input; busy: boolean; onRun: (b: Input) => void; onDemo: () => void }) {
  const [vals, setVals] = React.useState<Record<string, string>>(() => {
    const v: Record<string, string> = {};
    for (const [g, ks] of Object.entries(FIELDS)) for (const k of ks) { const x = (input[g] as Record<string, unknown> | undefined)?.[k]; v[`${g}.${k}`] = x === undefined ? "" : String(x); }
    v["outbound.channel"] = String((input.outbound as Record<string, unknown> | undefined)?.channel ?? "cold");
    return v;
  });
  const [symbol, setSymbol] = React.useState(() => diagnosticCurrency(input.currency || currency));
  const set = (k: string, v: string) => {
    const unit = v.match(/[£$€]/)?.[0];
    if (unit) setSymbol(unit);
    setVals(o => ({ ...o, [k]: v.replace(/[£$€,]/g, "").trim() }));
  };
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const body: Input = { currency: symbol };
    for (const [g, ks] of Object.entries(FIELDS)) {
      const o: Record<string, unknown> = {};
      for (const k of ks) { const v = vals[`${g}.${k}`].trim(); if (v !== "" && !Number.isNaN(+v)) o[k] = +v; }
      if (Object.keys(o).length) { if (g === "outbound") o.channel = vals["outbound.channel"]; body[g] = o; }
    }
    onRun(body);
  };
  return (
    <Card className="mb-4">
      <form onSubmit={submit} className="grid gap-5">
        {(Object.keys(FIELDS) as (keyof typeof FIELDS)[]).map((g) => (
          <fieldset key={g} className="grid gap-2">
            <legend className="mb-1 text-[13px] font-semibold">{FUNNEL[g]}</legend>
            {g === "ads" && <label>Currency <select className="rounded border bg-card p-1" value={symbol} onChange={e => setSymbol(e.target.value)}>
              <option value="£">£ GBP</option><option value="$">$ USD</option><option value="€">€ EUR</option><option value="A$">A$ AUD</option><option value="C$">C$ CAD</option><option value="NZ$">NZ$ NZD</option>
            </select></label>}
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 xl:grid-cols-6">
              {g === "outbound" && (
                <label className="grid gap-1 text-[12px] text-muted-foreground">Channel
                  <select value={vals["outbound.channel"]} onChange={(e) => set("outbound.channel", e.target.value)} className="h-8 rounded-[10px] bg-card px-2 text-[13px] text-foreground ring-1 ring-border">
                    <option value="cold">Cold</option><option value="warm">Warm intro</option>
                  </select>
                </label>
              )}
              {FIELDS[g].map((k) => (
                <label key={k} className="grid gap-1 text-[12px] text-muted-foreground">{label(k)}
                  <input inputMode="decimal" type={["spend","cash_collected","target_cpl","target_cpa"].includes(k) ? "text" : "number"} pattern="[0-9]+([.][0-9]+)?" min="0" step={["spend","cash_collected","target_cpl","target_cpa"].includes(k) ? "any" : "1"} value={vals[`${g}.${k}`]} onChange={(e) => set(`${g}.${k}`, e.target.value)}
                    className="h-8 min-w-0 rounded-[10px] bg-card px-2 text-[13px] text-foreground tabular-nums ring-1 ring-border outline-none focus:ring-2 focus:ring-[var(--color-focus)]" />
                </label>
              ))}
            </div>
          </fieldset>
        ))}
        <div className="flex flex-wrap gap-2">
          <Button type="submit" variant="primary" size="sm" disabled={busy}>Diagnose</Button>
          <Button type="button" size="sm" onClick={onDemo} disabled={busy}>Load available example</Button>
          <span className="self-center text-[12px] text-muted-foreground">Leave a funnel blank to skip it.</span>
        </div>
      </form>
    </Card>
  );
}
