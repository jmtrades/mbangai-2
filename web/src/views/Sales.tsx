import { ov } from "@/lib/brand";
import { useRead } from "@/lib/useRead";
import * as React from "react";
import { api, runAgent, type Me, type RunDetail } from "@/lib/api";
import { ago, n } from "@/lib/format";
import { neutral } from "@/lib/scrub";
import { cn } from "@/lib/utils";
import { Badge, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, Skeleton } from "@/components/ui";
import { AddLead, LeadsEmpty } from "@/views/Leads";
import { AiOffNote, EvidenceList, ExternalList, Pre, RunButton, RunLabel, Section, plain, type Evidence, type External } from "@/components/agent";

interface Lead { id: number; name: string; source: string; message: string; answers: string; score: number | null; tier: string | null; status: string | null; created: number; demo: number }
interface SalesOut {
  lead_id: number; score: { score: number; tier: string; breakdown: string[] }; routing: { assigned_to: string; role: string; crm_contact: string };
  target_internal?: { internal_math?: string; qualified?: boolean }; drafts: { reply: string; setter_script: string; pre_call_brief: string; followups: (string | { when?: string; body?: string })[] };
  queued: number[]; evidence: Evidence[]; external?: External[]; replayed?: { label: string };
}
const TIER: Record<string, "bad" | "warn" | "neutral"> = { hot: "bad", warm: "warn", cold: "neutral" };
const who = (s: string) => s.replace(/^routed:/, "").replace(/_demo_?(\d+)/, " $1").replace(/^\w/, (c) => c.toUpperCase()).replace(/-list$/, "");

