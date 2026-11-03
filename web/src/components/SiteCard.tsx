import * as React from "react";
import { CalendarClock, Download, ExternalLink, FileText, Globe, Inbox, Loader2, Package, Sparkles } from "lucide-react";
import { cn } from "@/lib/utils";
import { api } from "@/lib/api";
import { ASK_API } from "@/lib/brand";

export interface SitePage { key: string; label: string; url: string }
export interface SiteWhen { iso: string; label: string; picked: boolean }
export interface SiteDomain { name: string; mode: string; status: string; detail?: string; records?: { type: string; host: string; value: string }[] }
export interface Site { slug: string; kind: string; title: string; brand?: string; url: string; pages: SitePage[]; zip: string; submissions?: number; when?: SiteWhen | null;
  published?: { url: string; where: string; at: number } | null; domain?: SiteDomain | null; pay_url?: string | null; ai?: boolean | null;
  versions?: { index: number; at: number; instruction: string }[]; last_instruction?: string; kit?: SiteKit | null }
/** build1: the download pack for a built funnel / tool: a zip of every page + docs, a public live preview, Word and PDF docs. */
export interface SiteKit { preview: string | null; zip: string; fallback: boolean; files: number; docs: { key: string; label: string; docx: string; pdf: string }[] }

export function KitPanel({ kit, kind }: { kit: SiteKit; kind?: string }) {
  return (
    <div data-testid="kit-panel" className="border-t border-border/70 px-5 py-3 text-[12.5px]">
      <div className="flex flex-wrap items-center gap-2">
        <a data-testid="kit-zip" href={kit.zip} download className="inline-flex items-center gap-1.5 rounded-full bg-foreground px-3.5 py-1.5 font-medium text-background hover:opacity-90"><Package size={13} aria-hidden /> Download pack (.zip)</a>
        {kit.preview && <a data-testid="kit-preview" href={kit.preview} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 rounded-full border border-border px-3 py-1.5 font-medium hover:bg-muted"><ExternalLink size={13} aria-hidden /> Live preview</a>}
        <span className="text-[11.5px] text-muted-foreground">{kit.files} files: {kind === "tool" ? "the working tool" : "every page"} as HTML/CSS/JS (runs on any host) + the docs below</span>
        {kit.fallback && <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-medium text-amber-900">Template fallback: AI writing was off</span>}
      </div>
      {!!kit.docs.length && <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1.5">{kit.docs.map((d) => (
        <li key={d.key} className="inline-flex items-center gap-1.5"><FileText size={12} className="text-muted-foreground" aria-hidden />{d.label}:
          <a href={d.docx} download className="font-medium underline decoration-rule underline-offset-2 hover:text-signal">Word</a>
          <a href={d.pdf} download className="font-medium underline decoration-rule underline-offset-2 hover:text-signal">PDF</a></li>))}</ul>}
    </div>
  );
}

