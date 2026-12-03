/* Go-live scorecard (22 Oct; honesty1: REAL vs PRACTICE split): the 38 parity rows with their honest final status, the test behind each, and the exact key each
   NEEDS_LOGIN row waits for. Plus the features beyond parity. Owner only. */
import * as React from "react";
import { CheckCircle2, FlaskConical, KeyRound, Sparkles } from "lucide-react";
import { api, type Me } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Badge, Card, CardHeader, Demo, ErrorBox, PageHeader, Skeleton, useAsync } from "@/components/ui";
import { Tabs } from "@/components/form";

type Status = "REAL_OK" | "PRACTICE_OK" | "NEEDS_LOGIN" | "NEEDS_AI_BUDGET";
interface Row { row: number; feature: string; status: Status; mode: "REAL" | "PRACTICE" | "RULES"; how: string; test: string; key?: { connection: string; label: string; login: string; how: string; fields: string[]; state: string; verified: boolean } }
interface SC { rows: Row[]; totals: Record<Status, number>; split: Record<"REAL" | "PRACTICE" | "RULES", number>; headline: string; beyond: { feature: string; what: string; test: string }[]; logins: { connection: string; label: string; login: string; how: string; fields: string[]; state: string; rows: number[] }[]; ai_budget: { budget: number; rows: number[]; note: string } }
const LABEL: Record<Status, string> = { REAL_OK: "Real: live and verified", PRACTICE_OK: "Practice: sandbox or stand-in only", NEEDS_LOGIN: "Built, waiting for a key", NEEDS_AI_BUDGET: "Rules now, model later" };
const TONE: Record<Status, "ok" | "warn" | "neutral"> = { REAL_OK: "ok", PRACTICE_OK: "warn", NEEDS_LOGIN: "warn", NEEDS_AI_BUDGET: "neutral" };
const ICON = { REAL_OK: CheckCircle2, PRACTICE_OK: FlaskConical, NEEDS_LOGIN: KeyRound, NEEDS_AI_BUDGET: Sparkles };

export default function Scorecard({ go }: { me: Me; go: (k: string) => void }) {
  const sc = useAsync(() => api<SC>("/api/owner/scorecard"));
  const [f, setF] = React.useState<"all" | Status>("all");
  if (sc.error) return <ErrorBox error={sc.error} />;
  if (!sc.data) return <><PageHeader title="Go-live scorecard" /><Skeleton className="h-72" /></>;
  const d = sc.data; const rows = d.rows.filter((r) => f === "all" || r.status === f);
  return (
    <div>
      <PageHeader eyebrow="Control" title="Go-live scorecard" subtitle="Every feature of the reference system, row by row, with its honest status and the test that proves it. Real means it runs live now (key saved and its test passed, or no outside key needed). Practice means it only runs on a sandbox or local stand-in." />
      <p className="mb-4 text-[13px] text-muted-foreground" data-testid="sc-headline">{d.headline}</p>
      <div className="mb-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {(Object.keys(LABEL) as Status[]).map((s) => { const I = ICON[s]; return (
          <Card key={s} className="p-4">
            <div className="flex items-start justify-between"><p className="font-display text-[44px] leading-none font-semibold tracking-[-0.04em] tabular-nums">{d.totals[s]}</p><I size={18} className={cn(s === "REAL_OK" ? "text-ok" : s === "NEEDS_LOGIN" || s === "PRACTICE_OK" ? "text-warn" : "text-primary")} aria-hidden /></div>
            <p className="mt-2 text-[13px] font-medium">{LABEL[s]}</p><p className="text-[12px] text-muted-foreground">{s === "REAL_OK" || s === "PRACTICE_OK" ? `of ${d.rows.length} rows` : s === "NEEDS_LOGIN" ? `${d.logins.length} logins unlock them` : `AI spend limit is ${d.ai_budget.budget}`}</p>
          </Card>); })}
      </div>
      <div className="grid gap-5 xl:grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)]">
        <Card>
          <CardHeader title="All 38 rows" actions={<><Demo title="Opened from the pitch demo: the statuses are the real build status, not demo data" /><Tabs value={f} onChange={setF} items={[["all", "All"], ["REAL_OK", "Real"], ["PRACTICE_OK", "Practice"], ["NEEDS_LOGIN", "Key"], ["NEEDS_AI_BUDGET", "AI spend"]]} /></>} />
          <ul className="divide-y divide-border">
            {rows.map((r) => (
              <li key={r.row} className="grid grid-cols-[2.25rem_minmax(0,1fr)] gap-x-3 py-3">
                <span className="pt-0.5 text-[12px] text-muted-foreground tabular-nums">{String(r.row).padStart(2, "0")}</span>
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2"><p className="text-[13.5px] font-medium">{r.feature}</p><Badge tone={TONE[r.status]}>{LABEL[r.status]}</Badge></div>
                  <p className="mt-0.5 text-[12.5px] leading-[1.5] text-muted-foreground">{r.how}</p>
                  {r.key && <p className="mt-1 text-[12px]"><span className="text-muted-foreground">Needs:</span> {r.key.login} <span className="text-muted-foreground">· {r.key.state}</span></p>}
                  <p className="mt-1 truncate font-mono text-[11px] text-muted-foreground" title={r.test}>{r.test}</p>
                </div>
              </li>))}
          </ul>
        </Card>
        <div className="grid content-start gap-4">
          <Card>
            <CardHeader title="Logins that unlock the rest" subtitle="Each goes in Settings → Connections. Stored encrypted; never shown again." actions={<button className="text-[12px] text-primary underline-offset-2 hover:underline" onClick={() => go("settings")}>Open settings</button>} />
            <ul className="grid gap-3">{d.logins.map((l) => (
              <li key={l.connection} className="border-t border-rule py-3">
                <div className="flex items-center justify-between gap-2"><p className="text-[13px] font-medium">{l.label}</p><span className="text-[11px] text-muted-foreground tabular-nums">row{l.rows.length > 1 ? "s" : ""} {l.rows.join(", ")}</span></div>
                <p className="mt-0.5 text-[12px] text-muted-foreground">{l.login}</p><p className="mt-1 text-[11.5px] text-muted-foreground">Fields: {l.fields.join(", ")}</p>
              </li>))}</ul>
          </Card>
          <Card>
            <CardHeader title="Beyond parity" subtitle={`${d.beyond.length} features the reference system doesn't have`} />
            <ul className="grid gap-2.5">{d.beyond.map((b) => <li key={b.feature}><p className="text-[13px] font-medium">{b.feature}</p><p className="text-[12px] leading-[1.45] text-muted-foreground">{b.what}</p></li>)}</ul>
          </Card>
          <Card><CardHeader title="AI spend limit" subtitle={d.ai_budget.note} /><p className="text-[12.5px] text-muted-foreground">Rows {d.ai_budget.rows.join(", ")}.</p></Card>
        </div>
      </div>
    </div>
  );
}
