/* P9 #15: the member's OWN clients (people they run ads, webinars or funnels for). Each client keeps its own offer and audience, so
   "build an ad for Harbour Dental" uses the client's facts, not the member's. Pick the client in chat with "For:". Research reads
   public pages only; anything it finds is marked unverified until you confirm it. Removed clients are never used. */
import * as React from "react";
import { api, send, timeLimit, type Me } from "@/lib/api";
import { ASK_API } from "@/lib/brand";
import { Badge, Button, Card, CardHeader, Empty, ErrorBox, LoadingOrSlow, PageHeader } from "@/components/ui";
import { Field, Input, TextArea } from "@/components/form";
import { Md } from "@/components/agent";

interface Sec { user?: string; web?: string | { summary?: string } }
const choices = {
  audience_language: {"en": "English", "es": "Español", "fr": "Français", "pt": "Português", "de": "Deutsch", "it": "Italiano", "nl": "Nederlands", "ar": "العربية", "ru": "Русский", "zh": "中文", "ja": "日本語", "ko": "한국어", "hi": "हिन्दी", "sv": "Svenska", "no": "Norsk", "da": "Dansk", "fi": "Suomi"},
  target_country: Object.fromEntries(["Argentina", "Australia", "Austria", "Belgium", "Brazil", "Canada", "Chile", "China", "Colombia", "Egypt", "France", "Germany", "Hong Kong", "India", "Indonesia", "Ireland", "Italy", "Japan", "Mexico", "Morocco", "Netherlands", "New Zealand", "Nigeria", "Pakistan", "Peru", "Philippines", "Poland", "Portugal", "Qatar", "Saudi Arabia", "Singapore", "South Africa", "South Korea", "Spain", "Sweden", "Switzerland", "Taiwan", "United Arab Emirates", "United Kingdom", "United States"].map(k=>[k,k])),
};
const DETAILS = [
  ["audience_language", "Language for customer-facing work"], ["target_country", "Target country for research"],
  ["niche", "Industry or niche"], ["pain", "What gets in their customers’ way"],
  ["mechanism", "Their method or distinctive process"], ["result", "The outcome they work towards"],
  ["tone", "Voice and words to avoid"], ["voice_samples", "Example of their writing"],
  ["brand_style", "Visual direction, colours and mood"], ["funnel", "Next step for the audience"],
  ["ads", "Ideas, scenes and creative constraints"], ["deliverables", "What customers receive, separated by commas"],
  ["objections", "Questions and objections buyers raise"],
  ["budget", "Ad budget"], ["price", "Offer price"], ["location", "Location"],
  ["channel", "Marketing channel"], ["tools", "Tools"],
] as const;
type Detail = typeof DETAILS[number][0];
export interface Client { id: string; name: string; website?: string; status: string; research_status?: string; dossier?: string; sources?: number; profile?: Partial<Record<Detail, Sec | string>> & { offer?: Sec | string; audience?: Sec | string; notes?: { text: string }[] } }
interface Source { kind?: string; url?: string; title?: string; error?: string }
interface Dossier { note?: string; full?: string; gaps?: string[]; competitors?: string[]; sources?: Source[] }
interface ClientFull { id: string; research_status?: string; sources?: Source[]; profile?: { dossier?: Dossier } }

/** What the research badge says, in plain words. A client with saved research always reads "Research done". */
export const RESEARCH: Record<string, { label: string; tone: "ok" | "warn" | "neutral" }> = {
  done: { label: "Research done", tone: "ok" }, running: { label: "Researching…", tone: "neutral" },
  failed: { label: "Research didn't finish", tone: "warn" }, cancelled: { label: "Research cancelled", tone: "neutral" }, none: { label: "Not researched yet", tone: "neutral" },
};
export const researchState = (s?: string | null) => RESEARCH[String(s || "none")] ?? RESEARCH.none;
const host = (u?: string) => String(u || "").replace(/^https?:\/\/(www\.)?/, "").split("/")[0];
interface BoardTask { id: string; key: string; title: string; state: string; blocked_reason?: string | null; deliverable?: string | null }

