import { refreshFailed } from "@/components/ActionNotice";
/** Goal run (E) + swarm team board (G): live progress of a long-running goal. Polls while active. Pause/resume/cancel.
 *  Outward items are only ever in the approval queue; this card links there and never sends anything itself. */
import * as React from "react";
import { Check, CircleDashed, Clock, Loader2, Pause, Play, ShieldCheck, Square, X } from "lucide-react";
import { ASK_API } from "@/lib/brand";
import { api, ApiError } from "@/lib/api";
import { clipWords, plain } from "@/lib/format";
import { shell } from "@/components/AgentPlus";
import { Md } from "@/components/agent";

type Any = Record<string, unknown>;
interface Step { id: string; role: string; label: string; status: string; attempts: number; error?: string | null; depends_on: string[]; output?: Any | null }
interface Member { role: string; label: string; steps: number; done: number; status: string; now: string; due?: number }
interface Run { id: string; goal: string; kind: string; status: string; steps: Step[]; team: Member[]; board: { role: string; key: string; value: unknown }[];
  approvals: { id: number; kind: string; recipient: string; status: string; step: string }[]; progress: { done: number; total: number };
  report?: { markdown: string } | null; budget: Any; used: Any; estimate?: { credits: number; browser_minutes: number; text: string } }
const G = `${ASK_API}/goals`;
const eyebrow = "text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase";
const btn = "inline-flex items-center gap-1.5 rounded-full border border-border bg-card px-3 py-1.5 text-[12.5px] font-medium hover:border-foreground/30 disabled:opacity-50";
const ACTIVE = new Set(["queued", "running", "waiting_approval"]);
const nice = (s: string) => ({ scheduled: "scheduled", waiting_approval: "waiting for you", queued: "queued", running: "working", done: "done", failed: "failed", skipped: "skipped", paused: "paused", cancelled: "cancelled", idle: "idle" } as Record<string, string>)[s] ?? s;

function Dot({ s }: { s: string }) {
  if (s === "done") return <Check size={13} className="text-ok" />;
  if (s === "running") return <Loader2 size={13} className="animate-spin text-signal" />;
  if (s === "scheduled") return <Clock size={13} className="text-muted-foreground" />;
  if (s === "waiting_approval") return <ShieldCheck size={13} className="text-warn" />;
  if (s === "failed") return <X size={13} className="text-bad" />;
  if (s === "skipped") return <Square size={11} className="text-muted-foreground" />;
  return <CircleDashed size={13} className="text-muted-foreground" />;
}

