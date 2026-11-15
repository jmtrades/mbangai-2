import * as React from "react";
import { api, type Me } from "@/lib/api";
import { when } from "@/lib/format";
import { Badge, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, Skeleton, useAsync } from "@/components/ui";

interface EvalRun { ts: number; suite: string; mode: string; metrics: Record<string, number | string>; excluded?: string; rescored?: boolean }
interface EvalSet { total: number; gold: number; multi: number; tricky: number; not_covered: number; audits: number }
// [target, label, help, lowerIsBetter]
const T: Record<string, [number, string, string, boolean?]> = {
  "hit@5": [0.9, "Finds the right lesson (top 5)", "Retrieval hit@5"], "hit@10": [0.95, "Finds the right lesson (top 10)", "Retrieval hit@10"],
  "passage@5": [0.7, "Finds the exact passage (top 5)", "Passage@5"], citation_accuracy: [0.7, "Citations point to the right lesson", "Citation precision"],
  expected_source_cited: [0.9, "Cites the key lesson", "Expected source cited"], groundedness: [0.85, "Claims backed by the cited text", "Groundedness (AI judge)"],
  not_covered_honesty: [0.9, "Flags thin coverage internally", "Not-covered honesty"], false_not_covered: [0.05, "Wrongly flags thin coverage", "Lower is better", true],
  flaw_detection: [0.85, "Work reviewer catches planted flaws", "Audit flaw detection"], fixes_cited: [0.9, "Fixes cite the course", "Fixes cited"],
};
// Same selection as the classic screen: excluded (outage) runs are skipped; retrieval prefers hybrid_llm, then hybrid_local.
function metrics(ev: EvalRun[]) {
  const by: Record<string, { pref: number; vals: number[]; rescored: boolean }> = {};
  for (const e of ev) {
    if (e.excluded) continue;
    const base = e.mode.split(":")[0];
    const pref = e.suite === "retrieval" ? (base === "hybrid_llm" ? 2 : base === "hybrid_local" ? 1 : 0) : 2;
    if (pref < 1) continue;
    for (const [k, v] of Object.entries(e.metrics)) {
      if (!(k in T) || typeof v !== "number") continue;
      if (!by[k] || pref > by[k].pref) by[k] = { pref, vals: [], rescored: false };
      if (pref === by[k].pref) { by[k].vals.push(v); by[k].rescored = !!e.rescored; }
    }
  }
  return Object.keys(T).filter((k) => by[k]).map((k) => ({ k, ...by[k] }));
}
function Spark({ vals }: { vals: number[] }) {
  if (vals.length < 2) return null;
  const w = 120, h = 26, mn = Math.min(...vals), mx = Math.max(...vals), r = mx - mn || 1;
  const pts = vals.map((v, i) => `${((i / (vals.length - 1)) * w).toFixed(1)},${(h - 3 - ((v - mn) / r) * (h - 6)).toFixed(1)}`).join(" ");
  return <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`} aria-hidden className="text-foreground/60"><polyline points={pts} fill="none" stroke="currentColor" strokeWidth="1.5" /></svg>;
}

export default function Evals(_: { me: Me; go: (k: string) => void }) {
  const d = useAsync(() => Promise.all([api<EvalRun[]>("/api/evals"), api<EvalSet>("/api/evalset")]));
  const [all, setAll] = React.useState(false);
  if (d.error !== undefined) return <ErrorBox error={d.error} />;
  if (!d.data) return <><PageHeader title="Quality checks" /><Skeleton className="h-64" /></>;
  const [ev, es] = d.data, M = metrics(ev), runs = ev.slice().reverse();
  return (
    <>
      <PageHeader title="Quality checks" subtitle={`${es.total} questions: ${es.gold} answerable (${es.multi} multi-part, ${es.tricky} tricky) and ${es.not_covered} out of scope, plus ${es.audits} review tasks. Every run is stored; the trend shows recent runs.`} actions={<Demo title="Measured on the demo build" />} />
      {!M.length ? <Card><Empty title="No eval runs yet" hint="Evals are run offline from the scripts folder." /></Card> : (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
          {M.map((m) => {
            const [th, label, help, lower] = T[m.k], v = m.vals[m.vals.length - 1], prev = m.vals.length > 1 ? m.vals[m.vals.length - 2] : null;
            const pass = lower ? v <= th : v >= th, prov = pass && m.rescored;
            return (
              <Card key={m.k} className="grid content-start gap-1.5">
                <p className="text-[12px] text-muted-foreground">{label}</p>
                <div className="flex flex-wrap items-baseline gap-2"><span className="text-[22px] font-semibold tabular-nums">{v}</span>
                  {prov ? <Badge tone="warn">Provisional</Badge> : <Badge tone={pass ? "ok" : "bad"}>{pass ? "Meets target" : "Below target"}</Badge>}</div>
                {prov && <p className="text-[11.5px] leading-[1.45] text-muted-foreground">A re-score of recorded answers with the current citation logic (offline, no new AI calls), not a fresh run. It stays provisional until a fresh run with under 5% AI fallback confirms it.</p>}
                <p className="text-[11.5px] text-muted-foreground">Target {lower ? "≤" : "≥"} {th}{prev != null ? ` · previous ${prev}` : ""} · {m.vals.length} run{m.vals.length > 1 ? "s" : ""}</p>
                <Spark vals={m.vals} />
                <p className="text-[11.5px] text-muted-foreground">{help}</p>
              </Card>
            );
          })}
        </div>
      )}
      <Card className="mt-4 p-0">
        <div className="px-5 pt-5"><CardHeader title="All runs" subtitle={`${runs.length} stored · runs during an AI outage are excluded from the cards`} /></div>
        <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Table (scrolls sideways)"><table className="w-full min-w-[640px] text-[13px]">
          <thead><tr className="border-b border-border text-left text-[12px] text-muted-foreground"><th className="px-5 py-2 font-medium">When</th><th className="pr-4 font-medium">Suite</th><th className="pr-4 font-medium">Mode</th><th className="px-5 font-medium">Scores</th></tr></thead>
          <tbody className="divide-y divide-border">{(all ? runs : runs.slice(0, 15)).map((e, i) => (
            <tr key={i} className="align-top"><td className="whitespace-nowrap px-5 py-2 text-muted-foreground">{when(e.ts)}</td><td className="py-2 pr-4">{e.suite}</td>
              <td className="py-2 pr-4"><span className="break-all">{e.mode}</span>{e.excluded ? <span className="ml-1.5"><Badge tone="warn">Excluded: AI outage</Badge></span> : null}{e.rescored ? <span className="ml-1.5"><Badge tone="neutral">Re-score</Badge></span> : null}</td>
              <td className="px-5 py-2 text-muted-foreground">{Object.entries(e.metrics).filter(([k, v]) => typeof v === "number" && !["n", "seconds"].includes(k)).map(([k, v]) => `${k} ${v}`).join(" · ")}</td></tr>
          ))}</tbody>
        </table></div>
        {runs.length > 15 && <div className="px-5 py-3"><button className="text-[12.5px] underline underline-offset-2" onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${runs.length}`}</button></div>}
      </Card>
    </>
  );
}
