/* Automation flows (operator_ai/api_flows.py): list flows and versions, edit a draft with plain forms (no drag and drop), validate,
   dry-run with a sample person, review / publish / switch on (both wait for the workspace owner's approval when the flow touches an
   outside account), pause / resume / cancel / roll back, and read each enrolment's history. Unsupported nodes are highlighted. */
import { useRead } from "@/lib/useRead";
import * as React from "react";
import { api, ApiError, when, type Me } from "@/lib/api";
import { Badge, Button, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, Skeleton } from "@/components/ui";
import { Input, Select, TextArea } from "@/components/form";

type Rec = Record<string, unknown>;
type FNode = { id: string; type: string; [k: string]: unknown };
type FEdge = { from: string; to: string; when?: string };
type Defn = { nodes: FNode[]; edges: FEdge[]; limits?: Rec; settings?: Rec; definitions?: Rec };
type Version = { version: number; state: string; reviewed: boolean; def_hash: string; definition: Defn; note?: string | null; published_at?: number | null };
type Flow = { id: string; name: string; member: string; state: string; active_version: number | null; source: string; reason?: string | null;
  pending?: { kind: string; queue_id: number; version: number } | null; versions?: Version[]; counts?: Record<string, number> };
type Issue = { node: string | null; error?: string; warning?: string; reason?: string };
type Validation = { ok: boolean; errors: Issue[]; warnings: Issue[]; unsupported: Issue[]; external: boolean; connections: string[] };
type Step = { node: string; type: string; decision?: string; outcome?: string; unsupported?: string | null; checks?: string[] };
type Enr = { id: string; version: number; state: string; node: string | null; reason?: string | null; created: number; contact_key: string };

const P = "/api/flows";
const NODE_TYPES = ["trigger", "condition", "action", "delay", "branch", "human_escalation", "end"];
const TRIGGERS = ["webhook", "inbound_message", "comment_keyword", "form_submission", "account_event", "schedule"];
const ACTIONS = ["send_message", "crm_update", "crm_merge", "notify_team"];
const CHANNELS = ["email", "sms", "whatsapp", "telegram", "slack", "instagram"];
const OPS = ["exists", "eq", "neq", "in", "has_tag", "lacks_tag", "gte", "gt", "lte", "lt", "intent_is", "choice"];
const REPLY = ["positive", "negative", "uncertain", "question", "reaction", "unanswered", "default"];
const STARTER: Defn = {
  nodes: [
    { id: "start", type: "trigger", trigger: { type: "form_submission" } },
    { id: "thanks", type: "action", action: "send_message", channel: "email", purpose: "transactional", text: "Thanks {first_name|there}, we have your request. Nothing is booked yet." },
    { id: "done", type: "end" },
  ],
  edges: [{ from: "start", to: "thanks" }, { from: "thanks", to: "done" }],
  settings: { quiet_hours: [21, 8] },
};

async function put<T>(url: string, body: unknown): Promise<T> { return api<T>(url, body); }
const tone = (s: string) => (["active", "published", "completed"].includes(s) ? "ok" : ["cancelled", "stopped", "failed", "escalated"].includes(s) ? "bad" : ["paused", "held", "activation_pending", "publish_pending", "awaiting_approval"].includes(s) ? "warn" : "neutral");
const words = (s: string) => s.replace(/_/g, " ");
const whens = (t: string): string[] => (t === "condition" ? ["true", "false", "unknown"] : t === "branch" ? REPLY : ["next"]);

function Lbl({ id, label, children }: { id: string; label: string; children: React.ReactNode }) {
  return <div className="grid min-w-0 gap-1 text-[12px] font-medium text-muted-foreground"><label htmlFor={id}>{label}</label>{children}</div>;
}

