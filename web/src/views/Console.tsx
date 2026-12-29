import { tell } from "@/components/ActionNotice";
import * as React from "react";
import { Copy, KeyRound, Plus } from "lucide-react";
import { api, send, when, type Me } from "@/lib/api";
import { Badge, Button, Card, CardHeader, Demo, Empty, ErrorBox, LoadingBlock, PageHeader, Skeleton, Stat, useAsync, useIsDemo } from "@/components/ui";
import { Field, GoLive, Input, Select, TextArea, Tabs } from "@/components/form";
import { cn } from "@/lib/utils";

type Tab = "kb" | "personality" | "members" | "queries" | "alerts" | "connectors" | "minis" | "integrations" | "sending";
interface Corpus { id: string; label: string; licence_status: string; third_party: boolean; enabled: boolean; source: string; ingested: number | null; live: number | null; words?: number; weight: number; priority: number }
interface Doc { id: string; title: string; doc_type: string; status: string; words: number; ingested: string }
interface Personality { owner_display_name: string; assistant_name: string; instructions: string; speaking_style: string; rules: string[]; examples: string[]; no_answer_message: string; limits: { rules: number; examples: number }; style_note: string }

const LICENCE: Record<string, [string, "ok" | "warn" | "neutral"]> = { owner: ["Owner's own", "ok"], licence_pending: ["Licence pending", "warn"], pending_junior_decision: ["Awaiting decision", "warn"] };

export default function Console(_: { me: Me; go: (k: string) => void }) {
  const [tab, setTab] = React.useState<Tab>("kb");
  return (
    <>
      <PageHeader title="Owner console" subtitle={<>Run the AI coach: what it knows, how it sounds, who can use it, what people ask and who is slipping. <Demo className="ml-1 align-middle" /></>} />
      <Tabs className="mb-4" value={tab} onChange={setTab} items={[["kb", "Knowledge base"], ["personality", "Personality"], ["members", "Members"], ["queries", "Recent queries"], ["alerts", "Engagement alerts"], ["connectors", "Connectors and MCP"], ["minis", "Lead magnets"], ["integrations", "Integrations"], ["sending", "Sending"]]} />
      {tab === "kb" && <KB />}{tab === "personality" && <PersonalityTab />}{tab === "members" && <Members />}{tab === "queries" && <Queries />}{tab === "alerts" && <Alerts />}{tab === "connectors" && <Connectors />}{tab === "minis" && <Minis />}{tab === "integrations" && <Integrations />}{tab === "sending" && <PlatformSend />}
    </>
  );
}

