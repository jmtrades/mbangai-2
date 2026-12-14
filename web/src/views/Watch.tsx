/* Watch it work: polls /api/runs/{id} every second and streams the run's real trace (plan + tool steps) as a live feed. */
import * as React from "react";
import { CheckCircle2, CircleDashed, FileText, Loader2, TriangleAlert } from "lucide-react";
import { api, ApiError, type Me } from "@/lib/api";
import { hashParams } from "@/lib/ask";
import { Button, Empty, ErrorBox, useStaffSources } from "@/components/ui";
import { memberProgress } from "@/lib/scrub";
import { cn } from "@/lib/utils";
import { SiteCard, type Site } from "@/components/SiteCard";

interface Step { tool: string; input?: unknown; status: string; output?: unknown; ms?: number }
interface Trace { plan: { step: string; status: string }[]; steps: Step[]; notes: string[] }
// Older runs stored the internal prompt in the title; show only the user's words (agent6 audit).
const cleanTitle = (t?: string) => {
  let x = (t ?? "").replace(/^Ask [^:]{1,20}:\s*/, "").replace(/LOCKED NAMES FROM THE OFFER[\s\S]*?(\n\n|$)/, "");
  x = x.split(/\s*(?:Strict rules:|Earlier in this chat|SAVED BUSINESS INFO|\[Attached )/)[0].replace(/\s+/g, " ").trim();
  return x || "Launch piece built from your offer";
};

interface RunD { id: number; title: string; status: string; started: number; finished?: number; trace: Trace | null;
  output: { request?: string; sites?: Site[]; deliverables?: { id: number; title: string; stage: string; flags: string[]; queued: number }[]; error?: string } | null }

const NAMES: Record<string, string> = { route_request: "Reading the request and picking the skills", search_playbook: "Gathering what this needs" };
const nice = (t: string) => NAMES[t] ?? t.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
const brief = (v: unknown): string => {
  if (v == null) return "";
  if (typeof v === "string") return v.slice(0, 220);
  if (Array.isArray(v)) return `${v.length} item${v.length === 1 ? "" : "s"}${v.length ? `: ${v.slice(0, 3).map((x) => (typeof x === "string" ? x : JSON.stringify(x))).join(" · ")}` : ""}`.slice(0, 220);
  const o = v as Record<string, unknown>;
  if (typeof o.sections === "number") return `${o.sections} sections written${o.ai ? " from the playbook" : ""}`;
  for (const k of ["title", "skills", "summary", "angle", "request"]) if (o[k]) return `${k}: ${Array.isArray(o[k]) ? (o[k] as unknown[]).join(", ") : String(o[k])}`.slice(0, 220);
  return JSON.stringify(v).slice(0, 220);
};
const clock = (t: number) => new Date(t).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });

