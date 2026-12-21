import { watchCreatives } from "@/lib/watchCreatives";
import { ASK_API } from "@/lib/brand";
import { SiteCard } from "@/components/SiteCard";
/* One-click full build (Webinar / Make ads / Fulfilment): starts the ask API with a fixed skill, streams the run's notes as each part
   lands, then shows the finished deliverable inline with its downloads. Never a blank screen: every state has a visible message. */
import * as React from "react";
import { CheckCircle2, Download, Loader2 } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { creditsChanged } from "@/lib/credits";
import { Badge, Button, Card, CardHeader, WorkspaceContext } from "@/components/ui";
import { Md, NeedsInput } from "@/components/agent";
import type { Deliverable } from "@/lib/ask";
import { Customise, FallbackNotice } from "@/components/Customise";
import { DeckDesign } from "@/components/DeckDesign";

interface RunD { id: number; status: string; started: number; finished?: number; trace: { plan: { step: string; status: string }[]; notes: string[] } | null;
  output: { deliverables?: { id: number; title: string }[]; error?: string } | null }
interface AdItem { angle: string; name: string; placement: string; aspect: string; hook: string; headline?: string; cta?: string; image_prompt: string; kind?: string }
interface Job { id: string; kind: string; status: string; stage?: string; progress?: number; message?: string; url?: string }
const LIVE = ["queued", "generating", "checking"];
const SOFT = "Generation isn't available right now. The brief and prompt are ready above; try again in a minute.";

