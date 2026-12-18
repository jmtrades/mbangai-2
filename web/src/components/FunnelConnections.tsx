import { PageComposer } from "./PageComposer";
import * as React from "react";
import { ArrowUpRight, ChevronDown, Copy, Globe2, ScanSearch, RefreshCw, Send } from "lucide-react";
import { api } from "@/lib/api";
import { ASK_API } from "@/lib/brand";
import { cn } from "@/lib/utils";

type Dns = { type: string; host: string; value: string; ttl: number; note?: string };
type Domain = {
  domain: string; slug: string; state: string; status: string; hostname?: string;
  awaiting_owner?: boolean; records: Dns[]; retry: boolean; card?: { hash: string; summary: string };
};
type Domains = { domains: Domain[]; limit: number | null; builtin: {available: boolean}; netlify: {available: boolean} };
type Contact = { event: string; name: string; email: string; proof: string; destination?: string; state: string; created: number };
type Delivery = {
  kind: string; revision: string; destination: string; ready: boolean; leads: Contact[]; next: number | null;
  providers: {id: string; name: string; connector: string}[];
};

const field = "mt-1.5 min-h-11 w-full min-w-0 rounded-xl border border-border bg-background px-3 py-2 text-[16px] text-foreground";
const btn = "inline-flex min-h-10 max-w-full items-center justify-center gap-2 rounded-xl border border-border px-3 py-2 font-medium hover:bg-muted disabled:opacity-50";
const primary = cn(btn, "border-transparent bg-foreground text-background hover:bg-foreground/85");
const panel = "space-y-3 rounded-2xl border border-border bg-background p-3 sm:p-4";
const row = "flex flex-wrap items-center gap-2";
const link = "inline-flex items-center gap-1 font-medium underline underline-offset-4";
const muted = "text-[12.5px] leading-relaxed text-muted-foreground";
const domainBase = ASK_API + "/custom-domains";

function RecordValue({ value }: {value: string}) {
  const [message, setMessage] = React.useState("Copy");
  return <div className={cn(row, "justify-between")}>
    <code className="min-w-0 select-all [overflow-wrap:anywhere]">{value}</code>
    <button type="button" className={btn} onClick={async () => {
      try { await navigator.clipboard.writeText(value); setMessage("Copied"); }
      catch { setMessage("Select the value to copy"); }
    }}><Copy size={13}/>{message}</button>
  </div>;
}

function useTask() {
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState("");
  const locked = React.useRef(false);
  const run = React.useCallback(async (fn: () => Promise<void>) => {
    if (locked.current) return;
    locked.current = true;
    setBusy(true);
    setError("");
    try { await fn(); }
    catch (err) { setError(err instanceof Error ? err.message : "Could not load the latest status. Please refresh."); }
    finally { setBusy(false); locked.current = false; }
  }, []);
  return { busy, run, error };
}

