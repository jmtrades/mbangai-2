/* Owner command centre: live, owner-only view across every member workspace (GET /api/owner/command, owner_command.py).
   Polls every ~10s only while the tab is visible. Demo/sample workspaces carry a "Demo data" badge; real rows don't.
   pkg37 contract: the agent log carries thread titles, areas, timing, sizes and links, never message bodies (request/response
   text stays in the member's workspace); every tile carries as_of/stale and the page shows the server's freshness label;
   approvals/blockers/finance/capacity/providers are shown as the server reports them, with 'unknown' kept as unknown. */
import * as React from "react";
import { createPortal } from "react-dom";
import { api } from "@/lib/api";
import { Skeleton } from "@/components/ui";
import { cn } from "@/lib/utils";
import { useDialog } from "@/lib/a11y";
import { TestToggle, useShowTest } from "@/components/TestFilter";

type Credits = { opened?: boolean; plan?: string; allowance?: number; allowance_left: number; topup_left: number; balance: number; used: number; used_all_time?: number; topups: number } | null;
type Onb = { steps: { label: string; done: boolean }[]; done: number; total: number } | null;
type FU = { awaiting_approval: number; held_guardrail: number; done: number; rejected: number; overdue: number; due: number } | null;
type Ful = { clients: number; deliverables: number; goals_running: number; goals_done: number; goals_failed: number } | null;
interface Member { id: string; name: string; member?: string; demo?: boolean; test?: boolean; status?: string; created?: number; last_active?: number; chats?: number; chats_24h?: number; builds?: number; funnels?: number; tools?: number; errors?: number; inactive?: boolean; error?: string; credits: Credits; onboarding: Onb; followups: FU; fulfilment: Ful; agentic?: Record<string, number> }
interface Feed { ts: number; member: string; kind: string; what: string; tid: string; workspace: string; demo?: boolean }
interface Log { ts: number; member: string; area: string; status: string; ms?: number; first_ms?: number; title?: string; thread_id?: number; request_chars?: number; response_chars?: number; href?: string | null; credits?: number; tid: string; workspace: string; demo?: boolean; msg_id: number }
interface Person { name: string; stage: string; source: string; ts?: number; demo?: boolean; detail?: string; workspace?: string }
interface Cmd {
  generated: number; stale: number; ms: number; refresh_secs: number; members_total: number;
  totals: Record<string, number>; ai_images?: AiImg | null; ai_video?: AiVid | null; feed: Feed[]; log: Log[]; members: Member[];
  pipeline: { stages: string[]; counts: Record<string, number>; people: Person[]; total_people: number };
  followups: Record<string, number>; fulfilment: Record<string, number>; agentic?: Record<string, number>;
  reporting: { days: string[]; chats: number[]; credits: number[]; signups: number[]; p50_ms: number | null; p95_ms: number | null; error_rate: number };
  freshness?: Fresh; own_queue?: { pending: number; held: number; overdue: number; href: string } | null; approvals?: Tile; blockers?: Tile; finance?: Tile; capacity?: Tile; providers?: Providers; reconciliation?: Recon;
  privacy?: { note?: string };
}
/** A summed tile: numbers, or the string "unknown" when no workspace knows that field (never shown as 0). */
type Tile = Record<string, unknown> & { as_of?: number; stale?: boolean; known?: boolean; why?: string; reconciled?: boolean };
interface Fresh { label: string; stale: boolean; cache_hit: boolean; oldest_as_of?: number | null; stale_workspaces: number; stale_after_s: number }
interface Recon { reconciled: boolean; checked: number; of: number; label: string; mismatches: { tid: string; field: string; tile: unknown; direct: unknown }[] }
interface Providers { known: boolean; why?: string; label?: string; all_connected: boolean; counts: Record<string, number>;
  areas: { id: string; label: string; state: string; missing: string[]; fields_set: number; fields_required: number; green: boolean }[] }
interface LogPage { rows: Log[]; total: number; page: number; per: number; areas?: string[]; scope: string }
interface LogItem { workspace: string; member: string; thread?: string | null; request_chars: number; response_chars: number; area: string; status: string; ms?: number; first_ms?: number; credits?: number; steps: string[]; requested_at?: number; answered_at: number; demo?: boolean; privacy?: string }

