import { refreshFailed } from "@/components/ActionNotice";
/* Goals: every goal, planned or run by a team, in one list. For a team run:  each agent on its team, the job it has, its live status and what it produced.
   Polls while a run is active. Outward steps only ever land in the approval queue; booking invites are approval-gated too. */
import * as React from "react";
import { CalendarClock, Check, CircleDashed, Clock, Loader2, MessageSquareReply, ShieldCheck, Square, X } from "lucide-react";
import { api, ApiError, when, type Me } from "@/lib/api";
import { clipWords } from "@/lib/format";
import { ASK_API } from "@/lib/brand";
import { Badge, Empty, ErrorBox, PageHeader, Skeleton } from "@/components/ui";
import { TextArea } from "@/components/form";
import { Detail, EP, msg, STATUS, tone, type EngineRow } from "@/views/GoalRuns";
import { GoalCard } from "@/components/GoalCard";
import { KitPanel, LiveBar, type SiteKit } from "@/components/SiteCard";

type Any = Record<string, unknown>;
interface Step { id: string; role: string; tool: string; label: string; status: string; attempts: number; error?: string | null; output?: Any | null }
interface Run { id: string; goal: string; kind: string; status: string; steps: Step[]; board: { role: string; key: string; value: unknown }[];
  team: { role: string; label: string; status: string; now: string; steps: number; done: number }[]; used: Any; budget: Any;
  progress: { done: number; total: number } }
interface Row { id: string; goal: string; kind: string; status: string; created: number; updated?: number; progress: { d: number | null; n: number } }
interface Offer { qid?: number; lead_id?: number; slots?: { label: string; start?: string }[]; blocked?: boolean }

const G = `${ASK_API}/goals`;
const ACTIVE = new Set(["queued", "running", "waiting_approval"]);
const eyebrow = "text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase";
const btn = "inline-flex items-center gap-1.5 rounded-full border border-border bg-card px-3 py-1.5 text-[12.5px] font-medium hover:border-foreground/30 disabled:opacity-50";
const KIND: Record<string, string> = { clients: "Get clients", hiring: "Hire", launch: "Launch funnel + ads", content: "Content", research: "Research" };
const nice = (s: string) => ({ waiting_approval: "waiting for you", running: "working", queued: "queued", done: "done", failed: "failed", skipped: "skipped", paused: "paused", cancelled: "cancelled", idle: "idle" } as Record<string, string>)[s] ?? s;

function Dot({ s }: { s: string }) {
  if (s === "done") return <Check size={13} className="text-ok" />;
  if (s === "running") return <Loader2 size={13} className="animate-spin text-signal" />;
  if (s === "waiting_approval") return <ShieldCheck size={13} className="text-warn" />;
  if (s === "failed") return <X size={13} className="text-bad" />;
  if (s === "skipped") return <Square size={11} className="text-muted-foreground" />;
  if (s === "scheduled") return <Clock size={13} className="text-muted-foreground" />;
  return <CircleDashed size={13} className="text-muted-foreground" />;
}

/** One short line describing what a step produced. */
function said(o: Any | null | undefined): string {
  if (!o) return "";
  if (typeof o.skipped === "string") return o.skipped;
  if (typeof o.note === "string") return o.note;
  const bits: string[] = [];
  for (const [k, v] of Object.entries(o)) {
    if (["queue", "until", "due", "offered", "args"].includes(k)) continue;
    if (Array.isArray(v)) bits.push(`${v.length} ${k.replace(/_/g, " ")}`);
    else if (typeof v === "string" || typeof v === "number") bits.push(`${k.replace(/_/g, " ")}: ${clipWords(String(v), 80)}`);
    if (bits.length >= 3) break;
  }
  if (Array.isArray(o.queue) && o.queue.length) bits.push(`${o.queue.length} on approval`);
  return bits.join(" · ");
}