function DomainPanel({ slug, live }: {slug: string; live: boolean}) {
  const [list, setList] = React.useState<Domains>();
  const [domain, setDomain] = React.useState("");
  const [path, setPath] = React.useState("builtin");
  const [host, setHost] = React.useState("apex");
  const { busy, error, run } = useTask();
  const reload = React.useCallback(async () => {
    const data = await api<Domains>(domainBase);
    setList(data);
    if (!data.builtin.available && data.netlify.available) setPath("netlify");
  }, []);
  React.useEffect(() => { void run(reload); }, [reload, run]);
  const change = (d: Domain, op: string, body: object = {}) => run(async () => {
    await api(domainBase + "/" + encodeURIComponent(d.domain) + "/" + op, body);
    await reload();
  });
  const active = list?.domains.filter(d => d.state !== "removed") ?? [];
  const limit = list && list.limit !== null && active.length >= list.limit;
  return <div className="space-y-3">
    <div className={cn(row, "justify-between")}><b>Your domain</b>
      <button className={btn} type="button" disabled={busy} onClick={() => run(reload)}><RefreshCw size={13}/> Refresh</button>
    </div>
    {error && <p role="alert">{error}</p>}
    {!live && <p className={muted}>You can prepare DNS now. Visitors can open this page once you publish and the domain is verified.</p>}
    {active.filter(d => d.slug === slug).map(d => <div className={panel} key={d.domain}>
      <b>{d.domain}</b>
      <p role="status">{d.status}</p>
      {d.card ? <>
        <p>{d.card.summary}</p>
        <div className={row}>{[true, false].map(yes => <button key={String(yes)} type="button" className={yes ? primary : btn}
          disabled={busy} onClick={() => change(d, "approve", {hash: d.card?.hash, yes})}>{yes ? "Approve change" : "Cancel"}</button>)}</div>
      </> : <>
        {d.awaiting_owner && <p className={muted}>Our hosting team still needs to add this hostname. You can update your DNS while you wait.</p>}
        {d.records?.length > 0 && <details open={d.state !== "live"}>
          <summary className="cursor-pointer font-medium">DNS records for your registrar</summary>
          <p className={muted}>Keep your email records. Check for an existing site on the same host before changing anything.</p>
          {d.records.map(r => <div key={r.type + r.host} className="mt-2 space-y-1 border-t border-border pt-2">
            <b>{r.type} · {r.host}</b> · TTL {r.ttl}s
            <RecordValue key={r.value} value={r.value}/>
            {r.note && <p className={muted}>{r.note}</p>}
          </div>)}
        </details>}
        <div className={row}>
          {live && d.state === "live" && <a className={link} href={"https://" + (d.hostname || d.domain)} rel="noreferrer" target="_blank">Open site <ArrowUpRight size={14}/></a>}
          {d.retry && <button type="button" className={btn} disabled={busy} onClick={() => change(d, "retry")}>Retry verification</button>}
          <button type="button" className={btn} disabled={busy} onClick={() => change(d, "remove")}>Review removal</button>
        </div>
      </>}
    </div>)}
    {list && (limit ? <p className={muted}>Your current plan has no more domain slots. Your included link stays available.</p>
      : list.builtin.available || list.netlify.available ? <div className={panel}>
        <label className="block font-medium">Domain you own
          <input className={field} autoCapitalize="none" autoComplete="off" spellCheck={false} inputMode="url" maxLength={253}
            placeholder="join.example.com" value={domain} onChange={e => setDomain(e.target.value)} />
        </label>
        <p className={muted}>Already have a website? Use a subdomain like join.example.com to keep it in place.</p>
        <label className="block">Hosting
          <select className={field} value={path} onChange={e => setPath(e.target.value)}>
            {list.builtin.available && <option value="builtin">Built-in hosting</option>}
            {list.netlify.available && <option value="netlify">Your Netlify account</option>}
          </select>
        </label>
        <label className="block">Preferred address for a root domain
          <select className={field} value={host} onChange={e => setHost(e.target.value)}>
            <option value="apex">example.com</option><option value="www">www.example.com</option>
          </select>
        </label>
        <button type="button" className={primary} disabled={!domain.trim() || busy} onClick={() => run(async () => {
          await api(ASK_API + "/sites/" + slug + "/domain", { domain: domain.trim(), path, primary: host });
          setDomain(""); await reload();
        })}>Review domain</button>
      </div> : <p>Hosting needs setup. <a href="#/connections?q=netlify" className={link}>Check Netlify</a></p>)}
  </div>;
}

const states: Record<string, string> = {
  review: "In workspace", awaiting: "Waiting for approval", running: "Processing", sending: "Sending",
  accepted: "Webhook accepted", done: "CRM action complete", unknown: "Unconfirmed. Check the destination before taking further action.",
  unreachable: "Could not connect. Safe to retry.", rejected: "Webhook declined. Check the receiving workflow.",
  blocked: "Blocked. Review connection and approval settings.", failed: "Action failed. Check the approval queue.",
  expired: "Approval expired", denied: "Declined", cancelled: "Cancelled",
};

