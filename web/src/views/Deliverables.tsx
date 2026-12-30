/* Deliverables library: everything Ask the assistant has made, filterable by cycle stage, each one exportable. */
import * as React from "react";
import { ASK_API, ov } from "@/lib/brand";
import { ArrowLeft, FileText, Megaphone, Send } from "lucide-react";
import { api, ApiError, send, type Me } from "@/lib/api";
import { libraryQuery } from "@/lib/viewFormat";
import { hashParams, type Deliverable } from "@/lib/ask";
import { DeliverableDoc } from "@/components/askbar";
import { Badge, Button, Demo, Empty, ErrorBox, PageHeader, Skeleton, useBrand } from "@/components/ui";
import { Input } from "@/components/form";
import { scrub } from "@/lib/scrub";
import { cn } from "@/lib/utils";

interface Item { id: number; skill: string; title: string; request: string; created: number; stage: string; skill_title: string; ai: boolean; queued: number; practice: boolean; demo: number; versions?: { id: number; title: string; created: number; version: number }[] }
interface Lib { client_name?: string; items: Item[]; stages: { key: string; stage: string; title: string }[] }

export default function Deliverables({ go }: { me: Me; go: (k: string) => void }) {
  const brand = useBrand();
  const [hash, setHash] = React.useState(location.hash);
  React.useEffect(() => { const on = () => setHash(location.hash); addEventListener("hashchange", on); return () => removeEventListener("hashchange", on); }, []);
  const id = Number(React.useMemo(() => hashParams().get("id"), [hash]) || 0); // eslint-disable-line react-hooks/exhaustive-deps
  const [skill, setSkill] = React.useState("");
  const [text, setText] = React.useState("");
  const [q, setQ] = React.useState("");
  React.useEffect(() => { const t = setTimeout(() => setQ(text.trim()), 250); return () => clearTimeout(t); }, [text]);
  const [lib, setLib] = React.useState<Lib | null>(null);
  const [err, setErr] = React.useState<unknown>();
  const latest = React.useRef("");
  const params = React.useMemo(() => hashParams(), [hash]);
  const query = libraryQuery(params, skill, q);
  const client = query.get("for_client");
  const key = query.toString();
  const load = React.useCallback(() => {
    latest.current = key;
    setErr(undefined);
    api<Lib>(ASK_API + "/deliverables?" + key).then(
      r => { if (latest.current === key) setLib(r); },
      error => { if (latest.current === key) setErr(error); });
  }, [key]);
  React.useEffect(() => setLib(null), [client]);
  React.useEffect(() => { load(); }, [load]);
  const [doc, setDoc] = React.useState<Deliverable | null>(null);
  const family = lib?.items.find(item => item.id === id || item.versions?.some(v => v.id === id));
  const history = family?.versions?.length ? [family, ...family.versions] : [];
  const [docErr, setDocErr] = React.useState<unknown>();   // QA audit D12: one piece that fails to open never breaks the list behind it
  const loadDoc = React.useCallback(() => { setDoc(null); setDocErr(undefined); if (id) api<Deliverable>(`${ASK_API}/deliverables/${id}`).then(setDoc, setDocErr); }, [id]);
  React.useEffect(() => { loadDoc(); }, [loadDoc]);
  const gone = docErr instanceof ApiError && (docErr.status === 404 || docErr.status === 403);
  const del = async (d: Deliverable) => { if (!confirm(`Delete “${d.title}”? This can't be undone.`)) return; await send("DELETE", `${ASK_API}/deliverables/${d.id}`).catch(setErr); location.hash = "/deliverables"; load(); };

  if (id) return (
    <div>
      <button type="button" onClick={() => { location.hash = "/deliverables"; }} className="mb-8 inline-flex items-center gap-1.5 text-[13px] text-muted-foreground hover:text-foreground"><ArrowLeft size={14} aria-hidden />All deliverables</button>
      {gone ? <Empty title="We can't find that piece of work" hint="It may have been deleted, or the link is wrong. Everything you still have is in your list."
          action={<Button variant="primary" onClick={() => { location.hash = "/deliverables"; }}>See all deliverables</Button>} />
        : docErr !== undefined ? <ErrorBox error={docErr} onRetry={loadDoc} /> : !doc ? <div className="grid gap-3" aria-busy><p role="status" className="text-[14px] text-muted-foreground">Loading your work…</p><Skeleton className="h-10 w-2/3" /><Skeleton className="h-64" /></div> : <DeliverableDoc d={doc} history={history} go={go} onDelete={() => del(doc)} onNew={(nd) => { setDoc(nd); location.hash = `/deliverables?id=${nd.id}`; load(); }} />}
    </div>
  );
  const used = new Set(lib?.items.map((i) => i.skill));
  return (
    <div>
      <PageHeader eyebrow={`Made by ${brand}`} title="Deliverables" subtitle={ov("Everything it's built for you: ads, scripts, funnels, plans, reports. Open one, copy it, take it as Markdown or a PDF and go use it.", "Every ad, script, funnel, plan and report it has built. Open one to copy it, download the Markdown, or save it as a PDF.")}
        actions={<Button variant="primary" onClick={() => go("agent")}>New request</Button>} />
      {client && <p className="mb-4">Viewing work for {lib?.client_name || client} · <a className="underline" href="#/deliverables">Clear client filter</a></p>}
      <label className="mb-4 block max-w-[420px] text-[12.5px] text-muted-foreground">Search your work
        <Input data-testid="deliverables-search" type="search" className="mt-1" value={text} onChange={(e) => setText(e.target.value)} placeholder="A title, or words from what you asked for" maxLength={120} />
      </label>
      {lib && lib.stages.length > 0 && (
        <div role="tablist" aria-label="Filter by stage" className="mb-6 flex flex-wrap gap-1.5">
          {[{ key: "", stage: "All" }, ...lib.stages.filter((s) => used.has(s.key) || s.key === skill)].map((s) => (
            <button key={s.key} role="tab" aria-selected={skill === s.key} onClick={() => setSkill(s.key)}
              className={cn("rounded-full px-3 py-1.5 text-[12.5px] transition-colors", skill === s.key ? "bg-primary text-primary-foreground" : "text-muted-foreground ring-1 ring-[color-mix(in_oklab,var(--foreground)_12%,transparent)] hover:text-foreground")}>{s.stage}</button>))}
        </div>)}
      {err !== undefined ? <ErrorBox error={err} onRetry={load} /> : !lib ? <div className="grid gap-2" aria-busy><p role="status" className="text-[14px] text-muted-foreground">Loading your work…</p>{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-[68px]" />)}</div>
        : !lib.items.length && (q || skill) ? <Empty title="Nothing matches" hint="Try another word, or look in All." action={<Button onClick={() => { setText(""); setQ(""); setSkill(""); }}>Show everything</Button>} />
        : !lib.items.length ? <Empty art title="No deliverables yet" hint={`Ask ${brand} for an ad, a VSL, a funnel or a media-buying plan. Each one lands here, so you can find it later.`}
            action={<Button variant="primary" onClick={() => go("agent")}>Get a first win in 10 minutes</Button>} />
        : <ul className="grid border-t border-rule">
          {lib.items.map((it) => {
            const I = it.practice ? Megaphone : it.queued ? Send : FileText;
            return (
              <li key={it.id} className="border-b border-rule" data-testid="deliverable-row">
                <a href={`#/deliverables?id=${it.id}`} className="group grid grid-cols-[36px_minmax(0,1fr)_auto] items-center gap-4 py-4 transition-colors hover:bg-[color-mix(in_oklab,var(--foreground)_2.5%,transparent)] sm:px-2">
                  <span className="grid h-9 w-9 place-items-center rounded-full bg-signal-soft text-signal"><I size={15} aria-hidden /></span>
                  <span className="min-w-0"><span className="block truncate text-[14.5px] font-medium tracking-[-0.01em] group-hover:text-signal">{scrub(it.title)}</span>
                    <span className="block truncate text-[12.5px] text-muted-foreground">{[it.stage, scrub(it.request) && `“${scrub(it.request)}”`].filter(Boolean).join(" · ")}</span></span>
                  <span className="hidden items-center gap-2 text-[12px] text-muted-foreground sm:flex">
                    {it.queued > 0 && <Badge tone="warn">{it.queued} to approve</Badge>}{it.practice && <Badge>Practice build</Badge>}{it.demo ? <Demo /> : null}
                    <span className="w-[86px] text-right tabular-nums">{new Date(it.created * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short" })}</span></span>
                </a>
                {!!it.versions?.length && <details className="-mt-2 mb-3 ml-[52px] text-[12.5px] text-muted-foreground"><summary className="cursor-pointer hover:text-signal">Current version · {it.versions.length} earlier version{it.versions.length === 1 ? "" : "s"}</summary>
                  <ul className="mt-1 grid gap-1">{it.versions.map((v) => <li key={v.id}><a className="hover:text-signal" href={`#/deliverables?id=${v.id}`}>{scrub(v.title)} · {new Date(v.created * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short" })}</a></li>)}</ul></details>}
              </li>);
          })}
        </ul>}
    </div>
  );
}