const TZ = "Europe/London";
const fmtN = (v?: number | null, d = 0) => (v == null ? "–" : Number(v).toLocaleString("en-GB", { maximumFractionDigits: d }));
const clock = (t?: number) => (t ? new Date(t * 1000).toLocaleString("en-GB", { timeZone: TZ, day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "–");
function ago(t?: number) {
  if (!t) return "never"; const s = Math.max(0, Date.now() / 1000 - t);
  return s < 60 ? "just now" : s < 3600 ? `${Math.floor(s / 60)}m ago` : s < 86400 ? `${Math.floor(s / 3600)}h ago` : `${Math.floor(s / 86400)}d ago`;
}
const plain = (t?: string) => (t || "").replace(/\*\*|__|`/g, "");
const secs = (ms?: number | null) => (ms == null ? "–" : ms < 1000 ? `${Math.round(ms)}ms` : `${(ms / 1000).toFixed(1)}s`);

function DemoTag() { return <span title="Demo / sample workspace: fictional data" className="inline-flex h-[18px] items-center rounded-full bg-[color-mix(in_oklab,var(--warn)_14%,transparent)] px-1.5 text-[10px] font-semibold tracking-[0.06em] text-warn uppercase">Demo data</span>; }
function Pill({ tone = "neutral", children }: { tone?: "ok" | "warn" | "bad" | "neutral" | "signal"; children: React.ReactNode }) {
  const t = { neutral: "text-muted-foreground bg-[color-mix(in_oklab,var(--foreground)_6%,transparent)]", ok: "text-ok bg-[color-mix(in_oklab,var(--ok)_12%,transparent)]",
    warn: "text-warn bg-[color-mix(in_oklab,var(--warn)_13%,transparent)]", bad: "text-[color-mix(in_oklab,var(--bad)_76%,var(--foreground))] bg-[color-mix(in_oklab,var(--bad)_11%,transparent)]", signal: "text-[color-mix(in_oklab,var(--signal)_76%,var(--foreground))] bg-[color-mix(in_oklab,var(--signal)_12%,transparent)]" }[tone];
  return <span className={cn("inline-flex h-[20px] items-center gap-1 rounded-full px-2 text-[11px] font-medium whitespace-nowrap", t)}>{children}</span>;
}
function Section({ id, title, hint, right, children }: { id: string; title: string; hint?: string; right?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section id={id} className="min-w-0 border-t border-rule pt-7 pb-3">
      <header className="mb-5 flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0"><h2 className="font-display text-[26px] leading-tight tracking-[-0.01em]">{title}</h2>{hint && <p className="mt-1 max-w-[64ch] text-[13px] text-muted-foreground">{hint}</p>}</div>
        {right}
      </header>
      {children}
    </section>
  );
}
function Spark({ data, className }: { data: number[]; className?: string }) {
  const max = Math.max(1, ...data), w = 140, h = 34, step = w / Math.max(1, data.length - 1);
  const pts = data.map((v, i) => `${(i * step).toFixed(1)},${(h - 3 - (v / max) * (h - 6)).toFixed(1)}`).join(" ");
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className={cn("h-[34px] w-full max-w-[140px]", className)} aria-hidden>
      <polyline points={`0,${h} ${pts} ${w},${h}`} fill="color-mix(in oklab, var(--signal) 12%, transparent)" stroke="none" />
      <polyline points={pts} fill="none" stroke="var(--signal)" strokeWidth="1.6" strokeLinejoin="round" strokeLinecap="round" />
    </svg>
  );
}
function Big({ label, value, sub, spark }: { label: string; value: React.ReactNode; sub?: React.ReactNode; spark?: number[] }) {
  return (
    <div className="min-w-0 py-1">
      <p className="text-[11.5px] font-medium tracking-[0.08em] text-muted-foreground uppercase">{label}</p>
      <p className="mt-1.5 font-display text-[38px] leading-none tabular-nums">{value}</p>
      {sub && <p className="mt-1.5 text-[12.5px] text-muted-foreground">{sub}</p>}
      {spark && <Spark data={spark} className="mt-2" />}
    </div>
  );
}
/** A24: a failed read says so in plain words (never raw error text, "undefined" or a status code). */
function Unavailable({ what, retry }: { what: string; retry?: () => void }) {
  return <p className="rounded-2xl bg-[color-mix(in_oklab,var(--foreground)_3%,transparent)] px-5 py-6 text-[13.5px] text-muted-foreground">{what} couldn't load just now.{retry ? <> <button type="button" onClick={retry} className="underline underline-offset-2">Try again</button></> : " Refresh to try again."}</p>;
}
function Empty({ children }: { children: React.ReactNode }) { return <p className="rounded-2xl bg-[color-mix(in_oklab,var(--foreground)_3%,transparent)] px-5 py-6 text-[13.5px] text-muted-foreground">{children}</p>; }
function Bar({ v, max, tone = "signal" }: { v: number; max: number; tone?: string }) {
  return <div className="h-1.5 w-full overflow-hidden rounded-full bg-[color-mix(in_oklab,var(--foreground)_7%,transparent)]"><div className="h-full rounded-full" style={{ width: `${max ? Math.min(100, (v / max) * 100) : 0}%`, background: `var(--${tone})` }} /></div>;
}
const KIND_TONE: Record<string, "ok" | "warn" | "bad" | "neutral" | "signal"> = { signup: "signal", login: "neutral", chat: "neutral", build: "ok", run_finished: "ok", queued_for_approval: "warn", guardrail_blocked: "bad", profile_saved: "ok", setup_step: "ok" };
const STATUS_TONE: Record<string, "ok" | "warn" | "bad" | "neutral"> = { done: "ok", running: "warn", error: "bad", failed: "bad", busy: "warn" };
const NAV = [["system", "System"], ["health", "Approvals and blockers"], ["activity", "Activity"], ["credits", "Credits"], ["aiimages", "AI images"], ["agents", "Agent log"], ["pipeline", "Pipeline"], ["onboarding", "Onboarding"], ["followups", "Follow-ups"], ["delivery", "Delivery"], ["reporting", "Reporting"]];

function usePoll<T>(url: string, every: number) {
  const [data, setData] = React.useState<T>(); const [error, setError] = React.useState<unknown>(); const [at, setAt] = React.useState(0);
  const load = React.useCallback(() => api<T>(url).then((d) => { setData(d); setError(undefined); setAt(Date.now()); }).catch(setError), [url]);
  React.useEffect(() => {
    load(); const t = setInterval(() => { if (document.visibilityState === "visible") load(); }, every * 1000);
    const vis = () => { if (document.visibilityState === "visible") load(); };
    document.addEventListener("visibilitychange", vis); return () => { clearInterval(t); document.removeEventListener("visibilitychange", vis); };
  }, [load, every]);
  return { data, error, at, reload: load };
}

export default function OwnerCommand() {
  const { data: raw, error, at, reload } = usePoll<Cmd>("/api/owner/command", 10);
  const [showTest, setShowTest] = useShowTest();   // D3: test workspaces are hidden from the lists by default (totals never count them)
  const [, tick] = React.useState(0);
  React.useEffect(() => { const t = setInterval(() => tick((x) => x + 1), 5000); return () => clearInterval(t); }, []);
  if (error && !raw) return <Unavailable what="The command centre" retry={reload} />;
  if (!raw) return <div className="grid gap-4"><Skeleton className="h-24" /><Skeleton className="h-64" /></div>;
  const testIds = new Set(raw.members.filter((m) => m.test).map((m) => m.id));
  const d: Cmd = showTest ? raw : { ...raw, members: raw.members.filter((m) => !m.test), feed: raw.feed.filter((e) => !testIds.has(e.tid)), log: raw.log.filter((e) => !testIds.has(e.tid)) };
  const T = d.totals, R = d.reporting;
  return (
    <div className="grid gap-2 pb-24" data-testid="owner-command">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-6">
        <div className="min-w-0">
          <p className="eyebrow mb-4 flex items-center gap-2"><span className="relative flex h-2 w-2"><span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-ok opacity-60" /><span className="relative inline-flex h-2 w-2 rounded-full bg-ok" /></span>Live · owner only</p>
          <h1 className="font-display text-[44px] leading-[1.02] sm:text-[56px]">Command centre</h1>
          <p className="mt-3 max-w-[60ch] text-[15px] text-muted-foreground">Every member workspace at a glance: who's active, what the agents are doing, credits, pipeline, onboarding, follow-ups and delivery.</p>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-[12px] text-muted-foreground">
          {d.freshness && <span data-testid="cc-freshness"><Pill tone={d.freshness.stale ? "warn" : d.freshness.cache_hit ? "neutral" : "ok"}>{d.freshness.label}</Pill></span>}
          <span>Updated {ago(at / 1000)} · refreshes every {d.refresh_secs}s while open{d.freshness?.stale_workspaces ? ` · ${d.freshness.stale_workspaces} workspaces stale` : d.stale ? ` · ${d.stale} workspaces catching up` : ""}</span>
          <button onClick={reload} className="h-8 rounded-full border border-rule px-3 text-[12.5px] text-foreground hover:bg-[color-mix(in_oklab,var(--foreground)_5%,transparent)]">Refresh</button>
          <TestToggle count={testIds.size} show={showTest} onChange={setShowTest} />
          <a href="/api/owner/command/export.csv" className="h-8 rounded-full bg-foreground px-3 text-[12.5px] leading-8 text-background">Export CSV</a>
        </div>
      </div>
      <nav className="sticky top-0 z-10 -mx-1 mb-2 flex gap-1 overflow-x-auto bg-background/85 px-1 py-2 backdrop-blur" aria-label="Sections">
        {NAV.map(([k, l]) => <a key={k} href={`#cc-${k}`} onClick={(e) => { e.preventDefault(); document.getElementById(`cc-${k}`)?.scrollIntoView({ behavior: "smooth" }); }} className="shrink-0 rounded-full px-3 py-1.5 text-[12.5px] text-muted-foreground hover:bg-[color-mix(in_oklab,var(--foreground)_6%,transparent)] hover:text-foreground">{l}</a>)}
      </nav>
      <div className="grid grid-cols-2 gap-x-8 gap-y-6 border-t border-rule pt-7 pb-4 sm:grid-cols-3 lg:grid-cols-6">
        <Big label="Members" value={fmtN(showTest ? T.members : T.real_members)} sub={<>{fmtN(T.real_members)} real · {fmtN(T.demo_members)} demo{T.test_members ? <> · {fmtN(T.test_members)} test{showTest ? "" : " (hidden)"}</> : null}</>} spark={R.signups} />
        <Big label="Active 24h" value={fmtN(T.active_24h)} sub={`${fmtN(T.active_7d)} this week`} />
        <Big label="Chats 24h" value={fmtN(T.chats_24h)} sub={`${fmtN(T.chats)} all time`} spark={R.chats} />
        <Big label="Builds" value={fmtN(T.builds)} sub={`${fmtN(T.funnels)} funnels live`} />
        <Big label="Credits left across members" value={fmtN(T.credits_balance)} sub={`Credits used by members this cycle: ${fmtN(T.credits_used)}`} spark={R.credits} />
        <Big label="Agent speed" value={secs(R.p50_ms)} sub={`p95 ${secs(R.p95_ms)} · ${(R.error_rate * 100).toFixed(1)}% errors`} />
      </div>
      <SystemHealth />
      <EnvCheck />
      <OpsHealth d={d} />
      <Activity d={d} />
      <CreditsSec d={d} />
      <AiImages d={d} />
      <AiVideo d={d} />
      <AgentLog d={d} />
      <Pipeline d={d} />
      <Onboarding d={d} />
      <Followups d={d} />
      <Delivery d={d} />
      <Agentic d={d} />
      <Reporting d={d} />
      <p className="pt-6 text-[11.5px] text-muted-foreground">Times are UK time. Served in {Math.round(d.ms)}ms. Members never see this page.</p>
    </div>
  );
}

interface Sys { status: "green" | "amber" | "red"; alerts: { level: string; key: string; text: string }[];
  tiles: { error_rate_pct: number | null; errors_5m: number; requests_5m: number; p95_ms: number | null; queue_depth: number | null; job_workers: number;
    disk_free_mb: number | null; mem_avail_mb: number | null; backup_age_h: number | null; workers_reporting: number;
    ai_budget?: { used_usd?: number; cap_usd?: number; thresholds?: Record<string, boolean | null> };
    offsite_backup?: { configured: boolean; age_h?: number | null; fresh?: boolean | null; state: string } } }
/* ent-v1: system health tiles + in-app owner alerts (GET /api/owner/command/system). Alerts only show here; nothing is sent. */
function SystemHealth() {
  const { data: s } = usePoll<Sys>("/api/owner/command/system", 15);
  if (!s) return null;
  const t = s.tiles, gb = (mb: number | null) => (mb == null ? "-" : `${(mb / 1024).toFixed(1)} GB`);
  const dot = s.status === "green" ? "bg-ok" : s.status === "amber" ? "bg-amber-500" : "bg-red-600";
  return (
    <section id="cc-system" className="border-t border-rule pt-6 pb-2" data-testid="cc-system">
      <h2 className="mb-3 flex items-center gap-2 text-[13px] font-medium"><span className={cn("inline-block h-2 w-2 rounded-full", dot)} />System health</h2>
      {s.alerts.length > 0 && <ul className="mb-4 grid gap-1.5">{s.alerts.map((a) => (
        <li key={a.key} className={cn("rounded-md px-3 py-2 text-[13px]", a.level === "red" ? "bg-red-600/10 text-red-700" : "bg-amber-500/10 text-amber-800")}>{a.text}</li>))}</ul>}
      <div className="grid grid-cols-2 gap-x-8 gap-y-4 sm:grid-cols-4 lg:grid-cols-7">
        <Big label="Error rate (5m)" value={t.error_rate_pct == null ? "no data" : `${t.error_rate_pct.toFixed(1)}%`} sub={`${fmtN(t.errors_5m)} of ${fmtN(t.requests_5m)}`} />
        <Big label="p95 (5m)" value={t.p95_ms == null ? "-" : `${t.p95_ms} ms`} sub={`${t.workers_reporting} app workers`} />
        <Big label="Job queue" value={t.queue_depth == null ? "-" : fmtN(t.queue_depth)} sub={`${t.job_workers} job workers`} />
        <Big label="Disk free" value={gb(t.disk_free_mb)} sub="data volume" />
        <Big label="Memory free" value={gb(t.mem_avail_mb)} sub="server" />
        <Big label="Last backup" value={t.backup_age_h == null ? "none" : `${t.backup_age_h} h ago`} sub="newest backup file" />
        {t.offsite_backup && <Big label="Off-site copy" value={!t.offsite_backup.configured ? "Not set up" : t.offsite_backup.age_h == null ? "none yet" : `${t.offsite_backup.age_h} h ago`} sub={t.offsite_backup.configured ? "encrypted, in the bucket" : "on the server disk only"} />}
        {typeof t.ai_budget?.used_usd === "number" && typeof t.ai_budget?.cap_usd === "number" && <Big label="AI budget used" value={`US$${t.ai_budget.used_usd.toFixed(2)} of US$${t.ai_budget.cap_usd.toFixed(2)}`} sub={t.ai_budget.thresholds?.["100"] ? "used up: members get built-in versions" : t.ai_budget.thresholds?.["80"] ? "over 80%" : "spent + reserved"} />}
        <Big label="Status" value={s.status === "green" ? "All good" : s.status === "amber" ? "Watch" : "Action needed"} sub={`${s.alerts.length} alerts`} />
      </div>
    </section>
  );
}

interface EnvName { name: string; present: boolean; required: boolean; via: string | null; default?: string }
interface EnvGroup { id: string; label: string; kind: string; state: "ready" | "partial" | "missing" | "optional"; names: EnvName[] }
interface EnvSum { groups: EnvGroup[]; counts: Record<string, number>; note: string }
/* P2: configuration names present / missing per connector and provider (names only, never values). */
function EnvCheck() {
  const { data: e } = usePoll<EnvSum>("/api/owner/command/env", 120);
  const [open, setOpen] = React.useState(false);
  if (!e) return null;
  const tone = (st: EnvGroup["state"]) => (st === "ready" ? "ok" : st === "partial" ? "warn" : st === "missing" ? "bad" : "neutral") as "ok" | "warn" | "bad" | "neutral";
  const order = { partial: 0, missing: 1, ready: 2, optional: 3 } as const;
  const groups = [...e.groups].sort((a, b) => order[a.state] - order[b.state] || a.label.localeCompare(b.label));
  return (
    <section id="cc-env" className="border-t border-rule pt-6 pb-2" data-testid="cc-env">
      <h2 className="mb-1 flex flex-wrap items-center gap-2 text-[13px] font-medium">Configuration names
        <Pill tone="ok">{e.counts.ready ?? 0} ready</Pill>{(e.counts.partial ?? 0) > 0 && <Pill tone="warn">{e.counts.partial} partial</Pill>}
        <Pill tone="neutral">{e.counts.missing ?? 0} not set</Pill>
        <button type="button" className="ml-auto text-[12px] text-muted-foreground underline underline-offset-2" onClick={() => setOpen(!open)} aria-expanded={open}>{open ? "Hide" : "Show all"}</button></h2>
      <p className="mb-3 text-[11.5px] text-muted-foreground">Which environment variable names each connector needs and whether they are set. Names only; values are never read here.</p>
      <ul className="grid grid-cols-[minmax(0,1fr)] gap-x-10 sm:grid-cols-2">{(open ? groups : groups.filter((g) => g.state === "partial")).map((g) => (
        <li key={g.id} className="min-w-0 border-b border-rule/60 py-2">
          <span className="flex items-center justify-between gap-3"><span className="min-w-0 truncate text-[13px]">{g.label}</span><Pill tone={tone(g.state)}>{g.state === "missing" ? "not set" : g.state}</Pill></span>
          <span className="mt-1 block text-[11.5px] text-muted-foreground">{g.names.map((n) => (
            <span key={n.name} className="mr-3 inline-block break-all">{n.present ? "●" : n.required ? "×" : "○"} {n.name}{n.via ? ` (via ${n.via})` : ""}{!n.present && n.default ? ` (default ${n.default})` : ""}</span>))}</span>
        </li>))}</ul>
      {!open && !groups.some((g) => g.state === "partial") && <p className="text-[12.5px] text-muted-foreground">No connector is half-configured. Use "Show all" for the full list.</p>}
    </section>
  );
}

const show = (v: unknown, d = 0) => (typeof v === "number" ? fmtN(v, d) : v == null ? "–" : v === "unknown" ? "not known yet" : String(v));   // never 0 when unknown
/* pkg37: approvals, blockers, finance, capacity and provider connections as the server reports them, with reconciliation and as_of. */
function OpsHealth({ d }: { d: Cmd }) {
  const A = d.approvals, B = d.blockers, F = d.finance, C = d.capacity, P = d.providers, R = d.reconciliation;
  if (!A && !B && !F && !C && !P) return null;
  const tile = (label: string, v: unknown, tone?: "warn" | "bad") => (
    <div key={label}><p className="text-[11.5px] text-muted-foreground">{label}</p><p className={cn("mt-1 font-display text-[28px] leading-none tabular-nums", typeof v === "number" && v > 0 && tone === "bad" && "text-bad", typeof v === "number" && v > 0 && tone === "warn" && "text-warn", typeof v !== "number" && "text-[18px] text-muted-foreground")}>{show(v)}</p></div>);
  return (
    <Section id="cc-health" title="Approvals and blockers" hint={`Your own queue first (the same count as the Queue screen), then counts from members' own queues. Members approve their own drafts in their own workspaces, so those never appear on your Queue screen, and you see counts only, never their content. Demo and test workspaces are not counted.${typeof A?.as_of === "number" ? ` Read ${ago(A.as_of)}.` : ""}`}
      right={<span className="flex flex-wrap gap-1.5">{R && <Pill tone={R.reconciled ? "ok" : "warn"}>{R.reconciled ? "Counts checked" : R.mismatches.length ? "Counts catching up" : `Checked ${R.checked} of ${R.of}`}</Pill>}{A?.stale && <Pill tone="warn">catching up</Pill>}</span>}>
      <div data-testid="cc-health" className="grid gap-6">
        {d.own_queue && <div data-testid="cc-own-queue"><p className="mb-2 text-[12px] font-medium">Your queue <a className="ml-1 text-muted-foreground underline" href={d.own_queue.href}>open</a></p><div className="grid grid-cols-2 gap-x-8 gap-y-4 sm:grid-cols-4">{[tile("Your drafts pending", d.own_queue.pending, "warn"), tile("Your drafts held", d.own_queue.held, "warn"), tile("Your overdue (48h+)", d.own_queue.overdue, "bad")]}</div></div>}
        {A && <div data-testid="cc-members-queues"><p className="mb-2 text-[12px] font-medium">Members' own queues <span className="font-normal text-muted-foreground">(counts only; each member approves their own)</span> <a className="ml-1 text-muted-foreground underline" href="#/members">see members</a></p><div className="grid grid-cols-2 gap-x-8 gap-y-4 sm:grid-cols-4">{[tile("Members' drafts and actions waiting for their approval", A.waiting, "warn"), tile("Members' drafts waiting for their approval", A.queue_pending, "warn"), tile("Members' drafts held by the copy rules", A.queue_blocked, "warn"), tile("Members' actions waiting for their tap", A.ex_awaiting, "warn")]}</div></div>}
        {B && <div className="grid grid-cols-2 gap-x-8 gap-y-4 sm:grid-cols-4">{[tile("Members' drafts overdue (48h+, waiting for their approval)", B.overdue_approvals, "bad"), tile("Members' actions failed", B.ex_failed, "bad"), tile("Members' actions with no result yet", B.ex_unknown, "warn"), tile("Members' goals failed", B.goals_failed, "bad")]}</div>}
        {R && !R.reconciled && R.mismatches.length > 0 && <p className="text-[12.5px] text-muted-foreground">{R.mismatches.length === 1 ? "One count is" : `${R.mismatches.length} counts are`} catching up with a member's latest changes. They settle on the next refresh.</p>}
        {(F || C) && <div className="grid grid-cols-2 gap-x-8 gap-y-4 sm:grid-cols-4">
          {F && <>{tile("Credits left across members", F.balance)}{tile("Credits used by members this cycle", F.used)}</>}
          {C && <>{tile("Goals running", C.goals_running)}{tile("Jobs waiting", C.jobs_waiting)}</>}
        </div>}
        {F && F.known === false && <p className="text-[12.5px] text-muted-foreground">No member credits to count yet.</p>}
        {C && C.known === false && <p className="text-[12.5px] text-muted-foreground">No member goals or jobs to count yet.</p>}
        {P && <div>
          <p className="mb-2 flex flex-wrap items-center gap-2 text-[13px] font-medium">Connections <Pill tone={P.all_connected ? "ok" : "warn"}>{P.known ? (P.label || "") : "not checked"}</Pill></p>
          {!P.known ? <Empty>Connections couldn't be checked just now. Refresh to try again.</Empty> : !P.areas.length ? <Empty>No connection areas reported.</Empty> :
            <ul className="grid grid-cols-[minmax(0,1fr)] gap-x-10 sm:grid-cols-2">{P.areas.map((a) => <li key={a.id} className="flex min-w-0 items-center justify-between gap-3 border-b border-rule/60 py-2"><span className="min-w-0 truncate text-[13px]">{a.label}{a.missing.length ? <span className="block truncate text-[11.5px] text-muted-foreground">missing: {a.missing.join(", ")}</span> : null}</span><Pill tone={a.green ? "ok" : a.state === "partial" ? "warn" : a.state === "setup_required" ? "neutral" : "bad"}>{a.state.replace(/_/g, " ")}</Pill></li>)}</ul>}
        </div>}
      </div>
    </Section>
  );
}

function Who({ name, sub, demo }: { name: string; sub?: string; demo?: boolean }) {
  const ini = (name || "?").replace(/^demo[- ]/i, "").slice(0, 2).toUpperCase();
  return (
    <span className="flex min-w-0 items-center gap-2.5">
      <span aria-hidden className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-[color-mix(in_oklab,var(--signal)_14%,transparent)] text-[10.5px] font-semibold text-signal">{ini}</span>
      <span className="min-w-0"><span className="flex items-center gap-1.5 truncate text-[13.5px] font-medium">{name}{demo && <DemoTag />}</span>{sub && <span className="block truncate text-[11.5px] text-muted-foreground">{sub}</span>}</span>
    </span>
  );
}

function Activity({ d }: { d: Cmd }) {
  const [kind, setKind] = React.useState("");
  const kinds = Array.from(new Set(d.feed.map((f) => f.kind)));
  const rows = d.feed.filter((f) => !kind || f.kind === kind).slice(0, 40);
  return (
    <Section id="cc-activity" title="Live member activity" hint="Signups, logins, chats and builds as they happen, newest first."
      right={<select aria-label="Filter activity" value={kind} onChange={(e) => setKind(e.target.value)} className="h-8 rounded-full border border-rule bg-transparent px-3 text-[12.5px]"><option value="">Everything</option>{kinds.map((k) => <option key={k} value={k}>{k.replace(/_/g, " ")}</option>)}</select>}>
      {!rows.length ? <Empty>No member activity yet. The first signup will show here within 10 seconds.</Empty> :
        <ol className="grid">
          {rows.map((f, i) => (
            <li key={i} className="grid grid-cols-[1fr_auto] items-center gap-3 border-b border-rule/60 py-2.5 last:border-0 sm:grid-cols-[minmax(0,15rem)_1fr_auto]">
              <Who name={f.member || f.workspace} sub={f.workspace} demo={f.demo} />
              <span className="col-span-2 row-start-2 flex min-w-0 items-center gap-2 sm:col-span-1 sm:row-start-auto"><Pill tone={KIND_TONE[f.kind] || "neutral"}>{f.kind.replace(/_/g, " ")}</Pill><span className="truncate text-[13px] text-muted-foreground">{f.what.replace(/^chat: |^built: /, "")}</span></span>
              <time title={clock(f.ts)} className="text-right text-[12px] whitespace-nowrap text-muted-foreground tabular-nums">{ago(f.ts)}</time>
            </li>
          ))}
        </ol>}
    </Section>
  );
}

interface AiImg { on: boolean; model: string; day: string; today: number; usd_today: number; cap_global: number; cap_member: number; price_usd: number; by_member: { member: string; n: number }[] }
/* grokparity-v2: real AI image spend (xAI), today's count against the global + per-member daily caps. Read-only. */
function AiImages({ d }: { d: Cmd }) {
  const a = d.ai_images; if (!a) return null;
  const name = (tid: string) => { const m = d.members.find((x) => x.id === tid); return m ? (m.member || m.name) : tid; };
  const demo = (tid: string) => !!d.members.find((x) => x.id === tid)?.demo;
  return (
    <Section id="cc-aiimages" title="AI images" hint={`Real AI images and edits (${a.model}, about $${a.price_usd.toFixed(2)} each). Caps reset at midnight: ${a.cap_global}/day across the server, ${a.cap_member}/day per member.`}
      right={<div className="flex gap-2"><Pill tone={a.on ? "ok" : "neutral"}>{a.on ? "On" : "Off"}</Pill><Pill tone={a.today >= a.cap_global ? "bad" : "signal"}>{fmtN(a.today)} / {fmtN(a.cap_global)} today</Pill><Pill>${a.usd_today.toFixed(2)} spent today</Pill></div>}>
      <div data-testid="cc-aiimages">
      {!a.by_member.length ? <Empty>No AI images made today.</Empty> :
        <div className="grid gap-x-10 gap-y-4 md:grid-cols-2">
          {a.by_member.map((r) => (
            <div key={r.member} className="grid gap-1.5">
              <div className="flex items-center justify-between gap-3"><Who name={name(r.member)} demo={demo(r.member)} /><span className="text-[12.5px] tabular-nums">{r.n} / {a.cap_member}{r.n >= a.cap_member && <> · <span className="text-warn">at cap</span></>}</span></div>
              <Bar v={r.n} max={Math.max(1, a.cap_member)} />
            </div>))}
        </div>}
      </div>
    </Section>
  );
}

interface AiVid { on: boolean; model: string; resolution: string; price_per_s: number; max_s: number; day: string; today: number; usd_today: number; cap_usd: number; cap_member: number; by_member: { member: string; n: number }[] }
/* gp2: real AI video spend (xAI), today's $ against the server cap + clips per member. Read-only. */
function AiVideo({ d }: { d: Cmd }) {
  const a = d.ai_video; if (!a) return null;
  const name = (tid: string) => { const m = d.members.find((x) => x.id === tid); return m ? (m.member || m.name) : tid; };
  const demo = (tid: string) => !!d.members.find((x) => x.id === tid)?.demo;
  return (
    <Section id="cc-aivideo" title="AI video" hint={`Real AI video clips (${a.model}, ${a.resolution}, $${a.price_per_s.toFixed(2)}/s: a 2 s clip is about $${(a.price_per_s * 2).toFixed(2)}, max ${a.max_s} s). Caps reset at midnight: $${a.cap_usd.toFixed(2)}/day across the server, ${a.cap_member} clips/day per member. Past a cap, members get the free in-house motion ad.`}
      right={<div className="flex gap-2"><Pill tone={a.on ? "ok" : "neutral"}>{a.on ? "On" : "Off"}</Pill><Pill tone={a.usd_today >= a.cap_usd ? "bad" : "signal"}>${a.usd_today.toFixed(2)} / ${a.cap_usd.toFixed(2)} today</Pill><Pill>{fmtN(a.today)} clips</Pill></div>}>
      <div data-testid="cc-aivideo">
      {!a.by_member.length ? <Empty>No AI video clips made today.</Empty> :
        <div className="grid gap-x-10 gap-y-4 md:grid-cols-2">
          {a.by_member.map((r) => (
            <div key={r.member} className="grid gap-1.5">
              <div className="flex items-center justify-between gap-3"><Who name={name(r.member)} demo={demo(r.member)} /><span className="text-[12.5px] tabular-nums">{r.n} / {a.cap_member}{r.n >= a.cap_member && <> · <span className="text-warn">at cap</span></>}</span></div>
              <Bar v={r.n} max={Math.max(1, a.cap_member)} />
            </div>))}
        </div>}
      </div>
    </Section>
  );
}

function CreditsSec({ d }: { d: Cmd }) {
  const ms = d.members.filter((m) => m.credits).sort((a, b) => (b.credits?.used || 0) - (a.credits?.used || 0)).slice(0, 25);
  const max = Math.max(1, ...ms.map((m) => (m.credits?.used || 0) + (m.credits?.balance || 0)));
  return (
    <Section id="cc-credits" title="Credits" hint="Each member's own wallet: credits left and credits used this cycle, with top-ups. The totals add up real members only (demo and test workspaces are left out). A member who hasn't spent anything yet shows the allowance their wallet opens with. Low balances are flagged."
      right={<div className="flex flex-wrap gap-2"><Pill tone="ok">{fmtN(d.totals.credits_balance)} left across members</Pill><Pill>{fmtN(d.totals.credits_used)} used by members this cycle</Pill><Pill tone="signal">{fmtN(d.totals.credits_topups)} topped up</Pill></div>}>
      {!ms.length ? <Empty>No member has used credits yet.</Empty> :
        <div className="grid gap-x-10 gap-y-4 md:grid-cols-2">
          {ms.map((m) => { const c = m.credits!; const low = c.balance <= Math.max(50, (c.allowance || 0) * 0.1);
            return (
              <div key={m.id} className="grid gap-1.5">
                <div className="flex items-center justify-between gap-3"><Who name={m.member || m.name} sub={`${m.name} · ${c.plan || "plan"}`} demo={m.demo} /><span className="text-right text-[12.5px] whitespace-nowrap tabular-nums"><b className="font-semibold">{fmtN(c.balance)}</b> left{low && <> · <span className="text-warn">low</span></>}</span></div>
                <Bar v={c.used} max={max} /><p className="text-[11.5px] text-muted-foreground tabular-nums">{c.opened === false ? "Nothing spent yet: starting allowance" : `${fmtN(c.used, 1)} used this cycle`} · {fmtN(c.allowance_left)} allowance + {fmtN(c.topup_left)} top-up{c.topups ? ` · ${fmtN(c.topups)} bought` : ""}</p>
              </div>); })}
        </div>}
    </Section>
  );
}

function AgentLog({ d }: { d: Cmd }) {
  const [q, setQ] = React.useState(""); const [area, setArea] = React.useState(""); const [status, setStatus] = React.useState(""); const [tid, setTid] = React.useState(""); const [page, setPage] = React.useState(1);
  const [res, setRes] = React.useState<LogPage>(); const [open, setOpen] = React.useState<{ tid: string; id: number }>(); const [err, setErr] = React.useState<unknown>();
  React.useEffect(() => { const t = setTimeout(() => {
    const p = new URLSearchParams({ q, area, status, tid, page: String(page), per: "15" });
    api<LogPage>(`/api/owner/command/log?${p}`).then((r) => { setRes(r); setErr(undefined); }).catch(setErr);
  }, 250); return () => clearTimeout(t); }, [q, area, status, tid, page, d.generated]);
  const areas = res?.areas || Array.from(new Set(d.log.map((l) => l.area)));
  const sel = "h-8 rounded-full border border-rule bg-transparent px-3 text-[12.5px]";
  return (
    <Section id="cc-agents" title="Agent requests and responses" hint="Every member turn: the thread it was in, the area, how long it took and the credits it used. Message text stays in the member's own workspace; tap a row for timing and steps."
      right={<span className="text-[12px] text-muted-foreground">{res ? `${fmtN(res.total)} ${res.scope === "workspace" ? "in this workspace" : "recent"}` : ""}</span>}>
      <div className="mb-4 flex flex-wrap gap-2">
        <input aria-label="Search thread titles and members" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} placeholder="Search thread titles, members…" className="h-8 min-w-[12rem] flex-1 rounded-full border border-rule bg-transparent px-3.5 text-[13px]" />
        <select aria-label="Member" value={tid} onChange={(e) => { setTid(e.target.value); setPage(1); }} className={sel}><option value="">All members</option>{d.members.filter((m) => !m.inactive).slice(0, 300).map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select>
        <select aria-label="Area" value={area} onChange={(e) => { setArea(e.target.value); setPage(1); }} className={sel}><option value="">All areas</option>{areas.map((a) => <option key={a}>{a}</option>)}</select>
        <select aria-label="Status" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }} className={sel}><option value="">Any status</option>{["done", "error", "busy", "running"].map((s) => <option key={s}>{s}</option>)}</select>
      </div>
      {err !== undefined && <Unavailable what="The agent log" />}
      {!res ? <Skeleton className="h-40" /> : !res.rows.length ? <Empty>{q || area || status || tid ? "Nothing matches those filters." : "No agent requests yet. They appear here as members chat."}</Empty> :
        <div className="grid">
          {res.rows.map((r) => (
            <button key={`${r.tid}-${r.msg_id}`} onClick={() => setOpen({ tid: r.tid, id: r.msg_id })} className="grid w-full grid-cols-[1fr_auto] gap-x-4 gap-y-1 border-b border-rule/60 py-3 text-left last:border-0 hover:bg-[color-mix(in_oklab,var(--foreground)_3%,transparent)] md:grid-cols-[minmax(0,13rem)_minmax(0,1fr)_auto]">
              <Who name={r.member || r.workspace} sub={r.workspace} demo={r.demo} />
              <span className="col-span-2 row-start-2 min-w-0 md:col-span-1 md:row-start-auto"><span className="block truncate text-[13.5px]">{plain(r.title) || <i className="text-muted-foreground">(untitled thread)</i>}</span><span className="block truncate text-[12.5px] text-muted-foreground">{fmtN(r.request_chars)} characters asked · {fmtN(r.response_chars)} answered</span></span>
              <span className="flex flex-col items-end gap-1 text-[11.5px] whitespace-nowrap text-muted-foreground tabular-nums"><span className="flex gap-1.5"><Pill tone="signal">{r.area}</Pill><Pill tone={STATUS_TONE[r.status] || "neutral"}>{r.status}</Pill></span><span>{secs(r.ms)} · {r.credits != null ? `${fmtN(r.credits, 1)} cr` : "– cr"} · {ago(r.ts)}</span></span>
            </button>))}
          <div className="mt-3 flex items-center justify-between text-[12.5px] text-muted-foreground">
            <span>Page {res.page} of {Math.max(1, Math.ceil(res.total / res.per))}</span>
            <span className="flex gap-2"><button disabled={page <= 1} onClick={() => setPage((p) => p - 1)} className="h-8 rounded-full border border-rule px-3 disabled:opacity-40">Previous</button><button disabled={page * res.per >= res.total} onClick={() => setPage((p) => p + 1)} className="h-8 rounded-full border border-rule px-3 disabled:opacity-40">Next</button></span>
          </div>
        </div>}
      {open && <Drill tid={open.tid} id={open.id} close={() => setOpen(undefined)} />}
    </Section>
  );
}

function Drill({ tid, id, close }: { tid: string; id: number; close: () => void }) {
  const [it, setIt] = React.useState<LogItem>(); const [err, setErr] = React.useState<unknown>();
  React.useEffect(() => { let alive = true; setIt(undefined); setErr(undefined); api<LogItem>(`/api/owner/command/log/${encodeURIComponent(tid)}/${id}`).then(x => { if (alive) setIt(x); }).catch(e => { if (alive) setErr(e); }); return () => { alive = false; }; }, [tid, id]);
  const box = React.useRef<HTMLDivElement>(null);
  useDialog(box, close);   // Escape closes, Tab stays inside, focus returns to the row that opened it
  return createPortal(
    <div className="fixed inset-0 z-50 flex justify-end bg-black/30 backdrop-blur-[2px]">
      <button type="button" aria-label="Close request detail" className="absolute inset-0 h-full w-full cursor-default" onClick={close} />
      <div ref={box} role="dialog" aria-modal="true" aria-label="Agent request detail" tabIndex={-1} className="relative h-full w-full max-w-[680px] overflow-y-auto bg-background px-6 py-7 shadow-2xl sm:rounded-l-3xl">
        <div className="mb-5 flex items-start justify-between gap-4"><h3 className="font-display text-[26px] leading-tight">Turn detail</h3><button onClick={close} className="h-8 rounded-full border border-rule px-3 text-[12.5px]">Close</button></div>
        {err !== undefined ? <Unavailable what="This turn" /> : !it ? <Skeleton className="h-64" /> : <>
          <div className="mb-5 flex flex-wrap items-center gap-2"><Who name={it.member} sub={`${it.workspace} · ${it.thread || "chat"}`} demo={it.demo} /><Pill tone="signal">{it.area}</Pill><Pill tone={STATUS_TONE[it.status] || "neutral"}>{it.status}</Pill><Pill>{secs(it.ms)} total · first words {secs(it.first_ms)}</Pill><Pill>{it.credits != null ? `${fmtN(it.credits, 2)} credits` : "credits n/a"}</Pill></div>
          <dl className="mb-6 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-[13px]">
            <dt className="text-muted-foreground">Thread</dt><dd className="min-w-0 [overflow-wrap:anywhere]">{plain(it.thread || "") || "untitled"}</dd>
            <dt className="text-muted-foreground">Asked</dt><dd className="tabular-nums">{clock(it.requested_at)} · {fmtN(it.request_chars)} characters</dd>
            <dt className="text-muted-foreground">Answered</dt><dd className="tabular-nums">{clock(it.answered_at)} · {fmtN(it.response_chars)} characters</dd>
          </dl>
          {!!it.steps.length && <><p className="text-[11.5px] font-medium tracking-[0.08em] text-muted-foreground uppercase">What the agent did</p><ol className="mt-2 mb-6 grid gap-1 text-[13px] text-muted-foreground">{it.steps.map((s, i) => <li key={i}>· {s}</li>)}</ol></>}
          <p className="rounded-2xl bg-[color-mix(in_oklab,var(--foreground)_4%,transparent)] px-4 py-3 text-[12.5px] text-muted-foreground">{it.privacy || "Owner scope: titles, counts and timing only."} The request and reply text stay in the member's own workspace.</p>
        </>}
      </div>
    </div>,
    document.body,
  );
}

const STAGE_LABEL: Record<string, string> = { lead: "Lead", qualified: "Qualified", booked: "Call booked", member: "Member", onboarded: "Onboarded" };
function Pipeline({ d }: { d: Cmd }) {
  const P = d.pipeline; const max = Math.max(1, ...P.stages.map((s) => P.counts[s] || 0)); const [stage, setStage] = React.useState("");
  const people = P.people.filter((p) => !stage || p.stage === stage).slice(0, 30);
  return (
    <Section id="cc-pipeline" title="Sales pipeline" hint="Lead → qualified → call booked → member → onboarded. Tap a stage to see who's in it.">
      <div className="mb-6 grid grid-cols-2 gap-3 sm:grid-cols-5">
        {P.stages.map((s, i) => (
          <button key={s} onClick={() => setStage(stage === s ? "" : s)} className={cn("grid gap-2 rounded-2xl px-4 py-3 text-left transition", stage === s ? "bg-[color-mix(in_oklab,var(--signal)_12%,transparent)]" : "bg-[color-mix(in_oklab,var(--foreground)_3%,transparent)] hover:bg-[color-mix(in_oklab,var(--foreground)_6%,transparent)]")}>
            <span className="text-[11px] font-medium tracking-[0.08em] text-muted-foreground uppercase">{i + 1}. {STAGE_LABEL[s]}</span>
            <span className="font-display text-[30px] leading-none tabular-nums">{fmtN(P.counts[s] || 0)}</span><Bar v={P.counts[s] || 0} max={max} />
          </button>))}
      </div>
      {!people.length ? <Empty>{stage ? `Nobody at ${STAGE_LABEL[stage]} right now.` : "No leads or members yet. This fills from your Leads and Pipeline screens (both empty for now) and from member sign-ups; no lead source is connected yet."}</Empty> :
        <ul className="grid grid-cols-[minmax(0,1fr)] gap-x-10 sm:grid-cols-2">{people.map((p, i) => <li key={i} className="flex min-w-0 items-center justify-between gap-3 border-b border-rule/60 py-2.5"><Who name={p.name} sub={[p.workspace, p.source, p.detail].filter(Boolean).join(" · ")} demo={p.demo} /><Pill tone={p.stage === "onboarded" ? "ok" : p.stage === "member" ? "signal" : "neutral"}>{STAGE_LABEL[p.stage]}</Pill></li>)}</ul>}
    </Section>
  );
}

function Onboarding({ d }: { d: Cmd }) {
  const ms = d.members.filter((m) => m.onboarding).slice(0, 40);
  const steps = ms[0]?.onboarding?.steps.map((s) => s.label) || [];
  const done = ms.filter((m) => m.onboarding!.done === m.onboarding!.total).length;
  return (
    <Section id="cc-onboarding" title="Onboarding" hint="Each member's steps to their first win: account, business profile, first chat, first build, first win (asset plus funnel)."
      right={<Pill tone="ok">{done} of {ms.length} reached first win</Pill>}>
      {!ms.length ? <Empty>No members yet.</Empty> :
        <div className="overflow-x-auto"><table className="w-full min-w-[560px] text-[13px]"><thead><tr className="text-left text-[11px] tracking-[0.06em] text-muted-foreground uppercase"><th className="py-2 font-medium">Member</th>{steps.map((s) => <th key={s} className="px-2 py-2 text-center font-medium">{s}</th>)}<th className="py-2 text-right font-medium">Progress</th></tr></thead>
          <tbody>{ms.map((m) => <tr key={m.id} className="border-t border-rule/60"><td className="py-2.5 pr-3"><Who name={m.member || m.name} sub={`joined ${ago(m.created)}`} demo={m.demo} /></td>
            {m.onboarding!.steps.map((s, i) => <td key={i} className="px-2 text-center">{s.done ? <span className="text-ok" aria-label="done">●</span> : <span className="text-muted-foreground/40" aria-label="not yet">○</span>}</td>)}
            <td className="text-right tabular-nums">{m.onboarding!.done}/{m.onboarding!.total}</td></tr>)}</tbody></table></div>}
    </Section>
  );
}

function Followups({ d }: { d: Cmd }) {
  const F = d.followups;
  const tiles: [string, string, number, "ok" | "warn" | "bad" | "neutral"][] = [["due", "Due today", F.due, "neutral"], ["awaiting_approval", "Drafted, awaiting the member's approval", F.awaiting_approval, "warn"], ["overdue", "Overdue (48h+ unapproved)", F.overdue, "bad"], ["done", "Done (approved)", F.done, "ok"]];
  const ms = d.members.filter((m) => m.followups && (m.followups.awaiting_approval || m.followups.overdue || m.followups.due)).slice(0, 20);
  return (
    <Section id="cc-followups" title="Follow-ups" hint="Nothing is sent automatically. Every follow-up waits for the member's approval; these are the counts across workspaces.">
      <div className="mb-5 grid grid-cols-2 gap-x-8 gap-y-4 sm:grid-cols-4">{tiles.map(([k, l, v, t]) => <div key={k}><p className="text-[11.5px] text-muted-foreground">{l}</p><p className={cn("mt-1 font-display text-[32px] leading-none tabular-nums", t === "bad" && v ? "text-bad" : t === "warn" && v ? "text-warn" : "")}>{fmtN(v)}</p></div>)}</div>
      {F.held_guardrail ? <p className="mb-4 text-[12.5px] text-muted-foreground">{fmtN(F.held_guardrail)} drafts held by the guardrail until edited (claims or wording that can't go out as written).</p> : null}
      {!ms.length ? <Empty>No follow-ups waiting in any workspace.</Empty> : <ul className="grid grid-cols-[minmax(0,1fr)] gap-x-10 sm:grid-cols-2">{ms.map((m) => <li key={m.id} className="flex min-w-0 items-center justify-between gap-3 border-b border-rule/60 py-2.5"><Who name={m.member || m.name} sub={m.name} demo={m.demo} /><span className="flex gap-1.5">{!!m.followups!.overdue && <Pill tone="bad">{m.followups!.overdue} overdue</Pill>}{!!m.followups!.awaiting_approval && <Pill tone="warn">{m.followups!.awaiting_approval} awaiting</Pill>}{!!m.followups!.due && <Pill>{m.followups!.due} due</Pill>}</span></li>)}</ul>}
    </Section>
  );
}

function Delivery({ d }: { d: Cmd }) {
  const F = d.fulfilment;
  const ms = d.members.filter((m) => m.fulfilment && (m.fulfilment.clients || m.fulfilment.deliverables || m.fulfilment.goals_running)).sort((a, b) => (b.fulfilment!.deliverables) - (a.fulfilment!.deliverables)).slice(0, 20);
  return (
    <Section id="cc-delivery" title="Client delivery" hint="What members are delivering: client profiles, finished assets, and multi-step goals in progress.">
      <div className="mb-5 grid grid-cols-2 gap-x-8 gap-y-4 sm:grid-cols-5">{([["Clients", F.clients], ["Assets delivered", F.deliverables], ["Goals running", F.goals_running], ["Goals done", F.goals_done], ["Goals failed", F.goals_failed]] as [string, number][]).map(([l, v]) => <div key={l}><p className="text-[11.5px] text-muted-foreground">{l}</p><p className="mt-1 font-display text-[32px] leading-none tabular-nums">{fmtN(v)}</p></div>)}</div>
      {!ms.length ? <Empty>No client delivery yet.</Empty> : <ul className="grid grid-cols-[minmax(0,1fr)] gap-x-10 sm:grid-cols-2">{ms.map((m) => <li key={m.id} className="flex min-w-0 items-center justify-between gap-3 border-b border-rule/60 py-2.5"><Who name={m.member || m.name} sub={m.name} demo={m.demo} /><span className="text-[12.5px] whitespace-nowrap text-muted-foreground tabular-nums">{m.fulfilment!.clients} clients · {m.fulfilment!.deliverables} assets{m.fulfilment!.goals_running ? ` · ${m.fulfilment!.goals_running} running` : ""}</span></li>)}</ul>}
    </Section>
  );
}

/* t985u: the agentic work members have running (Autopilot, goals, ads, undo, reviews), counts only, with who has something that needs a look. */
function Agentic({ d }: { d: Cmd }) {
  const A = d.agentic;
  if (!A) return null;
  const tiles: [string, number, string?][] = [["Autopilot jobs running", A.autopilot_running], ["Autopilot waiting on the member", A.autopilot_needs_you, "warn"], ["Autopilot paused", A.autopilot_paused],
    ["Goals in progress", A.engine_active + (d.fulfilment.goals_running || 0)], ["Ad launches waiting for approval", A.ads_waiting, "warn"], ["Ad launches done", A.ads_done], ["Ad launches failed", A.ads_failed, "bad"],
    ["Actions undone", A.undone], ["Actions failed", A.actions_failed, "bad"], ["Calls reviewed", A.calls_reviewed], ["Work reviews done", A.reviews], ["Work reviews that didn't finish", A.reviews_failed, "bad"]];
  const look = (m: Member) => { const a = m.agentic; return a ? a.autopilot_needs_you + a.ads_failed + a.actions_failed + a.reviews_failed : 0; };
  const ms = d.members.filter((m) => m.agentic && (look(m) || m.agentic.autopilot_running || m.agentic.ads_waiting)).sort((a, b) => look(b) - look(a)).slice(0, 20);
  return (
    <Section id="cc-agentic" title="Agentic work" hint="What members have running on their behalf: Autopilot, goals, ad launches, undo and reviews. Counts only.">
      <div className="mb-5 grid grid-cols-2 gap-x-8 gap-y-4 sm:grid-cols-4">{tiles.map(([l, v, tone]) => <div key={l} className="min-w-0"><p className="text-[11.5px] text-muted-foreground">{l}</p><p className={cn("mt-1 font-display text-[28px] leading-none tabular-nums", v > 0 && tone === "bad" && "text-bad", v > 0 && tone === "warn" && "text-warn")}>{fmtN(v, 0)}</p></div>)}</div>
      {!ms.length ? <Empty>Nothing running that needs a look.</Empty> : <ul className="grid grid-cols-[minmax(0,1fr)] gap-x-10 sm:grid-cols-2">{ms.map((m) => <li key={m.id} className="flex min-w-0 flex-wrap items-center justify-between gap-x-3 gap-y-1 border-b border-rule/60 py-2.5"><Who name={m.member || m.name} sub={m.name} demo={m.demo} /><span className="text-[12.5px] text-muted-foreground tabular-nums">{[m.agentic!.autopilot_running && `${m.agentic!.autopilot_running} running`, m.agentic!.autopilot_needs_you && `${m.agentic!.autopilot_needs_you} waiting on them`, m.agentic!.ads_waiting && `${m.agentic!.ads_waiting} ad approval`, (m.agentic!.ads_failed + m.agentic!.actions_failed + m.agentic!.reviews_failed) > 0 && `${m.agentic!.ads_failed + m.agentic!.actions_failed + m.agentic!.reviews_failed} failed`].filter(Boolean).join(" · ")}</span></li>)}</ul>}
    </Section>
  );
}

function Reporting({ d }: { d: Cmd }) {
  const R = d.reporting;
  const Chart = ({ label, data }: { label: string; data: number[] }) => {
    const max = Math.max(1, ...data);
    return (<div className="min-w-0"><p className="mb-2 text-[11.5px] font-medium tracking-[0.08em] text-muted-foreground uppercase">{label} · last 14 days</p>
      <div className="flex h-28 items-end gap-[3px]">{data.map((v, i) => <div key={i} title={`${R.days[i]}: ${fmtN(v, 1)}`} className="flex-1 rounded-t-[4px] bg-[color-mix(in_oklab,var(--signal)_55%,transparent)]" style={{ height: `${Math.max(2, (v / max) * 100)}%` }} />)}</div>
      <div className="mt-1 flex justify-between text-[10.5px] text-muted-foreground"><span>{R.days[0]?.slice(5)}</span><span>{fmtN(data.reduce((a, b) => a + b, 0), 0)} total</span><span>{R.days[13]?.slice(5)}</span></div></div>);
  };
  return (
    <Section id="cc-reporting" title="Reporting" hint="Trends across all member workspaces. Export the per-member table as CSV for your own reporting."
      right={<a href="/api/owner/command/export.csv" className="h-8 rounded-full border border-rule px-3 text-[12.5px] leading-8">Download CSV</a>}>
      <div className="grid gap-8 md:grid-cols-3"><Chart label="Signups" data={R.signups} /><Chart label="Member chats" data={R.chats} /><Chart label="Credits used by members per day" data={R.credits} /></div>
    </Section>
  );
}
