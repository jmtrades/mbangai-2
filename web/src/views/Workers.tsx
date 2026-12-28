import * as React from "react";
import { Lock, Play, Plus, Trash2 } from "lucide-react";
import { api, send, runAgent, when, type Me, type RunDetail } from "@/lib/api";
import { Badge, Button, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, Skeleton, useAsync } from "@/components/ui";
import { Field, Input, Select, TextArea, ScoreBar } from "@/components/form";
import { SourceList, type Source } from "@/components/sources";
import { cn } from "@/lib/utils";

interface Skill { id: string; name: string; group: string; blurb: string; inputs: string[]; allowed: boolean }
interface Worker { id: number; name: string; skill: string; skill_name: string; group: string; locked: boolean; trigger: string; instructions: string; last_run?: number; project: string }
type Out = Record<string, unknown> & { headline?: string; error?: string; citations?: Source[]; evidence?: Source[]; ai_slot?: { reason: string; would_add: string }; note?: string }

const EXAMPLES: Record<string, string> = {
  bottleneck_diagnosis: '{"outbound": {"channel": "cold", "sent": 400, "opened": 260, "quality_conversation": 52, "link_sent": 30, "booked": 24, "showed": 12, "closed": 3}}',
  webinar_funnel_diagnosis: '{"webinar": {"visitors": 1200, "registrations": 300, "attendees": 75, "stayed_to_pitch": 40, "booked": 6, "sales": 1}}',
  ad_creative_diagnosis: '{"ad": {"impressions": 48200, "clicks": 690, "leads": 61, "booked": 4, "spend": 820}, "ad_text": "Still living in the gym? There is a plan built around a working week."}',
  vsl_diagnosis: '{"vsl": {"views": 1000, "watched_50": 220, "applications": 30, "showed": 14, "closed": 3}}',
  offer_check: '{"offer_text": "I help busy professionals lose 10kg in 90 days with a 3-part plan and weekly check-ins."}',
  coaching_review: '{"text": "Hey just checking in to see if you are still interested?", "kind": "follow-up"}',
};

export default function Workers({ me }: { me: Me; go: (k: string) => void }) {
  const skills = useAsync(() => api<Skill[]>("/api/skills"), []);
  const workers = useAsync(() => api<Worker[]>("/api/workers"), []);
  const [sel, setSel] = React.useState<Worker | null>(null);
  const [creating, setCreating] = React.useState(false);
  const canSchedule = me.user.role === "owner" || me.user.role === "coach";
  const groups = Array.from(new Set((workers.data ?? []).map((w) => w.group)));
  return (
    <>
      <PageHeader title="Skills and workers" subtitle={<>A skill is one focused job (diagnose a funnel, review a call, rescue quiet leads). A worker is a saved set-up of a skill with your instructions, sources and a schedule. Everything a worker writes lands as a draft in the approval queue. <Demo className="ml-1 align-middle" /></>}
        actions={<Button size="sm" variant="primary" onClick={() => { setCreating(true); setSel(null); }}><Plus size={14} />New worker</Button>} />
      <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-[300px_minmax(0,1fr)]">
        <Card className="p-3">
          {workers.loading && !workers.data && <Skeleton className="h-40" />}
          {groups.map((g) => (
            <div key={g} className="mb-3"><p className="px-2.5 pb-1 text-[11px] font-medium tracking-[0.02em] text-muted-foreground uppercase">{g}</p>
              <ul className="grid gap-0.5">{workers.data!.filter((w) => w.group === g).map((w) => (
                <li key={w.id}><button onClick={() => { setSel(w); setCreating(false); }} className={cn("flex w-full items-center justify-between gap-2 rounded-[10px] px-2.5 py-1.5 text-left text-[13px] outline-none focus-visible:ring-2 focus-visible:ring-ring", sel?.id === w.id ? "bg-[var(--color-bg-secondary)] ring-1 ring-border" : "hover:bg-[var(--color-bg-secondary)]")}>
                  <span className="truncate">{w.name}</span>{w.locked ? <Lock size={12} className="shrink-0 text-muted-foreground" aria-label="Shared, locked" /> : <Badge>{w.trigger}</Badge>}
                </button></li>))}</ul></div>
          ))}
        </Card>
        {creating ? <CreateWorker skills={(skills.data ?? []).filter((s) => s.allowed)} canSchedule={canSchedule} onDone={(id) => { setCreating(false); workers.reload(); setSel(null); void id; }} /> :
          sel ? <WorkerRun key={sel.id} w={sel} owner={me.user.role === "owner"} onDeleted={() => { setSel(null); workers.reload(); }} /> :
            <Card><Empty title="Pick a worker" hint="Shared workers (locked) follow a proven structure. Make your own with New worker." /></Card>}
      </div>
    </>
  );
}

