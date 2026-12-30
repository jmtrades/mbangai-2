import { checkLabels } from "@/lib/scrub";
/* AI departments (25 Oct pitch build): pick a business > generate its five AI departments > run one agent on DEMO data.
   Departments come from the department playbooks + the business profile (rules). An agent run is a real traced run: rules draft,
   one live model pass with a 25 s limit (falls back to the rules draft, labelled), rubric + guardrail review, approval queue.
   Nothing is sent, posted or written to an ad, calendar or client account. */
import * as React from "react";
import { ArrowLeft, ArrowRight, Check, CircleDashed, Clapperboard, Inbox, LifeBuoy, Loader2, Megaphone, MessagesSquare, Plus, Presentation, RotateCcw, ShieldCheck, Sparkles, TriangleAlert } from "lucide-react";
import { api, runAgent, type Me } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Badge, Button, Card, CardHeader, Demo, ErrorBox, PageHeader, Skeleton, useAsync, useIsDemo } from "@/components/ui";
import { Field, Input, TextArea } from "@/components/form";

interface Preset { key: string; name: string; niche: string; offer: string; audience: string }
interface Cat { presets: Preset[]; builds: { id: number; name: string; created: number }[]; ai: { on: boolean; why: string }; demo: boolean }
interface DemoInput { label: string; items?: string[]; rows?: Record<string, string | number>[]; messages?: { from: string; text: string }[]; tickets?: { from: string; text: string }[]; leads?: { name: string; stage: string; days_quiet: number }[] }
interface Agent { key: string; name: string; job: string; outputs: string; guardrails: string[]; trigger: string; instructions: string; demo_input: DemoInput }
interface Dept { key: string; name: string; icon: string; mission: string; kpi: string; agents: Agent[] }
interface Business { name: string; niche: string; offer: string; price: string; audience: string; outcome: string; mechanism: string }
interface Build { id: number; demo: boolean; business: Business; departments: Dept[]; agents: number; generated_by: string; ms?: number }
interface Review { score: number; rubric: string; passed: boolean; blocked: boolean; failing: { label: string; fix?: string; blocking: boolean }[]; flags: { rule: string; match: string }[]; sources: string[] }
interface OutAsset { title: string; body: string; kind: string; recipient: string; source: "ai" | "rules"; note: string; escalate: boolean; review: Review; queue_id: number; queue_status: string }
interface Out { agent: string; department: string; ai: { used: boolean; ms?: number; reason: string; model: string }; assets: OutAsset[]; passed: number; held: number; sent: number; note: string }
interface PlanStep { step: string; status: string }

const DEPT_ICON: Record<string, typeof Megaphone> = { ads: Megaphone, webinars: Presentation, sales: MessagesSquare, content: Clapperboard, support: LifeBuoy };
const FORM: { id: keyof Business; label: string; placeholder: string; long?: boolean }[] = [
  { id: "name", label: "Business name", placeholder: "e.g. Harbour Yoga Studio" }, { id: "niche", label: "What it does", placeholder: "e.g. online yoga for desk workers" },
  { id: "offer", label: "Main offer", placeholder: "e.g. 8-week Back Reset" }, { id: "price", label: "Offer price (client assets only, never in DMs)", placeholder: "e.g. $600" },
  { id: "audience", label: "Who it's for", placeholder: "e.g. desk workers with a stiff back" }, { id: "outcome", label: "The result they want", placeholder: "e.g. sit through a workday without back pain", long: true },
  { id: "mechanism", label: "The method, by name", placeholder: "e.g. the Back Reset" },
];

