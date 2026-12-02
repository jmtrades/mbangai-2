/* Closed-loop goals (operator_ai/goal_engine.py, addendum 19): what was asked, the plan version and why it was chosen, each step's
   dependency state and acceptance check, what needs the owner (plan approval, one-off change approvals, the one open question),
   progress from durable task events, and the final evaluation with what is still the owner's to do. Nothing on this screen sends,
   publishes, books or spends: approving a plan covers internal work and prepared drafts only. Polls while a goal is working. */
import * as React from "react";
import { api, ApiError, when, type Me } from "@/lib/api";
import { ASK_API } from "@/lib/brand";
import { Badge, Button, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, Skeleton } from "@/components/ui";
import { TextArea } from "@/components/form";

type Rec = Record<string, unknown>;
interface Step { id: string; kind: string; agent: string; label: string; deps: string[]; boundary: string; effect: string; artifacts: string[];
  prereqs: string[]; acceptance: string; verify: string; risk: string; status: string; error?: string | null;
  verification?: { ok: boolean; findings: string[] } | null; waiting_for?: string | null }
interface Plan { version: number; state: string; outcome_label: string; authority: string; scope_hash: string;
  strategy: { chosen: { id: string; label: string; why: string } | null; rejected: { id: string; label: string; why: string }[]; tradeoffs: string[] };
  steps: Step[]; success_criteria: { id: string; text: string; source: string }[]; risks: string[]; stop_conditions: string[];
  cost_envelope: { ai: { estimate_usd: string; gate: string; gate_reason?: string | null; currency: string }; external_spend: { amount_minor: number; currency: string; authority: string } };
  adapter?: { name: string; controlled: boolean; label: string } }
interface Need { kind: string; version?: number; why?: string; covers?: string; queue_id?: number; subject?: string; where?: string; flow_id?: string }
interface Question { id: string; text: string; options: { id: string; label: string }[]; why: string }
interface Progress { seq: number; kind: string; phase: string; summary: string; occurred: number; effect?: string | null }
interface Evaluation { status: string; criteria: { id: string; text: string; met: boolean | null; evidence: string }[];
  blocked_branches: { step: string; why: unknown }[]; unknown_effects: { key: string; kind: string; target: string }[];
  remaining_obligations: string[]; not_claimed: string[]; plan_version: number }
interface Goal { id: string; title: string; status: string; why?: string | null; version: number; member: string; plan: Plan | null;
  approvals_needed: Need[]; questions: Question[]; progress: Progress[]; evaluation: Evaluation | null;
  facts: { key: string; value: unknown; class: string; source: string; controlled: boolean }[];
  effects: { key: string; kind: string; target: string; state: string }[]; plans: { version: number; state: string; reason: string }[];
  adapter?: { name: string; controlled: boolean; label: string } | null; deadline?: number | null; expires?: number | null }
interface Row { id: string; title: string; status: string; outcome: string | null; version: number; member: string; updated: number }

const EP = `${ASK_API}/goals/engine`;
const WORKING = new Set(["executing", "waiting", "awaiting_approval"]);
const STATUS: Record<string, string> = { needs_input: "needs your answer", executing: "working", awaiting_approval: "needs your approval", waiting: "following up",
  paused: "paused", completed: "reached", incomplete: "not reached", partial: "partly reached", cancelled: "cancelled", expired: "expired", failed: "stopped" };
const STEP: Record<string, string> = { done: "passed its check", waiting_approval: "waiting", queued: "not started", running: "working", blocked: "blocked",
  skipped: "skipped", unknown: "outcome unknown", failed: "failed", planned: "planned" };
const tone = (s: string): "ok" | "warn" | "bad" | "neutral" =>
  ["completed", "done"].includes(s) ? "ok" : ["blocked", "failed", "unknown", "cancelled", "expired", "incomplete"].includes(s) ? "bad" : ["waiting_approval", "awaiting_approval", "needs_input", "partial", "paused"].includes(s) ? "warn" : "neutral";
const msg = (e: unknown) => (e instanceof ApiError ? e.message : "Something went wrong. Try again.");