function KB() {
  const kb = useAsync(() => api<Corpus[]>("/api/owner/kb"), []);
  const [open, setOpen] = React.useState<string | null>(null);
  const docs = useAsync(() => (open && !["course", "sops"].includes(open) ? api<Doc[]>(`/api/owner/kb/${open}`) : Promise.resolve([] as Doc[])), [open]);
  const [add, setAdd] = React.useState({ title: "", text: "" }); const [msg, setMsg] = React.useState(""); const [err, setErr] = React.useState<unknown>();
  const prio = async (corpus: string, priority: number) => { await api("/api/owner/kb/priority", { corpus, priority }); kb.reload(); };
  return (
    <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,1fr)_360px]">
      <Card>
        <CardHeader title="Sources" subtitle="Each folder shows whose method it is, its licence, how much is live, and its priority in answers. The owner's own material always ranks first." />
        {kb.error !== undefined ? <ErrorBox error={kb.error} /> : !kb.data ? <LoadingBlock label="Loading your sources…" /> : <ul className="grid gap-2">{kb.data.map((c) => (
          <li key={c.id} className="border-t border-rule">
            <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2.5">
              <button className="text-left" onClick={() => setOpen(open === c.id ? null : c.id)}><p className="text-[13px] font-medium">{c.label}</p>
                <p className="text-[11.5px] text-muted-foreground">{c.source.replace(/_/g, " ")} · {c.ingested ?? "all"} {c.ingested === 1 ? "doc" : "docs"}{c.live != null ? ` · ${c.live} live` : ""}{c.words ? ` · ${Math.round(c.words / 1000)}k words` : ""}{c.enabled ? "" : " · switched off"}</p></button>
              <div className="flex items-center gap-2"><Badge tone={(LICENCE[c.licence_status] ?? [c.licence_status, "neutral"])[1]}>{(LICENCE[c.licence_status] ?? [c.licence_status])[0]}</Badge>
                <Select aria-label={`Priority for ${c.label}`} className="h-8 w-auto" value={String(c.priority)} onChange={(e) => prio(c.id, Number(e.target.value))}><option value="0.5">Low priority</option><option value="1">Normal</option><option value="1.25">High</option><option value="1.5">Highest</option></Select></div>
            </div>
            {open === c.id && <div className="border-t border-border px-3 py-2">{["course", "sops"].includes(c.id) ? <p className="text-[12px] text-muted-foreground">Files on the server; edited in the repository.</p> : !docs.data ? <Skeleton className="h-10" /> :
              <ul className="grid max-h-[280px] gap-1 overflow-auto text-[12.5px]">{docs.data.map((d) => <li key={d.id} className="flex justify-between gap-2"><span className="truncate">{d.title}</span><span className="shrink-0 text-muted-foreground">{d.doc_type} · {d.words ?? 0} words · {d.status}</span></li>)}{!docs.data.length && <li className="text-muted-foreground">No documents ingested yet.</li>}</ul>}</div>}
          </li>))}</ul>}
      </Card>
      <Card>
        <CardHeader title="Add to the knowledge base" subtitle="A note or SOP in the owner's words. It goes live at the next knowledge-base build." />
        <div className="grid gap-3">
          <Field label="Title"><Input value={add.title} onChange={(e) => setAdd({ ...add, title: e.target.value })} /></Field>
          <Field label="Text"><TextArea rows={8} value={add.text} onChange={(e) => setAdd({ ...add, text: e.target.value })} /></Field>
          <div><Button size="sm" variant="primary" onClick={async () => { setErr(undefined); try { await api("/api/owner/kb/docs", add); setMsg("Added. Live at the next build."); setAdd({ title: "", text: "" }); kb.reload(); } catch (e) { setErr(e); } }}><Plus size={14} />Add</Button></div>
          {msg && <p className="text-[12.5px] text-ok">{msg}</p>}{err !== undefined && <ErrorBox error={err} />}
        </div>
      </Card>
    </div>
  );
}

function PersonalityTab() {
  const p = useAsync(() => api<Personality>("/api/owner/personality"), []);
  const [d, setD] = React.useState<Personality | null>(null); const [msg, setMsg] = React.useState(""); const [err, setErr] = React.useState<unknown>();
  React.useEffect(() => { if (p.data) setD(p.data); }, [p.data]);
  if (!d) return <Skeleton className="h-60" />;
  const save = async () => { setErr(undefined); try { setD(await send<Personality>("PUT", "/api/owner/personality", { ...d, rules: d.rules.filter(Boolean), examples: d.examples.filter(Boolean) })); setMsg("Saved."); } catch (e) { setErr(e); } };
  return (
    <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-2">
      <Card>
        <CardHeader title="Identity" subtitle="The brand is shared, so the name members see is set here, never hard-coded." />
        <div className="grid gap-3">
          <Field label="Owner display name" hint="Shown on invites, sign-offs and the app."><Input value={d.owner_display_name} onChange={(e) => setD({ ...d, owner_display_name: e.target.value })} /></Field>
          <Field label="Assistant name"><Input value={d.assistant_name} onChange={(e) => setD({ ...d, assistant_name: e.target.value })} /></Field>
          <Field label="When a question needs a human"><TextArea rows={2} value={d.no_answer_message} onChange={(e) => setD({ ...d, no_answer_message: e.target.value })} /></Field>
          <Field label="Instructions"><TextArea rows={4} value={d.instructions} onChange={(e) => setD({ ...d, instructions: e.target.value })} /></Field>
          <Field label="Speaking style"><TextArea rows={3} value={d.speaking_style} onChange={(e) => setD({ ...d, speaking_style: e.target.value })} /></Field>
        </div>
      </Card>
      <Card>
        <CardHeader title={`Rules (${d.rules.filter(Boolean).length}/${d.limits.rules}) and examples (${d.examples.filter(Boolean).length}/${d.limits.examples})`} subtitle={d.style_note} />
        <div className="grid gap-3">
          <Field label="Rules, one per line"><TextArea rows={6} value={d.rules.join("\n")} onChange={(e) => setD({ ...d, rules: e.target.value.split("\n") })} /></Field>
          <Field label="Example answers in his voice, one per line"><TextArea rows={6} value={d.examples.join("\n")} onChange={(e) => setD({ ...d, examples: e.target.value.split("\n") })} /></Field>
          <div className="flex items-center gap-2"><Button size="sm" variant="primary" onClick={save}>Save</Button><GoLive>Applying the style needs AI budget</GoLive></div>
          {msg && <p className="text-[12.5px] text-ok">{msg}</p>}{err !== undefined && <ErrorBox error={err} />}
        </div>
      </Card>
    </div>
  );
}