export default function Builder({ go }: { me: Me; go: (k: string) => void }) {
  const cat = useAsync(() => api<Cat>("/api/builder"));
  const isDemo = useIsDemo();
  const [build, setBuild] = React.useState<Build | null>(null);
  const [pick, setPick] = React.useState<string>("");
  const [own, setOwn] = React.useState<Partial<Business>>({});
  const [busy, setBusy] = React.useState(false); const [err, setErr] = React.useState<unknown>();
  const [agentKey, setAgentKey] = React.useState<string>("");
  React.useEffect(() => { if (cat.data && !pick) setPick(cat.data.presets[0]?.key ?? "own"); }, [cat.data, pick]);
  const generate = async () => {
    setBusy(true); setErr(undefined);
    try { const b = await api<Build>("/api/builder/build", pick === "own" ? { business: own } : { preset: pick }); setBuild(b); setAgentKey(""); cat.reload(); }
    catch (e) { setErr(e); } finally { setBusy(false); }
  };
  const open = async (id: number) => { setErr(undefined); try { setBuild(await api<Build>(`/api/builder/build/${id}`)); setAgentKey(""); } catch (e) { setErr(e); } };
  const startOver = async () => { if (isDemo) { try { await api("/api/builder/reset", {}); } catch { /* reset is best effort */ } } setBuild(null); setAgentKey(""); cat.reload(); };
  const agent = build?.departments.flatMap((d) => d.agents.map((a) => ({ d, a }))).find((x) => x.a.key === agentKey);
  return (
    <div>
      <PageHeader eyebrow="AI departments" title={build ? build.business.name : "Build a business's AI team"}
        subtitle={build ? `${build.business.offer} · for ${build.business.audience}` : "Pick a business, generate its five AI departments, then run any agent on a practice example (not your data). Every output is reviewed and waits in your approval queue; nothing is sent."}
        actions={<>{build && <Button onClick={startOver} data-testid="builder-start-over"><RotateCcw size={14} />Start over</Button>}<Button onClick={() => go("queue")}><Inbox size={14} />Approval queue</Button></>} />
      {cat.error ? <ErrorBox error={cat.error} /> : !cat.data ? <Skeleton className="h-64" /> : !build ? (
        <div className="grid gap-5 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,0.9fr)]">
          <Card>
            <CardHeader title="1. Pick a business" subtitle={cat.data.demo ? "Fictional businesses for the demo, or describe your own." : "Describe the business."} actions={<Demo title="Fictional businesses and people, made up for the demo" />} />
            <div role="radiogroup" aria-label="Business" className="grid gap-2 sm:grid-cols-2">
              {cat.data.presets.map((p) => <Choice key={p.key} on={pick === p.key} onClick={() => setPick(p.key)} title={p.name} detail={`${p.offer} · ${p.audience}`} testid={`preset-${p.key}`} />)}
              <Choice on={pick === "own"} onClick={() => setPick("own")} title="Your own business" detail="Seven short fields; the departments are built around them." testid="preset-own" icon />
            </div>
            {pick === "own" && <div className="mt-4 grid gap-3 sm:grid-cols-2">
              {FORM.map((f) => <Field key={f.id} label={f.label}>{f.long ? <TextArea rows={2} value={own[f.id] ?? ""} placeholder={f.placeholder} onChange={(e) => setOwn({ ...own, [f.id]: e.target.value })} />
                : <Input value={own[f.id] ?? ""} placeholder={f.placeholder} onChange={(e) => setOwn({ ...own, [f.id]: e.target.value })} />}</Field>)}
            </div>}
            <div className="mt-4 flex items-center justify-between gap-3">
              <p className="text-[11.5px] text-muted-foreground">Builds Ads, Webinars & VSL, Sales follow-up & DM setter, Content and Support: ten agents.</p>
              <Button variant="primary" onClick={generate} disabled={busy || (pick === "own" && !own.name?.trim())} className="shrink-0 whitespace-nowrap" data-testid="builder-generate">{busy ? "Generating…" : <>Generate departments<ArrowRight size={14} /></>}</Button>
            </div>
            {err !== undefined && <div className="mt-3"><ErrorBox error={err} /></div>}
          </Card>
          <div className="grid content-start gap-4">
            <Card>
              <CardHeader title="How it works" />
              <ol className="grid gap-3">{[["Departments", "Five departments, two agents each, with their job, rules, trigger and KPI written for this business."], ["Run an agent", "It drafts from the department playbook, then AI tailors it to this business. If AI is not available you get the playbook draft, labelled as such."], ["Review and approve", "Each output is scored and checked by the guardrails, then waits in the approval queue. Nothing is sent."]].map(([t, d], i) => (
                <li key={t} className="flex gap-2.5"><span className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-[var(--color-bg-secondary)] text-[12px] font-medium ring-1 ring-border tabular-nums">{i + 1}</span><div><p className="text-[13px] font-medium">{t}</p><p className="text-[12px] leading-[1.45] text-muted-foreground">{d}</p></div></li>))}</ol>
              <p className="mt-3 text-[11.5px] text-muted-foreground">AI: {cat.data.ai.on ? "on" : "off"} ({cat.data.ai.why}).</p>
            </Card>
            {cat.data.builds.length > 0 && <Card>
              <CardHeader title="Recent builds" />
              <ul className="divide-y divide-border">{cat.data.builds.slice(0, 5).map((b) => <li key={b.id}><button onClick={() => open(b.id)} className="flex w-full items-center justify-between py-2 text-left text-[13px] hover:text-foreground"><span>{b.name}</span><ArrowRight size={13} className="text-muted-foreground" /></button></li>)}</ul>
            </Card>}
          </div>
        </div>
      ) : (
        <>
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <p className="text-[12.5px] text-muted-foreground" data-testid="builder-summary">{build.departments.length} departments · {build.agents} agents · {build.generated_by}{build.ms != null ? ` Built in ${build.ms} ms.` : ""}</p>
            {build.demo && <Demo title="Fictional business, people and numbers" />}
          </div>
          <div className="mb-6 grid gap-3 md:grid-cols-2 xl:grid-cols-5" data-testid="builder-departments">
            {build.departments.map((d) => { const I = DEPT_ICON[d.key] ?? Sparkles; return (
              <Card key={d.key} className="flex flex-col p-4" data-testid={`dept-${d.key}`}>
                <div className="flex items-center gap-2"><I size={16} strokeWidth={1.7} aria-hidden /><h3 className="text-[13.5px] font-semibold">{d.name}</h3></div>
                <p className="mt-1.5 text-[12px] leading-[1.45] text-muted-foreground">{d.mission}</p>
                <p className="mt-1.5 text-[11.5px] text-muted-foreground">KPI: {d.kpi}</p>
                <ul className="mt-3 grid gap-1.5">{d.agents.map((a) => (
                  <li key={a.key}><button onClick={() => { setAgentKey(a.key); setTimeout(() => document.getElementById("builder-agent")?.scrollIntoView({ behavior: "smooth", block: "start" }), 50); }} data-testid={`agent-${a.key}`}
                    className={cn("flex w-full items-center justify-between gap-2 rounded-[10px] px-2.5 py-2 text-left text-[12.5px] ring-1 transition-colors", agentKey === a.key ? "bg-[var(--color-bg-secondary)] ring-border font-medium" : "ring-border/70 hover:bg-[var(--color-bg-secondary)]")}>
                    <span>{a.name}</span><ArrowRight size={12} className="shrink-0 text-muted-foreground" /></button></li>))}</ul>
              </Card>); })}
          </div>
          {agent ? <AgentPanel key={agent.a.key} build={build} dept={agent.d} agent={agent.a} go={go} /> :
            <Card className="p-5"><p className="text-[13px] text-muted-foreground">Pick an agent above to see its job, its rules and the demo data it runs on.</p></Card>}
          <div className="mt-4"><Button variant="ghost" size="sm" onClick={() => { setBuild(null); setAgentKey(""); cat.reload(); }}><ArrowLeft size={13} />Pick another business</Button></div>
        </>
      )}
    </div>
  );
}

function Choice({ on, onClick, title, detail, testid, icon }: { on: boolean; onClick: () => void; title: string; detail: string; testid: string; icon?: boolean }) {
  return (
    <button role="radio" aria-checked={on} onClick={onClick} data-testid={testid}
      className={cn("flex flex-col items-start gap-1 rounded-[14px] px-3.5 py-3 text-left ring-1 transition-colors", on ? "bg-[var(--color-bg-secondary)] ring-foreground/40" : "bg-card ring-border/80 hover:bg-[var(--color-bg-secondary)]")}>
      <span className="flex items-center gap-1.5 text-[13px] font-medium">{icon && <Plus size={13} aria-hidden />}{title}{on && <Check size={13} className="text-ok" aria-hidden />}</span>
      <span className="text-[11.5px] leading-[1.4] text-muted-foreground">{detail}</span>
    </button>
  );
}

function DemoData({ d }: { d: DemoInput }) {
  const box = "rounded-[10px] bg-[var(--color-bg-secondary)] px-3 py-2 ring-1 ring-border text-[12.5px] leading-[1.5]";
  return (
    <div data-testid="agent-demo-input">
      <div className="mb-1.5 flex items-center gap-2"><p className="text-[11.5px] font-semibold tracking-[0.04em] text-muted-foreground uppercase">{d.label}</p><Demo /></div>
      <ul className="grid gap-1.5">
        {d.items?.map((x) => <li key={x} className={box}>{x}</li>)}
        {(d.messages ?? d.tickets)?.map((m) => <li key={m.from} className={box}><span className="font-medium">{m.from}:</span> {m.text}</li>)}
        {d.leads?.map((l) => <li key={l.name} className={box}><span className="font-medium">{l.name}:</span> {l.stage}{l.days_quiet ? ` · quiet ${l.days_quiet} days` : ""}</li>)}
      </ul>
      {d.rows && <div className="overflow-x-auto"><table className="w-full text-left text-[12px] tabular-nums"><thead className="text-muted-foreground"><tr>{["Ad", "Spend", "Impr.", "Clicks", "Leads", "Booked"].map((h) => <th key={h} className="py-1 pr-3 font-medium">{h}</th>)}</tr></thead>
        <tbody>{d.rows.map((r) => <tr key={String(r.ad)} className="border-t border-border"><td className="py-1.5 pr-3">{r.ad}</td><td className="pr-3">${r.spend}</td><td className="pr-3">{Number(r.impressions).toLocaleString("en-GB")}</td><td className="pr-3">{r.clicks}</td><td className="pr-3">{r.leads}</td><td>{r.booked}</td></tr>)}</tbody></table></div>}
    </div>
  );
}

function AgentPanel({ build, dept, agent, go }: { build: Build; dept: Dept; agent: Agent; go: (k: string) => void }) {
  const [plan, setPlan] = React.useState<PlanStep[] | null>(null);
  const [out, setOut] = React.useState<Out | null>(null);
  const [busy, setBusy] = React.useState(false); const [err, setErr] = React.useState<unknown>();
  const run = async () => {
    setBusy(true); setErr(undefined); setOut(null); setPlan(null);
    const ac = new AbortController(); const t = setTimeout(() => ac.abort(), 90000);   // stage guard: never spin forever
    try {
      const r = await runAgent<Out>(`/api/builder/build/${build.id}/agents/${agent.key}/run`, {}, (x) => setPlan(((x.trace as { plan?: PlanStep[] } | null)?.plan) ?? null), ac.signal);
      setPlan(((r.trace as { plan?: PlanStep[] } | null)?.plan) ?? null);
      if (r.status !== "done" || !r.output) throw new Error("The run stopped before finishing. Press Run again; nothing was sent.");
      setOut(r.output);
    } catch (e) { setErr(ac.signal.aborted ? new Error("The run took too long. Press Run again; nothing was sent.") : e); } finally { clearTimeout(t); setBusy(false); }
  };
  return (
    <div id="builder-agent" className="grid scroll-mt-4 gap-5 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.2fr)]" data-testid="builder-agent">
      <Card>
        <CardHeader title={agent.name} subtitle={`${dept.name} · ${agent.job}`} />
        <dl className="grid gap-2 text-[12.5px]">
          <div className="flex gap-2"><dt className="w-20 shrink-0 text-muted-foreground">Produces</dt><dd>{agent.outputs}</dd></div>
          <div className="flex gap-2"><dt className="w-20 shrink-0 text-muted-foreground">Trigger</dt><dd>{agent.trigger}</dd></div>
          <div className="flex gap-2"><dt className="w-20 shrink-0 text-muted-foreground">KPI</dt><dd>{dept.kpi}</dd></div>
        </dl>
        <div className="border-l-2 border-rule pl-4 mt-3 py-3">
          <p className="text-[11.5px] font-semibold tracking-[0.04em] text-muted-foreground uppercase">Guardrails</p>
          <ul className="mt-1.5 grid gap-1">{agent.guardrails.map((g) => <li key={g} className="flex gap-2 text-[12.5px] leading-[1.45]"><ShieldCheck size={13} className="mt-0.5 shrink-0 text-ok" aria-hidden />{g}</li>)}</ul>
        </div>
        <details className="mt-3 text-[12.5px]"><summary className="cursor-pointer text-muted-foreground">Agent instructions</summary><pre className="mt-2 rounded-[10px] bg-[var(--color-bg-secondary)] p-3 font-sans text-[12px] leading-[1.55] whitespace-pre-wrap">{agent.instructions}</pre></details>
        <div className="mt-4"><DemoData d={agent.demo_input} /></div>
        <div className="mt-4 flex justify-end"><Button variant="primary" onClick={run} disabled={busy} data-testid="agent-run">{busy ? <><Loader2 size={14} className="animate-spin" />Running…</> : <>Run on demo data<ArrowRight size={14} /></>}</Button></div>
      </Card>
      <div className="grid content-start gap-4">
        <Card>
          <ol className="grid gap-2" aria-label="Run steps" data-testid="agent-plan">
            {(plan ?? ["Load the DEMO input", "Draft from the department playbook (rules)", "AI pass tailored to the business (25 s limit)", "Review: rubric + guardrails", "Queue for approval (nothing sent)"].map((s) => ({ step: s, status: "todo" }))).map((s) => (
              <li key={s.step} className="flex items-center gap-2.5 text-[13px]">
                <span className={cn("grid h-6 w-6 shrink-0 place-items-center rounded-full ring-1", s.status === "done" ? "bg-primary text-primary-foreground ring-transparent" : s.status === "fallback" ? "text-warn ring-border" : "bg-[var(--color-bg-secondary)] text-muted-foreground ring-border")}>
                  {s.status === "done" ? <Check size={12} aria-hidden /> : s.status === "doing" ? <Loader2 size={12} className="animate-spin" aria-hidden /> : s.status === "fallback" ? <TriangleAlert size={12} aria-hidden /> : <CircleDashed size={12} aria-hidden />}</span>
                <span className={s.status === "todo" ? "text-muted-foreground" : ""}>{s.step}</span></li>))}
          </ol>
        </Card>
        {err !== undefined && <ErrorBox error={err} />}
        {out && <>
          <Card className="p-4" data-testid="agent-result">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={out.ai.used ? "ok" : "warn"}>{out.ai.used ? `Live AI pass · ${((out.ai.ms ?? 0) / 1000).toFixed(1)} s` : "Rules draft (AI not used)"}</Badge>
              <Badge>{out.assets.length} drafts · {out.passed} pass review{out.held ? ` · ${out.held} held` : ""}</Badge>
              <Badge>Sent: {out.sent}</Badge>
            </div>
            <p className="mt-2 text-[12.5px] text-muted-foreground">{out.ai.used ? "Drafted from the playbook, then rewritten for this business by a live model call." : out.ai.reason}. {out.note}</p>
            <div className="mt-3"><Button size="sm" onClick={() => go("queue")}>Review in the queue<ArrowRight size={13} /></Button></div>
          </Card>
          {out.assets.map((a) => <OutCard key={a.queue_id} a={a} />)}
        </>}
      </div>
    </div>
  );
}

function OutCard({ a }: { a: OutAsset }) {
  const held = a.queue_status === "blocked_guardrail";
  return (
    <Card data-testid="agent-output">
      <CardHeader title={a.title} subtitle={`${a.kind}${a.recipient && a.recipient !== "-" ? ` · for ${a.recipient}` : ""}`}
        actions={<>{a.escalate && <Badge tone="warn">Escalated to a person</Badge>}<Badge tone={a.source === "ai" ? "ok" : "neutral"}>{a.source === "ai" ? "AI" : "Rules"}</Badge>
          <Badge tone={a.review.passed ? "ok" : a.review.blocked ? "bad" : "warn"}>{a.review.score}/100</Badge><Badge tone={held ? "bad" : "neutral"}>{held ? "Held until edited" : `Queue #${a.queue_id}`}</Badge></>} />
      <pre className="max-h-[320px] overflow-auto rounded-[12px] bg-[var(--color-bg-secondary)] p-3.5 font-sans text-[13px] leading-[1.6] whitespace-pre-wrap">{a.body}</pre>
      {a.note && <p className="mt-2 text-[12px] text-warn">{a.note}</p>}
      {(a.review.failing.length > 0 || a.review.flags.length > 0) && <ul className="mt-3 grid gap-1.5">
        {a.review.flags.map((f, i) => <li key={`f${i}`} className="text-[12.5px] text-bad">Guardrail: {f.rule} (“{f.match}”)</li>)}
        {a.review.failing.map((f, i) => <li key={`r${i}`} className={cn("text-[12.5px]", f.blocking ? "text-bad" : "text-warn")}>{f.label}{f.fix ? ` · ${f.fix}` : ""}</li>)}
      </ul>}
      <p className="mt-3 text-[11.5px] text-muted-foreground">Checked against: {a.review.rubric}{a.review.sources.length ? ` · ${checkLabels(a.review.sources).join(" · ")}` : ""}</p>
    </Card>
  );
}