export default function Watch({ go }: { me: Me; go: (k: string) => void }) {
  const showSources = useStaffSources();
  const say = (s: string) => (showSources ? s : memberProgress(s));
  const [hash, setHash] = React.useState(location.hash);
  React.useEffect(() => { const on = () => setHash(location.hash); addEventListener("hashchange", on); return () => removeEventListener("hashchange", on); }, []);
  const id = Number(React.useMemo(() => hashParams().get("id"), [hash]) || 0); // eslint-disable-line react-hooks/exhaustive-deps
  const [run, setRun] = React.useState<RunD | null>(null); const [err, setErr] = React.useState<unknown>();
  const seen = React.useRef<Record<string, number>>({}); const [now, setNow] = React.useState(Date.now());
  React.useEffect(() => {
    if (!id) return; let live = true; seen.current = {}; setRun(null); setErr(undefined);
    const tick = async () => {
      try { const r = await api<RunD>(`/api/runs/${id}`); if (!live) return; setRun(r); if (r.status === "running") setTimeout(tick, 1000); }
      catch (e) { if (live) setErr(e); }
    };
    tick(); const t = setInterval(() => setNow(Date.now()), 250);
    return () => { live = false; clearInterval(t); };
  }, [id]);
  if (!id) return <RecentRuns go={go} />;
  // QA audit D12: a run that does not exist (or is not yours) gets a plain not-found state, not a "Starting the run" screen with a timer
  if (!run && err instanceof ApiError && (err.status === 404 || err.status === 403)) return (
    <div className="mx-auto max-w-[880px]">
      <Empty title="We can't find that run" hint="It may have been removed, or the link is wrong. Your recent runs are listed on the next screen."
        action={<Button variant="primary" onClick={() => { location.hash = "/watch"; }}>See recent runs</Button>} />
    </div>
  );
  const tr = run?.trace; const running = run?.status === "running";
  const stamp = (k: string) => (seen.current[k] ??= Date.now());
  const elapsed = run ? Math.max(0, ((running ? now / 1000 : run.finished ?? now / 1000) - run.started)) : 0;
  const feed = [
    ...(tr?.steps ?? []).map((s, i) => ({ k: `s${i}`, name: say(nice(s.tool)), detail: s.status === "running" ? "Working…" : say(brief(s.output)), status: s.status, ms: s.ms })),
    ...(tr?.notes ?? []).map((n, i) => ({ k: `n${i}`, name: "Quality check", detail: say(n), status: "note", ms: undefined })).filter((x) => x.detail),
  ];
  return (
    <div className="mx-auto max-w-[880px]">
      <div className="flex flex-wrap items-center gap-3">
        <span className={cn("inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-[12px] font-medium", running ? "bg-[color-mix(in_oklab,var(--signal)_16%,transparent)] text-signal" : run?.status === "done" ? "bg-[color-mix(in_oklab,var(--ok,#16a34a)_16%,transparent)] text-[var(--ok,#16a34a)]" : "bg-muted text-muted-foreground")}>
          {running ? <Loader2 size={13} className="animate-spin" aria-hidden /> : <CheckCircle2 size={13} aria-hidden />}{running ? "Working" : run?.status === "done" ? "Done" : run?.status ?? "Starting"}
        </span>
        <span className="font-mono text-[13px] tabular-nums text-muted-foreground">{elapsed.toFixed(1)}s</span>
        <span className="text-[12px] text-muted-foreground">Run #{id}</span>
      </div>
      <h1 className="mt-4 font-display text-[40px] leading-[1.05] text-balance">{run ? cleanTitle(run.output?.request ?? run.title) : "Starting the run…"}</h1>
      {err !== undefined && <div className="mt-4"><ErrorBox error={err} /></div>}

      {!!tr?.plan.length && <section aria-label="Plan" className="mt-8">
        <h2 className="text-[11.5px] font-medium tracking-[0.12em] text-muted-foreground uppercase">The plan</h2>
        <ol className="mt-3 grid gap-1.5">{tr.plan.map((p, i) => (
          <li key={i} className={cn("flex items-center gap-2.5 text-[14px] transition-colors duration-500", p.status === "todo" && "text-muted-foreground")}>
            {p.status === "done" ? <CheckCircle2 size={15} className="text-signal" aria-hidden /> : p.status === "doing" ? <Loader2 size={15} className="animate-spin text-signal" aria-hidden /> : p.status === "todo" ? <CircleDashed size={15} aria-hidden /> : <TriangleAlert size={15} className="text-warn" aria-hidden />}{say(p.step)}
          </li>))}</ol>
      </section>}

      <section aria-label="Live feed" aria-live="polite" className="mt-10">
        <h2 className="text-[11.5px] font-medium tracking-[0.12em] text-muted-foreground uppercase">Live feed</h2>
        <ol className="mt-3 border-l border-rule">
          {feed.map((f) => (
            <li key={f.k} className="page-enter relative py-3 pl-6">
              <span className={cn("absolute top-[18px] -left-[5px] h-2.5 w-2.5 rounded-full", f.status === "running" ? "animate-pulse bg-signal" : f.status === "ok" ? "bg-signal" : "bg-muted-foreground")} />
              <p className="flex flex-wrap items-baseline gap-x-3 text-[14px]"><span className="font-mono text-[12px] text-muted-foreground tabular-nums">{clock(stamp(f.k))}</span><span className="font-medium">{f.name}</span>{f.ms != null && <span className="text-[12px] text-muted-foreground">{(f.ms / 1000).toFixed(1)}s</span>}</p>
              {f.detail && <p className="mt-1 text-[13px] leading-[1.5] text-muted-foreground">{f.detail}</p>}
            </li>))}
          {running && <li className="relative py-3 pl-6 text-[13px] text-muted-foreground"><span className="absolute top-[18px] -left-[5px] h-2.5 w-2.5 animate-ping rounded-full bg-signal" />Thinking…</li>}
        </ol>
      </section>

      {run?.status === "done" && !!run.output?.sites?.length && <section aria-label="Pages and files" className="mt-10">
        <h2 className="text-[11.5px] font-medium tracking-[0.12em] text-muted-foreground uppercase">Pages and files</h2>
        {run.output.sites.map((s) => <SiteCard key={s.slug} site={s} label="Form entries land in your workspace; nothing is emailed." />)}
      </section>}
      {run?.status === "done" && !!run.output?.deliverables?.length && <section aria-label="Built" className="mt-10">
        <h2 className="text-[11.5px] font-medium tracking-[0.12em] text-muted-foreground uppercase">Built</h2>
        <div className="mt-3 grid gap-3 sm:grid-cols-2">{run.output.deliverables.map((d) => (
          <a key={d.id} href={`#/deliverables?id=${d.id}`} className="flex items-start gap-3 rounded-[16px] bg-card p-4 ring-1 ring-[color-mix(in_oklab,var(--foreground)_9%,transparent)] transition-all hover:-translate-y-0.5 hover:ring-[color-mix(in_oklab,var(--signal)_45%,transparent)]">
            <FileText size={18} className="mt-0.5 text-signal" aria-hidden /><span><span className="block text-[15px] font-semibold">{d.title}</span><span className="block text-[12.5px] text-muted-foreground">{d.stage}{d.queued ? ` · ${d.queued} draft${d.queued === 1 ? "" : "s"} waiting for approval` : ""}</span></span>
          </a>))}</div>
      </section>}
      <p className="mt-14 border-t border-rule pt-5 text-[12px] text-muted-foreground">Practice mode: nothing is sent.</p>
    </div>
  );
}

