import { ASK_FEATURE, ov } from "@/lib/brand";
import { EmptyCanvas, GhostRows } from "@/components/EmptyCanvas";
import * as React from "react";
import { api, type Me } from "@/lib/api";
import { Badge, Button, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, Skeleton, useAsync } from "@/components/ui";
import { ago, n, when } from "@/lib/format";
import { assistantProse, scrub } from "@/lib/scrub";
import { cn } from "@/lib/utils";
import { contacted, DRAFT_FOLLOWUP, DRAFT_OUTREACH } from "@/lib/labels";

/** P1-5: what qualifying recorded on the lead (POST /api/leads/{id}/qualify, or a lead qualified in chat). */
interface Qualification { score?: number; tier?: string; breakdown?: string[]; unknown?: string[]; status?: string; next_step?: string; at?: number }
interface Answers { business?: string; brand?: string; company?: string; revenue?: number; capital?: string; timeline?: string; decision?: string; bottleneck?: string;
  notes?: string; phone?: string; observation?: string; breakdown?: string[]; qualification?: Qualification }
interface Lead { id: number; name: string; email: string; source: string; message: string; answers: string | Answers; score: number | null; tier: string | null; status: string | null; created: number; demo: number; found_on?: string; found_at?: number; why?: string | null }
interface Page { total: number; offset: number; limit: number; rows: Lead[] }
interface QItem { id: number; kind: string; status: string; subject: string | null; meta: { lead_id?: number } }

const TIER: Record<string, [string, "ok" | "warn" | "neutral"]> = { hot: ["Hot", "ok"], warm: ["Warm", "warn"], cold: ["Cold", "neutral"] };
const PAGE = 25;
const parse = (a: Lead["answers"]): Answers => { if (typeof a !== "string") return a ?? {}; try { return JSON.parse(a); } catch { return {}; } };
const plain = (s: string) => s.replace(/\s*\(DEMO\)$/, "");
/** P1-5: the lead's status in plain words. "routed:closer_demo_1" -> "With Closer 1"; "routed:nurture-list" -> "With Nurture list". */
const STATUS: Record<string, string> = {
  new: "New: not qualified yet", qualified: "Qualified", not_yet: "Not yet qualified: answers missing", not_a_fit: "Not a fit right now",
  do_not_contact: "Do not contact", contacted: "Contacted", replied: "They replied", booking_offered: "Call offered", booked: "Call booked",
  opted_out: "Opted out", unsubscribed: "Unsubscribed", won: "Won", lost: "Lost",
};
const routed = (s: string | null) => {
  if (!s) return STATUS.new;
  if (STATUS[s]) return STATUS[s];
  if (!s.startsWith("routed:")) { const w = s.replace(/[_-]+/g, " ").trim(); return w.charAt(0).toUpperCase() + w.slice(1); }
  const w = s.slice(7).replace(/_demo_?/, " ").replace(/[_-]+/g, " ").trim();
  return "With " + w.charAt(0).toUpperCase() + w.slice(1);
};
/** "+30 matches who you serve (desk, pain)" -> "Matches who you serve (desk, pain)" */
const reason = (b: string) => { const t = b.replace(/^[+-]?\d+\s+/, ""); return t.charAt(0).toUpperCase() + t.slice(1); };
const money = (v?: number) => (v === undefined ? "–" : v >= 1000 ? `$${Math.round(v / 1000)}k / month` : `$${v} / month`);

