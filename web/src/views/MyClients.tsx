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
const briefFields = {
  mechanism: "How does this creator teach or deliver the work?",
  result: "What does the audience want to achieve?",
  pain: "Where does the audience get stuck?",
  deliverables: "What’s included in the offer?",
  objections: "What would stop someone signing up?",
  tone: "How should this sound?",
};
type BriefKey = keyof typeof briefFields;
const keys = Object.keys(briefFields) as BriefKey[];
interface Client { id: string; name: string; website?: string; status: string; research_status?: string; dossier?: string; sources?: number; profile?: Partial<Record<BriefKey, Sec>> & { offer?: Sec | string; audience?: Sec | string; notes?: { text: string }[] } }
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
const webText = (w?: Sec["web"]) => (typeof w === "string" ? w : txt(w?.summary));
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
      profile: { ...Object.fromEntries(keys.filter((k) => p[k]).map((k) => [k, p[k]])), offer: p.offer, audience: p.audience } });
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
  const [adding, setAdding] = React.useState(false);
  const add = async () => {
    if (adding || !name.trim()) return;
    setAdding(true); setErr(undefined); setNote("");
    try {
      const r = await api<{ created: boolean }>(`${ASK_API}/clients`, { name: name.trim(), website: site.trim() || undefined, research: true });
      setName(""); setSite(""); setNote(r.created ? "Client saved. Review the public research below and confirm the offer and audience." : "Existing client found. Check their saved details below.");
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
      <PageHeader title="Clients" subtitle="Save each creator’s offer, audience and voice. Choose their name in chat to use their brief." />
      {note && <p role="status" className="mb-3 text-[12.5px] text-ok">{note}</p>}
      {err !== undefined && <div className="mb-3"><ErrorBox error={err} /></div>}
      <Card className="mb-4">
        <CardHeader title="Add a client" />
        <div className="grid gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
          <Field label="Creator or client name"><Input maxLength={80} disabled={adding} ref={nameRef} value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. After Hours Piano" /></Field>
          <Field label="Website (optional, public pages only)"><Input inputMode="url" disabled={adding} value={site} onChange={(e) => setSite(e.target.value)} placeholder="example.com" /></Field>
          <Button variant="primary" onClick={add} disabled={adding || name.trim().length < 2}>{adding ? "Adding…" : "Add client"}</Button>
        </div>
      </Card>
      {st.error !== undefined && (
        <div data-testid="clients-error" className="mb-4 grid gap-3">
          <ErrorBox error={st.error} />
          <div><Button data-testid="clients-retry" onClick={() => load()}>Retry</Button></div>
        </div>)}
      {!list.data ? (st.error === undefined && <LoadingOrSlow label="Loading your clients…" className="h-40" onRetry={() => load()} />) :
        list.data.clients.length === 0 ? <Empty title="No clients yet" hint="Add the first business you work with here, or say “add a new client” in chat. Your own business stays in Business profile."
          action={<Button data-testid="clients-add-first" variant="primary" onClick={() => nameRef.current?.focus()}>Add a client</Button>} /> :
        <div data-testid="clients-list" className="grid min-w-0 grid-cols-1 gap-4 lg:grid-cols-2">{list.data.clients.map((c) => <ClientCard key={c.id} c={c} onChange={list.reload} />)}</div>}
    </>
  );
}

function ClientCard({ c, onChange }: { c: Client; onChange: () => void }) {
  const [offer, setOffer] = React.useState(val(c.profile?.offer)); const [aud, setAud] = React.useState(val(c.profile?.audience));
  const [err, setErr] = React.useState<unknown>(); const [msg, setMsg] = React.useState("");
  const [edits, setEdits] = React.useState<Partial<Record<BriefKey, string>>>({});
  const [saving, setSaving] = React.useState(false);
  const previous = React.useRef({ offer, aud });
  React.useEffect(() => {
    const old = previous.current;
    const next = { offer: val(c.profile?.offer), aud: val(c.profile?.audience) };
    setOffer((v) => v === old.offer ? next.offer : v);
    setAud((v) => v === old.aud ? next.aud : v);
    previous.current = next;
  }, [c.profile]);
  const save = async () => {
    if (saving) return;
    setSaving(true); setMsg(""); setErr(undefined);
    try {
      if (offer !== val(c.profile?.offer)) await api(`${ASK_API}/clients/${c.id}/note`, { field: "offer", text: offer });
      if (aud !== val(c.profile?.audience)) await api(`${ASK_API}/clients/${c.id}/note`, { field: "audience", text: aud });
      for (const field of keys) {
        const text = edits[field];
        if (text !== undefined && text !== val(c.profile?.[field])) {
          await api(`${ASK_API}/clients/${c.id}/note`, { field, text });
        }
      }
      setMsg("Saved.");
    } catch (e) { setErr(e); } finally { setSaving(false); onChange(); }
  };
  const confirmField = async (field: "offer" | "audience", text: string) => {
    setErr(undefined);
    try { await api(`${ASK_API}/clients/${c.id}/note`, { field, text }); setMsg("Confirmed."); onChange(); }
    catch (e) { setErr(e); }
  };
  const remove = async () => { setErr(undefined); try { await send("DELETE", `${ASK_API}/clients/${c.id}`); onChange(); } catch (e) { setErr(e); } };
  const [board, setBoard] = React.useState<BoardTask[] | null>(null);
  const toggleBoard = async () => {
    if (board) { setBoard(null); return; }
    setErr(undefined);
    try { const r = await api<{ tasks?: BoardTask[] }>(`/api/ops/fulfilment/clients/${encodeURIComponent(c.name)}`); setBoard(r.tasks ?? []); }
    catch (e) { setErr(e); }
  };
  const [full, setFull] = React.useState<ClientFull | null>(null);
  const [busy, setBusy] = React.useState(false);
  const st = researchState(c.research_status);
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
        <Field label="What they sell" hint={fromWeb(c.profile?.offer) ? "From their public pages: unverified until you confirm it" : undefined}>
          <TextArea maxLength={600} rows={2} value={offer} onChange={(e) => setOffer(e.target.value)} /></Field>
        {fromWeb(c.profile?.offer) && offer.trim() && <Button size="sm" variant="ghost" onClick={() => confirmField("offer", offer)}>Confirm offer</Button>}
        <Field label="Who their customers are" hint={fromWeb(c.profile?.audience) ? "From their public pages: unverified until you confirm it" : undefined}>
          <TextArea maxLength={600} rows={2} value={aud} onChange={(e) => setAud(e.target.value)} /></Field>
        <details className="rounded-xl border border-border p-3">
          <summary className="cursor-pointer text-[13px] font-medium text-signal">Creative brief</summary>
          <div className="mt-3 grid gap-4">
            {keys.map((k) => <Field key={k} label={briefFields[k]}>
              <TextArea rows={2} maxLength={600} disabled={saving} value={edits[k] ?? val(c.profile?.[k])}
                onChange={(e) => { setMsg(""); setEdits({ ...edits, [k]: e.target.value }); }} />
            </Field>)}
          </div>
        </details>
        <div className="flex flex-wrap items-center gap-2">
          {fromWeb(c.profile?.audience) && aud.trim() && <Button size="sm" variant="ghost" onClick={() => confirmField("audience", aud)}>Confirm audience</Button>}
          <Button variant="primary" size="sm" disabled={saving} onClick={save}>{saving ? "Saving…" : "Save"}</Button>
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
