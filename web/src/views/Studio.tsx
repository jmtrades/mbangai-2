import { ClientScope, useClientScope } from "@/components/ClientScope";
import { assistantProse, checkLabels } from "@/lib/scrub";
import { ov } from "@/lib/brand";
/* Studio (22 Oct): seven lines of work end to end. Brief → draft (member outreach: AI when on, else the labelled template, B13) → review (rubric + guardrails) → approval queue.
   Nothing is sent, posted or written to an ad or client account. */
import * as React from "react";
import { ArrowRight, Check, CircleDashed, Clapperboard, FileText, Inbox, Megaphone, MonitorPlay, PackageCheck, Presentation, Send, ShieldCheck, Target, Users } from "lucide-react";
import { api, type Me } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Badge, Button, Card, CardHeader, Demo, ErrorBox, PageHeader, Skeleton, useAsync } from "@/components/ui";
import { Field, Input, TextArea } from "@/components/form";
import { SiteCard, type Site } from "@/components/SiteCard";

interface FieldDef { id: string; label: string; placeholder: string; long: boolean }
interface Domain { id: string; label: string; lane: string; what: string; fields: FieldDef[]; rules: string[] }
interface Cat { domains: Domain[]; defaults: Record<string, string>; recent: { id: number; domain: string; created: number; assets: number }[]; ai: string }
interface Review { score: number; pass_bar: number; rubric: string; passed: boolean; blocked: boolean; failing: { label: string; fix?: string; blocking: boolean }[]; flags: { rule: string; match: string }[]; sources: string[] }
interface Asset { kind: string; title: string; body: string; channel: string; recipient: string; prospect: boolean; client_asset: boolean; review: Review; queue_id: number; queue_status: string; ai?: boolean; template?: boolean; label?: string; reason?: string | null }
interface Result { id: number; domain: string; steps: { key: string; label: string; detail: string }[]; assets: Asset[]; note: string; site?: Site; site_error?: string }
const ICON: Record<string, typeof Send> = { outreach: Send, ads: Megaphone, funnels: FileText, creatives: Clapperboard, webinars: Presentation, training: Users, delivery: PackageCheck };
const STEP_ICON = [FileText, ShieldCheck, Inbox];
interface Next { stage: string | null; rate_pct?: number; domain: string | null; domain_label?: string; why: string; source: string }
interface Kit { runs: { id: number; domain: string; assets: number; passed: number }[]; assets: number; held: number; note: string }

export default function Studio(props: { me: Me; go: (k: string) => void }) {
  const scope = useClientScope();
  return <><ClientScope {...scope} /><StudioPanel key={scope.client} {...props} client={scope.client} /></>;
}