interface MemberRow { username: string; display: string; stage: string | null; joined: string | null; revoked: number }
interface Payment { id: number; type: string; email: string; product: string; amount: number; created: number; result: string }
function Members() {
  const m = useAsync(() => api<{ members: MemberRow[]; payments: Payment[]; mode: string }>("/api/owner/members"), []);
  const pitch = useIsDemo();
  const [email, setEmail] = React.useState(pitch ? "new.member@example.test" : ""); const [name, setName] = React.useState(pitch ? "New Member (DEMO)" : "");
  const [csv, setCsv] = React.useState(pitch ? "email,name\na.student@example.test,A Student (DEMO)" : "email,name\n"); const [out, setOut] = React.useState(""); const [err, setErr] = React.useState<unknown>();
  const pay = async (type: string) => { setErr(undefined); try { setOut(JSON.stringify(await api("/api/owner/members/simulate-payment", { email, name, type }))); m.reload(); } catch (e) { setErr(e); } };
  const invite = async () => { const rows = csv.trim().split("\n").slice(1).map((l) => { const [e, n] = l.split(","); return { email: (e ?? "").trim(), name: (n ?? "").trim() }; });
    setErr(undefined); try { const r = await api<unknown[]>("/api/owner/members/invite", { rows }); setOut(`${r.length} invites drafted in the approval queue (not sent).`); } catch (e) { setErr(e); } };
  return (
    <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,1fr)_360px]">
      <Card>
        <CardHeader title="Members" subtitle={m.data?.mode} actions={<GoLive>Payments: needs credentials + approval</GoLive>} />
        {!m.data ? <Skeleton className="h-40" /> : <div className="max-h-[420px] overflow-auto"><table className="w-full text-left text-[13px]"><thead className="text-[12px] text-muted-foreground"><tr><th className="py-1.5 font-medium">Member</th><th className="font-medium">Stage</th><th className="font-medium">Joined</th><th className="font-medium">Access</th></tr></thead>
          <tbody>{m.data.members.slice(0, 200).map((r) => <tr key={r.username} className="border-t border-border"><td className="py-1.5">{r.display}<span className="block text-[11.5px] text-muted-foreground">{r.username}</span></td><td>{r.stage ?? "-"}</td><td>{r.joined ?? "-"}</td><td>{r.revoked ? <Badge tone="bad">Revoked</Badge> : <Badge tone="ok">Active</Badge>}</td></tr>)}</tbody></table></div>}
        {m.data && m.data.payments.length > 0 && <><p className="mt-4 mb-1.5 text-[12px] font-medium text-muted-foreground">Payment events (simulated)</p><ul className="grid gap-1 text-[12.5px]">{m.data.payments.slice(0, 10).map((p) => <li key={p.id} className="flex justify-between gap-2"><span>{p.type} · {p.email}</span><span className="text-muted-foreground">{when(p.created)}</span></li>)}</ul></>}
      </Card>
      <div className="grid gap-4">
        <Card>
          <CardHeader title="Simulate a payment" subtitle="A signed, Stripe-shaped test event: a purchase creates the member, starts onboarding and drafts the welcome; a cancellation revokes access." />
          <div className="grid gap-2"><Field label="Email"><Input value={email} onChange={(e) => setEmail(e.target.value)} /></Field><Field label="Name"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
            <div className="flex flex-wrap gap-2"><Button size="sm" variant="primary" onClick={() => pay("checkout.session.completed")}>Purchase</Button><Button size="sm" variant="danger" onClick={() => pay("customer.subscription.deleted")}>Cancel</Button></div></div>
        </Card>
        <Card>
          <CardHeader title="Invite from CSV" subtitle="Each row becomes a drafted invite in the approval queue." />
          <TextArea rows={4} className="font-mono text-[12px]" value={csv} onChange={(e) => setCsv(e.target.value)} aria-label="CSV" />
          <div className="mt-2"><Button size="sm" onClick={invite}>Draft invites</Button></div>
        </Card>
        {out && <p className="text-[12px] break-words text-muted-foreground">{out}</p>}{err !== undefined && <ErrorBox error={err} />}
      </div>
    </div>
  );
}

