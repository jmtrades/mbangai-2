import * as React from "react";
import { api, type Me } from "@/lib/api";
import { Badge, Button, Card, CardHeader, Demo, ErrorBox, PageHeader, Skeleton } from "@/components/ui";
import { Funnel } from "@/components/ui/funnel";
import { n } from "@/lib/format";
import { neutral } from "@/lib/scrub";
import { cn } from "@/lib/utils";

interface Cite { file?: string; line?: number; lines?: string; quote?: string; title?: string; at?: string; kind?: string; ref?: string }
interface Bench { min_pct: number; good_pct: number | null; context: string; cite: Cite[] }
interface Stage {
  key: string; funnel: "outbound" | "webinar" | "ads"; label: string; numerator: number; denominator: number; rate_pct: number | null; channel: string | null;
  benchmark: Bench | string; status: string; note?: string; see?: Cite[]; uplift_factor?: number; if_fixed?: { extra_closes_at_benchmark_min: number; assumes: string };
}
interface AdCost { label: string; value: number; benchmark?: string; note?: string; reading?: string; see?: Cite[]; cite?: Cite[]; your_target?: number; vs_target?: string }
interface Result {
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
const money = (v: number) => `$${v.toLocaleString("en-GB", { maximumFractionDigits: v < 100 ? 2 : 0, minimumFractionDigits: v < 100 ? 2 : 0 })}`;

export default function Diagnostic(_: { me: Me; go: (k: string) => void }) {
  const [input, setInput] = React.useState<Input | null>(null);
  const [result, setResult] = React.useState<Result | null>(null);
  const [busy, setBusy] = React.useState(false);
  const [err, setErr] = React.useState<unknown>();
  const [editing, setEditing] = React.useState(false);

  const run = React.useCallback(async (body: Input) => {
    setBusy(true); setErr(undefined);
    try { setResult(await api<Result>("/api/diagnostic", body)); } catch (e) { setErr(e); } finally { setBusy(false); }
  }, []);
  const loadDemo = React.useCallback(async () => {
    try { const d = await api<Input>("/api/diagnostic/demo"); setInput(d); await run(d); } catch (e) { setErr(e); }
  }, [run]);

  // C11: opening the screen only READS the example numbers into the form (a GET). Nothing is posted or audited until the member clicks.
  React.useEffect(() => { api<Input>("/api/diagnostic/demo").then((d) => { setInput(d); setEditing(true); }, setErr); }, []);

  return (
    <>
      <PageHeader title="Funnel diagnostic"
        subtitle="Plain maths against the benchmarks in your own SOPs and lessons. It names one bottleneck at a time, the fix your material gives for it, and the line every number comes from. No AI involved."
        actions={<Button size="sm" onClick={() => setEditing((v) => !v)} aria-expanded={editing}>{editing ? "Hide numbers" : "Enter your numbers"}</Button>} />

      {input?.demo && (
        <div className="border-l-2 border-rule pl-4 mb-4 flex flex-wrap items-center gap-2 py-2.5 text-[13px]">
          <Demo /> <span className="text-muted-foreground">Fictional numbers, not a real student or client. Enter your own to replace them.</span>
        </div>
      )}
      {editing && input && <NumbersForm input={input} busy={busy} onRun={(b) => { setInput(b); run(b); }} onDemo={loadDemo} />}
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
          {Object.keys(result.ads).length > 0 && <AdsCard ads={result.ads} />}
          <p className="text-[12px] text-muted-foreground">Method: {neutral(result.method.rule)}. <Cites list={result.method.cite} inline /></p>
        </div>
      )}
    </>
  );
}