/** Customise with AI for built pages (t208u): rewrite the copy from an instruction, from scratch or on the method; earlier copy kept. */
function SiteCustomise({ slug, versions, onSaved }: { slug: string; versions: NonNullable<Site["versions"]>; onSaved: (s: Site) => void }) {
  const [open, setOpen] = React.useState(false); const [text, setText] = React.useState(""); const [busy, setBusy] = React.useState(false);
  const [msg, setMsg] = React.useState<{ ok: boolean; t: string } | null>(null);
  const go = async (body: Record<string, unknown>, url = "customise") => {
    setBusy(true); setMsg(null);
    try { const r = await api<Site>(`${ASK_API}/sites/${slug}/${url}`, body); onSaved(r); setText(""); setMsg({ ok: true, t: url === "restore" ? "Earlier copy restored. The other version is kept." : "Pages rewritten with AI. The earlier copy is kept below." }); }
    catch (e) { setMsg({ ok: false, t: e instanceof Error && e.message ? e.message : "That didn't work, so nothing changed." }); }
    setBusy(false);
  };
  if (!open) return <button type="button" onClick={() => setOpen(true)} className="inline-flex items-center gap-1 font-medium text-signal hover:underline"><Sparkles size={12} /> Customise with AI</button>;
  return (
    <div data-testid="customise-ai" className="basis-full rounded-[10px] p-3 ring-1 ring-[color-mix(in_oklab,var(--signal)_30%,transparent)]">
      <textarea aria-label="What to change on the pages" rows={2} maxLength={800} value={text} onChange={(e) => setText(e.target.value)} placeholder="e.g. make the headline more direct and aim the page at dentists"
        className="w-full min-w-0 rounded-[8px] bg-background p-2 text-[13px] ring-1 ring-border outline-none focus-visible:ring-2 focus-visible:ring-ring" />
      <div className="mt-2 flex flex-wrap gap-2">
        <button type="button" disabled={busy} onClick={() => text.trim() ? go({ instruction: text.trim() }) : setMsg({ ok: false, t: "Type what to change first." })} className="rounded-full bg-foreground px-3 py-1 text-[12px] font-medium text-background disabled:opacity-60">{busy ? <Loader2 size={12} className="inline animate-spin" /> : "Apply with AI"}</button>
        <button type="button" disabled={busy} onClick={() => go({ instruction: text.trim(), mode: "scratch" })} className="rounded-full border border-border px-3 py-1 text-[12px] disabled:opacity-60">Rewrite fully (custom)</button>
        <button type="button" disabled={busy} onClick={() => go({ instruction: text.trim(), mode: "method" })} className="rounded-full border border-border px-3 py-1 text-[12px] disabled:opacity-60">Rewrite on the method</button>
      </div>
      {msg && <p role="status" className={cn("mt-2 text-[12px]", msg.ok ? "text-ok" : "text-amber-800")}>{msg.t}</p>}
      {versions.length > 0 && <p className="mt-2 flex flex-wrap items-center gap-1.5 text-[11.5px] text-muted-foreground">Earlier copy:
        {versions.map((v) => <button key={v.index} type="button" disabled={busy} onClick={() => go({ index: v.index }, "restore")} title={v.instruction || "original"} className="rounded-full border border-border px-2 py-0.5 hover:text-foreground">
          {new Date(v.at * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}{v.instruction ? ` · ${v.instruction.slice(0, 30)}` : " · original"}</button>)}</p>}
    </div>
  );
}

/** "2026-11-05T19:00:00+00:00" -> "2026-11-05T19:00" for a datetime-local input (the stored value is already UK wall time). */
const toLocalInput = (iso: string) => iso.slice(0, 16);

function WhenRow({ slug, when, onSaved }: { slug: string; when: SiteWhen; onSaved: (w: SiteWhen) => void }) {
  const [edit, setEdit] = React.useState(false);
  const [val, setVal] = React.useState(toLocalInput(when.iso));
  const [err, setErr] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const save = async () => {
    setBusy(true); setErr("");
    try { const r = await api<Site>(`${ASK_API}/sites/${slug}/when`, { when: val }); if (r.when) onSaved(r.when); setEdit(false); }
    catch (e) { setErr(e instanceof Error ? e.message : "Couldn't save that date"); }
    finally { setBusy(false); }
  };
  return (
    <div className="mx-5 mt-3 flex flex-wrap items-center gap-x-3 gap-y-2 rounded-[10px] bg-muted/60 px-3 py-2 text-[12.5px]">
      <CalendarClock size={14} className="shrink-0 text-muted-foreground" />
      {edit ? (
        <>
          <input type="datetime-local" aria-label="Webinar date and time (UK)" value={val} onChange={(e) => setVal(e.target.value)} className="rounded-[8px] border border-border bg-background px-2 py-1 text-[12.5px]" />
          <span className="text-muted-foreground">UK time</span>
          <button disabled={busy || !val} onClick={save} className="rounded-full bg-foreground px-3 py-1 font-medium text-background disabled:opacity-50">{busy ? "Saving" : "Save"}</button>
          <button onClick={() => { setEdit(false); setErr(""); }} className="text-muted-foreground hover:text-foreground">Cancel</button>
          {err && <span className="w-full text-[12px] text-destructive">{err}</span>}
        </>
      ) : (
        <>
          <span><span className="font-medium">{when.label}</span>{!when.picked && <span className="text-muted-foreground"> · suggested, change it before you share</span>}</span>
          <button onClick={() => setEdit(true)} className="ml-auto font-medium underline decoration-rule underline-offset-2 hover:text-signal">Change date</button>
        </>
      )}
    </div>
  );
}
interface Sub { page: string; fields: Record<string, string>; at: number }

/** Live, scaled preview of one built page. Scripts may run (mini-apps render with JS) but the frame has an opaque origin
 *  (no allow-same-origin), so it cannot read cookies or the app; pointer-events are off, so it is display-only. */
export function PageThumb({ url, label, className }: { url: string; label: string; className?: string }) {
  return (
    <div className={cn("relative overflow-hidden rounded-[10px] border border-border bg-background", className)}>
      <iframe title={label} src={url} loading="lazy" tabIndex={-1} aria-hidden="true" sandbox="allow-scripts"
        className="pointer-events-none absolute top-0 left-0 h-[300%] w-[300%] origin-top-left scale-[0.3333] border-0" />
    </div>
  );
}

/** The chat card for a built funnel: page previews, open each live, see form entries, download the HTML. */
export function SiteCard({ site: site0, label }: { site: Site; label?: string }) {
  const [site, setSite] = React.useState(site0);
  React.useEffect(() => setSite(site0), [site0]);
  const [sel, setSel] = React.useState(0);
  const [when, setWhen] = React.useState<SiteWhen | null | undefined>(site.when);
  const [ver, setVer] = React.useState(0);
  const [subs, setSubs] = React.useState<Sub[] | null>(null);
  const page = site.pages[sel] ?? site.pages[0];
  const [count, setCount] = React.useState<number | null>(typeof site.submissions === "number" ? site.submissions : null);
  const fetchSubs = React.useCallback(() => api<{ submissions: Sub[]; site?: Site }>(`${ASK_API}/sites/${site.slug}/submissions`).then((r) => {
    setCount(r.submissions.length);
    // The chat message holds the date as it was at build time; the server holds any later "Change date".
    const w = r.site?.when;
    if (w) setWhen((cur) => { if (cur && cur.iso !== w.iso) setVer((v) => v + 1); return cur && cur.iso === w.iso ? cur : w; });
    return r.submissions;
  }), [site.slug]);
  const loadSubs = () => (subs !== null ? setSubs(null) : fetchSubs().then(setSubs).catch(() => setSubs([])));
  React.useEffect(() => {   // live count: refresh when the owner comes back from testing the form in the other tab
    const on = () => { if (document.visibilityState === "visible") fetchSubs().then((l) => setSubs((cur) => (cur === null ? cur : l))).catch(() => undefined); };
    on(); window.addEventListener("focus", on); document.addEventListener("visibilitychange", on);
    return () => { window.removeEventListener("focus", on); document.removeEventListener("visibilitychange", on); };
  }, [fetchSubs]);
  return (
    <div className="mt-3 overflow-hidden rounded-[14px] border border-border bg-card">
      <div className="flex flex-wrap items-center justify-between gap-2 px-5 pt-4">
        <div className="min-w-0">
          <p className="flex items-center gap-1.5 text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase"><Globe size={12} /> {site.kind === "webinar" ? "Webinar funnel" : site.kind === "tool" ? "Mini-app" : "VSL funnel"} · {site.published ? "live" : "built"} · {site.pages.length} pages</p>
          <p className="mt-0.5 truncate text-[15px] font-medium">{site.title}</p>
        </div>
        <a href={site.kit?.zip ?? site.zip} download className="inline-flex items-center gap-1.5 rounded-full border border-border px-3 py-1.5 text-[12.5px] font-medium hover:bg-muted"><Download size={13} /> {site.kit ? "Download pack" : "HTML (.zip)"}</a>
      </div>
      {site.kind === "webinar" && when && <WhenRow slug={site.slug} when={when} onSaved={(w) => { setWhen(w); setVer((v) => v + 1); }} />}
      <div className="mt-3 flex gap-1.5 overflow-x-auto px-5">
        {site.pages.map((p, i) => (
          <button key={p.key} onClick={() => setSel(i)} className={cn("shrink-0 rounded-full border px-3 py-1 text-[12px]", i === sel ? "border-foreground bg-foreground text-background" : "border-border text-muted-foreground hover:text-foreground")}>{p.label}</button>
        ))}
      </div>
      <div className="grid gap-3 px-5 pt-3 pb-4 sm:grid-cols-[1fr_120px]">
        <a href={page.url} target="_blank" rel="noreferrer" className="group block"><PageThumb key={`d${ver}`} url={ver ? `${page.url}?v=${ver}` : page.url} label={page.label} className="aspect-[16/10] transition group-hover:border-foreground/40" /></a>
        <a href={page.url} target="_blank" rel="noreferrer" className="hidden sm:block"><PageThumb key={`m${ver}`} url={ver ? `${page.url}?v=${ver}` : page.url} label={`${page.label} on a phone`} className="aspect-[9/19] w-[120px]" /></a>
      </div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-border/70 px-5 py-3 text-[12.5px]">
        <a href={page.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 font-medium underline decoration-rule underline-offset-2 hover:text-signal"><ExternalLink size={12} /> Open {page.label.toLowerCase()}</a>
        {site.published?.url && <a href={site.published.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 font-medium text-ok underline decoration-rule underline-offset-2"><Globe size={12} /> Live link</a>}
        {site.domain && <span className="text-[11.5px]">{site.domain.name}: <b className={site.domain.status === "live" ? "text-ok" : "text-muted-foreground"}>{site.domain.status === "live" ? "connected" : "waiting for DNS"}</b></span>}
        <button onClick={loadSubs} className="inline-flex items-center gap-1 text-muted-foreground hover:text-foreground"><Inbox size={12} /> Form entries{count !== null ? ` (${count})` : ""}</button>
        {site.kind !== "tool" && <SiteCustomise slug={site.slug} versions={site.versions ?? []} onSaved={(s2) => { setSite(s2); setVer((v) => v + 1); }} />}
        <span className="text-[11.5px] text-muted-foreground">{label ?? "Preview, not live. Entries stay in your workspace; nothing is emailed."}</span>
      </div>
      {site.kit && <KitPanel kit={site.kit} kind={site.kind} />}
      {subs !== null && (
        <div className="border-t border-border/70 px-5 py-3 text-[12.5px]">
          {subs.length === 0 ? <p className="text-muted-foreground">No entries yet. Open the page and fill the form to test it.</p> :
            <ul className="grid gap-1.5">{subs.slice(0, 8).map((s, i) => <li key={i} className="rounded-[8px] bg-background px-3 py-2"><span className="font-medium">{s.fields.name || s.fields.email || "Entry"}</span> <span className="text-muted-foreground">· {s.page} · {new Date(s.at * 1000).toLocaleString()}</span></li>)}</ul>}
        </div>
      )}
    </div>
  );
}

export interface DomainRow { domain: string; status: string; price?: { registration?: string; renewal?: string; currency?: string; source?: string; display?: string } | null; checkout: { name: string; url: string }[] }
/** Domain search result: availability (RDAP) + public price + registrar checkout links. The owner buys and pays at the registrar. */
export function DomainCard({ rows, note }: { rows: DomainRow[]; note?: string }) {
  return (
    <div className="mt-3 overflow-hidden rounded-[14px] border border-border bg-card">
      <p className="flex items-center gap-1.5 px-5 pt-4 text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase"><Globe size={12} /> Domain check</p>
      <ul className="mt-2 divide-y divide-border/70">{rows.map((r) => (
        <li key={r.domain} className="flex flex-wrap items-center justify-between gap-2 px-5 py-2.5 text-[13px]">
          <span className="font-medium">{r.domain} <span className={cn("ml-1 text-[11.5px]", r.status === "available" ? "text-ok" : "text-muted-foreground")}>{r.status === "available" ? "available" : r.status === "taken" ? "taken" : "couldn't check"}</span>
            {r.price?.registration && r.status !== "taken" ? <span className="ml-2 text-[11.5px] text-muted-foreground">{r.price.display || `US$${r.price.registration} first year · renews US$${r.price.renewal}`}</span> : null}</span>
          {r.status !== "taken" && <span className="flex gap-2">{r.checkout.map((c, i) => <a key={c.name} href={c.url} target="_blank" rel="noreferrer" className={cn("rounded-full px-3 py-1 text-[12px] font-medium", i === 0 ? "bg-foreground text-background" : "border border-border hover:bg-muted")}>Buy at {c.name}</a>)}</span>}
        </li>))}</ul>
      <p className="border-t border-border/70 px-5 py-3 text-[11.5px] text-muted-foreground">{note ?? "You buy and pay at the registrar yourself; nothing is bought or charged from here. Then tell me 'I bought it' and I'll set it up."}</p>
    </div>
  );
}