export default function Sales({ me, go }: { me: Me; go: (k: string) => void }) {
  const [q, setQ] = React.useState("");
  const [query, setQuery] = React.useState("");
  React.useEffect(() => { const t = setTimeout(() => setQuery(q), 250); return () => clearTimeout(t); }, [q]);
  const leads = useRead(signal => api<{ total: number; rows: Lead[] }>(`/api/leads?limit=60&q=${encodeURIComponent(query)}`, undefined, undefined, signal), [query]);
  const [sel, setSel] = React.useState<Lead | null>(null);
  const rows = leads.data?.rows ?? [];
  // Default to the lead the sales agent worked on most recently, so the screen opens on a real result.
  const recent = useRead(signal => api<{ subject: string; status: string }[]>("/api/runs?agent=sales&limit=10", undefined, undefined, signal), []);
  const lastSubj = recent.data?.find((r) => r.status === "done")?.subject;
  const cur = sel && rows.some((l) => l.id === sel.id) ? sel : rows.find((l) => l.name === lastSubj) ?? rows.find((l) => l.score !== null) ?? rows[0] ?? null;
  const [run, setRun] = React.useState<RunDetail<SalesOut> | null | undefined>(undefined);
  const [busy, setBusy] = React.useState(false);
  const [err, setErr] = React.useState<unknown>();
  const detail = useRead(async signal => {
    if (!cur) return null;
    const rows = await api<{id: number; status: string}[]>("/api/runs?agent=sales&limit=3&subject=" + encodeURIComponent(cur.name), undefined, undefined, signal);
    const row = rows.find(r => r.status === "done");
    return row ? api<RunDetail<SalesOut>>("/api/runs/" + row.id, undefined, undefined, signal) : null;
  }, [cur?.id], !!cur);
  React.useEffect(() => { setRun(undefined); setErr(undefined); }, [cur?.id]);
  React.useEffect(() => { if (!detail.loading) setRun(detail.data); }, [detail.data, detail.loading]);
  const qualify = async () => {
    if (!cur) return; setBusy(true); setErr(undefined);
    try { setRun(await runAgent<SalesOut>("/api/sales/qualify", { lead_id: cur.id })); leads.reload?.(); } catch (e) { setErr(e); } finally { setBusy(false); }
  };
  return (
    <>
      <PageHeader title="Sales agent" subtitle={ov("It scores every enquiry, writes a short reply in your voice and gets it to the right person: hot to a closer, warm to a setter. You approve every reply.", "Scores each enquiry on your criteria, drafts a short reply in your voice and routes it: hot to closers, warm to setters, the rest to nurture. Replies wait for approval.")} actions={<Demo title="Fictional leads" />} />
      {me.features.includes("leads") || me.user.role === "owner" ? <AddLead onDone={() => leads.reload?.()} /> : null}
      {leads.data && !leads.data.total && !query && !q ? <LeadsEmpty me={me} go={go} sales /> : (
      <div className="grid gap-4 xl:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <Card className="self-start p-0">
          <div className="flex items-center justify-between gap-2 border-b border-border px-4 py-3">
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name, business or message" aria-label="Search leads"
              className="h-8 w-full max-w-[260px] rounded-[10px] bg-card px-2.5 text-[13px] ring-1 ring-border outline-none focus-visible:ring-2 focus-visible:ring-ring" />
            <span className="text-[12px] whitespace-nowrap text-muted-foreground">{n(leads.data?.total)} {leads.data?.total === 1 ? "lead" : "leads"}</span>
          </div>
          {leads.error !== undefined ? <div className="p-4"><ErrorBox error={leads.error} onRetry={leads.reload} /></div> : leads.loading && !leads.data ? <div className="p-4"><Skeleton className="h-40" /></div> : !rows.length ? <div className="p-4">{!query && !leads.data?.total ? <Empty title="No leads yet" /> : <Empty title="No leads match" hint="Clear the search to see everyone." />}</div> : (
            <ul className="max-h-[640px] divide-y divide-border overflow-y-auto">
              {rows.map((l) => {
                const a = safe(l.answers);
                return (
                  <li key={l.id}>
                    <button type="button" onClick={() => setSel(l)} className={cn("grid w-full grid-cols-[minmax(0,1fr)_auto] gap-x-3 px-4 py-2.5 text-left text-[13px] hover:bg-[var(--color-bg-secondary)]", cur?.id === l.id && "bg-[var(--color-bg-secondary)]")}>
                      <span className="min-w-0"><span title={plain(l.name)} className="block truncate font-medium">{/^(are you|do you|can you|would you|have you)\b|\?$/i.test(plain(l.name)) ? "No name given" : plain(l.name)}</span><span className="block truncate text-[12px] text-muted-foreground">{neutral(String(a.brand || a.business || l.message || ""))}</span></span>
                      <span className="text-right">{l.tier ? <span className="flex items-center justify-end gap-1.5"><span className="tabular-nums">{l.score}</span><Badge tone={TIER[l.tier] ?? "neutral"}>{l.tier}</Badge></span> : <span className="text-[12px] text-muted-foreground">Not scored</span>}
                        <span className="block text-[11.5px] text-muted-foreground">{ago(l.created)}</span></span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </Card>
        <div className="grid min-w-0 gap-4 self-start">
          {cur && (
            <Card>
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0"><p className="text-[12px] text-muted-foreground">{cur.source} · {ago(cur.created)}</p><h2 className="text-[16px] font-semibold tracking-[-0.01em]">{plain(cur.name)}</h2></div>
                <div className="flex items-center gap-2"><Demo /><RunButton label={run ? "Run again" : "Run the sales agent"} busyLabel="Scoring…" busy={busy} onClick={qualify} /></div>
              </div>
              {cur.message ? <p className="mt-2 text-[13px] text-muted-foreground">“{neutral(cur.message)}”</p> : null}
              <AiOffNote className="mt-2" />
            </Card>
          )}
          {err !== undefined && <ErrorBox error={err} />}
          {cur && detail.error !== undefined ? <ErrorBox error={detail.error} onRetry={detail.reload} /> : cur && run === undefined ? <Card><Skeleton className="h-40" /></Card> : cur && run === null ? <Card><Empty title="Not run for this lead yet" hint="Run the sales agent to score it and draft a reply." /></Card> : run?.output ? <SalesView run={run} o={run.output} me={me} go={go} /> : null}
        </div>
      </div>)}
    </>
  );
}
function safe(s: string): Record<string, unknown> { try { return JSON.parse(s || "{}"); } catch { return {}; } }

// t963u: member lead runs (member_lead.py) save a flat shape (reply / followups / route, no drafts / routing / evidence); the screen crashed on it.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
function norm(x: any): SalesOut {
  const o = x ?? {}; const d = o.drafts ?? {};
  return { ...o, lead_id: o.lead_id, score: { score: o.score?.score ?? 0, tier: o.score?.tier ?? "", breakdown: o.score?.breakdown ?? [] },
    routing: { assigned_to: o.routing?.assigned_to ?? o.route?.route ?? "", role: o.routing?.role ?? "", crm_contact: o.routing?.crm_contact ?? "" },
    drafts: { reply: d.reply ?? o.reply ?? "", setter_script: d.setter_script ?? o.setter_script ?? "", pre_call_brief: d.pre_call_brief ?? o.pre_call_brief ?? "", followups: d.followups ?? o.followups ?? [] },
    queued: o.queued ?? [], evidence: o.evidence ?? [], external: o.external ?? [] };
}

function SalesView({ run, o: raw, me, go }: { run: RunDetail<SalesOut>; o: SalesOut; me: Me; go: (k: string) => void }) {
  const o = norm(raw);
  const fu = (o.drafts.followups ?? []).map((f) => (typeof f === "string" ? f : `${f.when ? f.when + ": " : ""}${f.body ?? ""}`));
  return (
    <>
      <Card>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-[12px] text-muted-foreground">Lead score</p>
            <p className="mt-1 flex items-baseline gap-2"><span className="text-[34px] leading-none font-semibold tabular-nums">{o.score.score}</span><Badge tone={TIER[o.score.tier] ?? "neutral"}>{o.score.tier}</Badge></p>
          </div>
          {o.routing.assigned_to ? <div className="text-right text-[13px]"><p className="text-[12px] text-muted-foreground">Routed to</p><p className="font-medium">{who(o.routing.assigned_to)}</p>{o.routing.crm_contact ? <p className="text-[12px] text-muted-foreground">Added to the practice CRM</p> : null}</div> : null}
        </div>
        <div className="mt-2"><RunLabel run={run} /></div>
        <ul className="mt-3 grid gap-0.5 text-[12.5px] text-muted-foreground">{o.score.breakdown.map((b, i) => <li key={i} className="tabular-nums">{neutral(b)}</li>)}</ul>
      </Card>
      <Card>
        <CardHeader title="Drafts" subtitle="Waiting for approval. Nothing here has been sent." actions={o.queued?.length && me.features.includes("queue") ? <button className="text-[12.5px] underline underline-offset-2" onClick={() => go(`queue?item=${o.queued[0]}`)}>Open in approval queue</button> : undefined} />
        <div className="grid gap-4">
          <Section title="Reply"><Pre text={o.drafts.reply} /></Section>
          {fu.length ? <Section title="Follow-ups"><ol className="grid list-decimal gap-1 pl-5 text-[13px] marker:text-muted-foreground">{fu.map((f, i) => <li key={i}>{neutral(f)}</li>)}</ol></Section> : null}
          {o.drafts.setter_script || o.drafts.pre_call_brief ? <div className="grid gap-4 md:grid-cols-2">
            {o.drafts.setter_script ? <Section title="Setter call script"><Pre text={o.drafts.setter_script} /></Section> : null}
            {o.drafts.pre_call_brief ? <Section title="Pre-call brief for the closer"><Pre text={o.drafts.pre_call_brief} /></Section> : null}
          </div> : null}
        </div>
      </Card>
      {o.evidence.length || o.external?.length ? <Card>
        <CardHeader title="What it rests on" subtitle="Notes and outside references" />
        <EvidenceList items={o.evidence} max={5} />
        {o.external?.length ? <div className="mt-3"><ExternalList items={o.external} /></div> : null}
      </Card> : null}
    </>
  );
}