export function GoalCard({ c }: { c: Any }) {
  const id = String(c.run_id ?? "");
  const [r, setR] = React.useState<Run | null>(null);
  const [busy, setBusy] = React.useState(""); const [err, setErr] = React.useState("");
  const load = React.useCallback(() => api<Run>(`${G}/${id}`).then(setR).catch(() => refreshFailed("Could not check the goal status. Refresh to try again.")), [id]);
  React.useEffect(() => { load(); }, [load]);
  React.useEffect(() => { if (r && !ACTIVE.has(r.status)) return; const t = setInterval(load, 3000); return () => clearInterval(t); }, [r?.status, load]);   // eslint-disable-line react-hooks/exhaustive-deps
  const act = (a: string) => { setBusy(a); setErr(""); api<Run>(`${G}/${id}/${a}`, {}).then(setR).catch((e) => setErr(e instanceof ApiError ? e.message : "Try again.")).finally(() => setBusy("")); };
  const st = r?.status ?? String(c.status ?? "queued");
  const team = r?.team ?? (c.team as Member[] | undefined) ?? [];
  const prog = r?.progress ?? (c.progress as Run["progress"] | undefined) ?? { done: 0, total: 0 };
  const pend = (r?.approvals ?? []).filter((a) => a.status === "pending" || a.status === "blocked_guardrail");
  const pct = prog.total ? Math.round((100 * prog.done) / prog.total) : 0;
  return (
    <div className={shell} data-testid="goal-card">
      <div className="flex items-center justify-between gap-3">
        <p className={eyebrow}>Goal run · {st === "waiting_approval" && r && pend.length === 0 ? "scheduled" : nice(st)}</p>
        <div className="flex gap-1.5">
          {ACTIVE.has(st) && <button type="button" className={btn} disabled={!!busy} onClick={() => act("pause")}><Pause size={12} /> Pause</button>}
          {st === "paused" && <button type="button" className={btn} disabled={!!busy} onClick={() => act("resume")}><Play size={12} /> Resume</button>}
          {(ACTIVE.has(st) || st === "paused") && <button type="button" className={btn} disabled={!!busy} onClick={() => act("cancel")}><X size={12} /> Cancel</button>}
        </div>
      </div>
      <p className="mt-2 text-[14px] font-medium leading-snug">{r?.goal ?? String(c.goal ?? "")}</p>
      <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-muted"><div className="h-full rounded-full bg-signal transition-all" style={{ width: `${pct}%` }} /></div>
      <p className="mt-1 text-[12px] text-muted-foreground">{prog.done} of {prog.total} steps · agents work in parallel where they can</p>
      {r?.estimate?.text && <p className="mt-1 text-[12px] text-muted-foreground" data-testid="goal-estimate">Cost: {r.estimate.text}</p>}

      <p className={`${eyebrow} mt-4`}>Team board</p>
      <div className="mt-2 grid gap-2 sm:grid-cols-2" data-testid="goal-team">
        {team.map((m) => (
          <div key={m.role} className="rounded-[12px] border border-border bg-background/60 px-3 py-2">
            <div className="flex items-center gap-2 text-[13px] font-medium"><Dot s={m.status} /> {m.label}<span className="ml-auto text-[11px] font-normal text-muted-foreground">{m.done}/{m.steps}</span></div>
            <p className="mt-0.5 truncate text-[12px] text-muted-foreground">{m.status === "done" ? "Finished" : m.status === "scheduled" && m.due ? `next run ${new Date(m.due * 1000).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" })}` : `${nice(m.status)}${m.now ? ` · ${m.now}` : ""}`}</p>
          </div>))}
      </div>

      {r && <details className="mt-3 text-[12.5px]"><summary className="cursor-pointer text-muted-foreground">Plan and checkpoints ({r.steps.length} steps)</summary>
        <ol className="mt-2 grid gap-1">{r.steps.map((s) => (
          <li key={s.id} className="flex items-start gap-2"><span className="mt-0.5"><Dot s={s.status} /></span>
            <span className="flex-1"><span className="text-muted-foreground">{team.find((m) => m.role === s.role)?.label ?? s.role}:</span> {s.label}
              {s.attempts > 0 && s.status !== "done" ? <span className="text-warn"> · retry {s.attempts}</span> : null}
              {s.error ? <span className="block text-[11.5px] text-muted-foreground">{s.error}</span> : null}
              {s.status === "waiting_approval" && s.output && (s.output as Any).due && !(s.output as Any).queue ? <span className="block text-[11.5px] text-muted-foreground"><Clock size={11} className="inline" /> due {new Date(Number((s.output as Any).due) * 1000).toLocaleString()}</span> : null}
            </span></li>))}</ol></details>}

      {pend.length > 0 && <a href="#/queue" className="mt-3 flex items-center gap-3 rounded-[12px] border border-warn/30 bg-warn/[0.06] px-3 py-2 text-[13px] hover:border-warn/50" data-testid="goal-approvals">
        <ShieldCheck size={15} className="text-warn" /><span className="flex-1">{pend.length} message{pend.length === 1 ? "" : "s"} wait for your approval. Nothing is sent without you.</span><span className="text-[12.5px] font-medium">Review →</span></a>}

      {r && r.board.length > 0 && <details className="mt-2 text-[12.5px]"><summary className="cursor-pointer text-muted-foreground">Shared notes the agents left ({r.board.length})</summary>
        <ul className="mt-1 grid gap-1">{r.board.map((b, i) => <li key={i}><span className="text-muted-foreground">{b.role} · {b.key}:</span> {Array.isArray(b.value) ? `${b.value.length} item${b.value.length === 1 ? "" : "s"}` : typeof b.value === "object" && b.value ? Object.entries(b.value as Any).slice(0, 3).map(([k, v]) => `${k}: ${clipWords(plain(v), 60)}`).join(" · ") : clipWords(plain(b.value), 120)}</li>)}</ul></details>}

      {r?.report?.markdown && <details className="mt-2" open><summary className="cursor-pointer text-[12.5px] text-muted-foreground">Report</summary><Md text={r.report.markdown} className="mt-2 text-[13px]" /></details>}
      {err && <p className="mt-2 text-[12.5px] text-bad">{err}</p>}
    </div>
  );
}

/** Closed-loop goal recorded from chat (goal_engine.intake): the record itself, the one open question, and what still needs approval.
 *  Intake records a goal and its first plan version only; nothing is sent, published or spent from this card. */
export function GoalEngineCard({ c }: { c: Any }) {
  const q = c.question as { text?: string; key?: string; options?: { id: string; label: string }[] } | string | null | undefined;
  const qText = typeof q === "string" ? q : q?.text;
  const qOptions = typeof q === "object" && q ? q.options ?? [] : [];
  const approvals = ((c.approvals_needed as unknown[]) || []).map(plain).filter((s) => s && s !== "[object Object]");
  const intake = (c.intake as { success_criteria?: unknown[]; scope?: string[]; deadline?: number | string | null } | undefined) ?? {};
  const success = (intake.success_criteria || []).map(plain).filter((s) => s && s !== "[object Object]");
  const deadline = c.deadline ? new Date(Number(c.deadline) * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "no deadline yet";
  return (
    <div className={shell} data-testid="goal-engine-card">
      <div className="flex items-center justify-between gap-3">
        <p className={eyebrow}>Goal · {c.status === "needs_input" ? "Needs your input" : String(c.status ?? "recorded").replace(/_/g, " ")}</p>
        <a className={btn} href={c.id ? `#/goals?goal=${encodeURIComponent(String(c.id))}` : "#/goals"}>Open in Goals</a>
      </div>
      <p className="mt-2 text-[14px] font-semibold">{String(c.title ?? c.outcome ?? "Goal")}</p>
      <p className="mt-1 text-[12.5px] text-muted-foreground">Deadline: {deadline}{typeof c.steps === "number" ? ` · ${String(c.steps)} planned steps` : ""}</p>
      {success.length ? <p className="mt-1 text-[12.5px]">Success means: {success.join("; ")}</p> : null}
      {qText ? <p className="mt-2 rounded-[10px] bg-muted px-3 py-2 text-[12.5px]">Needs your answer: {qText}{qOptions.length ? ` Options: ${qOptions.map((o) => o.label).join("; ")}.` : ""}</p> : null}
      {approvals.length ? <p className="mt-2 text-[12.5px] text-muted-foreground">Waits for your approval before anything acts: {approvals.join(", ")}</p> : null}
      <p className="mt-2 text-[11.5px] text-muted-foreground">Recorded only. Nothing is sent, published or spent until you approve it in Goals.</p>
    </div>
  );
}