/** A19: add a lead by hand, or paste a CSV (preview + dedupe first). Nothing is sent from here. */
export function AddLead({ onDone }: { onDone: (id?: number) => void }) {
  const [open, setOpen] = React.useState<"" | "one" | "csv">("");
  const [f, setF] = React.useState({ name: "", email: "", phone: "", source: "", notes: "" });
  const [csv, setCsv] = React.useState("");
  const [prev, setPrev] = React.useState<{ preview: { name: string; email: string; skip: string | null }[]; will_add: number; will_skip: number; note?: string } | null>(null);
  const [msg, setMsg] = React.useState(""); const [err, setErr] = React.useState<unknown>(undefined); const [busy, setBusy] = React.useState(false);
  const run = async (fn: () => Promise<void>) => { setBusy(true); setErr(undefined); try { await fn(); } catch (e) { setErr(e); } finally { setBusy(false); } };
  const inp = "h-8 rounded-[10px] bg-card px-2.5 text-[13px] ring-1 ring-border outline-none focus:ring-2 focus:ring-[var(--color-focus)]";
  return (
    <Card className="mb-4">
      <div className="flex flex-wrap items-center gap-2">
        <p className="text-[13px] font-medium">Add leads</p>
        <Button size="sm" variant={open === "one" ? "primary" : undefined} onClick={() => { setOpen(open === "one" ? "" : "one"); setMsg(""); }}>Add a lead</Button>
        <Button size="sm" variant={open === "csv" ? "primary" : undefined} onClick={() => { setOpen(open === "csv" ? "" : "csv"); setMsg(""); }}>Import a CSV</Button>
        {msg && <span role="status" className="text-[12.5px] text-ok">{msg}</span>}
      </div>
      {open === "one" && (
        <form className="mt-3 grid gap-2 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); void run(async () => {
          // retest 29b01706 item 7: api() takes the JSON body itself; wrapping it in {method, body} sent no name or email at all
          const r = await api<{ message: string; lead?: { id: number } }>("/api/leads", f);
          setMsg(r.message); setF({ name: "", email: "", phone: "", source: "", notes: "" }); onDone(r.lead?.id); }); }}>
          {(["name", "email", "phone", "source", "notes"] as const).map((k) => (
            <input key={k} aria-label={k} placeholder={{ name: "Name", email: "Email", phone: "Phone (optional)", source: "Where they came from (optional)", notes: "Notes (optional)" }[k]}
              value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} className={cn(inp, k === "notes" && "sm:col-span-2")} />))}
          <div><Button size="sm" variant="primary" type="submit" disabled={busy || (!f.name.trim() && !f.email.trim())}>{busy ? "Saving…" : "Save lead"}</Button></div>
        </form>
      )}
      {open === "csv" && (
        <div className="mt-3 grid gap-2">
          <textarea aria-label="CSV rows" rows={5} value={csv} onChange={(e) => { setCsv(e.target.value); setPrev(null); }}
            placeholder={"name,email,phone,source,notes\nSam Lee,sam@example.com,,Instagram,asked about pricing"} className={cn(inp, "h-auto py-2 font-mono text-[12px]")} />
          <div className="flex flex-wrap gap-2">
            <Button size="sm" disabled={busy || !csv.trim()} onClick={() => void run(async () => setPrev(await api("/api/leads/import", { csv, dry_run: true })))}>Preview</Button>
            {prev && <Button size="sm" variant="primary" disabled={busy || !prev.will_add} onClick={() => void run(async () => {
              const r = await api<{ message: string }>("/api/leads/import", { csv, dry_run: false });
              setMsg(r.message); setCsv(""); setPrev(null); onDone(); })}>Import {prev.will_add}</Button>}
          </div>
          {prev?.note && <p className="text-[12.5px] text-warn">{prev.note}</p>}
          {prev && <ul className="grid gap-0.5 text-[12.5px]">{prev.preview.slice(0, 20).map((x, i) => (
            <li key={i} className={x.skip ? "text-muted-foreground" : ""}>{x.name || x.email}{x.email && x.name ? ` · ${x.email}` : ""}{x.skip ? ` · skipped: ${x.skip}` : ""}</li>))}
            {prev.preview.length > 20 ? <li className="text-muted-foreground">…and {prev.preview.length - 20} more</li> : null}</ul>}
        </div>
      )}
      {err !== undefined && <div className="mt-2"><ErrorBox error={err} /></div>}
    </Card>
  );
}