function NewGoal({ onMade }: { onMade: (id: string) => void }) {
  const [outcome, setOutcome] = React.useState(""); const [crit, setCrit] = React.useState("");
  const [busy, setBusy] = React.useState(false); const [err, setErr] = React.useState("");
  const go = () => {
    setBusy(true); setErr("");
    api<Goal>(EP, { outcome, success_criteria: crit.split("\n").map((s) => s.trim()).filter(Boolean) })
      .then((g) => { setOutcome(""); setCrit(""); onMade(g.id); }).catch((e) => setErr(msg(e))).finally(() => setBusy(false));
  };
  return (
    <Card>
      <CardHeader title="New goal" subtitle="Say the result you want. It reads your saved context and current accounts first, and asks at most one question when something decisive is missing or conflicts." />
      <div className="grid gap-3">
        <TextArea aria-label="Desired outcome" rows={2} value={outcome} onChange={(e) => setOutcome(e.target.value)} placeholder="Qualify our inbound enquiries and get qualified people ready to book" />
        <TextArea aria-label="Success criteria, one per line" rows={2} value={crit} onChange={(e) => setCrit(e.target.value)} placeholder="Success criteria, one per line (optional)" />
        <div className="flex flex-wrap items-center gap-3">
          <Button variant="primary" disabled={busy || !outcome.trim()} onClick={go}>{busy ? "Starting" : "Start goal"}</Button>
          {err && <span role="alert" className="text-[13px] text-bad">{err}</span>}
        </div>
      </div>
    </Card>
  );
}

function Steps({ steps }: { steps: Step[] }) {
  const byId = Object.fromEntries(steps.map((s) => [s.id, s]));
  return (
    <ol className="grid gap-2">
      {steps.map((s) => {
        const waitingOn = s.deps.filter((d) => byId[d] && byId[d].status !== "done");
        return (
          <li key={s.id} className="rounded-[10px] border border-border px-3 py-2.5">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={tone(s.status)}>{STEP[s.status] ?? s.status}</Badge>
              <span className="text-[13.5px] font-medium">{s.label}</span>
              <span className="text-[12px] text-muted-foreground">{s.agent}</span>
              {s.boundary !== "autonomous" && <Badge tone="warn">{s.boundary === "plan_approval" ? "needs plan approval" : "needs its own approval"}</Badge>}
            </div>
            <p className="mt-1 text-[12.5px] text-muted-foreground">Check: {s.acceptance}</p>
            {waitingOn.length > 0 && s.status !== "done" && <p className="mt-1 text-[12.5px] text-muted-foreground">After: {waitingOn.map((d) => byId[d].label).join("; ")}</p>}
            {s.waiting_for && <p className="mt-1 text-[12.5px] text-warn">Waiting for {s.waiting_for}</p>}
            {s.error && s.status !== "done" && <p className="mt-1 text-[12.5px] text-bad">{s.error}</p>}
            {s.verification && !s.verification.ok && <p className="mt-1 text-[12.5px] text-bad">{s.verification.findings.join("; ")}</p>}
          </li>
        );
      })}
    </ol>
  );
}