function Booking({ run, reload }: { run: Run; reload: () => void }) {
  const offers = (run.board.filter((b) => b.key === "booking_offers").pop()?.value ?? {}) as Record<string, Offer>;
  const replied = (run.board.filter((b) => b.key === "replied").pop()?.value ?? []) as string[];
  const targets = ((run.board.filter((b) => b.key === "prospects").pop()?.value ?? []) as Any[]).map((p) => String(p.name ?? "")).filter(Boolean);
  const [who, setWho] = React.useState(""); const [email, setEmail] = React.useState<Record<string, string>>({});
  const [msg, setMsg] = React.useState(""); const [busy, setBusy] = React.useState(false);
  if (!run.steps.some((s) => s.tool === "booking")) return null;
  const call = (path: string, body: Any, ok: string) => { setBusy(true); setMsg("");
    api(`${G}/${run.id}/${path}`, body).then(() => { setMsg(ok); reload(); }).catch((e) => setMsg(e instanceof ApiError ? e.message : "Try again.")).finally(() => setBusy(false)); };
  return (
    <div className="mt-4 rounded-[14px] border border-border bg-card px-4 py-3" data-testid="goal-booking">
      <p className={eyebrow}>Replies and booking</p>
      <p className="mt-1 text-[12.5px] text-muted-foreground">When a prospect you messaged replies, the setter drafts a booking message with two real times from your calendar. It and the calendar invite both wait for your approval.</p>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <select className="rounded-full border border-border bg-background px-3 py-1.5 text-[12.5px]" value={who} onChange={(e) => setWho(e.target.value)} aria-label="Who replied">
          <option value="">Mark someone as replied…</option>{targets.filter((t) => !replied.includes(t)).map((t) => <option key={t}>{t}</option>)}
        </select>
        <button type="button" className={btn} disabled={!who || busy} onClick={() => call("replied", { name: who }, `${who} marked as replied. The setter will draft a booking message.`)}><MessageSquareReply size={12} /> They replied</button>
      </div>
      {Object.entries(offers).map(([name, o]) => (
        <div key={name} className="mt-3 border-t border-border pt-2 text-[13px]">
          <p className="font-medium">{name}{o.blocked ? <span className="text-warn"> · booking message blocked by a guardrail</span> : <span className="font-normal text-muted-foreground"> · booking message waiting in the approval queue</span>}</p>
          {(o.slots ?? []).length > 0 && <div className="mt-1 flex flex-wrap items-center gap-2">
            <input className="rounded-full border border-border bg-background px-3 py-1 text-[12.5px]" aria-label={`Email for ${name} invite`} placeholder="their email for the invite" value={email[name] ?? ""} onChange={(e) => setEmail({ ...email, [name]: e.target.value })} />
            {(o.slots ?? []).filter((s) => s.start).map((s) => <button key={s.label} type="button" className={btn} disabled={busy || !(email[name] ?? "").includes("@")}
              onClick={() => call("book", { name, email: email[name], start: s.start }, `Invite for ${name} at ${s.label} is waiting for your approval.`)}><CalendarClock size={12} /> Book {s.label}</button>)}
          </div>}
        </div>))}
      {msg && <p className="mt-2 text-[12.5px] text-muted-foreground">{msg}</p>}
    </div>
  );
}

function GoalKit({ run }: { run: Run }) {   // t228u: the funnel a goal built, live on its link first; the download is an optional copy
  const f = run.board.filter((b) => b.key === "funnel").pop()?.value as { title?: string; url?: string; published?: boolean; kit?: SiteKit | null } | undefined;
  if (!f?.kit && !f?.url) return null;
  return <div className="mt-4 overflow-hidden rounded-[14px] border border-border bg-card" data-testid="goal-kit"><p className="px-5 pt-3 pb-2 text-[13px] font-medium">{f.title}</p>
    <LiveBar url={f.url ?? f.kit?.preview ?? ""} live={!!f.published} />{f.kit && <KitPanel kit={f.kit} />}</div>;
}

function Agents({ run }: { run: Run }) {
  return (
    <>
    <GoalKit run={run} />
    <div className="mt-4 grid gap-3 md:grid-cols-2" data-testid="goal-agents">
      {run.team.map((m) => {
        const steps = run.steps.filter((s) => s.role === m.role);
        const notes = run.board.filter((b) => b.role === m.role);
        return (
          <div key={m.role} className="rounded-[14px] border border-border bg-card px-4 py-3" data-testid="goal-agent">
            <div className="flex items-center gap-2 text-[14px] font-medium"><Dot s={m.status} /> {m.label}<span className="ml-auto text-[11.5px] font-normal text-muted-foreground">{nice(m.status)} · {m.done}/{m.steps}</span></div>
            <ul className="mt-2 grid gap-1.5 text-[12.5px]">{steps.map((s) => (
              <li key={s.id} className="flex items-start gap-2"><span className="mt-0.5"><Dot s={s.status} /></span>
                <span className="flex-1"><span>{s.label}</span>
                  {s.error ? <span className="block text-[11.5px] text-bad">{s.error}</span> : null}
                  {said(s.output) ? <span className="block text-[11.5px] text-muted-foreground">{said(s.output)}</span> : null}</span></li>))}</ul>
            {notes.length > 0 && <p className="mt-2 text-[11.5px] text-muted-foreground">Outputs: {notes.map((n) => n.key.replace(/_/g, " ")).join(", ")}</p>}
          </div>);
      })}
    </div>
    </>
  );
}