function CrmPanel({ slug }: {slug: string}) {
  const base = ASK_API + "/sites/" + slug + "/delivery";
  const [info, setInfo] = React.useState<Delivery>();
  const [kind, setKind] = React.useState("local");
  const [url, setUrl] = React.useState("");
  const [review, setReview] = React.useState("");
  const { busy, error, run } = useTask();
  const send = React.useCallback((suffix = "", data?: object) => run(async () => {
    setReview("");
    const result = await api<Delivery>(base + suffix, data);
    setInfo(result); setKind(result.kind); setUrl("");
  }), [base, run]);
  React.useEffect(() => { void send(); }, [send]);
  const selected = info?.providers.find(p => p.id === kind);
  const unchanged = info?.kind === kind && !url.trim();
  return <div className="space-y-3">
    <div className={cn(row, "justify-between")}><b>Lead delivery</b>
      <button type="button" className={btn} disabled={busy} onClick={() => send()}><RefreshCw size={13}/> Refresh</button>
    </div>
    {error && <p role="alert">{error}</p>}
    {info && <>
      <p className={muted}>New contacts stay in <a className={link} href="#/leads">Leads</a>. The workspace owner reviews each transfer. No automatic exports.</p>
      <div className={panel}>
        <p role="status"><b>{info.destination || "Workspace only"}</b>
          {info.kind !== "local" && (info.ready ? " · Ready for review" : " · Needs verification")}</p>
        <label className="block">Destination
          <select className={field} value={kind} onChange={e => {setKind(e.target.value); setUrl(""); setReview("");}}>
            <option value="local">Workspace only</option>
            {info.providers.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
            <option value="webhook">Other CRM via webhook</option>
          </select>
        </label>
        {selected && <p>Connect, test and enable Live first. <a className={link} href={"#/connections?q=" + encodeURIComponent(selected.connector)}>Open Connections</a></p>}
        {kind === "webhook" && <>
          <label className="block">{info.kind === "webhook" ? "Replace HTTPS webhook" : "HTTPS webhook"}
            <input type="password" className={field} autoComplete="new-password" placeholder="https://…" value={url} maxLength={2048}
              onChange={e => {setUrl(e.target.value); setReview("");}}/>
          </label>
          <p className={muted}>Use a private receiving URL from your CRM, Make or Zapier. Map the JSON fields name, email, slug and id. Filter for funnel.lead before creating contacts. A successful response confirms receipt only.</p>
        </>}
        <div className={row}>
          {(!unchanged || (!!selected && !info.ready)) && <button type="button" className={primary} disabled={busy || (kind === "webhook" && !url.trim())}
            onClick={() => send("", {kind, revision: info.revision, ...(kind === "webhook" ? {url} : {})})}>Save destination</button>}
          {unchanged && kind === "webhook" && <>
            <p className={muted}>The test posts a funnel.test event with test@example.invalid. It may trigger your workflow.</p>
            <button type="button" className={btn} disabled={busy} onClick={() => send("/test", {revision: info.revision, confirm: true})}>Send test event</button>
          </>}
        </div>
      </div>
      <b className="block">Contacts from this funnel</b>
      {!info.leads.length && <p className={muted}>New submissions with an email address will appear here after publication.</p>}
      {info.leads.map(l => <div key={l.event} className={panel}>
        <div><b>{l.name || "New contact"}</b><p>{l.email}</p><p className={muted}>{new Date(l.created * 1000).toLocaleString()}</p></div>
        <p role="status">{l.destination && l.destination + " · "}{states[l.state] || "Check action status"}</p>
        {l.state === "awaiting" && <a className={link} href="#/queue">Open approval queue</a>}
        {info.ready && unchanged && ["review","unreachable"].includes(l.state) && (review === l.event ? <>
          <p>Send this name and email to <b>{info.destination}</b>{kind === "webhook" ? " with the funnel and event IDs" : " to create or update a contact"}? Confirm you have permission. The destination may run its own automations.</p>
          <div className={row}>
            <button type="button" className={primary} disabled={busy} onClick={() => send("/" + l.event + "/send", {proof: l.proof, revision: info.revision, confirm: true})}>Confirm transfer</button>
            <button type="button" className={btn} onClick={() => setReview("")}>Cancel</button>
          </div>
        </> : <button type="button" className={btn} disabled={busy} onClick={() => setReview(l.event)}>Review transfer</button>)}
      </div>)}
      {info.next && <button type="button" className={btn} disabled={busy} onClick={() => send("?before=" + info.next)}>Older contacts</button>}
    </>}
  </div>;
}

type Study = {
  status: string; language?: string; region?: string; layout?: string; at?: number;
  sources: {host: string; url: string; signals: string[]; reference: boolean}[];
};
function ResearchPanel({slug}: {slug: string}) {
  const [report, setReport] = React.useState<Study>();
  const {error, run} = useTask();
  React.useEffect(() => {
    void run(async () => setReport(await api<Study>(ASK_API + "/sites/" + slug + "/research")));
  }, [slug, run]);
  if (error) return <p role="alert">{error}</p>;
  if (!report) return <p role="status">Loading research…</p>;
  return <div className={panel}>
    <b>Research for this build</b>
    {(report.region || report.language) && <p>Target audience · {[report.region, report.language?.toUpperCase()].filter(Boolean).join(" · ")}</p>}
    {report.layout && <p className="capitalize">{report.layout} layout</p>}
    {report.sources.length ? <>
      <p className={muted}>Public pages reviewed {report.at && new Date(report.at * 1000).toLocaleDateString()}. These features describe the pages. Their conversion rates are unknown.</p>
      {report.sources.map(s => <div key={s.url}>
        <a className={link} target="_blank" rel="noreferrer" href={s.url}>{s.host}<ArrowUpRight size={13}/></a>
        {s.reference && " · Your reference"}
        <p className={muted}>{s.signals.join(" → ")}</p>
      </div>)}
    </> : <p>{report.status === "off" ? "Web research was off for this build." : report.status === "needs_niche"
      ? "Add an industry to the client profile or include a public reference link in your next brief."
      : "No public pages could be verified for this build. Only the brief and available workspace material were used."}</p>}
  </div>;
}

export function FunnelConnections({ slug, live, landing, onSave }: {slug: string; live: boolean; landing?: boolean; onSave?: () => void}) {
  const [tab, setTab] = React.useState<"domain" | "crm" | "research" | null>(null);
  return <div className="min-w-0 border-t border-border/70 px-4 py-3 text-[13px] leading-normal [overflow-wrap:anywhere] sm:px-5">
    <div className={row}>
      {landing && <PageComposer slug={slug} onSave={onSave}/>}
      {(["domain","crm","research"] as const).map(t => <button key={t} type="button" className={cn(btn, tab === t && "bg-muted")}
        aria-expanded={tab === t} onClick={() => setTab(tab === t ? null : t)}>
        {t === "domain" ? <Globe2 size={15}/> : t === "crm" ? <Send size={15}/> : <ScanSearch size={15}/>}{t === "domain" ? "Custom domain" : t === "crm" ? "CRM delivery" : "Research"}
        <ChevronDown size={14} className={cn(tab === t && "rotate-180")}/>
      </button>)}
    </div>
    {tab && <div key={slug} className="mt-4">{tab === "domain" ? <DomainPanel slug={slug} live={live}/> : tab === "crm" ? <CrmPanel slug={slug}/> : <ResearchPanel slug={slug}/>}</div>}
  </div>;
}