interface Q { run_id: number; question: string; covered: string | null; at: number; channel: string; replayed: boolean; citations: number }
function Queries() {
  const q = useAsync(() => api<{ queries: Q[]; unanswered: Q[]; kb_gaps_note: string }>("/api/owner/queries"), []);
  const [only, setOnly] = React.useState(false);
  if (!q.data) return <Skeleton className="h-40" />;
  const rows = only ? q.data.unanswered : q.data.queries;
  return (
    <Card>
      <CardHeader title="Recent queries" subtitle={q.data.kb_gaps_note} actions={<label className="flex items-center gap-2 text-[12.5px]"><input type="checkbox" checked={only} onChange={(e) => setOnly(e.target.checked)} />Unanswered only ({q.data.unanswered.length})</label>} />
      <div className="grid grid-cols-3 gap-4 pb-4"><Stat label="Questions" value={q.data.queries.length} /><Stat label="Not or weakly covered" value={q.data.unanswered.length} tone={q.data.unanswered.length ? "warn" : undefined} /><Stat label="Saved answers replayed" value={q.data.queries.filter((x) => x.replayed).length} /></div>
      {!rows.length ? <Empty title="Nothing here yet" /> : <ul className="grid gap-1.5">{rows.map((r) => (
        <li key={r.run_id} className="flex flex-wrap items-start justify-between gap-2 border-t border-border pt-1.5 text-[13px]"><span className="max-w-[80ch]">{r.question}</span>
          <span className="flex shrink-0 items-center gap-1.5 text-[11.5px] text-muted-foreground"><Badge tone={r.covered === "yes" ? "ok" : r.covered === "no" ? "bad" : "warn"}>{r.covered ?? "pending"}</Badge>{r.citations} {r.citations === 1 ? "source" : "sources"} · {when(r.at)}</span></li>))}</ul>}
    </Card>
  );
}

interface StudentAlert { student_id: number; name: string; risk: number; why: string[] }
interface LiveAlert { severity: "high" | "medium" | "low"; kind: string; message: string; source: string }
function Alerts() {
  const a = useAsync(() => api<{ alerts: (StudentAlert | LiveAlert)[]; count: number; combines: string; live?: boolean }>("/api/owner/alerts"), []);
  const [msg, setMsg] = React.useState("");
  if (!a.data) return <Skeleton className="h-40" />;
  const live = !!a.data.live;
  return (
    <Card>
      <CardHeader title={`Engagement alerts (${a.data.count})`} subtitle={live ? `From ${a.data.combines}. Prospects appear as anonymous ids.` : `One risk score from ${a.data.combines}.`} actions={<Button size="sm" onClick={async () => { const r = await api<{ queue_id: number }>("/api/owner/alerts/digest", {}); setMsg(`Digest drafted (queue #${r.queue_id}, not sent).`); }}>Draft owner digest</Button>} />
      {msg && <p className="mb-2 text-[12.5px] text-ok">{msg}</p>}
      {!a.data.alerts.length ? <Empty title={live ? "Nothing needs you right now" : "Nobody flagged"} hint={live ? "Checks: Skool engagement and members, replies waiting, no-shows, send warnings, DM pause." : undefined} /> : <ul className="grid gap-1.5">{a.data.alerts.slice(0, 60).map((x, i) => "message" in x ? (
        <li key={i} className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-1.5 text-[13px]"><span>{x.message}<span className="block text-[11.5px] text-muted-foreground">{x.source}</span></span>
          <Badge tone={x.severity === "high" ? "bad" : x.severity === "medium" ? "warn" : "neutral"}>{x.severity}</Badge></li>) : (
        <li key={x.student_id} className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-1.5 text-[13px]"><span>{x.name}<span className="block text-[11.5px] text-muted-foreground">{x.why.join("; ")}</span></span>
          <Badge tone={x.risk >= 70 ? "bad" : "warn"}>Risk {x.risk}</Badge></li>))}</ul>}
    </Card>
  );
}

