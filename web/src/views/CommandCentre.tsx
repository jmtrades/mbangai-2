import * as React from "react";
import { api, type Me } from "@/lib/api";
import { n, ago, agentName, when } from "@/lib/format";
import { Badge, Button, Card, CardHeader, Demo, Empty, Skeleton, useAsync } from "@/components/ui";
import { BarCompare, ChartCard, DonutBreakdown, KpiCard } from "@/components/ui/revenue-charts-kpi";

interface Dashboard {
  brand: string;
  kpis: { students: number; high_risk: number; medium_risk: number; outreach_total: number; calls_booked: number; show_rate: number; clients_won: number; demo_data: boolean };
  queue: Record<string, number>; actions: Record<string, number>; leads_by_tier: Record<string, number>; llm: boolean; jobs: Record<string, number>;
  agents: { agent: string; runs: number; done: number; errors: number; last: number; test_runs?: number }[];
  cohort?: { cohort: string; students: number; at: string } | null;
  scale_test?: { students: number; checkins: number; risk_scoring_s: number; recorded: string; tested?: string; note: string } | null;
  students_top_risk: { id: number; name: string; coach: string | null; risk: number; level: string; flags: string[]; demo: number }[];
}
interface Run { id: number; agent: string; title: string; status: string; started: number; finished: number | null }
interface Eval { id: number; ts: number; suite: string; mode: string; metrics: Record<string, number>; excluded: unknown; rescored: boolean }

const QUALITY: [string, string, number, boolean?][] = [
  ["hit@5", "Finds the right lesson (top 5)", 0.9],
  ["citation_accuracy", "Citations point to the right lesson", 0.7],
  ["groundedness", "Claims backed by the cited text", 0.85],
  ["not_covered_honesty", "Labels gaps instead of guessing", 0.9],
];
/** Latest value per metric from fresh runs; a re-score of recorded answers is shown separately as provisional. */
function quality(ev: Eval[]) {
  return QUALITY.map(([k, label, target]) => {
    const rows = ev.filter((e) => !e.excluded && typeof e.metrics[k] === "number" && (e.suite !== "retrieval" || e.mode.startsWith("hybrid_llm")));
    const fresh = rows.filter((e) => !e.rescored && !/^rescored/.test(e.mode));
    const last = fresh[fresh.length - 1], prov = rows[rows.length - 1];
    return { k, label, target, value: last?.metrics[k], at: last?.ts, provisional: prov && prov !== last ? prov.metrics[k] : undefined };
  });
}
function greeting() { const h = new Date().getHours(); return h < 5 ? "Hello" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening"; }
function waitingLine(w: { label: string; value: number }[]) {
  const total = w.reduce((t, x) => t + x.value, 0);
  return !w.length ? "Loading your day…" : total === 0 ? "Nothing is waiting on you." : `${total} ${total === 1 ? "thing needs" : "things need"} your call.`;
}
const STATUS_TONE: Record<string, "ok" | "warn" | "bad" | "neutral"> = { done: "ok", running: "warn", error: "bad" };
const TIER_ORDER = ["hot", "warm", "cold", "unscored"];

const OwnerCommand = React.lazy(() => import("./OwnerCommand"));
/** Platform owner (no tenant) gets the live cross-member view first; client workspaces keep their own command centre. */
export default function CommandCentre({ me, go }: { me: Me; go: (k: string) => void }) {
  const owner = !me.tenant && me.features.includes("usage_admin");
  const [tab, setTab] = React.useState<"live" | "agents">("live");
  if (!owner) return <WorkspaceCommand me={me} go={go} />;
  return (
    <div>
      <div role="tablist" aria-label="Command centre view" className="mb-6 inline-flex gap-1 rounded-full bg-[color-mix(in_oklab,var(--foreground)_5%,transparent)] p-1">
        {([["live", "Live owner view"], ["agents", "Agent runs & evals"]] as const).map(([k, l]) => (
          <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)} className={"h-8 rounded-full px-4 text-[12.5px] " + (tab === k ? "bg-background text-foreground shadow-sm" : "text-muted-foreground")}>{l}</button>))}
      </div>
      {tab === "live" ? <><BriefCard go={go} /><React.Suspense fallback={<Skeleton className="h-64" />}><OwnerCommand /></React.Suspense></> : <AgentRunsEvals />}
    </div>
  );
}