/** addendum c87a9f85 E-13: start a lead search from the Leads page (same path as chat). States the credit rule before it runs. */
type Found = { query: string; connected: boolean; message: string; credits: number; rows: { name?: string; handle?: string; platform?: string; url?: string; fit?: string }[]; saved: number; openers: number };
function FindLeads({ onDone }: { onDone: () => void }) {
  const [q, setQ] = React.useState(""); const [busy, setBusy] = React.useState(false); const [err, setErr] = React.useState<unknown>(); const [r, setR] = React.useState<Found | null>(null);
  const run = async () => { setBusy(true); setErr(undefined); try { const x = await api<Found>("/api/leads/search", { query: q }); setR(x); onDone(); } catch (e) { setErr(e); } finally { setBusy(false); } };
  return (
    <Card className="mb-4" data-testid="find-leads">
      <CardHeader title="Find leads" subtitle="Searches public profiles for people who fit. No credits: it doesn't use AI. Found people are added to Leads; opening messages wait for your approval." />
      <div className="flex flex-wrap gap-2">
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. fitness coaches in Manchester on Instagram" aria-label="Who to look for" className="h-10 min-w-[16rem] flex-1 rounded-[10px] border border-border bg-background px-3 text-[13.5px] outline-none focus:border-foreground/40" />
        <Button variant="primary" disabled={busy || q.trim().length < 3} onClick={run}>{busy ? "Searching…" : "Find leads"}</Button>
      </div>
      {err !== undefined && <div className="mt-3"><ErrorBox error={err} /></div>}
      {r && <div className="mt-3 text-[13px]">
        <p className="text-muted-foreground">{r.connected ? `"${r.query}": ${r.rows.length} found, ${r.saved} added to Leads, ${r.openers} opening message${r.openers === 1 ? "" : "s"} waiting for approval. 0 credits.` : r.message}</p>
        {!!r.rows.length && <ul className="mt-2 grid gap-1">{r.rows.slice(0, 20).map((x, i) => <li key={i}><span className="font-medium">{x.name || x.handle}</span>{x.platform ? ` · ${x.platform}` : ""}{x.fit ? <span className="text-muted-foreground"> · {x.fit}</span> : null}</li>)}</ul>}
      </div>}
    </Card>
  );
}

/** JI-04 (NJ-LIA): leads that lead search found wait here, outside the CRM and outreach, until a member approves each one. */
interface Sugg { id: number; name: string; found_on?: string; found_at?: number; why?: string | null; url?: string | null }
function SuggestedLeads({ onDone }: { onDone: () => void }) {
  const s = useAsync(() => api<{ rows: Sugg[]; days: number; auto_add: boolean }>("/api/leads/suggested"), []);
  const [busy, setBusy] = React.useState(0); const [err, setErr] = React.useState<unknown>(); const [msg, setMsg] = React.useState("");
  const act = async (id: number, what: "approve" | "dismiss") => {
    setBusy(id); setErr(undefined); setMsg("");
    try { const r = await api<{ message: string }>(`/api/leads/${id}/${what}`, {}); setMsg(r.message); s.reload(); onDone(); } catch (e) { setErr(e); } finally { setBusy(0); }
  };
  const rows = s.data?.rows ?? [];
  if (!rows.length && !msg) return null;
  return (
    <Card className="mb-4" data-testid="suggested-leads">
      <CardHeader title="Suggested leads" subtitle={`Found by lead search from public business information. Nobody is contacted and nothing goes to your pipeline until you approve one. Unused suggestions are removed after ${s.data?.days ?? 90} days.`} />
      {err !== undefined && <ErrorBox error={err} />}
      {msg && <p className="mb-2 text-[12.5px] text-muted-foreground">{msg}</p>}
      <ul className="grid gap-2">{rows.map((r) => (
        <li key={r.id} className="flex flex-wrap items-center gap-2 text-[13px]">
          <span className="font-medium">{r.name}</span>
          <span className="text-[12px] text-muted-foreground">{r.found_on}{r.found_at ? ` · ${new Date(r.found_at * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short" })}` : ""}{r.why ? ` · ${r.why}` : ""}</span>
          <span className="ml-auto flex gap-1.5"><Button size="sm" disabled={busy === r.id} onClick={() => void act(r.id, "approve")}>Approve</Button>
            <Button size="sm" disabled={busy === r.id} onClick={() => void act(r.id, "dismiss")}>Remove</Button></span>
        </li>))}</ul>
    </Card>
  );
}