interface Conn { id: string; label: string; mode: string; read_only: boolean; go_live: string; note: string; needs?: string | null }
interface Token { id: number; username: string; label: string; created: number; last_used: number | null; revoked: number }
function Connectors() {
  const pitch = useIsDemo();
  const c = useAsync(() => api<Conn[]>("/api/connectors"), []);
  const [peek, setPeek] = React.useState<{ id: string; data: unknown } | null>(null);
  const t = useAsync(() => api<{ tokens: Token[]; endpoint: string; tools: string[] }>("/api/mcp/tokens"), []);
  const [label, setLabel] = React.useState("Cursor on my laptop"); const [tok, setTok] = React.useState("");
  const read = async (id: string) => setPeek({ id, data: await api(`/api/connectors/${id}/${id === "meta_ads" ? "insights" : "pipeline"}`) });
  const cfg = tok ? JSON.stringify({ mcpServers: { "programme-coach": { url: `${location.origin}/mcp`, headers: { Authorization: `Bearer ${tok}` } } } }, null, 2) : "";
  return (
    <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-2">
      <Card>
        <CardHeader title="Connectors (read-only)" subtitle={pitch ? "Ads and CRM data for the diagnosis and lead workers. The pitch demo reads DEMO fixtures only." : "Ads and CRM data for the diagnosis and lead workers. Add each key in Connections; until then the workers use your own files."} />
        <ul className="grid gap-2">{(c.data ?? []).map((x) => <li key={x.id} className="border-t border-rule flex flex-wrap items-center justify-between gap-2 py-3"><span><span className="text-[13px] font-medium">{x.label}</span><span className="block text-[11.5px] text-muted-foreground">{x.note}</span></span><span className="flex items-center gap-2">{x.mode === "needs_login" ? (x.needs && !x.note.includes(x.needs) && <Badge tone="warn">{x.needs}</Badge>) : x.mode === "live" ? <Badge tone="ok">Live, read-only</Badge> : <GoLive>Needs credentials + approval</GoLive>}<Button size="sm" disabled={x.mode === "needs_login"} onClick={() => read(x.id).catch(() => tell("Could not load this preview. Please try again."))}>Preview</Button></span></li>)}</ul>
        {peek && <pre className="mt-3 max-h-[300px] overflow-auto rounded-[12px] bg-[var(--color-bg-secondary)] p-3 text-[11.5px]">{JSON.stringify(peek.data, null, 1)}</pre>}
      </Card>
      <Card>
        <CardHeader title="MCP server" subtitle={`Lets another app ask the coach. Read-only; each token acts as one user. Tools: ${(t.data?.tools ?? []).join(", ")}.`} />
        <div className="flex flex-wrap gap-2 sm:flex-nowrap"><Input value={label} onChange={(e) => setLabel(e.target.value)} aria-label="Token label" /><Button size="sm" variant="primary" className="shrink-0 whitespace-nowrap" onClick={async () => { setTok((await api<{ token: string }>("/api/mcp/tokens", { label })).token); t.reload(); }}><KeyRound size={14} />Make a token</Button></div>
        {tok && <div className="mt-3 grid gap-1.5"><p className="text-[12px] text-warn">Shown once. Copy it now.</p><pre className="overflow-auto rounded-[12px] bg-[var(--color-bg-secondary)] p-3 text-[11.5px]">{cfg}</pre><div><Button size="sm" onClick={() => navigator.clipboard?.writeText(cfg)}><Copy size={14} />Copy config</Button></div></div>}
        <ul className="mt-3 grid gap-1.5 text-[12.5px]">{(t.data?.tokens ?? []).map((x) => <li key={x.id} className={cn("flex items-center justify-between gap-2", x.revoked && "text-muted-foreground line-through")}><span>{x.label} · {x.username}</span><span className="flex items-center gap-2 text-muted-foreground">{x.last_used ? `used ${when(x.last_used)}` : "never used"}{!x.revoked && <button className="underline underline-offset-2" onClick={async () => { await send("DELETE", `/api/mcp/tokens/${x.id}`); t.reload(); }}>Revoke</button>}</span></li>)}</ul>
      </Card>
    </div>
  );
}