function WorkspaceCommand({ me, go }: { me: Me; go: (k: string) => void }) {
  const ws = !!me.tenant;   // client workspace: owner-only eval runs and brief are not fetched
  const d = useAsync(() => api<Dashboard>("/api/dashboard"));
  const runs = useAsync(() => api<Run[]>("/api/runs?limit=8"));
  const ev = useAsync(() => ws ? Promise.resolve([] as Eval[]) : api<Eval[]>("/api/evals"));
  const [stamp, setStamp] = React.useState(() => Date.now() / 1000);
  const refresh = () => { d.reload(); runs.reload(); ev.reload(); setStamp(Date.now() / 1000); };

  const k = d.data?.kpis;
  const onTrack = k ? Math.max(0, k.students - k.high_risk - k.medium_risk) : 0;
  const waiting = d.data ? [
    { label: "Drafts to approve", value: d.data.queue.pending ?? 0, tone: "neutral" as const },
    { label: "Held by copy rules", value: d.data.queue.blocked_guardrail ?? 0, tone: (d.data.queue.blocked_guardrail ? "warn" : "neutral") as "warn" | "neutral" },
    { label: "Ad changes waiting", value: d.data.actions.awaiting_approval ?? 0, tone: "neutral" as const },
  ] : [];

  return (
    <>
      <header className="mb-14 grid gap-8 lg:grid-cols-[minmax(0,1fr)_auto] lg:items-end">
        <div className="min-w-0">
          <p className="eyebrow mb-5 flex items-center gap-2"><span aria-hidden className="h-1.5 w-1.5 rounded-full bg-signal" />Command centre · {new Date().toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" })}</p>
          <h1 className="font-display max-w-[18ch] text-[46px] leading-[1] text-balance sm:text-[64px]">{greeting()}.<br /><span className="text-muted-foreground">{waitingLine(waiting)}</span></h1>
          <p className="mt-5 max-w-[56ch] text-[16px] leading-[1.55] text-muted-foreground text-pretty">Students, leads, ads and approvals in one place. Nothing reaches anyone without your approval.</p>
        </div>
        <div className="flex flex-wrap items-center gap-3 lg:justify-end">
          <Button variant="primary" onClick={() => go("queue")}>Open approval queue <span aria-hidden>→</span></Button>
          <Button variant="ghost" size="sm" onClick={refresh} title={`Updated ${when(stamp)}`}>Refresh</Button>
        </div>
      </header>

      {k?.demo_data && (
        <div className="mb-10 flex flex-wrap items-center gap-2 text-[13px] text-muted-foreground">
          <Demo />
          <span>Every number on this page comes from a fictional demo cohort{k && d.data?.cohort ? ` of ${n(k.students)} made-up students and their last six weeks of check-ins` : " (made-up students and leads)"}. They show the system working; they are not results.</span>
        </div>
      )}
      {d.error !== undefined && <Unavailable what="Today's numbers" />}

      <section aria-label="Waiting for you" className="mb-14 grid grid-cols-1 border-y border-rule sm:grid-cols-3">
        {d.loading && !d.data ? <Skeleton className="m-5 h-16 sm:col-span-3" /> : waiting.map((w, i) => (
          <button key={w.label} type="button" onClick={() => go("queue")} className={`group grid gap-2 py-6 text-left transition-colors hover:bg-[color-mix(in_oklab,var(--foreground)_2.5%,transparent)] sm:px-6 ${i ? "border-t border-rule sm:border-t-0 sm:border-l" : "sm:pl-0"}`}>
            <span className={`font-display text-[56px] leading-[0.9] tabular-nums ${w.tone === "warn" && w.value ? "text-signal" : ""}`}>{n(w.value)}</span>
            <span className="flex items-center justify-between text-[13px] text-muted-foreground">{w.label}<span aria-hidden className="opacity-0 transition-opacity group-hover:opacity-100">→</span></span>
          </button>
        ))}
      </section>

      {!ws && <BriefCard go={go} />}

      <div className="mb-14 grid grid-cols-2 gap-x-8 gap-y-8 xl:grid-cols-4">
        {k ? <>
          <KpiCard label="Students" value={n(k.students)} />
          <KpiCard label="Calls booked" value={n(k.calls_booked)} />
          <KpiCard label="Show rate" value={`${Math.min(100, Math.max(0, Math.round(k.show_rate * 100)))}%`} />
          <KpiCard label="Clients won" value={n(k.clients_won)} />
        </> : [0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-[86px]" />)}
      </div>

      <div className="mb-14 grid grid-cols-1 gap-x-12 gap-y-10 lg:grid-cols-2">
        <ChartCard title="Student risk" subtitle="From the weekly accountability sweep">
          {k ? <DonutBreakdown description={`${k.students} students: ${k.high_risk} high risk, ${k.medium_risk} medium risk, ${onTrack} on track`}
            centerLabel="Students" data={[{ label: "High risk", value: k.high_risk, slot: 1 }, { label: "Medium risk", value: k.medium_risk, slot: 2 }, { label: "On track", value: onTrack, slot: 3 }]} />
            : <Skeleton className="h-[176px]" />}
        </ChartCard>
        <ChartCard title="Leads by tier" subtitle="Scored by the Sales Agent">
          {d.data && !TIER_ORDER.some((t) => d.data!.leads_by_tier[t]) ? <Empty title="No leads scored yet" /> : d.data ? <BarCompare height={190} xKey="tier" description="Number of leads in each tier"
            data={TIER_ORDER.filter((t) => t in d.data!.leads_by_tier).map((t) => ({ tier: t[0].toUpperCase() + t.slice(1), leads: d.data!.leads_by_tier[t] }))}
            series={[{ key: "leads", label: "Leads" }]} /> : <Skeleton className="h-[190px]" />}
        </ChartCard>
      </div>

      <div className="mb-14 grid grid-cols-1 gap-x-12 gap-y-10 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <Card>
          <CardHeader title="Highest-risk students" subtitle="Who needs a coach this week, and why" actions={<Demo />} />
          {d.data ? d.data.students_top_risk.length ? (
            <div className="-mx-1 overflow-x-auto">
              <table className="w-full min-w-[560px] text-left text-[13px]">
                <thead><tr className="text-[11.5px] text-muted-foreground"><th className="px-1 pb-2 font-medium">Student</th><th className="px-1 pb-2 font-medium">Coach</th><th className="px-1 pb-2 text-right font-medium">Risk</th><th className="px-1 pb-2 font-medium">Why</th></tr></thead>
                <tbody>{d.data.students_top_risk.slice(0, 8).map((s) => (
                  <tr key={s.id} className="border-t border-border align-top">
                    <td className="px-1 py-2 font-medium whitespace-nowrap">{s.name}</td>
                    <td className="px-1 py-2 whitespace-nowrap text-muted-foreground">{s.coach ? s.coach.replace(/_demo_?/, " ").replace(/^\w/, (c) => c.toUpperCase()) : "–"}</td>
                    <td className="px-1 py-2 text-right tabular-nums"><Badge tone={s.level === "high" ? "bad" : s.level === "medium" ? "warn" : "neutral"}>{s.risk}</Badge></td>
                    <td className="px-1 py-2 text-[12.5px] text-muted-foreground">{s.flags.slice(0, 3).join(" · ")}{s.flags.length > 3 ? ` · +${s.flags.length - 3}` : ""}</td>
                  </tr>))}</tbody>
              </table>
            </div>) : <Empty title="No students at risk" /> : <Skeleton className="h-48" />}
        </Card>
        <Card>
          <CardHeader title="Answer quality" subtitle="Latest fresh test run against the gold question set" />
          {ws ? <Empty title="No test runs in this workspace" hint="Coach answers are based on the documents in this workspace. Ask one on the Coach screen." /> : ev.error !== undefined ? <Unavailable what="Answer quality" /> : ev.data ? <QualityList ev={ev.data} /> : <Skeleton className="h-48" />}
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-x-12 gap-y-10 xl:grid-cols-2">
        <Card>
          <CardHeader title="Agents" subtitle="Work runs since the workspace was set up" />
          {d.error !== undefined ? <Unavailable what="Agent runs" /> : d.data ? <AgentsTable agents={d.data.agents} /> : <Skeleton className="h-56" />}
        </Card>
        <Card>
          <CardHeader title="Recent runs" subtitle="Each run keeps its plan, tool calls and sources" actions={ws ? undefined : <a className="text-[12px] text-muted-foreground underline underline-offset-2" href="/">Open traces in the current interface</a>} />
          <RecentRuns runs={runs} />
        </Card>
      </div>
      {d.data?.scale_test && <ScaleNote t={d.data.scale_test} />}
    </>
  );
}

/** A24: a failed read is said in plain words, never raw error text. */
function Unavailable({ what }: { what: string }) {
  return <p className="py-6 text-[13px] text-muted-foreground">{what} couldn't load just now. Refresh to try again.</p>;
}

function QualityList({ ev }: { ev: Eval[] }) {
  return (
            <ul className="grid gap-3">{quality(ev).map((q) => {
              const pass = q.value !== undefined && q.value >= q.target;
              return (
                <li key={q.k} className="grid gap-1.5">
                  <div className="flex items-baseline justify-between gap-3 text-[13px]"><span>{q.label}</span>
                    <span className="flex items-center gap-2 tabular-nums">{q.value === undefined ? <span className="text-muted-foreground">no run</span> : <><b className="font-semibold">{Math.round(q.value * 100)}%</b><Badge tone={pass ? "ok" : "warn"}>{pass ? "on target" : "below target"}</Badge></>}</span></div>
                  <div className="relative h-1.5 rounded-full bg-muted" aria-hidden>
                    <div className="absolute inset-y-0 left-0 rounded-full bg-signal" style={{ width: `${Math.min(100, (q.value ?? 0) * 100)}%` }} />
                    <div className="absolute -top-0.5 h-2.5 w-px bg-muted-foreground" style={{ left: `${q.target * 100}%` }} title={`target ${Math.round(q.target * 100)}%`} />
                  </div>
                  <p className="text-[11.5px] text-muted-foreground">Target {Math.round(q.target * 100)}%{q.at ? ` · run ${when(q.at)}` : ""}{q.provisional !== undefined ? ` · re-score of recorded answers: ${Math.round(q.provisional * 100)}% (provisional)` : ""}</p>
                </li>);
            })}</ul>
  );
}

const realRuns = (a: Dashboard["agents"][number]) => a.runs - (a.test_runs ?? 0);
/** D2: real agent runs only; with none, a plain empty state instead of bare table headers. */
function AgentsTable({ agents, empty = "No agent runs recorded yet" }: { agents: Dashboard["agents"]; empty?: string }) {
  const rows = [...agents].filter((a) => realRuns(a) > 0).sort((a, b) => b.last - a.last);
  const tests = agents.reduce((t, a) => t + (a.test_runs ?? 0), 0);
  if (!rows.length) return <Empty title={empty} hint={tests ? `Not counted: ${n(tests)} test runs (load test and answer-quality checks).` : undefined} />;
  return (<>
    <table className="w-full text-left text-[13px]">
      <thead><tr className="text-[11.5px] text-muted-foreground"><th className="pb-2 font-medium">Agent</th><th className="pb-2 text-right font-medium">Runs</th><th className="pb-2 text-right font-medium">Errors</th><th className="pb-2 text-right font-medium">Last run</th></tr></thead>
      <tbody>{rows.map((a) => (
        <tr key={a.agent} className="border-t border-border"><td className="py-1.5">{agentName(a.agent)}</td><td className="py-1.5 text-right tabular-nums">{n(realRuns(a))}</td>
          <td className={`py-1.5 text-right tabular-nums ${a.errors ? "text-bad" : "text-muted-foreground"}`}>{a.errors || 0}</td><td className="py-1.5 text-right text-muted-foreground">{ago(a.last)}</td></tr>))}</tbody>
    </table>
    {tests > 0 && <p className="mt-3 text-[11.5px] text-muted-foreground">Not counted: {n(tests)} test runs (load test and answer-quality checks).</p>}
  </>);
}

function RecentRuns({ runs }: { runs: { data?: Run[]; error?: unknown } }) {
  if (runs.error !== undefined) return <Unavailable what="Recent runs" />;
  if (!runs.data) return <Skeleton className="h-56" />;
  if (!runs.data.length) return <Empty title="No runs yet" />;
  return (
    <ul className="divide-y divide-border">{runs.data.map((r) => (
      <li key={r.id} className="flex items-center gap-3 py-2 text-[13px]">
        <span className="min-w-0 flex-1"><span className="block truncate">{r.title || "Untitled run"}</span><span className="text-[12px] text-muted-foreground">{agentName(r.agent)} · {ago(r.started)}</span></span>
        <Badge tone={STATUS_TONE[r.status] ?? "neutral"}>{r.status}</Badge>
      </li>))}</ul>
  );
}

/** Owner's "Agent runs & evals" tab (D2): the owner's own agent runs (GET /api/dashboard agents, GET /api/runs) and the
 *  answer-quality eval runs (GET /api/evals). With nothing recorded it says so plainly instead of showing bare headers. */
function AgentRunsEvals() {
  const d = useAsync(() => api<Dashboard>("/api/dashboard"));
  const runs = useAsync(() => api<Run[]>("/api/runs?limit=8"));
  const ev = useAsync(() => api<Eval[]>("/api/evals"));
  const loading = (d.loading && !d.data) || (runs.loading && !runs.data) || (ev.loading && !ev.data);
  const failed = d.error !== undefined && runs.error !== undefined && ev.error !== undefined;
  const none = !!d.data && !d.data.agents.some((a) => realRuns(a) > 0) && (runs.data?.length ?? 0) === 0 && (ev.data?.length ?? 0) === 0;
  if (loading) return <Skeleton className="h-64" />;
  if (failed) return <Unavailable what="Agent runs and eval runs" />;
  if (none) return <Card data-testid="cc-agents-empty"><Empty title="No agent runs or eval runs recorded yet" hint="Agent runs show here once an agent does work in your workspace; eval runs once an answer-quality check has been run." /></Card>;
  return (
    <div className="grid grid-cols-1 gap-x-12 gap-y-10 xl:grid-cols-2" data-testid="cc-agents-tab">
      <Card>
        <CardHeader title="Agents" subtitle="Work runs in your own workspace since it was set up" />
        {d.error !== undefined ? <Unavailable what="Agent runs" /> : d.data ? <AgentsTable agents={d.data.agents} /> : <Skeleton className="h-56" />}
      </Card>
      <Card>
        <CardHeader title="Recent runs" subtitle="Each run keeps its plan, tool calls and sources" />
        <RecentRuns runs={runs} />
      </Card>
      <Card className="xl:col-span-2">
        <CardHeader title="Answer quality" subtitle="Latest fresh test run against the gold question set" />
        {ev.error !== undefined ? <Unavailable what="Eval runs" /> : !ev.data ? <Skeleton className="h-48" /> : ev.data.length ? <QualityList ev={ev.data} /> : <Empty title="No eval runs recorded yet" />}
      </Card>
    </div>
  );
}

/** The 2,000-student load test, kept as a labelled note: it shows capacity, never results. */
function ScaleNote({ t }: { t: NonNullable<Dashboard["scale_test"]> }) {
  return (
    <section aria-label="Scale test" className="mt-14 flex flex-wrap items-start gap-x-3 gap-y-1 border-t border-rule pt-4 text-[12px] text-muted-foreground">
      <span className="font-medium text-foreground">Scale test</span>
      <span className="min-w-0 flex-1">Load-tested{t.tested ? ` on ${t.tested}` : ""} with {n(t.students)} fictional students and {n(t.checkins)} check-ins: the risk sweep scored all of them in {t.risk_scoring_s}s. Test data only, not results, and not part of the cohort above.</span>
    </section>
  );
}

interface Brief { day: string; text: string; items: { key: string; rank: number; title: string; why: string; screen: string }[] }
/** Morning brief: the few things to do today, ranked by rules from data the app already has. Read-only; copying is local. */
function BriefCard({ go }: { go: (k: string) => void }) {
  const b = useAsync(() => api<Brief>("/api/owner/brief"));
  const [copied, setCopied] = React.useState(false);
  const copy = async () => { if (!b.data) return; try { await navigator.clipboard.writeText(b.data.text); setCopied(true); setTimeout(() => setCopied(false), 1600); } catch { /* clipboard blocked: nothing to do */ } };
  if (b.error !== undefined) return null;
  return (
    <Card className="mb-14">
      <CardHeader title={b.data ? `Today, in order · ${b.data.day}` : "Today, in order"} subtitle="Ranked by rules from your queue, student risk, funnel and connections. No AI, nothing sent."
        actions={<Button size="sm" onClick={copy} disabled={!b.data}>{copied ? "Copied" : "Copy as text"}</Button>} />
      {!b.data ? <Skeleton className="h-28" /> : b.data.items.length === 0 ? <p className="text-[13px] text-muted-foreground">Nothing needs you today.</p> : (
        <ol className="grid divide-y divide-border">
          {b.data.items.map((x) => (
            <li key={x.key}>
              <button type="button" onClick={() => go(x.screen)} className="group flex w-full items-start gap-5 py-4 text-left transition-colors hover:bg-[color-mix(in_oklab,var(--foreground)_2.5%,transparent)] focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-primary">
                <span className="font-display w-8 shrink-0 text-[32px] leading-[0.9] text-signal tabular-nums">{String(x.rank).padStart(2, "0")}</span>
                <span className="grid min-w-0 flex-1 gap-1"><span className="text-[15px] font-medium">{x.title}</span><span className="text-[12.5px] text-muted-foreground">{x.why}</span></span>
                <span aria-hidden className="mt-0.5 text-[13px] text-muted-foreground transition-transform group-hover:translate-x-0.5">→</span>
              </button>
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}