function StudioPanel({ go, client }: { client: string; me: Me; go: (k: string) => void }) {
  const cat = useAsync(() => api<Cat>("/api/studio?client=" + encodeURIComponent(client)));
  const nxt = useAsync(() => api<Next>("/api/studio/next"));
  const [kit, setKit] = React.useState<Kit | null>(null); const [kitBusy, setKitBusy] = React.useState(false);
  const runKit = async () => { setKitBusy(true); setErr(undefined); try { setKit(await api<Kit>("/api/studio/kit", { brief, client })); cat.reload(); } catch (e) { setErr(e); } finally { setKitBusy(false); } };
  const [d, setD] = React.useState("outreach");
  const [brief, setBrief] = React.useState<Record<string, string>>({});
  const [busy, setBusy] = React.useState(false); const [err, setErr] = React.useState<unknown>(); const [res, setRes] = React.useState<Result | null>(null);
  const dom = cat.data?.domains.find((x) => x.id === d);
  React.useEffect(() => { setRes(null); setErr(undefined); }, [d]);
  const run = async () => { setBusy(true); setErr(undefined); try { setRes(await api<Result>(`/api/studio/${d}`, { brief, client })); cat.reload(); } catch (e) { setErr(e); } finally { setBusy(false); } };
  return (
    <div>
      <PageHeader eyebrow="Studio" title="Draft, review, approve" subtitle={ov("Seven lines of work, start to finish. Give it a brief. It writes a draft, checks the copy and drops it in your approval queue. Nothing leaves without you.", "Seven lines of work end to end. Each brief becomes drafts written from your profile; every draft is scored and checked, and everything lands in your approval queue. Nothing is sent from here.")}
        actions={<Button onClick={() => go("queue")}><Inbox size={14} />Approval queue</Button>} />
      {cat.error ? <ErrorBox error={cat.error} /> : !cat.data ? <Skeleton className="h-64" /> : <>
        {nxt.data && <Card className="mb-4 flex flex-wrap items-center justify-between gap-4 p-4">
          <div className="flex min-w-0 items-start gap-3">
            <span className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-[var(--color-bg-secondary)] text-foreground ring-1 ring-border"><Target size={16} aria-hidden /></span>
            <div className="min-w-0"><p className="text-[12px] font-medium text-muted-foreground">Next best action</p>
              <p className="mt-0.5 text-[13.5px] font-medium">{nxt.data.stage ? <>Bottleneck: {nxt.data.stage}{nxt.data.rate_pct != null ? ` (${nxt.data.rate_pct}%)` : ""}</> : "Not enough data yet"}</p>
              <p className="text-[12.5px] text-muted-foreground">{nxt.data.why} <span>From {nxt.data.source}.</span></p></div>
          </div>
          <div className="flex shrink-0 gap-2">
            {nxt.data.domain && nxt.data.domain !== d && <Button size="sm" onClick={() => setD(nxt.data!.domain!)}>Open {nxt.data.domain_label}<ArrowRight size={13} /></Button>}
            <Button size="sm" onClick={runKit} disabled={kitBusy} title="Outreach, ads, funnel, creatives, webinar and client report from one brief">{kitBusy ? "Building…" : "Build the launch kit"}</Button>
          </div>
        </Card>}
        {kit && <Card className="mb-4 p-4"><div className="flex flex-wrap items-center justify-between gap-3"><p className="text-[13px] font-medium">Launch kit: {kit.note}</p><Button size="sm" variant="primary" onClick={() => go("queue")}>Review in the queue<ArrowRight size={13} /></Button></div>
          <ul className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">{kit.runs.map((r) => <li key={r.id} className="border-t border-rule py-2"><p className="text-[12.5px] font-medium">{cat.data!.domains.find((x) => x.id === r.domain)?.label}</p><p className="text-[11.5px] text-muted-foreground tabular-nums">{r.passed}/{r.assets} pass review</p></li>)}</ul></Card>}
        <div role="tablist" aria-label="Line of work" className="mb-8 flex flex-wrap gap-2">
          {cat.data.domains.map((x) => { const I = ICON[x.id] ?? MonitorPlay; const on = x.id === d; return (
            <button key={x.id} role="tab" aria-selected={on} onClick={() => setD(x.id)}
              className={cn("flex min-w-[7.5rem] flex-col items-start gap-2 rounded-[14px] px-3.5 py-3 text-left ring-1 transition-colors", on ? "bg-[var(--color-bg-secondary)] ring-border" : "bg-card ring-border/80 hover:bg-[var(--color-bg-secondary)]")}>
              <I size={16} strokeWidth={1.7} className={on ? "text-foreground" : "text-muted-foreground"} aria-hidden />
              <span className="text-[13px] font-medium">{x.label}</span><span className="text-[11px] text-muted-foreground">{x.lane}</span>
            </button>); })}
        </div>
        {dom && <div className="grid gap-5 lg:grid-cols-[minmax(0,0.95fr)_minmax(0,1.15fr)]">
          <Card>
            <CardHeader title={`${dom.label} brief`} subtitle={dom.what} actions={<Demo title="The pitch demo pre-fills a fictional brief" />} />
            <div className="grid gap-3">
              {dom.fields.map((f) => (
                <Field key={f.id} label={f.label}>
                  {f.long ? <TextArea rows={2} value={brief[f.id] ?? ""} placeholder={cat.data!.defaults[f.id] || f.placeholder} onChange={(e) => setBrief({ ...brief, [f.id]: e.target.value })} />
                    : <Input value={brief[f.id] ?? ""} placeholder={cat.data!.defaults[f.id] || f.placeholder} onChange={(e) => setBrief({ ...brief, [f.id]: e.target.value })} />}
                </Field>))}
            </div>
            <div className="border-l-2 border-rule pl-4 mt-4 py-3">
              <p className="text-[11.5px] font-semibold tracking-[0.04em] text-muted-foreground uppercase">Rules this follows</p>
              <ul className="mt-1.5 grid gap-1">{dom.rules.map((r) => <li key={r} className="flex gap-2 text-[12.5px] leading-[1.45]"><Check size={13} className="mt-0.5 shrink-0 text-ok" aria-hidden />{r}</li>)}</ul>
            </div>
            <div className="mt-4 flex items-center justify-between gap-3">
              <p className="text-[11.5px] text-muted-foreground">Empty fields use the hint shown. {cat.data.ai}.</p>
              <Button variant="primary" onClick={run} disabled={busy} className="shrink-0 whitespace-nowrap">{busy ? "Drafting…" : <>Draft and review<ArrowRight size={14} /></>}</Button>
            </div>
            {err !== undefined && <div className="mt-3"><ErrorBox error={err} /></div>}
          </Card>
          <div className="grid content-start gap-4">
            <Card>
              <ol className="grid gap-3 sm:grid-cols-3" aria-label="Steps">
                {(res?.steps ?? [{ key: "draft", label: "Draft", detail: "From your brief and your profile" }, { key: "review", label: "Review", detail: "Quality checks and guardrails" }, { key: "queue", label: "Approval queue", detail: "Waits for you" }]).map((s, i) => { const I = STEP_ICON[i]; return (
                  <li key={s.key} className="flex gap-2.5">
                    <span className={cn("grid h-8 w-8 shrink-0 place-items-center rounded-full ring-1", res ? "bg-primary text-primary-foreground ring-transparent" : "bg-[var(--color-bg-secondary)] text-muted-foreground ring-border")}>{res ? <I size={14} aria-hidden /> : <CircleDashed size={14} aria-hidden />}</span>
                    <div className="min-w-0"><p className="text-[13px] font-medium">{s.label}</p><p className="text-[12px] leading-[1.4] text-muted-foreground">{s.detail}</p></div>
                  </li>); })}
              </ol>
            </Card>
            {busy && <Card><Skeleton className="mb-2 h-5 w-1/2" /><Skeleton className="h-24" /></Card>}
            {res && <>
              <p className="px-1 text-[12.5px] text-muted-foreground">{res.note}</p>
              {res.site && <SiteCard site={res.site} label="Form entries stay in your workspace; nothing is emailed or sent." />}
              {res.site_error && <p className="px-1 text-[12.5px] text-warn">{res.site_error}</p>}
              {res.assets.map((a) => <AssetCard key={a.queue_id} a={a} />)}
            </>}
            {!res && !busy && <RecentRuns cat={cat.data} />}
          </div>
        </div>}
      </>}
    </div>
  );
}

function AssetCard({ a }: { a: Asset }) {
  const held = a.queue_status === "blocked_guardrail";
  return (
    <Card>
      <CardHeader title={a.title} subtitle={`${a.kind} · ${a.prospect ? "prospect-facing: no price" : a.client_asset ? "client asset" : "internal"}${a.recipient && a.recipient !== "-" ? ` · for ${a.recipient}` : ""}`}
        actions={<>{a.template ? <Badge tone="neutral">Standard draft</Badge> : a.ai ? <Badge tone="neutral">Written with AI</Badge> : null}<Badge tone={a.review.passed ? "ok" : a.review.blocked ? "bad" : "warn"}>{a.review.rubric} · {a.review.score}/100</Badge><Badge tone={held ? "bad" : "neutral"}>{held ? "Held until edited" : `Queue #${a.queue_id}`}</Badge></>} />
      {a.template && <p className="mb-2 text-[12.5px] text-muted-foreground">{assistantProse((a.label || "").replace(/^Built-in template\b/i, "Standard draft"))}{a.reason ? `: ${a.reason}.` : "."}</p>}
      <pre className="max-h-[320px] overflow-auto rounded-[12px] bg-[var(--color-bg-secondary)] p-3.5 font-sans text-[13px] leading-[1.6] whitespace-pre-wrap">{a.body}</pre>
      {(a.review.failing.length > 0 || a.review.flags.length > 0) && <ul className="mt-3 grid gap-1.5">
        {a.review.flags.map((f, i) => <li key={`f${i}`} className="text-[12.5px] text-bad">Guardrail: {f.rule} (“{f.match}”)</li>)}
        {a.review.failing.map((f, i) => <li key={`r${i}`} className={cn("text-[12.5px]", f.blocking ? "text-bad" : "text-warn")}>{f.label}{f.fix ? ` · ${f.fix}` : ""}</li>)}
      </ul>}
      {a.review.sources.length > 0 && <p className="mt-3 text-[11.5px] text-muted-foreground">Checked against: {checkLabels(a.review.sources).join(" · ")}</p>}
    </Card>
  );
}

function RecentRuns({ cat }: { cat: Cat }) {
  return (
    <Card>
      <CardHeader title="Recent Studio runs" subtitle="Each run's drafts are in the approval queue." />
      {cat.recent.length ? <ul className="divide-y divide-border">{cat.recent.slice(0, 8).map((r) => (
        <li key={r.id} className="flex items-center justify-between py-2 text-[13px]"><span>{cat.domains.find((x) => x.id === r.domain)?.label ?? r.domain}</span><span className="text-[12px] text-muted-foreground tabular-nums">{r.assets} drafts · {new Date(r.created * 1000).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}</span></li>))}</ul>
        : <p className="text-[13px] text-muted-foreground">No runs yet. Pick a line of work, fill the brief and press Draft and review.</p>}
    </Card>
  );
}