interface Mini { id: number; slug: string; name: string; intro: string; topics: string[]; max_questions: number; cta: string; status: string; embed: string; go_live: string; stats: { sessions: number; questions: number; leads: number } }
function Minis() {
  const list = useAsync(() => api<{ minis: Mini[] }>("/api/minis").then((r) => r.minis), []);
    const pitch = useIsDemo();
  const [f, setF] = React.useState(pitch ? { name: "Show-rate checker (DEMO)", intro: "Three free questions about getting people to turn up to your calls.", topics: "show rate, webinar, reminder, no-show", max_questions: 3, cta: "Want a hand applying this? Book a free review call." } : { ...{ name: "Show-rate checker (DEMO)", intro: "Three free questions about getting people to turn up to your calls.", topics: "show rate, webinar, reminder, no-show", max_questions: 3, cta: "Want a hand applying this? Book a free review call." }, name: "", intro: "", topics: "" });
  const [err, setErr] = React.useState<unknown>(); const [copied, setCopied] = React.useState("");
  const create = async () => { setErr(undefined); try { await api("/api/minis", { ...f, topics: f.topics.split(",").map((t) => t.trim()).filter(Boolean) }); list.reload(); } catch (e) { setErr(e); } };
  const status = async (m: Mini, s: string) => { try { await api(`/api/minis/${m.id}/status`, { status: s }); list.reload(); } catch (e) { setErr(e); } };
  return (
    <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[380px_minmax(0,1fr)]">
      <Card>
        <CardHeader title="New lead magnet" subtitle="A small public coach on a few topics, with a free-question limit and an opt-in lead form. Runs as a local preview." actions={<GoLive>Publishing needs hosting + approval</GoLive>} />
        <div className="grid gap-3">
          <Field label="Name"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
          <Field label="Intro"><TextArea rows={2} value={f.intro} onChange={(e) => setF({ ...f, intro: e.target.value })} /></Field>
          <Field label="Topics it answers (comma separated)" hint="Anything else is politely declined."><Input value={f.topics} onChange={(e) => setF({ ...f, topics: e.target.value })} /></Field>
          <Field label="Free questions per visitor"><Input type="number" min={1} max={10} value={f.max_questions} onChange={(e) => setF({ ...f, max_questions: Number(e.target.value) || 3 })} /></Field>
          <Field label="Call to action after the last answer"><Input value={f.cta} onChange={(e) => setF({ ...f, cta: e.target.value })} /></Field>
          {err !== undefined && <ErrorBox error={err} />}
          <div><Button variant="primary" size="sm" onClick={create}><Plus size={14} />Create preview</Button></div>
        </div>
      </Card>
      <div className="grid gap-3">
        {list.loading && <Skeleton className="h-32" />}
        {!list.loading && !(list.data ?? []).length && <Empty title="No lead magnets yet" hint="Create one on the left, then open its preview." />}
        {(list.data ?? []).map((m) => (
          <Card key={m.id}>
            <CardHeader title={m.name} subtitle={m.intro} actions={<Badge tone={m.status === "preview" ? "ok" : "neutral"}>{m.status === "preview" ? "Local preview" : "Paused"}</Badge>} />
            <div className="grid gap-3 text-[13px]">
              <div className="flex flex-wrap gap-1.5">{m.topics.map((t) => <Badge key={t}>{t}</Badge>)}</div>
              <div className="grid grid-cols-3 gap-2"><Stat label="Visitors" value={m.stats.sessions} /><Stat label="Questions" value={m.stats.questions} /><Stat label="Leads (opted in)" value={m.stats.leads} /></div>
              <Field label="Embed snippet"><div className="flex gap-2"><Input readOnly value={m.embed} className="font-mono text-[12px]" /><Button size="sm" onClick={async () => {
                try { await navigator.clipboard.writeText(m.embed); setCopied(m.slug); }
                catch { setCopied("failed:" + m.slug); }
              }}><Copy size={14} />{copied === m.slug ? "Copied" : copied === "failed:" + m.slug ? "Select and copy" : "Copy"}</Button></div></Field>
              <div className="flex flex-wrap gap-2">
                {m.status === "preview" && <a className="inline-flex h-8 items-center rounded-[10px] px-3 text-[13px] ring-1 ring-border hover:bg-[var(--color-bg-secondary)]" href={`/mini/${m.slug}`} target="_blank" rel="noreferrer">Open preview</a>}
                <Button size="sm" variant="ghost" onClick={() => status(m, m.status === "preview" ? "paused" : "preview")}>{m.status === "preview" ? "Pause" : "Resume preview"}</Button>
                <Button size="sm" variant="ghost" onClick={() => status(m, "archived")}>Archive</Button>
              </div>
              <p className="text-[12px] text-muted-foreground">Follow-ups to opted-in leads are drafts in the approval queue. Nothing is sent automatically.</p>
            </div>
          </Card>))}
      </div>
    </div>
  );
}