export function BuildPanel({ skill, title, button, hint, defaultText, extra, onDone, match, client }: { client?: string; match?: string; skill: string; title: string; button: string; hint: string; defaultText: string; extra?: (d: Deliverable) => React.ReactNode; onDone?: (d: Deliverable) => void }) {
  const [draft, setDraft] = React.useState<string | null>(null);
  const text = draft ?? defaultText;
  const [run, setRun] = React.useState<RunD | null>(null);
  const [doc, setDoc] = React.useState<Deliverable | null>(null);
  const [msg, setMsg] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  const [now, setNow] = React.useState(Date.now());
  const [pending, setPending] = React.useState<number | null>(null);
  const active = React.useRef<AbortController | null>(null);
  const restoring = React.useRef<AbortController | null>(null);
  React.useEffect(() => { if (!busy) return; const t = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t); }, [busy]);
  React.useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    restoring.current = controller;
    setDoc(null); setRun(null); setDraft(null); setBusy(false); setMsg(null); setPending(null);
    const timer = setTimeout(() => controller.abort(), 12000);
    const query = new URLSearchParams({ skill });
    if (client !== undefined) query.set("for_client", client);
    void api<{ items: { id: number; request?: string; title?: string }[] }>(`${ASK_API}/deliverables?${query}`, undefined, undefined, signal).then(async r => {
      const m = match?.toLowerCase();
      const it = m ? r.items.find(x => `${x.request ?? ""} ${x.title ?? ""}`.toLowerCase().includes(m)) : r.items[0];
      if (!it || signal.aborted) return;
      const saved = await api<Deliverable>(`${ASK_API}/deliverables/${it.id}`, undefined, undefined, signal);
      if (!signal.aborted) setDoc(saved);
    }).catch(() => null).finally(() => clearTimeout(timer));
    return () => {
      clearTimeout(timer); controller.abort();
      active.current?.abort(); active.current = null;
    };
  }, [skill, match, client]);

  const go = async () => {
    if (active.current) return;
    restoring.current?.abort();
    const controller = new AbortController();
    active.current = controller;
    const { signal } = controller;
    setBusy(true); setMsg(null); setRun(null);
    let runId = pending;
    let timeout: ReturnType<typeof setTimeout> | undefined;
    const request = async <T,>(url: string, body?: unknown) => {
      timeout = setTimeout(() => controller.abort(), body ? 60000 : 15000);
      try { return await api<T>(url, body, undefined, signal); }
      finally { clearTimeout(timeout); }
    };
    try {
      if (!runId) {
        const started = await request<{ run_id: number }>(`${ASK_API}/ask`, { text: text.trim() || defaultText, skills: [skill], for_client: client });
        if (signal.aborted) return;
        runId = started.run_id;
        if (!runId) throw new Error("We couldn't confirm the build. Check Deliverables before starting again.");
        setPending(runId);
      }
      let misses = 0;
      const until = Date.now() + 10 * 60 * 1000;
      while (!signal.aborted && Date.now() < until) {
        await new Promise(z => setTimeout(z, 900 * (1 + misses)));
        if (signal.aborted) return;
        let r: RunD;
        try {
          r = await request<RunD>(`/api/runs/${runId}`);
          misses = 0;
        } catch (error) {
          if (signal.aborted || (error instanceof ApiError && error.status >= 400 && error.status < 500) || ++misses >= 3) throw error;
          continue;
        }
        if (signal.aborted) return;
        setRun(r);
        if (r.status === "running" || r.status === "queued") continue;
        const id = r.output?.deliverables?.[0]?.id;
        if (id) {
          const d = await request<Deliverable>(`${ASK_API}/deliverables/${id}`);
          if (signal.aborted) return;
          setDoc(d); onDone?.(d);
        } else {
          setMsg("The build ended without a new document. Your previous work is still saved.");
        }
        setPending(null);
        return;
      }
      if (!signal.aborted) setMsg("This build is taking longer than usual. You can check it again without starting over.");
    } catch (error) {
      if (active.current !== controller) return;
      if (error instanceof ApiError && [401, 403, 404].includes(error.status)) {
        setPending(null);
        setMsg("This build isn’t available in the current workspace. Check your sign-in and the selected client.");
      } else if (runId) {
        setMsg("We couldn’t confirm that this build finished. Check progress to resume without starting another build.");
      } else {
        setMsg(error instanceof Error ? error.message : "We couldn't confirm the build. Check Deliverables before trying again.");
      }
    } finally {
      if (active.current === controller) {
        active.current = null;
        setBusy(false); creditsChanged();
      }
    }
  };
  const notes = run?.trace?.notes ?? []; const plan = run?.trace?.plan ?? [];
  const secs = run ? ((busy ? now / 1000 : run.finished ?? now / 1000) - run.started) : 0;
  const m = (doc?.meta ?? {}) as Record<string, any>;  // eslint-disable-line @typescript-eslint/no-explicit-any
  return (
    <div className="grid gap-4">
      <Card>
        <CardHeader title={title} subtitle={hint} />
        <textarea aria-label="What to build" rows={client ? 5 : 2} value={text} onChange={(e) => setDraft(e.target.value)} className="w-full rounded-[10px] bg-card p-2.5 text-[13.5px] ring-1 ring-border outline-none focus-visible:ring-2 focus-visible:ring-ring" />
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <Button variant="primary" disabled={busy} onClick={go}>{busy ? <><Loader2 size={14} className="mr-1.5 animate-spin" />Building… {secs.toFixed(0)}s</> : pending ? "Check progress" : button}</Button>
          <span className="text-[12px] text-muted-foreground">Drafts only. Nothing is sent or published.</span>
        </div>
        {msg && <p role="status" className="mt-3 rounded-md border border-amber-300 bg-amber-50 p-2 text-[13px] text-amber-900">{msg}</p>}
        {run && busy && <ul className="mt-4 grid gap-1.5 text-[12.5px]" aria-live="polite">
          {plan.map((p, i) => <li key={`p${i}`} className="flex items-center gap-2">{p.status === "done" ? <CheckCircle2 size={13} className="text-[var(--ok,#16a34a)]" /> : p.status === "doing" ? <Loader2 size={13} className="animate-spin text-signal" /> : <span className="inline-block h-[13px] w-[13px] rounded-full border border-border" />}<span className={p.status === "todo" ? "text-muted-foreground" : ""}>{p.step}</span></li>)}
          {notes.map((n, i) => <li key={`n${i}`} className="pl-5 text-muted-foreground">· {n}</li>)}
        </ul>}
      </Card>
      {doc && <Card>
        <CardHeader title={doc.title} subtitle={`${doc.skill_title} · ${new Date(doc.created * 1000).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" })}${m.seconds ? ` · built in ${Math.round(m.seconds)}s` : ""}`}
          actions={<Badge tone={m.ai === false ? "warn" : "ok"}>{m.ai === false ? "Built-in version (no AI, no credits)" : m.full_build ? "Full build" : m.version ? `Version ${m.version}` : "Draft"}</Badge>} />
        <div className="mb-4 flex flex-wrap gap-2 text-[12.5px]">
          {m.deck?.pptx && <a className="inline-flex items-center gap-1.5 rounded-[8px] bg-foreground px-3 py-1.5 font-medium text-background" href={`${ASK_API}/deliverables/${doc.id}/deck.pptx`}><Download size={13} />Slides (.pptx, {m.deck.slides})</a>}
          {m.deck?.pdf && <a className="inline-flex items-center gap-1.5 rounded-[8px] px-3 py-1.5 ring-1 ring-border" href={`${ASK_API}/deliverables/${doc.id}/deck.pdf`}><Download size={13} />Slides (.pdf)</a>}
          {m.deck?.html && <a className="inline-flex items-center gap-1.5 rounded-[8px] px-3 py-1.5 ring-1 ring-border" target="_blank" rel="noreferrer" href={`${ASK_API}/deliverables/${doc.id}/deck.html`}>View slides in browser</a>}
          <a className="inline-flex items-center gap-1.5 rounded-[8px] px-3 py-1.5 ring-1 ring-border" href={`${ASK_API}/deliverables/${doc.id}/md`}><Download size={13} />Markdown</a>
          <a className="inline-flex items-center gap-1.5 rounded-[8px] px-3 py-1.5 ring-1 ring-border" href={`${ASK_API}/deliverables/${doc.id}/docx`}><Download size={13} />Word</a>
          <a className="inline-flex items-center gap-1.5 rounded-[8px] px-3 py-1.5 ring-1 ring-border" target="_blank" rel="noreferrer" href={`${ASK_API}/deliverables/${doc.id}/print`}>Print / PDF</a>
        </div>
        {m.deck?.design && <div className="mb-4"><DeckDesign id={doc.id} /></div>}
        {doc.site && <div className="mb-4"><SiteCard site={doc.site} /></div>}
        <div className="mb-4 grid gap-3"><FallbackNotice d={doc} /><Customise d={doc} onNew={(nd) => { setDoc(nd); onDone?.(nd); }} /></div>
        {extra?.(doc)}
        <div className="mb-3"><NeedsInput text={doc.markdown} items={(doc as { meta?: { needs_input?: string[] } }).meta?.needs_input} flagged={((doc as { meta?: { claims_flagged?: string[] } }).meta?.claims_flagged || []).length} /></div>
        <div className="max-h-[1400px] overflow-y-auto pr-1"><Md text={doc.markdown} /></div>
      </Card>}
    </div>
  );
}

