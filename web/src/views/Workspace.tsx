import * as React from "react";
import { CheckCircle2, CircleAlert, Download, FileText, Play, Upload } from "lucide-react";
import { api, type Me } from "@/lib/api";
import { Badge, Button, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, useAsync } from "@/components/ui";
import { Field, GoLive, TextArea } from "@/components/form";

interface WsFile { id: number; owner: string; name: string; kind: string; size: number; demo: number; run_id?: number }
interface Step { n: number; tool: string; why: string; status: "ok" | "error" | "blocked"; summary: string; ms: number; input: Record<string, unknown>; output?: Record<string, any> }
interface Run { id: number; goal: string; planner: string; status: string; ms: number; answer: string; steps: Step[]; plan: { tool: string; why: string }[] }
interface Home { tools: Record<string, string>; files: WsFile[]; runs: { id: number; goal: string; status: string; planner: string }[]; demo_url: string; web_read_live: boolean }

const TOOL_LABEL: Record<string, string> = { kb_search: "Course search", read_doc: "Read document", analyse_table: "Analyse sheet", web_read: "Read web page", write_sheet: "Write sheet", draft_message: "Draft message" };

export default function Workspace({ go }: { me: Me; go: (k: string) => void }) {
  const h = useAsync(() => api<Home>("/api/workspace"), []);
  const [goal, setGoal] = React.useState(""); const [picked, setPicked] = React.useState<number[]>([]);
  const [run, setRun] = React.useState<Run>(); const [busy, setBusy] = React.useState(false); const [err, setErr] = React.useState<unknown>();
  const d = h.data;
  const leads = d?.files.find((f) => f.name.includes("leads")); const onb = d?.files.find((f) => f.name.includes("onboarding"));
  const presets = d ? [
    { label: "Leads → sheet → follow-up", goal: "Find the top 3 warm leads by budget, check what the course says about following up with warm leads, save them to a sheet and draft a follow-up email to the top lead.", files: leads ? [leads.id] : [] },
    { label: "Doc → checklist → Slack", goal: "Turn the onboarding doc into a checklist sheet and draft a Slack note to the team.", files: onb ? [onb.id] : [] },
    { label: "Web page vs the course", goal: `Read ${d.demo_url} and compare it with the course guidance on pricing your offer.`, files: [] },
  ] : [];
  const go_ = async () => {
    setErr(undefined); setBusy(true); setRun(undefined);
    try { setRun(await api<Run>("/api/workspace/run", { goal, file_ids: picked })); h.reload(); } catch (e) { setErr(e); } finally { setBusy(false); }
  };
  const open = async (id: number) => { setErr(undefined); try { setRun(await api<Run>(`/api/workspace/runs/${id}`)); } catch (e) { setErr(e); } };
  const upload = async (f?: File) => {
    if (!f) return; setErr(undefined);
    try { const r = await api<{ id: number }>("/api/workspace/files", { name: f.name, text: await f.text() }); setPicked((p) => [...p, r.id]); h.reload(); } catch (e) { setErr(e); }
  };
  return (
    <>
      <PageHeader title="Agent workspace" subtitle={<>Give the agent a multi-step job. It plans the steps, runs them with its tools (course search, documents, sheets, web pages, drafting) and shows every step. Anything that would leave the building is a draft in the approval queue. <Demo className="ml-1 align-middle" /></>}
        actions={<Button size="sm" onClick={() => go("queue")}>Open the approval queue</Button>} />
      {h.error !== undefined && <ErrorBox error={h.error} />}
      <div className="grid gap-4 lg:grid-cols-[1.4fr_1fr]">
        <Card>
          <CardHeader title="New task" subtitle="Describe the outcome. Pick the files the agent may use." />
          <div className="mb-3 flex flex-wrap gap-2">{presets.map((p) => <Button key={p.label} size="sm" variant="ghost" onClick={() => { setGoal(p.goal); setPicked(p.files); }}>{p.label}</Button>)}</div>
          <Field label="Task"><TextArea rows={3} value={goal} onChange={(e) => setGoal(e.target.value)} placeholder="e.g. Find the top 3 warm leads by budget and draft a follow-up to the best one" /></Field>
          <div className="mt-3 grid gap-1.5">
            <span className="text-[12.5px] font-medium">Files the agent may use</span>
            {(d?.files ?? []).filter((f) => f.kind !== "output").map((f) => (
              <label key={f.id} className="flex items-center gap-2 text-[13px]"><input type="checkbox" checked={picked.includes(f.id)} onChange={(e) => setPicked((p) => e.target.checked ? [...p, f.id] : p.filter((x) => x !== f.id))} />
                <FileText size={13} />{f.name}<span className="text-muted-foreground">({f.kind}, {Math.round(f.size / 102.4) / 10} KB)</span></label>))}
            <label className="mt-1 inline-flex w-fit cursor-pointer items-center gap-1.5 text-[12.5px] text-muted-foreground"><Upload size={13} />Add a CSV / text / markdown file
              <input type="file" accept=".csv,.tsv,.txt,.md" className="hidden" onChange={(e) => upload(e.target.files?.[0])} /></label>
          </div>
          <div className="mt-4 flex items-center gap-2"><Button variant="primary" onClick={go_} disabled={busy || goal.trim().length < 8}><Play size={14} />{busy ? "Working…" : "Plan and run"}</Button>
            {!d?.web_read_live && <GoLive>Live web reads: owner switch live_web_read_enabled is OFF (the DEMO page works).</GoLive>}</div>
          {err !== undefined && <div className="mt-3"><ErrorBox error={err} /></div>}
        </Card>
        <Card>
          <CardHeader title="Tools" subtitle="The only things the agent can do. Outward = approval first." />
          <ul className="grid gap-1.5 text-[13px]">{d && Object.entries(d.tools).map(([k, v]) => <li key={k}><Badge tone={k === "draft_message" ? "warn" : "neutral"}>{TOOL_LABEL[k] ?? k}</Badge> <span className="text-muted-foreground">{v}</span></li>)}</ul>
          <h3 className="mb-1.5 mt-5 text-[13px] font-semibold">Recent runs</h3>
          {(d?.runs ?? []).length === 0 ? <p className="text-[13px] text-muted-foreground">No runs yet.</p> :
            <ul className="grid gap-1 text-[13px]">{d!.runs.slice(0, 8).map((r) => <li key={r.id}><button className="text-left hover:underline" onClick={() => open(r.id)}>#{r.id} {r.goal.slice(0, 70)}{r.goal.length > 70 ? "…" : ""}</button> <Badge tone={r.status === "done" ? "ok" : "warn"}>{r.status}</Badge></li>)}</ul>}
        </Card>
      </div>
      {run ? <RunView run={run} go={go} /> : !busy && <div className="mt-4"><Empty title="Pick a starter task or write your own" hint="Every step, its inputs and its result show here." /></div>}
    </>
  );
}

function RunView({ run, go }: { run: Run; go: (k: string) => void }) {
  return (
    <Card className="mt-4">
      <CardHeader title={`Run #${run.id}`} subtitle={run.goal} actions={<><Badge>{run.planner}</Badge><Badge tone={run.status === "done" ? "ok" : "warn"}>{run.status}</Badge><span className="text-[12px] text-muted-foreground">{(run.ms / 1000).toFixed(1)} s</span></>} />
      <ol className="grid gap-3">{run.steps.map((s) => (
        <li key={s.n} className="rounded-[12px] border border-[var(--color-border)] p-3">
          <div className="flex flex-wrap items-center gap-2 text-[13px]">
            {s.status === "ok" ? <CheckCircle2 size={15} className="text-[var(--color-ok,#16a34a)]" /> : <CircleAlert size={15} className="text-[var(--color-warn,#d97706)]" />}
            <b>Step {s.n}: {TOOL_LABEL[s.tool] ?? s.tool}</b><span className="text-muted-foreground">{s.why}</span><span className="ml-auto text-[12px] text-muted-foreground">{s.ms} ms</span></div>
          <p className="mt-1 text-[13px]">{s.summary}</p>
          {s.output && <StepDetail s={s} go={go} />}
        </li>))}</ol>
      <h3 className="mb-1 mt-4 text-[13px] font-semibold">Result</h3>
      <pre className="whitespace-pre-wrap rounded-[12px] bg-[var(--color-bg-secondary)] p-3 text-[13px] font-[inherit]">{run.answer}</pre>
    </Card>
  );
}

function StepDetail({ s, go }: { s: Step; go: (k: string) => void }) {
  const o = s.output!;
  if (s.tool === "kb_search") return <ul className="mt-2 grid gap-1 text-[12.5px]">{(o.passages ?? []).map((p: any) => <li key={p.ref}><Badge>{p.ref}</Badge> <b>{p.title}</b> <span className="text-muted-foreground">lines {p.lines}</span><div className="text-muted-foreground">{p.quote.slice(0, 220)}…</div></li>)}</ul>;
  if (s.tool === "analyse_table") return <Table rows={o.top ?? []} />;
  if (s.tool === "read_doc") return <ul className="mt-2 list-disc pl-5 text-[12.5px]">{(o.items ?? []).slice(0, 6).map((it: any, i: number) => <li key={i}><span className="text-muted-foreground">{it.section}:</span> {it.item}</li>)}</ul>;
  if (s.tool === "web_read") return <div className="mt-2 text-[12.5px]"><Badge tone="neutral">{o.mode}</Badge> <b>{o.title}</b>{o.prices?.length > 0 && <div>Prices: {o.prices.join(", ")}</div>}{o.claims_to_check?.length > 0 && <div className="text-muted-foreground">Claims to check: {o.claims_to_check.join(" · ")}</div>}</div>;
  if (s.tool === "write_sheet") return <a className="mt-2 inline-flex items-center gap-1 text-[12.5px] underline" href={`/api/workspace/files/${o.file_id}`}><Download size={13} />{o.name}</a>;
  if (s.tool === "draft_message") return (
    <div className="mt-2 grid gap-1 text-[12.5px]"><div><Badge tone="warn">Approval first</Badge> {o.channel} to <b>{o.to}</b> · queue #{o.queue_id} ({o.queue_status}) · {o.drafted_by}</div>
      <pre className="whitespace-pre-wrap rounded-[10px] bg-[var(--color-bg-secondary)] p-2 font-[inherit]">{o.body}</pre>
      <div><Button size="sm" onClick={() => go("queue")}>Review in the queue</Button></div></div>);
  return null;
}

function Table({ rows }: { rows: Record<string, string>[] }) {
  if (!rows.length) return null; const cols = Object.keys(rows[0]).slice(0, 6);
  return <div className="mt-2 overflow-x-auto"><table className="w-full text-[12.5px]"><thead><tr>{cols.map((c) => <th key={c} className="pr-3 text-left font-medium text-muted-foreground">{c}</th>)}</tr></thead>
    <tbody>{rows.map((r, i) => <tr key={i}>{cols.map((c) => <td key={c} className="pr-3">{r[c]}</td>)}</tr>)}</tbody></table></div>;
}