type Item = { key: string; title: string; status: string; tone: "ok" | "warn" | "bad" | "neutral"; at: number; sub?: string };
const RUN_STATUS: Record<string, string> = { waiting_approval: "Needs your approval", running: "Working", queued: "Queued", done: "Reached", failed: "Stopped", paused: "Paused", cancelled: "Cancelled" };
/** "?goal=" and "?run=" open one goal; the id alone (an engine id starts "ge_") works too. */
const fromHash = () => { const q = new URLSearchParams(location.hash.split("?")[1] ?? ""); const g = q.get("goal"), r = q.get("run"); return g ? `goal:${g}` : r ? `run:${r}` : ""; };

function RunDetail({ id, reload, onArchived }: { id: string; reload: () => void; onArchived: () => void }) {
  const [run, setRun] = React.useState<Run | null>(null); const [busy, setBusy] = React.useState(false); const [note, setNote] = React.useState("");
  const one = React.useCallback(() => { api<Run>(`${G}/${id}`).then(setRun).catch(() => refreshFailed("Could not check the goal status. Refresh to try again.")); }, [id]);
  React.useEffect(() => { one(); }, [one]);
  React.useEffect(() => { if (run && !ACTIVE.has(run.status)) return; const t = setInterval(() => { one(); reload(); }, 4000); return () => clearInterval(t); }, [run?.status, one, reload]);   // eslint-disable-line react-hooks/exhaustive-deps
  if (!run) return <p className="text-[13px] text-muted-foreground"><Loader2 size={13} className="inline animate-spin" /> Loading…</p>;
  const archive = () => { setBusy(true); setNote(""); api(`${G}/${id}/archive`, {}).then(onArchived).catch((e) => { setNote(msg(e)); setBusy(false); }); };
  return <>
    <GoalCard key={run.id} c={{ run_id: run.id, goal: run.goal, status: run.status }} />
    {!ACTIVE.has(run.status) && run.status !== "paused" && <div className="mt-3"><button type="button" className={btn} disabled={busy} onClick={archive}>Archive</button></div>}
    {note && <p role="alert" className="mt-2 text-[12.5px] text-bad">{note}</p>}
    <Agents run={run} />
    <Booking run={run} reload={one} />
  </>;
}

