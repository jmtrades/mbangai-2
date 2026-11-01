import { ov } from "@/lib/brand";
/* Ask the assistant: one request in, a plan with live steps, real deliverables out (saved to the library, exportable). */
import * as React from "react";
import { ASK_API } from "@/lib/brand";
import { ArrowRight, CheckCircle2, Circle, Loader2, XCircle } from "lucide-react";
import { api, runAgent, type Me, type RunDetail } from "@/lib/api";
import { hashParams, loadCaps, type AskOut, type Capability, type Deliverable } from "@/lib/ask";
import { AskHero, DeliverableDoc } from "@/components/askbar";
import { Badge, Button, Demo, ErrorBox, Skeleton, useBrand } from "@/components/ui";
import { cn } from "@/lib/utils";

type Step = { step: string; status: string };
type Recent = { id: number; title: string; stage: string; created: number; demo?: number };

export default function Ask({ me, go }: { me: Me; go: (k: string) => void }) {
  const brand = useBrand();
  const [hash, setHash] = React.useState(location.hash);
  React.useEffect(() => { const on = () => setHash(location.hash); addEventListener("hashchange", on); return () => removeEventListener("hashchange", on); }, []);
  const p = React.useMemo(() => hashParams(), [hash]); // eslint-disable-line react-hooks/exhaustive-deps
  const q = p.get("q") ?? ""; const t = p.get("t") ?? "";
  const [steps, setSteps] = React.useState<Step[]>([]);
  const [notes, setNotes] = React.useState<string[]>([]);
  const [busy, setBusy] = React.useState(false);
  const [err, setErr] = React.useState<unknown>();
  const [run, setRun] = React.useState<RunDetail<AskOut> | null>(null);
  const [docs, setDocs] = React.useState<Deliverable[]>([]);
  const started = React.useRef("");
  React.useEffect(() => {
    if (!q || started.current === q + t) return;
    started.current = q + t;
    let live = true;
    setBusy(true); setErr(undefined); setRun(null); setDocs([]); setNotes([]); setSteps([{ step: "Understand the request and pick the right skills", status: "doing" }]);
    runAgent<AskOut>(`${ASK_API}/ask`, { text: q }, (r) => { const tr = r.trace as { plan?: Step[]; notes?: string[] } | null; if (live && tr?.plan?.length) setSteps(tr.plan); if (live && tr?.notes) setNotes(tr.notes); })
      .then(async (r) => {
        if (!live) return;
        setRun(r); const tr = r.trace as { plan?: Step[]; notes?: string[] } | null; if (tr?.plan?.length) setSteps(tr.plan); if (tr?.notes) setNotes(tr.notes);
        if (r.status !== "done") throw new Error((r.output as unknown as { error?: string })?.error || "That request didn't finish. Try rephrasing it.");
        const ds = await Promise.all((r.output?.deliverables ?? []).map((x) => api<Deliverable>(`${ASK_API}/deliverables/${x.id}`)));
        if (live) setDocs(ds);
      })
      .catch((e) => live && setErr(e)).finally(() => live && setBusy(false));
    return () => { live = false; };
  }, [q, t]);

  if (!q) return <AskHome me={me} go={go} brand={brand} />;
  const out = run?.output;
  return (
    <div>
      <div className="mb-8 border-b border-rule pb-6">
        <p className="eyebrow mb-3 flex items-center gap-2"><span aria-hidden className="h-1.5 w-1.5 rounded-full bg-signal" />Ask {brand}</p>
        <p className="font-display text-[30px] leading-[1.1] text-balance sm:text-[36px]">“{q}”</p>
        {out && <p className="mt-3 flex flex-wrap items-center gap-2 text-[12.5px] text-muted-foreground">
          <span>{out.deliverables.length} deliverable{out.deliverables.length === 1 ? "" : "s"}</span>
          {out.deliverables.map((x) => <Badge key={x.id}>{x.stage}</Badge>)}
          {out.queued > 0 && <Badge tone="warn">{out.queued} in the approval queue</Badge>}
        </p>}
      </div>
      <div className="grid gap-10 lg:grid-cols-[260px_minmax(0,1fr)]">
        <aside aria-label="Plan" className="lg:sticky lg:top-20 lg:self-start">
          <p className="eyebrow mb-3">Plan</p>
          <ol className="grid gap-1" aria-live="polite">
            {steps.map((s, i) => (
              <li key={i} className={cn("grid grid-cols-[18px_1fr] items-start gap-2.5 py-1.5 text-[13px] leading-[1.4]", s.status === "todo" && "text-muted-foreground")}>
                {s.status === "done" ? <CheckCircle2 size={16} className="mt-px text-ok" aria-label="done" /> : s.status === "doing" ? <Loader2 size={16} className="mt-px animate-spin text-signal" aria-label="working" />
                  : s.status === "error" ? <XCircle size={16} className="mt-px text-bad" aria-label="failed" /> : <Circle size={16} className="mt-px text-muted-foreground/50" aria-label="to do" />}
                <span>{s.step}</span>
              </li>))}
          </ol>
          {notes.length > 0 && <div className="mt-5 border-t border-rule pt-4">
            <p className="eyebrow mb-2">Working notes</p>
            <ul className="grid gap-1.5 text-[12.5px] leading-[1.45] text-muted-foreground" aria-live="polite">{notes.slice(-6).map((n, i) => <li key={i}>{n}</li>)}</ul>
          </div>}
          {!busy && <Button size="sm" className="mt-5" onClick={() => { location.hash = "/ask"; }}>New request</Button>}
        </aside>
        <div className="min-w-0">
          {err !== undefined && <ErrorBox error={err} />}
          {busy && !docs.length && <div aria-busy className="grid gap-4"><Skeleton className="h-4 w-28" /><Skeleton className="h-10 w-3/4" /><Skeleton className="h-4 w-1/2" /><div className="mt-6 grid gap-3">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-20" />)}</div>
            <p className="text-[12.5px] text-muted-foreground">Pulling the playbook and writing it up. Usually 15–40 seconds per deliverable.</p></div>}
          <div className="grid gap-16">{docs.map((d) => <DeliverableDoc key={d.id} d={d} go={go} onNew={(nd) => setDocs((xs) => xs.map((x) => (x.id === d.id ? nd : x)))} />)}</div>
        </div>
      </div>
    </div>
  );
}