/** JI-04: the owner's switch. Off by default; it stays off until Junior signs off the lead-search legitimate-interests assessment. */
function LeadAutoAdd() {
  const s = useAsync(() => api<{ on: boolean; note: string }>("/api/leads/auto-add"), []);
  const [err, setErr] = React.useState<unknown>();
  if (!s.data) return null;
  const flip = async () => { setErr(undefined); try { await api("/api/leads/auto-add", { on: !s.data!.on }); s.reload(); } catch (e) { setErr(e); } };
  return (
    <Card className="mb-4" data-testid="lead-auto-add">
      <label className="flex items-center gap-2 text-[13px]"><input type="checkbox" checked={s.data.on} onChange={() => void flip()} />
        Add found leads automatically (needs the owner's sign-off)</label>
      <p className="mt-1 text-[12px] text-muted-foreground">{s.data.note}</p>
      {err !== undefined && <ErrorBox error={err} />}
    </Card>
  );
}

export default function Leads({ me, go }: { me: Me; go: (k: string) => void }) {
  const [q, setQ] = React.useState(""); const [term, setTerm] = React.useState("");
  const [offset, setOffset] = React.useState(0);
  const [tier, setTier] = React.useState("all");
  const page = useAsync(() => api<Page>(`/api/leads?limit=${PAGE}&offset=${offset}&q=${encodeURIComponent(term)}`), [offset, term]);
  const queue = useAsync(() => (me.features.includes("queue") ? api<QItem[]>("/api/queue?limit=300") : Promise.resolve([] as QItem[])));
  const [sel, setSel] = React.useState<number | null>(null);
  const ref = React.useRef<HTMLDivElement>(null);
  React.useEffect(() => { const t = setTimeout(() => { setTerm(q); setOffset(0); }, 250); return () => clearTimeout(t); }, [q]);
  const rows = (page.data?.rows ?? []).filter((l) => tier === "all" || (l.tier ?? "unscored") === tier);
  const current = rows.find((l) => l.id === sel) ?? rows[0];
  const pick = (id: number) => { setSel(id); if (matchMedia("(max-width: 1279px)").matches) requestAnimationFrame(() => ref.current?.scrollIntoView({ block: "start" })); };
  const total = page.data?.total ?? 0;

  return (
    <>
      <PageHeader title="Leads" subtitle={ov("Every enquiry, scored on your criteria. Hot goes to a closer, warm to a setter, the rest to nurture. Replies get drafted; you hit send, nothing goes out from here.", "Every enquiry, scored on your criteria and routed: hot to closers, warm to setters, the rest to nurture. Replies are drafted for approval; nothing is sent from here.")} actions={<Demo title="Fictional leads" />} />
      {me.features.includes("leads") || me.user.role === "owner" ? <FindLeads onDone={() => page.reload()} /> : null}
      {me.features.includes("leads") || me.user.role === "owner" ? <SuggestedLeads onDone={() => page.reload()} /> : null}
      {me.user.role === "owner" ? <LeadAutoAdd /> : null}
      {me.features.includes("leads") || me.user.role === "owner" ? <AddLead onDone={(id) => { if (id) { setSel(id); setOffset(0); setQ(""); } page.reload(); }} /> : null}
      {page.error !== undefined ? <ErrorBox error={page.error} /> : page.data && total === 0 && !term ? <LeadsEmpty me={me} go={go} /> : (
        <>
          <div className="mb-4 flex flex-wrap items-center gap-2">
            <div role="radiogroup" aria-label="Tier" className="inline-flex rounded-[10px] bg-muted p-0.5">
              {[["all", "All"], ["hot", "Hot"], ["warm", "Warm"], ["cold", "Cold"], ["unscored", "New"]].map(([k, l]) => (
                <button key={k} role="radio" aria-checked={tier === k} onClick={() => setTier(k)}
                  className={cn("h-7 rounded-[8px] px-2.5 text-[12.5px]", tier === k ? "bg-foreground text-background" : "text-muted-foreground hover:text-foreground")}>{l}</button>))}
            </div>
            <span className="text-[12px] text-muted-foreground">{n(total)} lead{total === 1 ? "" : "s"}{tier !== "all" ? ` · tier filter applies to this page` : ""}</span>
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name, business or message" aria-label="Search leads"
              className="ml-auto h-8 w-full rounded-[10px] bg-card px-2.5 text-[13px] ring-1 ring-border outline-none focus:ring-2 focus:ring-[var(--color-focus)] sm:w-64" />
          </div>
          <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,1fr)_360px]">
            <Card className="overflow-hidden p-0">
              {page.loading && !page.data ? <div className="p-4"><Skeleton className="h-80" /></div> : rows.length === 0 ? <div className="p-4">{total === 0 && !term ? <Empty title="No leads yet" hint={ov("They land here the moment someone enquires: forms, DMs, your CRM. Hook up a source in Connections and they start flowing.", "Enquiries appear here as they arrive from your forms, DMs or CRM. Connect a source in Connections.")} /> : <Empty title="No leads match" hint="Try another tier or clear the search." />}</div> : (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[620px] text-left text-[13px]">
                    <thead><tr className="bg-[var(--color-bg-secondary)] text-[11.5px] text-muted-foreground">
                      <th className="px-4 py-2 font-medium">Lead</th><th className="px-2 py-2 font-medium">Source</th><th className="px-2 py-2 text-right font-medium">Score</th>
                      <th className="px-2 py-2 font-medium">Status</th><th className="px-4 py-2 text-right font-medium">Arrived</th></tr></thead>
                    <tbody>{rows.map((l) => {
                      const a = parse(l.answers); const t = TIER[l.tier ?? ""];
                      return (
                        <tr key={l.id} aria-selected={current?.id === l.id} className={cn("border-t border-border align-top hover:bg-muted/60", current?.id === l.id && "bg-muted")}>
                          <td className="px-4 py-2.5"><button className="text-left font-medium outline-none focus-visible:underline" onClick={() => pick(l.id)}>{plain(l.name)}</button>
                            <span className="block text-[12px] text-muted-foreground">{a.brand || a.business || a.company || "–"}</span></td>
                          <td className="px-2 py-2.5 text-muted-foreground">{l.found_on ? <span data-testid="lead-found-on">{l.found_on}{l.found_at ? ` · ${new Date(l.found_at * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short" })}` : ""}{l.why ? ` · ${l.why}` : ""}</span> : l.source}</td>
                          <td className="px-2 py-2.5 text-right">{l.score === null ? <span className="text-muted-foreground">–</span> : <span className="inline-flex items-center gap-1.5"><span className="tabular-nums">{l.score}</span>{t && <Badge tone={t[1]}>{t[0]}</Badge>}</span>}</td>
                          <td className="px-2 py-2.5 text-muted-foreground">{routed(l.status)}</td>
                          <td className="px-4 py-2.5 text-right whitespace-nowrap text-muted-foreground">{ago(l.created)}</td>
                        </tr>);
                    })}</tbody>
                  </table>
                </div>
              )}
              {total > PAGE && (
                <div className="flex items-center justify-between border-t border-border px-4 py-2 text-[12px] text-muted-foreground">
                  <span>{offset + 1}–{Math.min(total, offset + PAGE)} of {n(total)}</span>
                  <span className="flex gap-1.5"><Button size="sm" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Previous</Button><Button size="sm" disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)}>Next</Button></span>
                </div>
              )}
            </Card>
            <div ref={ref} className="scroll-mt-4 xl:sticky xl:top-6">
              {current ? <Detail l={current} drafts={(queue.data ?? []).filter((x) => x.meta?.lead_id === current.id)} canQueue={me.features.includes("queue")} go={go}
                onChange={() => { page.reload(); queue.reload(); }} /> : null}
            </div>
          </div>
        </>
      )}
    </>
  );
}