interface RunRow { id: number; agent: string; title: string; status: string; started: number; finished?: number }
function RecentRuns({ go }: { go: (k: string) => void }) {
  const [rows, setRows] = React.useState<RunRow[] | null>(null);
  const [err, setErr] = React.useState<unknown>();   // F-099: a failed load says so (it used to read as "No jobs yet")
  React.useEffect(() => { api<RunRow[]>("/api/runs?limit=12").then(setRows).catch((e) => { setErr(e); setRows([]); }); }, []);
  return (
    <div className="mx-auto max-w-[760px]">
      <h1 className="font-display text-[44px]">Watch it work</h1>
      <p className="mt-3 text-muted-foreground">Pick a recent job to replay its plan and every step, or start a new one from Home.</p>
      <button type="button" className="mt-4 underline" onClick={() => go("start")}>Start a job from Home</button>
      <ul className="mt-8 grid grid-cols-[minmax(0,1fr)] gap-1 border-t border-rule pt-4">
        {rows === null ? <li className="text-[13px] text-muted-foreground">Loading recent jobs…</li>
          : rows.length ? rows.map((r) => (
            <li key={r.id} className="min-w-0"><a href={`#/watch?id=${r.id}`} className="flex min-w-0 items-center justify-between gap-3 rounded-[10px] px-3 py-2.5 hover:bg-[color-mix(in_oklab,var(--foreground)_4%,transparent)]">
              <span className="min-w-0 truncate text-[13.5px] font-medium">{r.title ? cleanTitle(r.title) : r.agent.replace(/_/g, " ")}</span>
              <span className="shrink-0 text-[12px] text-muted-foreground">{r.status === "done" ? "Finished" : r.status === "running" ? "Running" : "Stopped"} · {new Date(r.started * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short" })}</span>
            </a></li>))
          : err !== undefined ? <li><ErrorBox error={err} /></li> : <li className="text-[13px] text-muted-foreground">No jobs yet. Start one from Home and it opens here live.</li>}
      </ul>
    </div>
  );
}