const txt = (v: unknown) => (typeof v === "string" ? v : typeof v === "number" ? String(v) : "");
const webText = (w?: Sec["web"]) => {
  const value = typeof w === "string" ? w : txt(w?.summary);
  return /^(Not stated publicly|No public description|Search or the site|No clear call|Check what they're running)/.test(value) ? "" : value;
};
const val = (s?: Sec | string | null) => (typeof s === "string" ? s : txt(s?.user) || webText(s?.web) || "");
const fromWeb = (s?: Sec | string | null) => !!s && typeof s === "object" && !!webText(s.web) && !txt(s.user);

/** 15 Dec sweep: how long the list may take before the page stops waiting and shows Retry. */
export const CLIENTS_TIMEOUT_MS = 20000;
export const CLIENTS_SLOW = "Your clients took too long to load. Nothing was lost. Check your connection and try again.";
/** An old or half-saved record (no name, a profile that is not an object, text saved as a number) still shows as a card; a row with
 *  no id cannot be opened or saved, so it is left out. Anything that is not a list is an empty list. */
export function cleanClients(raw: unknown): Client[] {
  const rows = raw && typeof raw === "object" && Array.isArray((raw as { clients?: unknown }).clients) ? (raw as { clients: unknown[] }).clients : [];
  const out: Client[] = [];
  for (const r of rows) {
    if (!r || typeof r !== "object") continue;
    const c = r as Record<string, unknown>;
    const id = txt(c.id).trim();
    if (!id) continue;
    const p = c.profile && typeof c.profile === "object" && !Array.isArray(c.profile) ? (c.profile as NonNullable<Client["profile"]>) : {};
    out.push({ id, name: txt(c.name).trim() || "Unnamed client", website: txt(c.website) || undefined, status: txt(c.status) || "active",
      research_status: txt(c.research_status) || "none", dossier: txt(c.dossier) || undefined, sources: typeof c.sources === "number" ? c.sources : undefined,
      profile: { ...p, offer: p.offer, audience: p.audience } });
  }
  return out;
}
const plainReason = (r: string) => r.replace(/\s*\([A-Za-z]*(?:Error|Exception)\)/g, "");
const STATE: Record<string, string> = { planned: "Not started", in_progress: "In progress", blocked: "Blocked", done: "Done" };

export default function MyClients(_: { me: Me; go: (k: string) => void }) {
  // The list keeps what it last showed: a failed background refresh never blanks the page, and a first load that fails or never
  // answers ends in an error with Retry (it used to sit on a grey block for as long as the request hung).
  const [st, setSt] = React.useState<{ clients?: Client[]; error?: unknown; loading: boolean }>({ loading: true });
  const seq = React.useRef(0);
  const load = React.useCallback((quiet = false) => {
    const mine = ++seq.current;
    if (!quiet) setSt((s) => ({ clients: s.clients, loading: true }));
    timeLimit(api<unknown>(`${ASK_API}/clients`), CLIENTS_TIMEOUT_MS, CLIENTS_SLOW).then(
      (d) => { if (mine === seq.current) setSt({ clients: cleanClients(d), loading: false }); },
      (error) => { if (mine === seq.current) setSt((s) => (quiet && s.clients ? { ...s, loading: false } : { clients: s.clients, error, loading: false })); },
    );
  }, []);
  React.useEffect(() => { load(); return () => { seq.current++; }; }, [load]);
  const list = { data: st.clients ? { clients: st.clients } : undefined, error: st.error, reload: () => load(true) };
  const nameRef = React.useRef<HTMLInputElement>(null);
  const [name, setName] = React.useState(""); const [site, setSite] = React.useState("");
  const [err, setErr] = React.useState<unknown>(); const [note, setNote] = React.useState("");
  const [research, setResearch] = React.useState(true);
  const [adding, setAdding] = React.useState(false);
  const add = async () => {
    if (adding || !name.trim() || !validSite(site)) return;
    setAdding(true); setErr(undefined); setNote("");
    try {
      const r = await api<{ created: boolean; client: Client }>(`${ASK_API}/clients`, { name: name.trim(), website: site.trim() || undefined, research });
      setName(""); setSite("");
      setNote(r.created ? (research ? "Client added. Review public findings before using them." : "Client added.") : "Existing client opened. Their saved details are still here.");
      list.reload();
    } catch (e) { setErr(e); } finally { setAdding(false); }
  };
  // while a client's research is running the list refreshes itself, so the badge turns to "Research done" without a reload
  const running = !!list.data?.clients.some((c) => c.research_status === "running");
  React.useEffect(() => {
    if (!running) return;
    const t = window.setInterval(() => list.reload(), 4000);
    return () => window.clearInterval(t);
  }, [running]); // eslint-disable-line
  return (
    <>
      <PageHeader title="Clients" subtitle="Save each client’s offer, audience and style here. Choose their name in chat to use those details for ads, webinars and funnels." />
      {note && <p role="status" className="mb-3 text-[12.5px] text-ok">{note}</p>}
      {err !== undefined && <div className="mb-3"><ErrorBox error={err} /></div>}
      <Card className="mb-4">
        <CardHeader title="Add a client" />
        <form onSubmit={(e) => { e.preventDefault(); add(); }} className="grid gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
          <Field label="Client name or creator"><Input ref={nameRef} maxLength={80} disabled={adding} value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Harbour Dental" /></Field>
          <Field label="Website or public profile (optional)"><Input disabled={adding} maxLength={300} value={site} onChange={(e) => setSite(e.target.value)} placeholder="https://" /></Field>
          {!validSite(site) && <p role="alert">Enter a website such as https://demo.example.invalid.</p>}
          <Button type="submit" disabled={adding || !name.trim() || !validSite(site)}>{adding ? "Adding…" : "Add client"}</Button>
          <label className="flex items-start gap-2 pr-8 text-sm text-muted-foreground sm:col-span-3 sm:pr-0">
            <input className="mt-1" type="checkbox" checked={research} onChange={(e) => setResearch(e.target.checked)} />
            Research public pages automatically. I’ll review matches before using them.
          </label>
        </form>
      </Card>
      {st.error !== undefined && (
        <div data-testid="clients-error" className="mb-4 grid gap-3">
          <ErrorBox error={st.error} />
          <div><Button data-testid="clients-retry" onClick={() => load()}>Retry</Button></div>
        </div>)}
      {!list.data ? (st.error === undefined && <LoadingOrSlow label="Loading your clients…" className="h-40" onRetry={() => load()} />) :
        list.data.clients.length === 0 ? <Empty title="No clients yet" hint="Add the first business you work with here, or say “add a new client” in chat. Your own business stays in Business profile."
          action={<Button data-testid="clients-add-first" variant="primary" onClick={() => nameRef.current?.focus()}>Go to form</Button>} /> :
        <div data-testid="clients-list" className="grid min-w-0 grid-cols-1 gap-4 lg:grid-cols-2">{list.data.clients.map((c) => <ClientCard key={c.id} c={c} canMakeAds={_.me.features.includes("ads") && ["owner", "coach"].includes(_.me.user.role)} onChange={list.reload} />)}</div>}
    </>
  );
}

export function ClientCard({ c, canMakeAds, onChange }: { c: Client; canMakeAds: boolean; onChange: () => void }) {
  // Keep only local edits. When background research finishes, untouched fields
  // update immediately without discarding anything typed during the search.
  const [edits, setEdits] = React.useState<Record<string, string>>({});
  const [saving, setSaving] = React.useState(false);
  const [err, setErr] = React.useState<unknown>(); const [msg, setMsg] = React.useState("");
  const save = async () => {
    if (saving || !Object.keys(edits).length) return;
    setErr(undefined); setSaving(true);
    try {
      await api(`${ASK_API}/clients/${c.id}/note`, { fields: edits });
      setMsg("Saved."); onChange(); setEdits({});
    } catch (e) { setErr(e); } finally { setSaving(false); }
  };
  const editor = (id: Detail | "offer" | "audience", label: string) => {
    const value = id === "offer" ? c.profile?.offer : c.profile?.[id];
    const suggestion = fromWeb(value) && edits[id] === undefined;
    const update = (text: string) => { setMsg(""); setEdits((prev) => ({ ...prev, [id]: text })); };
    return <div key={id} className="grid gap-1">
      <Field label={label} hint={suggestion ? "Public research · check this before confirming" : undefined}>
        {id === "audience_language" || id === "target_country" ?
          <select className="min-h-11 w-full rounded-lg border border-border bg-card px-3 text-sm" aria-label={label} disabled={saving}
            value={edits[id] ?? val(value)} onChange={e=>update(e.target.value)}>
            <option value="">{id==="audience_language"?"Follow the brief":"No country preference"}</option>
            {Object.entries(choices[id]).map(([k,v])=><option key={k} value={k}>{v}</option>)}
          </select>
          : <TextArea rows={2} maxLength={600} disabled={saving} value={edits[id] ?? (id === "offer" ? val(value).replace(/^(?:offer:\s*)+/i, "") : val(value))} onChange={(e) => update(e.target.value)} />}
      </Field>
      {suggestion && <button type="button" disabled={saving} className="justify-self-start text-xs underline" onClick={() => update(val(value))}>Use this suggestion</button>}
    </div>;
  };
  const remove = async () => { if (!confirm(`Remove ${c.name} from your clients?`)) return; setErr(undefined); try { await send("DELETE", `${ASK_API}/clients/${c.id}`); onChange(); } catch (e) { setErr(e); } };
  const [board, setBoard] = React.useState<BoardTask[] | null>(null);
  const toggleBoard = async () => {
    if (board) { setBoard(null); return; }
    setErr(undefined);
    try { const r = await api<{ tasks?: BoardTask[] }>(`/api/ops/fulfilment/clients/${encodeURIComponent(c.name)}`); setBoard(r.tasks ?? []); }
    catch (e) { setErr(e); }
  };
  const [full, setFull] = React.useState<ClientFull | null>(null);
  const [busy, setBusy] = React.useState(false);
  const st = c.research_status === "done" && c.dossier?.startsWith("No matching public information")
    ? { label: "No public match", tone: "warn" as const }
    : researchState(c.research_status);
  const loadFull = async () => { const r = await api<ClientFull>(`${ASK_API}/clients/${c.id}`); setFull(r); return r; };
  const toggleResearch = async () => {
    if (full) { setFull(null); return; }
    setErr(undefined);
    try { await loadFull(); } catch (e) { setErr(e); }
  };
  const research = async () => {
    setErr(undefined); setBusy(true);
    try { await api(`${ASK_API}/clients/${c.id}/research`, {}); setFull(null); setMsg("Reading their public pages now. Only pages that match this business are kept."); onChange(); }
    catch (e) { setErr(e); } finally { setBusy(false); }
  };
  // research finished while the panel was open: show the new result
  React.useEffect(() => { if (full && full.research_status !== c.research_status) loadFull().catch(() => undefined); }, [c.research_status]); // eslint-disable-line
  const d = full?.profile?.dossier;
  const links = (full?.sources ?? []).filter((s) => !!s.url);
  const failed = (full?.sources ?? []).find((s) => s.kind === "error" && s.error);
  return (
    <Card className="min-w-0" data-testid="client-card">
      <CardHeader title={<span className="break-words">{c.name}</span>} actions={<span className="flex flex-wrap items-center justify-end gap-1.5">
        <Badge tone={st.tone} className="whitespace-normal" >{st.label}</Badge>
        {c.website && <Badge tone="neutral">{host(c.website).slice(0, 32)}</Badge>}</span>} />
      {err !== undefined && <div className="mb-2"><ErrorBox error={err} /></div>}
      <div className="grid min-w-0 gap-3">
        {c.dossier && !full && <p className="line-clamp-3 text-[13px] break-words text-muted-foreground">{c.dossier}</p>}
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" onClick={toggleResearch} aria-expanded={!!full}>{full ? "Hide research" : "View research"}</Button>
          <Button size="sm" variant="ghost" onClick={research} disabled={busy || c.research_status === "running"}>{c.research_status === "done" ? "Research again" : c.research_status === "running" ? "Researching…" : "Research now"}</Button>
        </div>
        {full && (
          <div data-testid="client-dossier" className="min-w-0 rounded-[10px] bg-muted px-3 py-3 text-[13px]">
            {d?.full || d?.note ? <Md text={String(d.full || d.note)} className="text-[13px] break-words" />
              : failed ? <p className="text-warn">{String(failed.error)}</p>
              : c.research_status === "running" ? <p className="text-muted-foreground">Reading their public pages now. This fills in when it finishes.</p>
              : <p className="text-muted-foreground">No research saved yet. Press “Research now”, or in chat say “research {c.name}”.</p>}
            {!!d?.gaps?.length && <p className="mt-2 text-[12.5px] text-muted-foreground">Not found publicly: {d.gaps.join(", ")}.</p>}
            {!!d?.competitors?.length && <p className="mt-2 text-[12.5px] text-muted-foreground">Also mentioned alongside them: {d.competitors.join("; ")}.</p>}
            {links.length > 0 ? (
              <div className="mt-3">
                <p className="text-[12px] font-medium">Sources ({links.length})</p>
                <ul className="mt-1 grid gap-1">{links.map((s, i) => (
                  <li key={`${s.url}-${i}`} className="min-w-0 text-[12.5px]"><a className="break-all underline underline-offset-2" href={s.url} target="_blank" rel="noreferrer noopener">{s.title || host(s.url)}</a>
                    <span className="text-muted-foreground"> · {host(s.url)}</span></li>))}</ul>
                <p className="mt-2 text-[11.5px] text-muted-foreground">Only pages that match this business by name or website are listed. Public pages are unverified until you confirm them.</p>
              </div>
            ) : (d?.full || d?.note) ? <p className="mt-2 text-[12.5px] text-muted-foreground">No public page matched this business by name or website, so there are no sources to list.</p> : null}
          </div>
        )}
        {editor("offer", "What they sell")}
        {editor("audience", "Who their customers are")}
        <details className="rounded-xl border border-border p-3">
          <summary className="cursor-pointer text-sm font-medium">Voice, visuals and campaign details</summary>
          <div className="mt-3 grid gap-3">{DETAILS.map(([id, label]) => editor(id, label))}</div>
        </details>
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" onClick={save} disabled={saving || !Object.keys(edits).length}>{saving ? "Saving…" : "Save"}</Button>
          <a href={`#/agent?client=${encodeURIComponent(c.id)}`} className="px-2 py-2 text-sm font-medium underline">Start client chat</a>
          <a href={`#/brand?client=${encodeURIComponent(c.id)}`} className="px-2 py-2 text-sm font-medium underline">Brand kit</a>
          {canMakeAds && <a href={`#/ads?client=${encodeURIComponent(c.id)}`} className="px-2 py-2 text-sm font-medium underline">Make ads</a>}
          <Button size="sm" variant="ghost" onClick={toggleBoard}>{board ? "Hide build board" : "Build board"}</Button>
          <Button size="sm" variant="ghost" onClick={remove}>Remove client</Button>
          {msg && <span className="text-[12px] text-ok">{msg}</span>}
        </div>
        {board && (board.length === 0 ? <p className="text-[12.5px] text-muted-foreground">No build yet. In chat, say “Build everything for my client {c.name}” to draft their offer, funnel pages, ads, VSL, onboarding plan and first report.</p> :
          <ul className="grid gap-1.5 text-[13px]">{board.map((t) => (
            <li key={t.id} className="flex flex-wrap items-center gap-2"><span className="min-w-0 flex-1">{t.title}</span>
              <Badge tone={t.state === "done" ? "ok" : t.state === "blocked" ? "warn" : "neutral"}>{STATE[t.state] ?? "Not started"}</Badge>
              {t.deliverable && <a className="text-[12.5px] underline underline-offset-2" href={`#/deliverables?id=${t.deliverable}`}>Open</a>}
              {t.state === "blocked" && t.blocked_reason && <span className="w-full text-[12px] text-muted-foreground">{plainReason(t.blocked_reason)}</span>}</li>))}</ul>)}
      </div>
    </Card>
  );
}

function validSite(value:string) {
  return !value.trim() || /^(?:https?:\/\/)?(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}(?:[/?#][^\s]*)?$/i.test(value.trim());
}