function BottleneckCard({ r }: { r: Result }) {
  const b = r.bottleneck;
  if (!b || typeof b.benchmark === "string") return (
    <Card><CardHeader title="Bottleneck" actions={r.demo ? <Demo /> : undefined} />
      <p className="text-[14px]">{r.stages.length ? "No benchmarked stage is below its minimum." : "No stage could be worked out from these numbers."}</p>
    </Card>
  );
  const others = r.others_below.map((k) => r.stages.find((s) => s.key === k)?.label).filter(Boolean);
  return (
    <Card>
      <CardHeader title="Fix this first" subtitle={`${FUNNEL[b.funnel]}${b.channel ? ` · ${b.channel}` : ""}`} actions={r.demo ? <Demo /> : undefined} />
      <p className="text-[18px] font-semibold tracking-[-0.015em]">{b.label}</p>
      <div className="mt-3 flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <span className="text-[34px] leading-none font-semibold tabular-nums tracking-[-0.02em] text-bad">{b.rate_pct}%</span>
        <span className="text-[13px] text-muted-foreground">vs a {b.benchmark.min_pct}% minimum{b.benchmark.good_pct ? `, ${b.benchmark.good_pct}% good` : ""} · {n(b.numerator)} of {n(b.denominator)}</span>
      </div>
      <Meter className="mt-4" rate={b.rate_pct ?? 0} bench={b.benchmark} status={b.status} big />
      <p className="mt-3 text-[13px] text-muted-foreground">{cap(neutral(b.benchmark.context))}.</p>
      {b.if_fixed && (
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
  // Build notes written for this workspace's own docs (they point at method.md sections) are not lesson material.
  const evidence = (p?.evidence ?? []).filter((e) => !/method\.md|§\s?\d/.test(e.quote ?? ""));
  if (!p) return <Card><CardHeader title="The fix" /><p className="text-[13px] text-muted-foreground">Nothing to fix from these numbers.</p></Card>;
  return (
    <Card>
      <CardHeader title="The fix your material gives" subtitle="Rules only, written from the cited lines" />
      <p className="text-[14px] leading-[1.65]">{neutral(p.rules_only_fix)}</p>
      <Cites list={p.fix_cite} className="mt-4" />
      {evidence.length > 0 && (
        <details className="border-y border-rule group mt-4">
          <summary className="flex cursor-pointer list-none items-center justify-between px-3.5 py-2.5 text-[13px] font-medium">
            <span>Related lessons ({evidence.length})</span><span aria-hidden className="text-muted-foreground transition-transform group-open:rotate-90">›</span>
          </summary>
          <ol className="grid gap-3 border-t border-border px-3.5 py-3">
            {evidence.map((e, k) => (
              <li key={k} className="text-[12.5px]">
                <p className="font-medium">{neutral(e.title)} <span className="font-normal text-muted-foreground">· {e.kind === "transcript" ? "lesson video" : "lesson notes"}{e.at ? ` at ${e.at}` : e.lines ? `, lines ${e.lines}` : ""}</span></p>
                {e.quote && <p className="mt-0.5 line-clamp-3 text-muted-foreground">{neutral(e.quote.replace(/\*\*/g, ""))}</p>}
              </li>
            ))}
          </ol>
        </details>
      )}
      <p className="mt-4 text-[12px] text-muted-foreground">AI-written plan: off. {p.ai_prescription.status === "inactive" ? "No AI budget is approved, so the rules-only fix above is the answer." : neutral(p.ai_prescription.reason)}</p>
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
      <div className="px-5 pt-5"><CardHeader title="Every stage" subtitle="Rate at each step, against the minimum in your material where there is one" actions={r.demo ? <Demo /> : undefined} /></div>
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
                      <span className="font-semibold tabular-nums">{s.rate_pct ?? "–"}%</span>
                      <span className="text-[12px] text-muted-foreground">{bench ? `min ${bench.min_pct}%${bench.good_pct ? ` · good ${bench.good_pct}%` : ""}` : "No benchmark in your material"}</span>
                    </div>
                    <Meter rate={s.rate_pct ?? 0} bench={bench} status={s.status} />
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

function AdsCard({ ads }: { ads: Record<string, AdCost> }) {
  return (
    <Card>
      <CardHeader title="Ad costs" subtitle="Your material sets no fixed cost targets: compare each with your own history" />
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {Object.entries(ads).map(([k, a]) => (
          <div key={k} className="border-t border-rule py-3">
            <p className="text-[12px] text-muted-foreground">{neutral(a.label)}</p>
            <p className="mt-1 text-[20px] font-semibold tabular-nums tracking-[-0.015em]">{k.includes("ratio") ? `${a.value}×` : money(a.value)}</p>
            <p className="mt-1 text-[12px] text-muted-foreground">
              {a.reading ? <>Reading: <span className="font-medium text-foreground">{label(a.reading)}</span></> : "Judge against your own average"}
              {a.your_target ? ` · your target ${money(a.your_target)}: ${neutral(a.vs_target)}` : ""}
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

function Cites({ list, className, compact, inline }: { list?: Cite[]; className?: string; compact?: boolean; inline?: boolean }) {
  if (!list?.length) return null;
  const where = (c: Cite) => (c.at ? `at ${c.at}` : c.line ? `line ${c.line}` : c.lines ? `lines ${c.lines}` : "");
  if (inline) return <>{list.map((c, k) => <span key={k}>{k > 0 && "; "}{neutral(c.title)} {where(c)}: “{neutral(c.quote)}”</span>)}</>;
  return (
    <ul className={cn("grid gap-1.5", className)}>
      {list.map((c, k) => (
        <li key={k} className={cn("text-muted-foreground", compact ? "text-[11.5px]" : "border-l-2 border-border pl-2.5 text-[12px]")}>
          {compact ? <>{neutral(shortTitle(c.title))} · {where(c)}</> : <><span className="font-medium text-foreground">{neutral(shortTitle(c.title))}</span> · {where(c)}{c.quote ? <span className="block">“{neutral(c.quote)}”</span> : null}</>}
        </li>
      ))}
    </ul>
  );
}
/** "Messaging Mastery (course lesson; lines 421-423: '...')" -> "Messaging Mastery (course lesson)" */
const shortTitle = (t?: string) => (t ?? "Source").replace(/\s*\(([^;)]*);[^)]*\)/, " ($1)");

function NumbersForm({ input, busy, onRun, onDemo }: { input: Input; busy: boolean; onRun: (b: Input) => void; onDemo: () => void }) {
  const [vals, setVals] = React.useState<Record<string, string>>(() => {
    const v: Record<string, string> = {};
    for (const [g, ks] of Object.entries(FIELDS)) for (const k of ks) { const x = (input[g] as Record<string, unknown> | undefined)?.[k]; v[`${g}.${k}`] = x === undefined ? "" : String(x); }
    v["outbound.channel"] = String((input.outbound as Record<string, unknown> | undefined)?.channel ?? "cold");
    return v;
  });
  const set = (k: string, v: string) => setVals((o) => ({ ...o, [k]: v }));
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const body: Input = {};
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
                  <input inputMode="decimal" value={vals[`${g}.${k}`]} onChange={(e) => set(`${g}.${k}`, e.target.value)}
                    className="h-8 min-w-0 rounded-[10px] bg-card px-2 text-[13px] text-foreground tabular-nums ring-1 ring-border outline-none focus:ring-2 focus:ring-[var(--color-focus)]" />
                </label>
              ))}
            </div>
          </fieldset>
        ))}
        <div className="flex flex-wrap gap-2">
          <Button type="submit" variant="primary" size="sm" disabled={busy}>Diagnose</Button>
          <Button type="button" size="sm" onClick={onDemo} disabled={busy}>Reload DEMO numbers</Button>
          <span className="self-center text-[12px] text-muted-foreground">Leave a funnel blank to skip it.</span>
        </div>
      </form>
    </Card>
  );
}