/** v6 P1-16: every goal in one place. A goal with a plan and a team run used to have a screen each (#/goal-engine and #/goals). */
export default function Goals({ me }: { me: Me; go: (k: string) => void }) {
  const teams = me.features.includes("ads");   // the team runs' own access, as before
  const [engine, setEngine] = React.useState<EngineRow[] | null>(null); const [runs, setRuns] = React.useState<Row[]>([]); const [err, setErr] = React.useState<unknown>(null);
  const [sel, setSel] = React.useState(fromHash);
  const [goal, setGoal] = React.useState(""); const [crit, setCrit] = React.useState(""); const [busy, setBusy] = React.useState(false); const [note, setNote] = React.useState(""); const [bad, setBad] = React.useState("");
  const load = React.useCallback(() => Promise.all([api<{ goals: EngineRow[] }>(EP), teams ? api<{ runs: Row[] }>(G) : Promise.resolve({ runs: [] as Row[] })])
    .then(([e, r]) => { setEngine(e.goals); setRuns(r.runs); setErr(null); }).catch(setErr), [teams]);
  React.useEffect(() => { load(); }, [load]);
  React.useEffect(() => { const on = () => { const k = fromHash(); if (k) setSel(k); }; addEventListener("hashchange", on); return () => removeEventListener("hashchange", on); }, []);
  const open = (k: string) => { setSel(k); setNote(""); const [t, id] = [k.slice(0, k.indexOf(":")), k.slice(k.indexOf(":") + 1)]; location.hash = `/goals?${t}=${encodeURIComponent(id)}`; };
  const items: Item[] = [
    ...(engine ?? []).map((g): Item => ({ key: `goal:${g.id}`, title: g.title, status: STATUS[g.status] ?? g.status.replace(/_/g, " "), tone: tone(g.status), at: g.updated })),
    ...runs.map((r): Item => ({ key: `run:${r.id}`, title: r.goal, status: RUN_STATUS[r.status] ?? r.status.replace(/_/g, " "), tone: tone(r.status), at: r.updated ?? r.created, sub: `${KIND[r.kind] ?? "Team"} · ${r.progress?.d ?? 0} of ${r.progress?.n ?? 0} steps` })),
  ].sort((a, b) => b.at - a.at);
  const start = () => {
    setBusy(true); setBad(""); setNote("");
    const done = (k: string) => { setGoal(""); setCrit(""); open(k); return load(); };
    api<{ id: string }>(EP, { outcome: goal, success_criteria: crit.split("\n").map((s) => s.trim()).filter(Boolean) }).then((g) => done(`goal:${g.id}`))
      // a job the planner has no plan for ("find me 10 prospects and draft openers") goes to the team, as it did on its own screen
      .catch((e) => { if (!(teams && e instanceof ApiError && e.status === 422)) throw e; return api<Run>(G, { goal }).then((r) => done(`run:${r.id}`)); })
      .catch((e) => setBad(msg(e))).finally(() => setBusy(false));
  };
  const archived = () => { setSel(""); location.hash = "/goals"; setNote("Archived. It's off your list, and its record is kept."); load(); };
  const cur = sel || items[0]?.key || "";
  const [type, id] = [cur.slice(0, cur.indexOf(":")), cur.slice(cur.indexOf(":") + 1)];
  return (
    <div>
      <PageHeader eyebrow="Goals" title="Goals"
        subtitle="Say the result you want in plain words. It plans the work, does the safe parts and reports back. Anything that would go out, be booked or spend money waits for your approval." />
      <div className="mb-6 grid gap-2">
        <div className="flex flex-wrap gap-2">
          <input aria-label="Goal in plain words" className="min-w-0 basis-[18rem] flex-1 rounded-full border border-border bg-card px-4 py-2 text-[14px]" placeholder="e.g. qualify our inbound enquiries and get them ready to book" value={goal} onChange={(e) => setGoal(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && goal.trim() && !busy) start(); }} data-testid="goal-input" />
          <button type="button" className={btn} disabled={busy || !goal.trim()} onClick={start}>{busy ? <Loader2 size={12} className="animate-spin" /> : null} Start goal</button>
        </div>
        {goal.trim() && <TextArea aria-label="How you'll know it worked, one per line" rows={2} value={crit} onChange={(e) => setCrit(e.target.value)} placeholder="How you'll know it worked, one per line (optional)" />}
        {bad && <p role="alert" className="text-[12.5px] text-bad">{bad}</p>}
        {note && <p role="status" className="text-[12.5px] text-muted-foreground">{note}</p>}
      </div>
      {err ? <ErrorBox error={err} /> : engine === null ? <Skeleton className="h-24" /> : items.length === 0 ? <Empty title="No goals yet" hint="Try “hire me a video editor”, “find me 10 prospects and draft openers” or “launch a VSL funnel and ads for my programme”." /> : null}
      {items.length > 0 && <div className="grid grid-cols-[minmax(0,1fr)] gap-6 lg:grid-cols-[18rem_minmax(0,1fr)]">
        <ul className="grid min-w-0 grid-cols-[minmax(0,1fr)] content-start gap-1.5" data-testid="goal-list">{items.map((r) => (
          <li key={r.key} className="min-w-0"><button type="button" aria-current={r.key === cur || undefined} onClick={() => open(r.key)}
            className={`block w-full min-w-0 overflow-hidden rounded-[12px] border px-3 py-2 text-left text-[13px] ${r.key === cur ? "border-signal bg-signal/[0.06]" : "border-border bg-card hover:border-foreground/30"}`}>
            <span className="block truncate font-medium">{r.title}</span>
            <span className="mt-1 flex flex-wrap items-center gap-1.5 text-[11.5px] text-muted-foreground"><Badge tone={r.tone}>{r.status}</Badge>{r.sub ?? when(r.at)}</span></button></li>))}</ul>
        <div className="min-w-0">{type === "goal" ? <Detail key={cur} id={id} me={me} reload={load} onArchived={archived} /> : type === "run" ? <RunDetail key={cur} id={id} reload={load} onArchived={archived} /> : null}</div>
      </div>}
    </div>
  );
}