function CreateWorker({ skills, canSchedule, onDone }: { skills: Skill[]; canSchedule: boolean; onDone: (id: number) => void }) {
  const [f, setF] = React.useState({ name: "", skill: skills[0]?.id ?? "", instructions: "", trigger: "manual", project: "general" });
  const [err, setErr] = React.useState<unknown>();
  const save = async () => { setErr(undefined); try { const r = await api<{ id: number }>("/api/workers", f); onDone(r.id); } catch (e) { setErr(e); } };
  return (
    <Card>
      <CardHeader title="New worker" subtitle="Students get templates, not raw prompts: pick a skill, add instructions, choose when it runs." />
      <div className="grid max-w-[64ch] gap-3">
        <Field label="Name"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="e.g. Monday cohort check" /></Field>
        <Field label="Skill"><Select value={f.skill} onChange={(e) => setF({ ...f, skill: e.target.value })}>{skills.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</Select></Field>
        <p className="text-[12px] text-muted-foreground">{skills.find((s) => s.id === f.skill)?.blurb}</p>
        <Field label="Instructions" hint="Stored with the worker. The built-in skills don't read them yet."><TextArea rows={4} value={f.instructions} onChange={(e) => setF({ ...f, instructions: e.target.value })} /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="When it runs"><Select value={f.trigger} onChange={(e) => setF({ ...f, trigger: e.target.value })}><option value="manual">When I run it</option>{canSchedule && <><option value="daily">Every day</option><option value="weekly">Every week</option></>}</Select></Field>
          <Field label="Project (memory scope)"><Input value={f.project} onChange={(e) => setF({ ...f, project: e.target.value })} /></Field>
        </div>
        <div><Button variant="primary" size="sm" onClick={save} disabled={!f.skill}>Create worker</Button></div>
        {err !== undefined && <ErrorBox error={err} />}
      </div>
    </Card>
  );
}

function WorkerRun({ w, owner, onDeleted }: { w: Worker; owner: boolean; onDeleted: () => void }) {
  const [input, setInput] = React.useState(EXAMPLES[w.skill] ?? "{}");
  const [run, setRun] = React.useState<RunDetail<Out> | null>(null); const [busy, setBusy] = React.useState(false); const [err, setErr] = React.useState<unknown>();
  const connector = ["ad_creative_diagnosis", "lead_rescue", "setter_audit"].includes(w.skill);
  const go = async (fromConnector = false) => {
    setErr(undefined); setBusy(true);
    try { const inp = fromConnector ? {} : JSON.parse(input || "{}"); setRun(await runAgent<Out>(`/api/workers/${w.id}/run`, { input: { ...inp, demo: true }, from_connector: fromConnector }, setRun)); }
    catch (e) { setErr(e instanceof SyntaxError ? new Error("Input must be valid JSON") : e); } finally { setBusy(false); }
  };
  const o = run?.output;
  return (
    <div className="grid gap-4">
      <Card>
        <CardHeader title={w.name} subtitle={`${w.skill_name} · ${w.locked ? "Shared worker (locked)" : `Yours · runs ${w.trigger}`}${w.last_run ? ` · last run ${when(w.last_run)}` : ""}`}
          actions={!w.locked ? <Button size="sm" variant="danger" onClick={async () => { if (!window.confirm(`Remove ${w.name}?`)) return; await send("DELETE", `/api/workers/${w.id}`); onDeleted(); }}><Trash2 size={14} />Remove</Button> : undefined} />
        {w.skill === "sales_call_review" ? <p className="text-[13px] text-muted-foreground">Call reviews need consent from everyone on the call first. Use the Call review screen.</p> : <>
          <Field label="Input (JSON)" hint="DEMO numbers are pre-filled. Your business profile fills in anything you leave out."><TextArea rows={5} className="font-mono text-[12.5px]" value={input} onChange={(e) => setInput(e.target.value)} /></Field>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button size="sm" variant="primary" onClick={() => go(false)} disabled={busy}><Play size={14} />{busy ? "Running…" : "Run"}</Button>
            {connector && owner && <Button size="sm" onClick={() => go(true)} disabled={busy}>Run on connector data (DEMO fixture)</Button>}
          </div></>}
        {err !== undefined && <div className="mt-3"><ErrorBox error={err} /></div>}
      </Card>
      {o && <Card>
        <CardHeader title={o.error ? "Couldn't run" : String(o.headline ?? "Result")} subtitle={o.error ? String(o.error) : o.note} actions={<Demo />} />
        {!o.error && <ResultBody o={o} />}
        {o.ai_slot && <p className="mt-3 text-[12px] text-muted-foreground">AI pass: {o.ai_slot.reason}. Would add: {o.ai_slot.would_add}</p>}
      </Card>}
    </div>
  );
}

function ResultBody({ o }: { o: Out }) {
  const scores = (o.scores ?? o.stages) as { label: string; score: number }[] | undefined;
  const leads = o.leads as { lead: string; why: string; text: string; rank: number }[] | undefined;
  const list = (o.findings ?? o.fixes ?? o.issues ?? o.actions ?? o.checklist) as unknown[] | undefined;
  return (
    <div className="grid gap-4">
      {scores && <ul className="grid gap-2">{scores.map((s) => <li key={s.label} className="flex items-center justify-between gap-3 text-[13px]"><span>{s.label}</span><span className="flex items-center gap-2 tabular-nums"><ScoreBar value={s.score} />{s.score}/10</span></li>)}</ul>}
      {leads && <ol className="grid gap-2">{leads.map((l) => <li key={l.lead} className="border-t border-rule py-3 text-[13px]"><p className="font-medium">{l.rank}. {l.lead} <Badge className="ml-1">{l.why}</Badge></p><p className="mt-1 text-muted-foreground">{l.text}</p></li>)}<li className="text-[12px] text-muted-foreground">Each draft is in the approval queue. Nothing is sent.</li></ol>}
      {Array.isArray(list) && <ul className="grid list-disc gap-1 pl-5 text-[13px]">{list.slice(0, 12).map((x, i) => <li key={i}>{typeof x === "string" ? x : String((x as Record<string, unknown>).text ?? (x as Record<string, unknown>).fix ?? (x as Record<string, unknown>).label ?? JSON.stringify(x))}</li>)}</ul>}
      <SourceList items={[...(o.citations ?? []), ...(o.evidence ?? [])]} max={6} />
    </div>
  );
}