function Detail({ l, drafts, canQueue, go, onChange }: { l: Lead; drafts: QItem[]; canQueue: boolean; go: (k: string) => void; onChange: () => void }) {
  const a = parse(l.answers); const t = TIER[l.tier ?? ""];
  const qa = a.qualification;
  const reasons = (qa?.breakdown ?? a.breakdown ?? []).filter((b) => !/^[+]?0\s/.test(b)).map(reason);
  const row = (k: string, v?: string) => <div className="grid grid-cols-[120px_minmax(0,1fr)] gap-2"><dt className="text-muted-foreground">{k}</dt><dd className="min-w-0 break-words">{v || "–"}</dd></div>;
  // P1-5: only the fields this lead actually has (a lead added by hand never has the VSL application's revenue / capital / timeline)
  const opt = (k: string, v?: string | number | null) => (v === undefined || v === null || v === "" ? null : row(k, String(v)));
  return (
    <Card>
      <CardHeader title={plain(l.name)} subtitle={a.brand ? `${a.brand} · ${a.business ?? ""}` : a.business || a.company} actions={<div className="flex items-center gap-1.5">{l.demo ? <Demo /> : null}{t && <Badge tone={t[1]}>{t[0]} · {l.score}</Badge>}</div>} />
      <dl className="grid gap-1.5 text-[13px]">
        {row("Status", routed(l.status))}
        {row("Score", l.score === null ? "Not qualified yet" : `${l.score}/100${t ? ` · ${t[0]}` : ""}`)}
        {reasons.length > 0 && <div className="grid grid-cols-[120px_minmax(0,1fr)] gap-2"><dt className="text-muted-foreground">Why</dt>
          <dd className="min-w-0"><ul className="grid gap-0.5">{reasons.slice(0, 6).map((r, i) => <li key={i} className="break-words">{scrub(r)}</li>)}</ul></dd></div>}
        {qa?.next_step ? row("Next step", qa.next_step) : null}
        {qa?.unknown?.length ? row("Still to ask", qa.unknown.map((u) => u.replace(/_/g, " ")).join(", ")) : null}
        {a.revenue !== undefined ? row("Stated revenue", money(a.revenue)) : null}
        {a.bottleneck ? row("Biggest problem", scrub(a.bottleneck)) : null}
        {opt("Can invest", a.capital)}
        {opt("Timeline", a.timeline)}
        {opt("Decision maker", a.decision)}
        {a.notes ? row("Notes", scrub(a.notes)) : null}
        {a.observation ? row("You noticed", scrub(a.observation)) : null}
        {row("Source", l.source)}
        {row("Arrived", when(l.created))}
        {row("Email", l.email)}
        {opt("Phone", a.phone)}
      </dl>
      {!l.demo && <LeadActions key={l.id} l={l} go={go} onChange={onChange} followUp={contacted(l.status, drafts)} />}
      {canQueue && (
        <div className="mt-4 border-t border-border pt-4">
          <p className="mb-2 text-[12px] font-medium">Drafts for this lead</p>
          {drafts.length ? (
            <ul className="grid gap-1.5">{drafts.map((d) => (
              <li key={d.id}><button onClick={() => go(`queue?item=${d.id}`)} className="flex w-full items-center justify-between gap-2 rounded-[10px] px-2 py-1.5 text-left text-[13px] ring-1 ring-border hover:bg-muted">
                <span className="truncate">{d.kind.charAt(0).toUpperCase() + d.kind.slice(1)} · {scrub(d.subject)}</span>
                <Badge tone={d.status === "blocked_guardrail" ? "bad" : d.status === "approved" ? "ok" : "warn"}>{d.status === "blocked_guardrail" ? "Held" : d.status === "approved" ? "Approved" : "Waiting"}</Badge></button></li>))}</ul>
          ) : <p className="text-[12.5px] text-muted-foreground">No drafts waiting for this lead.</p>}
        </div>
      )}
    </Card>
  );
}