function NodeFields({ n, i, set, uns }: { n: FNode; i: number; set: (n: FNode) => void; uns?: string }) {
  const id = (k: string) => `fl-n${i}-${k}`;
  const v = (k: string) => (n[k] === undefined || n[k] === null ? "" : String(n[k]));
  const tr = (n.trigger as Rec | undefined) ?? {};
  const field = (k: string, label: string, type = "text") => (
    <Lbl id={id(k)} label={label}><Input id={id(k)} type={type} value={v(k)} onChange={(e) => set({ ...n, [k]: type === "number" ? (e.target.value === "" ? undefined : Number(e.target.value)) : e.target.value })} /></Lbl>);
  return (
    <fieldset className={`grid min-w-0 gap-3 rounded-[10px] p-3 ring-1 ${uns ? "ring-bad" : "ring-rule"}`} aria-describedby={uns ? id("uns") : undefined}>
      <legend className="px-1 text-[13px] font-semibold">{n.id || "(new node)"} {uns && <Badge tone="bad">unsupported</Badge>}</legend>
      {uns && <p id={id("uns")} className="text-[12.5px] text-bad">{uns}</p>}
      <div className="grid min-w-0 gap-3 sm:grid-cols-2">
        <Lbl id={id("id")} label="Node id"><Input id={id("id")} value={n.id} onChange={(e) => set({ ...n, id: e.target.value })} /></Lbl>
        <Lbl id={id("type")} label="Type"><Select id={id("type")} value={n.type} onChange={(e) => set({ id: n.id, type: e.target.value })}>{NODE_TYPES.map((t) => <option key={t} value={t}>{words(t)}</option>)}</Select></Lbl>
        {n.type === "trigger" && <>
          <Lbl id={id("tt")} label="Starts on"><Select id={id("tt")} value={String(tr.type ?? "webhook")} onChange={(e) => set({ ...n, trigger: { ...tr, type: e.target.value } })}>{TRIGGERS.map((t) => <option key={t} value={t}>{words(t)}</option>)}</Select></Lbl>
          {(["event", "channel", "keyword", "form"] as const).map((k) => (
            <Lbl key={k} id={id("t" + k)} label={`Trigger ${k} (optional)`}><Input id={id("t" + k)} value={String(tr[k] ?? "")} onChange={(e) => set({ ...n, trigger: { ...tr, [k]: e.target.value || undefined } })} /></Lbl>))}
          <Lbl id={id("tev")} label="Account events (comma separated)"><Input id={id("tev")} value={Array.isArray(tr.events) ? (tr.events as string[]).join(", ") : ""} onChange={(e) => set({ ...n, trigger: { ...tr, events: e.target.value.split(",").map((x) => x.trim()).filter(Boolean) } })} /></Lbl>
        </>}
        {n.type === "condition" && <>
          {field("field", "Field (e.g. answers.budget)")}
          <Lbl id={id("op")} label="Test"><Select id={id("op")} value={v("op") || "exists"} onChange={(e) => set({ ...n, op: e.target.value })}>{OPS.map((o) => <option key={o} value={o}>{o}</option>)}</Select></Lbl>
          {field("value", "Value (amounts are exact, e.g. 1500)")}
          {field("currency", "Currency (GBP, USD, EUR)")}
        </>}
        {n.type === "action" && <>
          <Lbl id={id("act")} label="Action"><Select id={id("act")} value={v("action") || "send_message"} onChange={(e) => set({ ...n, action: e.target.value })}>{ACTIONS.map((a) => <option key={a} value={a}>{words(a)}</option>)}</Select></Lbl>
          {(v("action") || "send_message") === "send_message" && <>
            <Lbl id={id("ch")} label="Channel"><Select id={id("ch")} value={v("channel") || "email"} onChange={(e) => set({ ...n, channel: e.target.value })}>{CHANNELS.map((c) => <option key={c} value={c}>{c}</option>)}</Select></Lbl>
            <Lbl id={id("pu")} label="Purpose"><Select id={id("pu")} value={v("purpose") || "marketing"} onChange={(e) => set({ ...n, purpose: e.target.value })}>{["marketing", "reply", "transactional"].map((c) => <option key={c} value={c}>{c}</option>)}</Select></Lbl>
          </>}
          {["send_message", "notify_team"].includes(v("action") || "send_message") && (
            <div className="sm:col-span-2"><Lbl id={id("tx")} label="Text ({first_name|fallback} fills from the contact)"><TextArea id={id("tx")} rows={3} value={v("text")} onChange={(e) => set({ ...n, text: e.target.value })} /></Lbl></div>)}
          {v("action") === "crm_update" && (
            <div className="sm:col-span-2"><Lbl id={id("crm")} label="CRM changes (JSON: fields, tags_add, pipeline_stage, assign_to, task, opportunity, source)">
              <TextArea id={id("crm")} rows={4} defaultValue={JSON.stringify(n.changes ?? { tags_add: ["new-lead"], source: true }, null, 1)}
                onBlur={(e) => { try { set({ ...n, changes: JSON.parse(e.target.value) }); } catch { /* kept as typed until it parses */ } }} /></Lbl></div>)}
        </>}
        {n.type === "delay" && field("seconds", "Wait (seconds, 60 or more)", "number")}
        {n.type === "branch" && <>{field("wait_seconds", "Wait for a reply (seconds)", "number")}<p className="text-[12px] text-muted-foreground sm:col-span-2">Branches on the person's reply. Opt-outs always stop the person and cannot be routed.</p></>}
        {n.type === "human_escalation" && field("reason", "Why a person takes over")}
      </div>
    </fieldset>
  );
}

function Editor({ flow, base, onSaved }: { flow: Flow; base: Defn; onSaved: () => void }) {
  const [d, setD] = React.useState<Defn>(base);
  const [val, setVal] = React.useState<Validation | null>(null);
  const [err, setErr] = React.useState<unknown>(null);
  const [busy, setBusy] = React.useState(false);
  React.useEffect(() => { setD(base); setVal(null); }, [base]);
  const uns = Object.fromEntries((val?.unsupported ?? []).map((u) => [u.node ?? "", u.reason ?? ""]));
  const ids = d.nodes.map((n) => n.id);
  const setNode = (i: number, n: FNode) => setD({ ...d, nodes: d.nodes.map((x, j) => (j === i ? n : x)) });
  const setEdge = (i: number, e: FEdge) => setD({ ...d, edges: d.edges.map((x, j) => (j === i ? e : x)) });
  const clean = (): Defn => ({ ...d, edges: d.edges.map((e) => (e.when && e.when !== "next" ? e : { from: e.from, to: e.to })) });
  const run = async (f: () => Promise<void>) => { setBusy(true); setErr(null); try { await f(); } catch (e) { setErr(e); } finally { setBusy(false); } };
  return (
    <Card aria-labelledby="fl-editor">
      <CardHeader title={<span id="fl-editor">Edit draft</span>} subtitle="Saving creates or updates the latest draft. Published versions never change; people already in the flow stay on their version."
        actions={<>
          <Button size="sm" disabled={busy} onClick={() => run(async () => setVal(await api<Validation>(P + "/validate", { definition: clean() })))}>Validate</Button>
          <Button size="sm" variant="primary" disabled={busy} onClick={() => run(async () => { await put(P + `/${flow.id}/draft`, { definition: clean() }); onSaved(); })}>Save draft</Button>
        </>} />
      {err ? <ErrorBox error={err} /> : null}
      {val && (
        <div role="status" className="mb-4 grid gap-1 text-[13px]">
          <p><Badge tone={val.ok ? "ok" : "bad"}>{val.ok ? "valid" : "not publishable yet"}</Badge> {val.external ? `touches outside accounts (${val.connections.join(", ") || "none named"}): publishing needs the owner's approval` : "internal only"}</p>
          {[...val.errors.map((x) => ["bad", `${x.node ?? "flow"}: ${x.error}`]), ...val.unsupported.map((x) => ["bad", `${x.node}: unsupported, ${x.reason}`]), ...val.warnings.map((x) => ["warn", `${x.node ?? "flow"}: ${x.warning}`])]
            .map(([t, m], k) => <p key={k} className={t === "bad" ? "text-bad" : "text-warn"}>{m}</p>)}
        </div>)}
      <h3 className="mb-2 text-[14px] font-semibold">Nodes</h3>
      <div className="grid gap-3">
        {d.nodes.map((n, i) => (
          <div key={i} className="grid gap-2">
            <NodeFields n={n} i={i} set={(x) => setNode(i, x)} uns={uns[n.id]} />
            <div><Button size="sm" variant="ghost" aria-label={`Remove node ${n.id}`} onClick={() => setD({ nodes: d.nodes.filter((_, j) => j !== i), edges: d.edges.filter((e) => e.from !== n.id && e.to !== n.id), limits: d.limits, settings: d.settings, definitions: d.definitions })}>Remove node</Button></div>
          </div>))}
        <div><Button size="sm" onClick={() => setD({ ...d, nodes: [...d.nodes, { id: `n${d.nodes.length + 1}`, type: "end" }] })}>Add node</Button></div>
      </div>
      <h3 className="mb-2 mt-6 text-[14px] font-semibold">Connections between nodes</h3>
      <ul className="grid gap-2">
        {d.edges.map((e, i) => {
          const ft = d.nodes.find((n) => n.id === e.from)?.type ?? "action";
          return (
            <li key={i} className="grid min-w-0 grid-cols-1 items-end gap-2 sm:grid-cols-[1fr_1fr_1fr_auto]">
              <Lbl id={`fl-e${i}-f`} label="From"><Select id={`fl-e${i}-f`} value={e.from} onChange={(x) => setEdge(i, { ...e, from: x.target.value })}>{ids.map((k) => <option key={k} value={k}>{k}</option>)}</Select></Lbl>
              <Lbl id={`fl-e${i}-w`} label="When"><Select id={`fl-e${i}-w`} value={e.when ?? "next"} onChange={(x) => setEdge(i, { ...e, when: x.target.value })}>{whens(ft).map((k) => <option key={k} value={k}>{k}</option>)}</Select></Lbl>
              <Lbl id={`fl-e${i}-t`} label="To"><Select id={`fl-e${i}-t`} value={e.to} onChange={(x) => setEdge(i, { ...e, to: x.target.value })}>{ids.map((k) => <option key={k} value={k}>{k}</option>)}</Select></Lbl>
              <Button size="sm" variant="ghost" aria-label={`Remove connection ${i + 1}`} onClick={() => setD({ ...d, edges: d.edges.filter((_, j) => j !== i) })}>Remove</Button>
            </li>);
        })}
      </ul>
      <div className="mt-3"><Button size="sm" onClick={() => setD({ ...d, edges: [...d.edges, { from: ids[0] ?? "", to: ids[ids.length - 1] ?? "" }] })}>Add connection</Button></div>
    </Card>
  );
}

function DryRun({ flow }: { flow: Flow }) {
  const [email, setEmail] = React.useState("sample@example.com");
  const [tz, setTz] = React.useState("Europe/London");
  const [consent, setConsent] = React.useState(true);
  const [budget, setBudget] = React.useState("");
  const [replies, setReplies] = React.useState("");
  const [out, setOut] = React.useState<{ steps: Step[]; unsupported: Issue[] } | null>(null);
  const [err, setErr] = React.useState<unknown>(null);
  const go = async () => {
    setErr(null);
    try {
      setOut(await api(P + `/${flow.id}/dry-run`, { sample: { contact: { email, first_name: "Sample", timezone: tz || undefined, ...(consent ? { consent: { email: true } } : {}) },
        answers: budget ? { budget } : {}, replies: replies.split("\n").map((r) => r.trim()).filter(Boolean) } }));
    } catch (e) { setErr(e); }
  };
  return (
    <Card aria-labelledby="fl-dry">
      <CardHeader title={<span id="fl-dry">Dry run</span>} subtitle="Walks the flow for a sample person. Nothing is sent, drafted or saved." actions={<Button size="sm" variant="primary" onClick={go}>Run dry run</Button>} />
      <div className="grid min-w-0 gap-3 sm:grid-cols-2">
        <Lbl id="fl-dr-e" label="Sample email"><Input id="fl-dr-e" value={email} onChange={(e) => setEmail(e.target.value)} /></Lbl>
        <Lbl id="fl-dr-tz" label="Their timezone (blank = unknown)"><Input id="fl-dr-tz" value={tz} onChange={(e) => setTz(e.target.value)} /></Lbl>
        <Lbl id="fl-dr-b" label="Budget answer (e.g. 1.5k, rather not say)"><Input id="fl-dr-b" value={budget} onChange={(e) => setBudget(e.target.value)} /></Lbl>
        <label htmlFor="fl-dr-c" className="flex min-h-10 items-center gap-2 text-[13px]"><input id="fl-dr-c" type="checkbox" className="h-4 w-4" checked={consent} onChange={(e) => setConsent(e.target.checked)} />Recorded email consent</label>
        <div className="sm:col-span-2"><Lbl id="fl-dr-r" label="Their replies, one per line"><TextArea id="fl-dr-r" rows={2} value={replies} onChange={(e) => setReplies(e.target.value)} /></Lbl></div>
      </div>
      {err ? <ErrorBox error={err} /> : null}
      {out && (
        <ol className="mt-4 grid gap-2" aria-label="Dry run steps">
          {out.steps.map((s, k) => (
            <li key={k} className={`min-w-0 rounded-[8px] px-3 py-2 text-[13px] ring-1 ${s.unsupported ? "ring-bad" : "ring-rule"}`}>
              <span className="font-semibold">{s.node}</span> <span className="text-muted-foreground">({words(s.type)})</span> {s.unsupported && <Badge tone="bad">unsupported</Badge>}
              <p className="break-words">{s.decision}</p>
              {s.unsupported && <p className="text-bad">{s.unsupported}</p>}
            </li>))}
        </ol>)}
    </Card>
  );
}

function Enrolments({ flow }: { flow: Flow }) {
  const {data: rows, error, reload: load} = useRead(async signal => (await api<{enrollments: Enr[]}>(P + "/" + flow.id + "/enrollments", undefined, undefined, signal)).enrollments, [flow.id]);
  const [open, setOpen] = React.useState<{ id: string; history: Rec[] } | null>(null);
  const [err, setErr] = React.useState<unknown>(null);

  const act = async (id: string, a: string) => { try { await api(P + `/enrollments/${id}/${a}`, {}); load(); } catch (e) { setErr(e); } };
  return (
    <Card aria-labelledby="fl-enr">
      <CardHeader title={<span id="fl-enr">People in this flow</span>} subtitle="Each person stays on the version they started on." actions={<Button size="sm" onClick={load}>Refresh</Button>} />
      {err ? <ErrorBox error={err} /> : null}
      {error !== undefined ? <ErrorBox error={error} onRetry={load} /> : !rows ? <Skeleton className="h-16" /> : rows.length === 0 ? <Empty title="Nobody yet" hint="People join when the trigger fires while the flow is switched on." /> : (
        <ul className="grid gap-2">
          {rows.map((r) => (
            <li key={r.id} className="grid min-w-0 gap-2 rounded-[8px] px-3 py-2 text-[13px] ring-1 ring-rule">
              <div className="flex flex-wrap items-center gap-2"><Badge tone={tone(r.state)}>{words(r.state)}</Badge><span>v{r.version}</span><span className="text-muted-foreground">at {r.node ?? "end"} · {when(r.created)}</span></div>
              {r.reason && <p className="break-words text-muted-foreground">{r.reason}</p>}
              <div className="flex flex-wrap gap-2">
                <Button size="sm" variant="ghost" onClick={() => api<{ id: string; history: Rec[] }>(P + `/enrollments/${r.id}`).then(setOpen, setErr)}>History</Button>
                {["pause", "resume", "cancel"].map((a) => <Button key={a} size="sm" variant={a === "cancel" ? "danger" : "ghost"} onClick={() => act(r.id, a)}>{a}</Button>)}
              </div>
              {open?.id === r.id && (
                <ol className="grid gap-1 text-[12.5px]" aria-label="Enrolment history">
                  {open.history.map((h, k) => <li key={k} className="break-words"><span className="font-medium">{String(h.node ?? "-")}</span> {String(h.kind)}: {String(h.outcome)} <span className="text-muted-foreground">{when(h.at as number)}</span></li>)}
                </ol>)}
            </li>))}
        </ul>)}
    </Card>
  );
}

export default function Flows({ me }: { me: Me; go: (k: string) => void }) {
  const {data: flows, error, reload: loadList} = useRead(async signal => (await api<{flows: Flow[]}>(P, undefined, undefined, signal)).flows, []);
  const [sel, setSel] = React.useState<Flow | null>(null);
  const [ver, setVer] = React.useState<number | null>(null);
  const [name, setName] = React.useState("");
  const [err, setErr] = React.useState<unknown>(null);
  const [note, setNote] = React.useState("");
  const owner = me.user.role === "owner";

  const loadFlow = React.useCallback((id: string) => api<Flow>(P + `/${id}`).then((f) => { setSel(f); setVer((v) => (v && f.versions?.some((x) => x.version === v) ? v : f.versions?.[f.versions.length - 1]?.version ?? null)); }, setErr), []);

  const act = async (path: string, body: unknown = {}) => {
    if (!sel) return; setErr(null); setNote("");
    try { const f = await api<Flow & { note?: string }>(P + `/${sel.id}/${path}`, body); if (f?.note) setNote(f.note); await loadFlow(sel.id); loadList(); }
    catch (e) { setErr(e); }
  };
  const v = sel?.versions?.find((x) => x.version === ver) ?? null;
  const latest = sel?.versions?.[sel.versions.length - 1];
  return (
    <div className="grid min-w-0 gap-8">
      <PageHeader eyebrow="Automations" title="Flows" subtitle="Triggers, conditions, replies and steps, built with forms. Every message and CRM change a flow makes waits for approval; new and imported flows stay off until reviewed." actions={<Demo />} />
      {err ? <ErrorBox error={err instanceof ApiError ? err.message : err} /> : null}
      <Card aria-labelledby="fl-list">
        <CardHeader title={<span id="fl-list">Your flows</span>} actions={
          <form className="flex max-w-full flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); if (!name.trim()) return;
            api<Flow>(P, { name: name.trim(), definition: STARTER }).then((f) => { setName(""); loadList(); loadFlow(f.id); }, setErr); }}>
            <Lbl id="fl-new" label="New flow name"><Input className="border border-border" id="fl-new" value={name} onChange={(e) => setName(e.target.value)} /></Lbl>
            <Button size="sm" variant="primary" type="submit">Create</Button>
          </form>} />
        {error !== undefined ? <ErrorBox error={error} onRetry={loadList} /> : !flows ? <Skeleton className="h-16" /> : flows.length === 0 ? <Empty title="No flows yet" hint="Create one: it starts switched off until you review and publish it." /> : (
          <ul className="grid gap-2">
            {flows.map((f) => (
              <li key={f.id}>
                <button type="button" onClick={() => loadFlow(f.id)} aria-pressed={sel?.id === f.id}
                  className={`flex w-full min-w-0 flex-wrap items-center gap-2 rounded-[8px] px-3 py-2 text-left text-[14px] ring-1 ${sel?.id === f.id ? "ring-foreground" : "ring-rule"}`}>
                  <span className="min-w-[8rem] flex-1 break-words font-medium">{f.name}</span>
                  <Badge tone={tone(f.state)}>{words(f.state)}</Badge>
                  <span className="text-[12px] text-muted-foreground">{f.active_version ? `live v${f.active_version}` : "not published"}{f.source === "imported" ? " · imported" : ""}{owner ? ` · ${f.member}` : ""}</span>
                </button>
              </li>))}
          </ul>)}
      </Card>
      {sel && (
        <>
          <Card aria-labelledby="fl-sel">
            <CardHeader title={<span id="fl-sel">{sel.name}</span>} subtitle={sel.reason ?? (sel.pending ? `Waiting for the owner to approve the ${sel.pending.kind} card in the approval queue.` : undefined)}
              actions={<>
                <Button size="sm" disabled={!latest || latest.state !== "draft"} onClick={() => latest && act(`versions/${latest.version}/review`)}>Mark draft reviewed</Button>
                <Button size="sm" disabled={!latest || latest.state !== "draft" || !latest.reviewed} onClick={() => latest && act("publish", { version: latest.version })}>Publish</Button>
                <Button size="sm" variant="primary" disabled={!sel.active_version || !["disabled", "paused"].includes(sel.state)} onClick={() => act("activate")}>Switch on</Button>
                <Button size="sm" disabled={sel.state !== "active"} onClick={() => act("pause")}>Pause</Button>
                <Button size="sm" disabled={sel.state !== "paused"} onClick={() => act("resume")}>Resume</Button>
                <Button size="sm" variant="danger" disabled={sel.state === "cancelled"} onClick={() => act("cancel")}>Cancel flow</Button>
              </>} />
            {note && <p role="status" className="mb-3 text-[13px] text-warn">{note}</p>}
            <p className="mb-3 text-[13px]"><Badge tone={tone(sel.state)}>{words(sel.state)}</Badge> · {Object.entries(sel.counts ?? {}).map(([k, n]) => `${n} ${words(k)}`).join(" · ") || "nobody enrolled"}</p>
            <h3 className="mb-2 text-[14px] font-semibold">Versions</h3>
            <ul className="flex flex-wrap gap-2" aria-label="Versions">
              {(sel.versions ?? []).map((x) => (
                <li key={x.version}><Button size="sm" variant={ver === x.version ? "primary" : "default"} aria-pressed={ver === x.version} onClick={() => setVer(x.version)}>
                  v{x.version} · {words(x.state)}{x.reviewed ? " · reviewed" : ""}</Button></li>))}
            </ul>
            {v && v.note && <p className="mt-2 text-[13px] text-warn">{v.note}</p>}
            {owner && v && ["superseded"].includes(v.state) && (
              <div className="mt-3 flex flex-wrap gap-2">
                <Button size="sm" onClick={() => act("rollback", { version: v.version })}>Roll back new people to v{v.version}</Button>
                <Button size="sm" variant="ghost" onClick={() => act("rollback", { version: v.version, migrate: true })}>Roll back and move people where safe</Button>
              </div>)}
          </Card>
          {v && <Editor key={`${sel.id}-${v.version}-${v.def_hash}`} flow={sel} base={v.definition} onSaved={() => loadFlow(sel.id)} />}
          <DryRun flow={sel} />
          <Enrolments key={sel.id} flow={sel} />
        </>
      )}
    </div>
  );
}