/** Ad package cards: one per finished ad, each with its own "Generate image" / "Generate video" (Higgsfield via the in-app generator). */
export function AdCards({ did, client }: { did: number; client?: string }) {
  const [items, setItems] = React.useState<AdItem[] | null>(null); const [jobs, setJobs] = React.useState<Record<number, Job>>({});
  const [configured, setConfigured] = React.useState<boolean | null>(null);
  React.useEffect(() => { api<{ items: AdItem[] }>(`${ASK_API}/deliverables/${did}/ads`).then((r) => setItems(r.items)).catch(() => setItems([])); }, [did]);
  React.useEffect(() => { api<{ configured: boolean }>(`${ASK_API}/creatives/live`).then((r) => setConfigured(r.configured)).catch(() => setConfigured(null)); }, []);
  React.useEffect(() => watchCreatives(Object.values(jobs), updates => {
    setJobs(cur => Object.fromEntries(Object.entries(cur).map(([key, job]) => [key, updates.get(job) ?? job])));
  }), [jobs]);
  const ws = React.useContext(WorkspaceContext); const [copied, setCopied] = React.useState<number | null>(null);
  if (!items?.length) return null;
  const gen = async (i: number, a: AdItem) => {
    const kind = a.kind === "video" ? "video" : "image"; const aspect = kind === "video" ? "9:16" : (["1:1", "9:16", "16:9"].includes(a.aspect) ? a.aspect : a.aspect === "4:5" ? "1:1" : "16:9");
    setJobs((c) => ({ ...c, [i]: { id: "", kind, status: "queued", stage: "Starting…" } }));
    try { const j = await api<Job>(`${ASK_API}/creatives/generate`, { kind, aspect, for_client: client, prompt: `${a.image_prompt}${a.headline ? ` On-image headline: "${a.headline}".` : ""}` }); setJobs((c) => ({ ...c, [i]: j })); }
    catch (e) { setJobs((c) => ({ ...c, [i]: { id: "", kind, status: "failed", message: e instanceof Error && e.message ? e.message : SOFT } })); }
  };
  return (
    <div className="mb-5">
      <p className="mb-2 text-[12.5px] font-medium">Creatives · {items.length} {ws ? <span className="font-normal text-muted-foreground">briefs with image prompts. Copy a prompt into your design or image tool.</span> : "ready to generate"} {!ws && configured === false && <span className="font-normal text-muted-foreground">(professional image/video renders aren't switched on; the briefs and prompts are ready)</span>}</p>
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {items.map((a, i) => { const j = jobs[i]; return (
          <div key={i} className="rounded-[12px] p-3 text-[12.5px] ring-1 ring-border">
            <div className="flex flex-wrap items-center gap-1.5"><Badge tone="neutral">{a.kind === "video" ? "Video" : "Image"} · {a.aspect}</Badge><span className="text-muted-foreground">{a.placement}</span></div>
            <p className="mt-2 font-medium">{a.hook || a.name}</p>
            {a.headline && <p className="mt-1 text-muted-foreground">Headline: {a.headline}{a.cta ? ` · ${a.cta}` : ""}</p>}
            <p className="mt-1 line-clamp-3 text-[11.5px] text-muted-foreground">{a.image_prompt}</p>
            <div className="mt-2">
              {ws ? <Button size="sm" variant="default" onClick={() => { void navigator.clipboard?.writeText(`${a.image_prompt}${a.headline ? ` On-image headline: "${a.headline}".` : ""}`).then(() => setCopied(i)).catch(() => setCopied(null)); }}>{copied === i ? "Prompt copied" : "Copy prompt"}</Button>
                : !j ? <Button size="sm" onClick={() => gen(i, a)}>Generate {a.kind === "video" ? "video" : "image"}</Button>
                : LIVE.includes(j.status) ? <p className="flex items-center gap-1.5 text-signal"><Loader2 size={13} className="animate-spin" />Generating… {j.stage ?? ""}{j.kind === "video" ? " (videos take a few minutes)" : ""}</p>
                : j.status === "done" && j.url ? (j.kind === "video" ? <video src={j.url} controls className="w-full rounded" /> : <img src={j.url} alt={a.hook} className="w-full rounded" />)
                : <><p className="text-amber-800">{j.message || SOFT}</p>{j.status !== "unconfirmed" && <button className="mt-1 underline" onClick={() => gen(i, a)}>Try again</button>}</>}
            </div>
          </div>); })}
      </div>
    </div>
  );
}