interface QQ { key: string; q: string; options?: string[] }
/** A19: Qualify (record the answers, scored by the same rules as every inbound lead) and Propose a time (a booking draft for approval). */
/** P1-5: onChange reloads the list and the drafts after every action. P1-8: a lead you haven't contacted gets "Draft outreach"; one you have gets "Draft follow-up". */
function LeadActions({ l, go, onChange, followUp }: { l: Lead; go: (k: string) => void; onChange: () => void; followUp: boolean }) {
  const [open, setOpen] = React.useState<"" | "qualify" | "book" | "outreach" | "followup">("");
  const [obs, setObs] = React.useState(""); const [tpl, setTpl] = React.useState("");
  const dnc = (l.status ?? "") === "do_not_contact";
  const [qs, setQs] = React.useState<QQ[]>([]); const [ans, setAns] = React.useState<Record<string, string>>({});
  const [slots, setSlots] = React.useState(["", "", ""]); const [mins, setMins] = React.useState("30");
  const [msg, setMsg] = React.useState(""); const [qid, setQid] = React.useState<number | null>(null);
  const [err, setErr] = React.useState<unknown>(undefined); const [busy, setBusy] = React.useState(false);
  const run = async (fn: () => Promise<void>, changed = true) => { setBusy(true); setErr(undefined); try { await fn(); if (changed) onChange(); } catch (e) { setErr(e); } finally { setBusy(false); } };
  const inp = "h-8 w-full rounded-[10px] bg-card px-2.5 text-[13px] ring-1 ring-border outline-none focus:ring-2 focus:ring-[var(--color-focus)]";
  const openQ = () => { setOpen(open === "qualify" ? "" : "qualify"); setMsg(""); if (!qs.length) void run(async () => setQs((await api<{ questions: QQ[] }>("/api/leads/qualify/questions")).questions), false); };
  const iso = (v: string) => { const d = new Date(v); return isNaN(d.getTime()) ? "" : (() => { const o = -d.getTimezoneOffset(), s = o >= 0 ? "+" : "-", a = Math.abs(o);
    return `${v.length === 16 ? v + ":00" : v}${s}${String(Math.floor(a / 60)).padStart(2, "0")}:${String(a % 60).padStart(2, "0")}`; })(); };
  return (
    <div className="mt-4 border-t border-border pt-4">
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" variant={open === "qualify" ? "primary" : undefined} onClick={openQ}>Qualify</Button>
        {followUp ? (
          <Button size="sm" variant={open === "followup" ? "primary" : undefined} disabled={dnc || !l.email} title={dnc ? "Marked do not contact: nothing is drafted for them" : l.email ? undefined : "Add an email first"} onClick={() => { setOpen(open === "followup" ? "" : "followup"); setMsg(""); setTpl(""); }}>{DRAFT_FOLLOWUP}</Button>
        ) : (
          <Button size="sm" variant={open === "outreach" ? "primary" : undefined} disabled={dnc} title={dnc ? "Marked do not contact: nothing is drafted for them" : undefined} onClick={() => { setOpen(open === "outreach" ? "" : "outreach"); setMsg(""); setTpl(""); }}>{DRAFT_OUTREACH}</Button>
        )}
        <Button size="sm" variant={open === "book" ? "primary" : undefined} disabled={!l.email} title={l.email ? undefined : "Add an email first"} onClick={() => { setOpen(open === "book" ? "" : "book"); setMsg(""); }}>Propose a time</Button>
      </div>
      {msg && <p role="status" className={cn("mt-2 text-[12.5px]", tpl ? "text-muted-foreground" : "text-ok")}>{msg}{qid !== null && <> <button className="underline" onClick={() => go(`queue?item=${qid}`)}>Open it</button></>}</p>}
      {err !== undefined && <div className="mt-2"><ErrorBox error={err} /></div>}
      {open === "followup" && (
        <form className="mt-3 grid gap-2" onSubmit={(e) => { e.preventDefault(); void run(async () => {
          // P1-8: you've already been in touch, so ONE follow-up draft (the G19 follow-up path), never a second cold first message
          const r = await api<{ message: string; draft: { id: number } | null }>(`/api/leads/${l.id}/follow-up`, {});
          setQid(r.draft?.id ?? null); setMsg(r.message); setTpl(""); }); }}>
          <p className="text-[12.5px] text-muted-foreground">You've been in touch with them, so this drafts one follow-up from what's on file. It waits in your approval queue; nothing is sent.</p>
          <div><Button size="sm" variant="primary" type="submit" disabled={busy}>{busy ? "Drafting…" : DRAFT_FOLLOWUP}</Button></div>
        </form>
      )}
      {open === "outreach" && (
        <form className="mt-3 grid gap-2" onSubmit={(e) => { e.preventDefault(); void run(async () => {
          // B13: a first message + two value-only follow-ups for this lead, written from your profile and what's on file for them
          const r = await api<{ message: string; member_message?: string; template: boolean; drafts: { id: number }[] }>(`/api/leads/${l.id}/outreach`, { member_view: true, observation: obs.trim() });
          setQid(r.drafts[0]?.id ?? null); setMsg(assistantProse(r.member_message ?? r.message)); setTpl(r.template ? "template" : ""); }); }}>
          <p className="text-[12.5px] text-muted-foreground">Drafts a first message and two follow-ups from your Business profile and only what's on file for this lead. They wait in your approval queue; nothing is sent.</p>
          <input aria-label="Something specific you saw (optional)" placeholder="Something specific you saw on their page (optional)" className={inp} value={obs} onChange={(e) => setObs(e.target.value)} />
          <div><Button size="sm" variant="primary" type="submit" disabled={busy}>{busy ? "Drafting…" : "Draft the messages"}</Button></div>
        </form>
      )}
      {open === "qualify" && (
        <form className="mt-3 grid gap-2" onSubmit={(e) => { e.preventDefault(); void run(async () => {
          const r = await api<{ label: string; score: number; ask_next: string[] }>(`/api/leads/${l.id}/qualify`, { answers: ans });
          setQid(null); setMsg(`${r.label} (score ${r.score}).${r.ask_next.length ? ` Still to ask: ${r.ask_next.join(", ")}.` : ""} Nothing was sent.`); setOpen(""); }); }}>
          {qs.map((q) => (<label key={q.key} className="grid gap-1 text-[12.5px]"><span>{q.q}</span>
            {q.options ? <select className={inp} value={ans[q.key] ?? ""} onChange={(e) => setAns({ ...ans, [q.key]: e.target.value })}><option value="">Not asked yet</option>{q.options.map((o) => <option key={o}>{o}</option>)}</select>
              : <input className={inp} value={ans[q.key] ?? ""} onChange={(e) => setAns({ ...ans, [q.key]: e.target.value })} />}</label>))}
          <div><Button size="sm" variant="primary" type="submit" disabled={busy || !Object.values(ans).some((v) => v.trim())}>{busy ? "Saving…" : "Save answers"}</Button></div>
        </form>
      )}
      {open === "book" && (
        <form className="mt-3 grid gap-2" onSubmit={(e) => { e.preventDefault(); void run(async () => {
          const r = await api<{ message: string; draft: { id: number } }>(`/api/leads/${l.id}/propose-time`, { slots: slots.filter(Boolean).map(iso), minutes: Number(mins), tz: Intl.DateTimeFormat().resolvedOptions().timeZone });
          setQid(r.draft.id); setMsg(r.message); }); }}>
          <p className="text-[12.5px] text-muted-foreground">Up to three times you're free. A draft goes to your approval queue; nothing is sent or booked until you approve it.</p>
          {slots.map((s, i) => <input key={i} type="datetime-local" aria-label={`Time ${i + 1}`} className={inp} value={s} onChange={(e) => setSlots(slots.map((x, j) => (j === i ? e.target.value : x)))} />)}
          <label className="flex items-center gap-2 text-[12.5px]">Length <select className={cn(inp, "w-auto")} value={mins} onChange={(e) => setMins(e.target.value)}>{["15", "30", "45", "60"].map((m) => <option key={m} value={m}>{m} min</option>)}</select></label>
          <div><Button size="sm" variant="primary" type="submit" disabled={busy || !slots.some(Boolean)}>{busy ? "Saving…" : "Draft the invite"}</Button></div>
        </form>
      )}
    </div>
  );
}