interface Integration { id: string; name: string; group: string; status: string; go_live: string; view: string }
function Integrations() {
  const r = useAsync(() => api<{ integrations: Integration[]; note: string }>("/api/integrations"), []);
  const tone = (s: string): "ok" | "warn" | "neutral" => s.startsWith("built") || s.startsWith("live") || s.startsWith("connected") ? "ok" : s === "blocked" || s.startsWith("needs") ? "warn" : "neutral";
  return (
    <Card>
      <CardHeader title="Integrations" subtitle={r.data?.note ?? "Curated list"} />
      {r.loading && <Skeleton className="h-40" />}
      <div className="overflow-x-auto">
        <table className="w-full min-w-[640px] text-left text-[13px]">
          <thead className="text-[11.5px] uppercase tracking-wide text-muted-foreground"><tr><th className="py-2 pr-3 font-medium">Integration</th><th className="py-2 pr-3 font-medium">Area</th><th className="py-2 pr-3 font-medium">Status here</th><th className="py-2 font-medium">To go live</th></tr></thead>
          <tbody>{(r.data?.integrations ?? []).map((i) => (
            <tr key={i.id} className="border-t border-border"><td className="py-2 pr-3">{i.name}</td><td className="py-2 pr-3 text-muted-foreground">{i.group}</td>
              <td className="py-2 pr-3"><Badge tone={tone(i.status)}>{i.status}</Badge></td><td className="py-2 text-muted-foreground">{i.go_live}</td></tr>))}</tbody>
        </table>
      </div>
    </Card>
  );
}
/* d1 (GA-01): the owner switch for members' platform sending. The box-only master switch must be on too; both default OFF. */
interface PSend { box_on: boolean; owner_on: boolean; configured: boolean; missing: string[]; sender: string; sender_env: string; daily_cap: number; recipient_cap: number; live: boolean; note: string }
function PlatformSend() {
  const r = useAsync(() => api<PSend>("/api/owner/platform-send"), []);
  const [cap, setCap] = React.useState<{ daily_cap: number; recipient_cap: number } | null>(null);
  const [err, setErr] = React.useState<unknown>(); const [busy, setBusy] = React.useState(false);
  React.useEffect(() => { if (r.data) setCap({ daily_cap: r.data.daily_cap, recipient_cap: r.data.recipient_cap }); }, [r.data]);
  if (r.error) return <ErrorBox error={r.error} />;
  if (!r.data || !cap) return <Skeleton className="h-40" />;
  const d = r.data;
  const save = async (body: Record<string, unknown>) => { setBusy(true); setErr(undefined); try { await api("/api/owner/platform-send", body); r.reload(); } catch (e) { setErr(e); } finally { setBusy(false); } };
  return (
    <Card>
      <CardHeader title="Members' email sending" subtitle={d.note} actions={<Badge tone={d.live ? "ok" : "neutral"}>{d.live ? "Live" : "Off"}</Badge>} />
      <div className="grid gap-3 text-[13px]">
        <label className="flex items-center gap-2"><input type="checkbox" checked={d.owner_on} disabled={busy} onChange={(e) => save({ on: e.target.checked })} />Let members' approved emails go out from the platform (owner switch)</label>
        <ul className="grid gap-1 text-[12.5px] text-muted-foreground">
          <li>Server master send switch: <Badge tone={d.box_on ? "ok" : "neutral"}>{d.box_on ? "On" : "Off"}</Badge></li>
          <li>Server mail key: <Badge tone={d.configured ? "ok" : "warn"}>{d.configured ? "Present" : "Not added yet"}</Badge></li>
          <li>Sender address: {d.sender || "not set yet"}</li>
        </ul>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="Daily cap per workspace"><Input type="number" min={1} max={5000} value={cap.daily_cap} onChange={(e) => setCap({ ...cap, daily_cap: Number(e.target.value) })} /></Field>
          <Field label="Per recipient, any 24 hours"><Input type="number" min={1} max={20} value={cap.recipient_cap} onChange={(e) => setCap({ ...cap, recipient_cap: Number(e.target.value) })} /></Field>
        </div>
        <div><Button size="sm" disabled={busy} onClick={() => save(cap)}>Save caps</Button></div>
        {err !== undefined && <ErrorBox error={err} />}
      </div>
    </Card>
  );
}