function Detail({ id, me, reload }: { id: string; me: Me; reload: () => void }) {
  const [g, setG] = React.useState<Goal | null>(null); const [err, setErr] = React.useState<unknown>(null);
  const [busy, setBusy] = React.useState(""); const [note, setNote] = React.useState(""); const [text, setText] = React.useState("");
  const load = React.useCallback(() => api<Goal>(`${EP}/${id}`).then((x) => { setG(x); setErr(null); }).catch(setErr), [id]);
  React.useEffect(() => { load(); }, [load]);
  React.useEffect(() => {
    if (!g || !WORKING.has(g.status)) return;
    const t = window.setInterval(load, 8000); return () => window.clearInterval(t);
  }, [g, load]);
  const act = (path: string, body?: Rec, done?: string) => {
    setBusy(path); setNote("");
    api<Goal>(`${EP}/${id}/${path}`, body ?? {}).then((x) => { setG(x); setNote(done ?? ""); reload(); }).catch((e) => setNote(msg(e))).finally(() => setBusy(""));
  };
  if (err) return <ErrorBox error={err} />;
  if (!g) return <Skeleton className="h-40" />;
  const p = g.plan; const owner = me.user.role === "owner"; const ev = g.evaluation;
  const final = ["completed", "cancelled", "expired", "failed"].includes(g.status);
  return (
    <div className="grid gap-8">
      <Card>
        <CardHeader title={g.title} subtitle={<>Status: <Badge tone={tone(g.status)}>{STATUS[g.status] ?? g.status}</Badge>{p && <> · plan v{p.version} ({p.state})</>}{g.deadline ? <> · deadline {when(g.deadline)}</> : null}</>}
          actions={<>
            {g.adapter?.controlled && <Demo title={g.adapter.label}>CONTROLLED TEST DATA</Demo>}
            {!final && g.status !== "paused" && <Button size="sm" disabled={!!busy} onClick={() => act("run", undefined, "Safe steps ran.")}>Run safe steps now</Button>}
            {!final && g.status !== "paused" && <Button size="sm" disabled={!!busy} onClick={() => act("pause", undefined, "Paused.")}>Pause</Button>}
            {g.status === "paused" && <Button size="sm" disabled={!!busy} onClick={() => act("resume", undefined, "Resumed.")}>Resume</Button>}
            {!final && <Button size="sm" variant="danger" disabled={!!busy} onClick={() => act("cancel", undefined, "Cancelled. Nothing more runs.")}>Cancel goal</Button>}
          </>} />
        {note && <p role="status" className="mb-3 text-[13px] text-muted-foreground">{note}</p>}
        {g.questions.length > 0 && g.status === "needs_input" && (
          <div className="mb-5 grid gap-2 rounded-[10px] border border-border p-3">
            <p className="text-[14px] font-medium">{g.questions[0].text}</p>
            <p className="text-[12.5px] text-muted-foreground">Why: {g.questions[0].why}</p>
            <div className="flex flex-wrap gap-2">
              {g.questions[0].options.map((o) => <Button key={o.id} size="sm" disabled={!!busy} onClick={() => act("answer", { question: g.questions[0].id, choice: o.id }, "Answer recorded; replanning.")}>{o.label}</Button>)}
            </div>
            {g.questions[0].options.length === 0 && (
              <div className="flex flex-wrap gap-2">
                <TextArea aria-label="Your answer" rows={1} value={text} onChange={(e) => setText(e.target.value)} />
                <Button size="sm" disabled={!!busy || !text.trim()} onClick={() => act("answer", { question: g.questions[0].id, text }, "Answer recorded; replanning.")}>Answer</Button>
              </div>
            )}
          </div>
        )}
        {g.approvals_needed.length > 0 && (
          <div className="mb-5 grid gap-2">
            <p className="text-[13px] font-medium">Needs you</p>
            {g.approvals_needed.map((n, i) => (
              <div key={i} className="flex flex-wrap items-center gap-2 text-[13px]">
                {n.kind === "plan" ? <>
                  <span>Plan v{n.version}: {n.why}. Approval covers {n.covers}.</span>
                  {owner && <Button size="sm" variant="primary" disabled={!!busy} onClick={() => act("approve", { version: n.version }, "Plan approved.")}>Approve plan v{n.version}</Button>}
                  {!owner && <span className="text-muted-foreground">The workspace owner approves plans.</span>}
                </> : n.kind === "owner_action" ? <span>{n.subject} (in {n.where})</span>
                  : <span>Approval card #{n.queue_id}: {n.subject} (decide it in your approval queue)</span>}
              </div>
            ))}
          </div>
        )}
        {p && (
          <div className="grid gap-4">
            <div className="grid gap-1 text-[13.5px]">
              <p><span className="font-medium">Outcome:</span> {p.outcome_label}</p>
              {p.strategy.chosen && <p><span className="font-medium">Strategy:</span> {p.strategy.chosen.label}</p>}
              <ul className="list-disc pl-5 text-[12.5px] text-muted-foreground">{p.strategy.tradeoffs.map((t, i) => <li key={i}>{t}</li>)}</ul>
              <p className="text-[12.5px] text-muted-foreground">Authority: {p.authority}. Paid AI planned: {p.cost_envelope.ai.estimate_usd} {p.cost_envelope.ai.currency} (spend gate {p.cost_envelope.ai.gate}). Spending authority: {p.cost_envelope.external_spend.authority}.</p>
            </div>
            <Steps steps={p.steps} />
          </div>
        )}
      </Card>
      {ev && (
        <Card>
          <CardHeader title={`Evaluation (plan v${ev.plan_version})`} subtitle={ev.status === "met" ? "Every checkable criterion is met, with evidence." : ev.status === "partial" ? "Part of the goal is reached; some branches are blocked." : "Not reached yet."} />
          <ul className="grid gap-1.5 text-[13.5px]">
            {ev.criteria.map((c) => <li key={c.id}><Badge tone={c.met ? "ok" : c.met === false ? "bad" : "neutral"}>{c.met ? "met" : c.met === false ? "not met" : "not checkable"}</Badge> {c.text} <span className="text-muted-foreground">({c.evidence})</span></li>)}
          </ul>
          {ev.blocked_branches.length > 0 && <p className="mt-3 text-[13px] text-bad">Blocked: {ev.blocked_branches.map((b) => `${b.step}: ${String(b.why)}`).join("; ")}</p>}
          {ev.unknown_effects.length > 0 && <p className="mt-2 text-[13px] text-warn">Changes with an unknown outcome (held, never repeated): {ev.unknown_effects.map((e) => `${e.kind} ${e.target}`).join("; ")}</p>}
          <p className="mt-3 text-[13px] font-medium">Still yours to do</p>
          <ul className="list-disc pl-5 text-[13px] text-muted-foreground">{ev.remaining_obligations.map((o, i) => <li key={i}>{o}</li>)}</ul>
          <p className="mt-2 text-[12.5px] text-muted-foreground">Not claimed: {ev.not_claimed.join("; ")}.</p>
        </Card>
      )}
      <Card>
        <CardHeader title="Progress" subtitle="From the durable event log: actions, observations, approvals and verified outcomes. No step-by-step reasoning is shown." />
        {g.progress.length === 0 ? <Empty title="Nothing yet" /> : (
          <ol className="grid gap-1.5 text-[13px]">
            {g.progress.slice(-30).map((e) => <li key={e.seq} className="flex gap-2"><span className="w-28 shrink-0 text-muted-foreground">{when(e.occurred)}</span><Badge tone={e.kind === "outcome_verified" ? "ok" : e.kind === "blocker" || e.kind === "outcome_unknown" ? "bad" : e.kind.includes("approval") || e.kind.includes("intervention") ? "warn" : "neutral"}>{e.kind.replace(/_/g, " ")}</Badge><span>{e.summary}</span></li>)}
          </ol>
        )}
        {g.plans.length > 1 && <p className="mt-3 text-[12.5px] text-muted-foreground">Plan versions: {g.plans.map((x) => `v${x.version} ${x.state} (${x.reason})`).join(" · ")}</p>}
      </Card>
    </div>
  );
}

export default function GoalRuns({ me }: { me: Me; go?: (k: string) => void }) {
  const [rows, setRows] = React.useState<Row[] | null>(null); const [err, setErr] = React.useState<unknown>(null);
  const [sel, setSel] = React.useState<string>("");
  const load = React.useCallback(() => api<{ goals: Row[] }>(EP).then((r) => { setRows(r.goals); setErr(null); }).catch(setErr), []);
  React.useEffect(() => { load(); }, [load]);
  return (
    <div className="grid gap-10">
      <PageHeader eyebrow="Goals" title="Goals" subtitle="Outcome-driven work: a versioned plan, safe steps done for you, approvals only where they matter, and an honest evaluation at the end." actions={<Demo />} />
      <NewGoal onMade={(id) => { setSel(id); load(); }} />
      {err ? <ErrorBox error={err} /> : rows === null ? <Skeleton className="h-24" /> : rows.length === 0 ? <Empty title="No goals yet" hint="Start one above." /> : (
        <Card>
          <CardHeader title="Your goals" />
          <ul className="grid gap-1.5">
            {rows.map((r) => (
              <li key={r.id}>
                <button type="button" onClick={() => setSel(r.id)} className={`flex w-full flex-wrap items-center gap-2 rounded-[8px] px-2 py-1.5 text-left text-[13.5px] hover:bg-[color-mix(in_oklab,var(--foreground)_5%,transparent)] ${sel === r.id ? "font-medium" : ""}`}>
                  <Badge tone={tone(r.status)}>{STATUS[r.status] ?? r.status}</Badge><span>{r.title}</span><span className="text-muted-foreground">plan v{r.version} · {when(r.updated)}</span>
                </button>
              </li>
            ))}
          </ul>
        </Card>
      )}
      {sel && <Detail key={sel} id={sel} me={me} reload={load} />}
    </div>
  );
}