/** First-run Leads/Sales canvas. Ghost rows are a labelled example, not data. */
export function LeadsEmpty({ me, go, sales }: { me: Me; go: (k: string) => void; sales?: boolean }) {
  const has = (f: string) => me.features.includes(f);
  return (
    <EmptyCanvas eyebrow={sales ? "Sales agent" : "Leads"}
      title={ov("Nothing in yet. Plug a source in and every enquiry lands here, already scored.", "No leads yet. Connect a source and every enquiry lands here, already scored.")}
      hint={ov("Forms, DMs, your CRM: the second someone enquires they show up here, get a score on your criteria and a reply drafted in your voice. You approve it. Nothing goes out on its own.", "Forms, DMs or your CRM: each enquiry appears here, is scored on your criteria and gets a reply drafted for approval. Nothing is sent on its own.")}
      actions={[...(has("settings") ? [{ label: "Connect a lead source", onClick: () => go("settings"), primary: true }] : []), ...(has("queue") ? [{ label: "Open approval queue", onClick: () => go("queue") }] : [])]}
      steps={[
        { title: "Connect a source", body: "Your form, DM inbox or CRM in Connections. Read-only until you say otherwise." },
        { title: "Scored and routed", body: "Hot goes to a closer, warm to a setter, the rest to nurture, on the criteria you set." },
        { title: sales ? "Reply, script and brief drafted" : "Reply drafted for approval", body: sales ? "A short reply, a setter script and a pre-call brief, all waiting in the approval queue." : "A short reply in your voice waits in the approval queue. You send it, or it never goes." },
      ]}
      prompts={has(ASK_FEATURE) ? ["Write the 5 questions I should ask every new lead", "Draft a DM reply for a warm lead", "What makes a lead hot vs warm?"] : []}
      preview={<GhostRows cols={["Lead", "Source", "Score", "Status"]} rows={[["Sam R.", "Form", "86 · hot", "With Closer"], ["Priya K.", "Instagram DM", "64 · warm", "With Setter"], ["Tom B.", "CRM", "31 · cold", "With Nurture"], ["Ana L.", "Form", "New", "New: not qualified yet"]]} />} />
  );
}