function AskHome({ me, go, brand }: { me: Me; go: (k: string) => void; brand: string }) {
  const [caps, setCaps] = React.useState<Capability[] | null>(null);
  const [recent, setRecent] = React.useState<Recent[] | null>(null);
  React.useEffect(() => { loadCaps().then((c) => setCaps(c.capabilities)).catch(() => setCaps([])); api<{ items: Recent[] }>(`${ASK_API}/deliverables`).then((r) => setRecent(r.items.slice(0, 5))).catch(() => setRecent([])); }, []);
  const first = (me.user.display || "").replace(/\s*\(DEMO\)/, "").split(" ")[0].replace(/^(Owner|Coach|Student|Admin)$/, "");
  return (
    <div>
      <AskHero autoFocus title={first ? ov(`What are we fixing today, ${first}?`, `What are we building today, ${first}?`) : ov("What are we fixing today?", "What are we building today?")}
        subtitle={`${brand} runs the whole growth-operator cycle: offer, ads, copy, VSL, funnel, webinar, media buying, outreach, sales calls, delivery and the numbers. Ask for the thing; it plans the steps, pulls the playbook, and hands you a cited draft.`} />
      <div className="mt-14 grid gap-12 lg:grid-cols-[minmax(0,1fr)_320px]">
        <section aria-label="What it can do">
          <div className="mb-4 flex items-baseline justify-between"><p className="eyebrow">The cycle, end to end</p><button className="text-[12.5px] text-muted-foreground hover:text-foreground" onClick={() => go("capabilities")}>All capabilities <ArrowRight size={12} className="inline" aria-hidden /></button></div>
          {!caps ? <div className="grid gap-2 sm:grid-cols-2">{[0, 1, 2, 3, 4, 5].map((i) => <Skeleton key={i} className="h-16" />)}</div> :
            <ol className="grid border-t border-rule sm:grid-cols-2">
              {caps.map((c, i) => (
                <li key={c.key} className="border-b border-rule sm:odd:border-r sm:odd:pr-5 sm:even:pl-5">
                  <button type="button" onClick={() => { location.hash = `/ask?q=${encodeURIComponent(c.starters[0])}&t=${Date.now()}`; }} className="group flex w-full items-start gap-3 py-3.5 text-left">
                    <span className="mt-0.5 w-5 shrink-0 text-[11px] font-medium text-muted-foreground tabular-nums">{String(i + 1).padStart(2, "0")}</span>
                    <span className="min-w-0"><span className="block text-[13.5px] font-medium group-hover:text-signal">{c.stage}</span><span className="block truncate text-[12px] text-muted-foreground">{c.makes}</span></span>
                  </button>
                </li>))}
            </ol>}
        </section>
        <aside aria-label="Recent deliverables" className="min-w-0">
          <div className="mb-4 flex items-baseline justify-between"><p className="eyebrow">Recent deliverables</p><button className="text-[12.5px] text-muted-foreground hover:text-foreground" onClick={() => go("deliverables")}>Library <ArrowRight size={12} className="inline" aria-hidden /></button></div>
          {!recent ? <Skeleton className="h-40" /> : recent.length ? <ul className="grid grid-cols-[minmax(0,1fr)] gap-1">{recent.map((r) => (
            <li key={r.id}><a href={`#/deliverables?id=${r.id}`} className="block rounded-[10px] px-3 py-2.5 hover:bg-[color-mix(in_oklab,var(--foreground)_4%,transparent)]"><span className="block truncate text-[13.5px] font-medium">{r.title}</span><span className="flex items-center gap-1.5 text-[12px] text-muted-foreground">{r.demo ? <Demo /> : null}{r.stage} · {new Date(r.created * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short" })}</span></a></li>))}</ul>
            : <p className="rounded-[12px] border border-dashed border-rule px-4 py-6 text-center text-[13px] text-muted-foreground">Nothing yet. Everything {brand} makes is saved here, ready to copy or export.</p>}
        </aside>
      </div>
    </div>
  );
}
