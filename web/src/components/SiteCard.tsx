import { FunnelConnections } from "./FunnelConnections";
import * as React from "react";
import { CalendarClock, Check, Copy, Download, ExternalLink, FileText, Globe, Inbox, Loader2, Pencil, Rocket, Share2, Sparkles } from "lucide-react";
import { cn } from "@/lib/utils";
import { api } from "@/lib/api";
import { ASK_API } from "@/lib/brand";

export interface SitePage { key: string; label: string; url: string }
export interface SiteWhen { iso: string; label: string; picked: boolean }
export interface SiteDomain { name: string; mode: string; status: string; detail?: string; records?: { type: string; host: string; value: string }[] }
export interface Site { local_calculation?: boolean; slug: string; kind: string; title: string; brand?: string; url: string; pages: SitePage[]; zip: string; submissions?: number; when?: SiteWhen | null;
  published?: { url: string; where: string; at: number } | null; unpublished_at?: number | null; domain?: SiteDomain | null; pay_url?: string | null; ai?: boolean | null;
  versions?: { index: number; at: number; instruction: string }[]; last_instruction?: string; kit?: SiteKit | null; fields?: Record<string, string> }
/** build1: the download pack for a built funnel / tool: a zip of every page + docs, a public live preview, Word and PDF docs. */
export interface SiteKit { preview: string | null; zip: string; fallback: boolean; files: number; docs: { key: string; label: string; docx: string; pdf: string }[] }

const absUrl = (u: string) => (/^https?:\/\//.test(u) ? u : `${window.location.origin}${u.startsWith("/") ? "" : "/"}${u}`);

/** t228u: the PRIMARY result of any build: "Your funnel is live" + one tap to open, share or copy the link. Members never handle files. */
export function LiveBar({ url, live, kind }: { url: string; live: boolean; kind?: string }) {
  const [copied, setCopied] = React.useState(false);
  const what = kind === "tool" ? "tool" : "funnel"; const href = absUrl(url);
  const [manual, setManual] = React.useState(false);
  const timer = React.useRef<number | undefined>(undefined);
  React.useEffect(() => () => window.clearTimeout(timer.current), []);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(href);
      setManual(false); setCopied(true);
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => setCopied(false), 1800);
    } catch { setManual(true); setCopied(false); }
  };
  const share = async () => {
    if (!navigator.share) return copy();
    try { await navigator.share({ url: href, title: 'My ' + what }); }
    catch (error) { if (!(error instanceof Error && error.name === 'AbortError')) setManual(true); }
  };
  return (
    <div data-testid="site-live" className="flex flex-wrap items-center gap-2 bg-ok/5 px-5 py-3">
      <p className="mr-1 flex items-center gap-1.5 text-[14px] font-semibold"><Globe size={14} className="text-ok" aria-hidden /> Your {what} is {live ? "live" : "a private preview"}</p>
      <a data-testid="site-open" href={href} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 rounded-full bg-foreground px-4 py-1.5 text-[13px] font-medium text-background hover:opacity-90"><ExternalLink size={13} aria-hidden /> {live ? "Open your" : "Preview"} {what}</a>
      {live && <>
      <button type="button" data-testid="site-share" onClick={share} className="inline-flex items-center gap-1.5 rounded-full border border-border px-3 py-1.5 text-[12.5px] font-medium hover:bg-muted"><Share2 size={13} aria-hidden /> Share</button>
      <button type="button" data-testid="site-copy" onClick={copy} className="inline-flex items-center gap-1.5 rounded-full border border-border px-3 py-1.5 text-[12.5px] font-medium hover:bg-muted">{copied ? <Check size={13} aria-hidden /> : <Copy size={13} aria-hidden />} {copied ? "Copied" : "Copy link"}</button>
      {manual && <label className="w-full text-[12px]">Copy this link manually
        <input readOnly value={href} onFocus={e => e.target.select()} className="mt-1 w-full rounded border bg-background p-2" />
      </label>}
      </>}
    </div>
  );
}

/** build1 / t228u: the download is SECONDARY: one small optional link; the docs sit behind it. */
export function KitPanel({ kit, local }: { kit: SiteKit; kind?: string; local?: boolean }) {
  return (
    <details data-testid="kit-panel" className="border-t border-border/70 px-5 py-2.5 text-[12px] text-muted-foreground">
      <summary className="cursor-pointer select-none"><span className="inline-flex items-center gap-1"><Download size={12} aria-hidden /> Download your own copy{!local && " (forms stay connected)"}</span>
        {kit.fallback && <span className="ml-2 rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-medium text-amber-900">Template copy: AI writing was off</span>}</summary>
      <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1.5">
        <a data-testid="kit-zip" href={kit.zip} download className="font-medium underline decoration-rule underline-offset-2 hover:text-foreground">Everything (.zip)</a>
        {kit.docs.map((d) => (
          <span key={d.key} className="inline-flex items-center gap-1.5"><FileText size={12} aria-hidden />{d.label}:
            <a href={d.docx} download className="font-medium underline decoration-rule underline-offset-2 hover:text-foreground">Word</a>
            <a href={d.pdf} download className="font-medium underline decoration-rule underline-offset-2 hover:text-foreground">PDF</a></span>))}
      </div>
      <p className="mt-1.5 text-[11px]">You don't need these: your {"funnel"} already runs on the link above.</p>
    </details>
  );
}

/** Stress test 12 Nov (C6): take a page, funnel or webinar offline (visitors get "not found"), and put it back. Asks once before going offline. */
function OfflineToggle({ slug, onOffline }: { slug: string; onOffline: () => void }) {
  const [ask, setAsk] = React.useState(false); const [busy, setBusy] = React.useState(false);
  const [err, setErr] = React.useState("");
  const run = async () => {
    setBusy(true); setErr("");
    try {
      const r = await api<{ ok?: boolean; published?: unknown }>(`${ASK_API}/sites/${slug}/unpublish`, {});
      if (r.ok && r.published === null) onOffline();
      else setErr("Couldn’t verify that the link was taken offline. Please try again.");
    } catch { setErr("Couldn’t take this link offline. Check your connection and try again."); }
    finally { setBusy(false); }
  };
  if (ask) return <span className="inline-flex items-center gap-2 text-[12px]">Take every page offline?<button disabled={busy} onClick={run} className="font-medium text-destructive underline underline-offset-2">Yes, take offline</button><button onClick={() => setAsk(false)} className="text-muted-foreground hover:text-foreground">Cancel</button>{err && <span role="alert" className="text-destructive">{err}</span>}</span>;
  return <button onClick={() => setAsk(true)} className="text-muted-foreground hover:text-destructive">Take offline</button>;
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

/** t974u: what the card calls the build (a landing page is not a "VSL funnel"). */
export const siteKindLabel = (site: Pick<Site, "kind" | "pages">) =>
  site.kind === "webinar" ? "Webinar funnel" : site.kind === "tool" ? "Mini-app" : site.pages[0]?.key === "optin" ? "Opt-in page"
    : site.pages[0]?.label === "Landing page" ? "Landing page" : "VSL funnel";

/** t974u (Junior: "a viewable page they can edit/deploy"): the member's own Publish button on a draft, with one confirmation.
 *  Publishing is the owner's tap on record (POST /sites/:slug/publish); a non-owner's press waits for the owner's Approve. */
export function PublishButton({ slug, onLive }: { slug: string; onLive: (url: string) => void }) {
  const [ask, setAsk] = React.useState(false); const [busy, setBusy] = React.useState(false); const [msg, setMsg] = React.useState<{ ok: boolean; t: string } | null>(null);
  const go = async () => {
    setBusy(true); setMsg(null);
    try {
      const r = await api<{ ok?: boolean; published?: boolean; url?: string; message?: string }>(`${ASK_API}/sites/${slug}/publish`, {});
      if (r.published && r.url) { setAsk(false); setMsg({ ok: true, t: r.message ?? "Live." }); onLive(r.url); }
      else setMsg({ ok: false, t: r.message ?? "Not live yet." });
    } catch (e) { setMsg({ ok: false, t: e instanceof Error && e.message ? e.message : "That didn't publish, so nothing changed." }); }
    setBusy(false);
  };
  if (ask) return (
    <span data-testid="publish-confirm" className="inline-flex flex-wrap items-center gap-2 text-[12.5px]">Publish to a public link? Anyone with the link can open it; you can take it offline any time.
      <button disabled={busy} onClick={go} className="inline-flex items-center gap-1 rounded-full bg-foreground px-3 py-1 font-medium text-background disabled:opacity-50">{busy ? <Loader2 size={12} className="animate-spin" /> : <Rocket size={12} />} Yes, publish</button>
      <button disabled={busy} onClick={() => setAsk(false)} className="text-muted-foreground hover:text-foreground">Cancel</button>
      {msg && <span role={msg.ok ? "status" : "alert"} className={msg.ok ? "text-ok" : "text-destructive"}>{msg.t}</span>}</span>);
  return (<span className="inline-flex items-center gap-2">
    <button data-testid="site-publish" onClick={() => setAsk(true)} className="inline-flex items-center gap-1.5 rounded-full bg-signal px-3.5 py-1.5 text-[12.5px] font-medium text-[var(--signal-foreground,white)] hover:opacity-90"><Rocket size={13} aria-hidden /> Publish</button>
    {msg && <span role={msg.ok ? "status" : "alert"} className={cn("text-[12px]", msg.ok ? "text-ok" : "text-destructive")}>{msg.t}</span>}</span>);
}

const EDIT_FIELDS: [string, string, boolean][] = [["headline", "Headline", false], ["sub", "Subheadline", true], ["cta", "Button text", false], ["eyebrow", "Small label above the headline", false], ["brand", "Business name", false]];
/** t974u: direct text editing (no AI needed). The previous version is kept: "Earlier copy" under Customise brings it back. */
export function EditText({ slug, fields, onSaved }: { slug: string; fields: Record<string, string>; onSaved: (s: Site) => void }) {
  const [open, setOpen] = React.useState(false); const [val, setVal] = React.useState<Record<string, string>>(fields);
  const [busy, setBusy] = React.useState(false); const [msg, setMsg] = React.useState<{ ok: boolean; t: string } | null>(null);
  React.useEffect(() => setVal(fields), [fields]);
  const save = async () => {
    setBusy(true); setMsg(null);
    try {
      const r = await api<Site & { changed?: string[]; message?: string; pending?: boolean }>(`${ASK_API}/sites/${slug}/edit`, { changes: val });
      onSaved(r); setMsg({ ok: true, t: r.pending ? (r.message ?? "Sent for approval.") : r.changed && r.changed.length ? "Saved. The earlier version is kept." : "Nothing changed." });
      if (!r.pending) setOpen(false);
    } catch (e) { setMsg({ ok: false, t: e instanceof Error && e.message ? e.message : "That didn't save, so nothing changed." }); }
    setBusy(false);
  };
  if (!open) return (<span className="inline-flex items-center gap-2"><button data-testid="site-edit" type="button" onClick={() => setOpen(true)} className="inline-flex items-center gap-1 font-medium hover:underline"><Pencil size={12} /> Edit text</button>
    {msg && <span role="status" className={cn("text-[12px]", msg.ok ? "text-ok" : "text-destructive")}>{msg.t}</span>}</span>);
  return (
    <div data-testid="site-edit-form" className="basis-full grid gap-2 rounded-[10px] p-3 ring-1 ring-border">
      {EDIT_FIELDS.map(([k, l, long]) => (
        <label key={k} className="grid gap-1 text-[12px] text-muted-foreground">{l}
          {long ? <textarea value={val[k] ?? ""} maxLength={240} rows={2} onChange={(e) => setVal({ ...val, [k]: e.target.value })} className="rounded-[8px] border border-border bg-background px-2 py-1.5 text-[13px] text-foreground" />
            : <input value={val[k] ?? ""} maxLength={160} onChange={(e) => setVal({ ...val, [k]: e.target.value })} className="rounded-[8px] border border-border bg-background px-2 py-1.5 text-[13px] text-foreground" />}
        </label>))}
      <div className="flex flex-wrap items-center gap-2">
        <button disabled={busy} onClick={save} className="rounded-full bg-foreground px-3 py-1 text-[12.5px] font-medium text-background disabled:opacity-50">{busy ? "Saving" : "Save changes"}</button>
        <button disabled={busy} onClick={() => { setOpen(false); setVal(fields); setMsg(null); }} className="text-[12.5px] text-muted-foreground hover:text-foreground">Cancel</button>
        {msg && <span role={msg.ok ? "status" : "alert"} className={cn("text-[12px]", msg.ok ? "text-ok" : "text-destructive")}>{msg.t}</span>}
      </div>
    </div>
  );
}

/** "2026-11-05T19:00:00+00:00" -> "2026-11-05T19:00" for a datetime-local input (the stored value is already UK wall time). */
const toLocalInput = (iso: string) => iso.slice(0, 16);

/* master I-3: the Schedule step. Date + timezone (Europe/London unless changed) + what kind of session it is. A recording is never called live.
   Reminder emails are drafts for the approval queue; nothing is sent from here. */
const VARIANT_OPTS: [string, string][] = [["recorded", "Recorded, shown at a set time (not live)"], ["live", "Live session"], ["on_demand", "On demand, watch any time (not live)"]];
function WhenRow({ slug, when, onSaved }: { slug: string; when: SiteWhen; onSaved: (w: SiteWhen) => void }) {
  const [edit, setEdit] = React.useState(!when.picked);
  const [val, setVal] = React.useState(when.picked ? toLocalInput(when.iso) : "");
  const [tz, setTz] = React.useState("Europe/London");
  const [variant, setVariant] = React.useState("recorded");
  const [err, setErr] = React.useState(""); const [note, setNote] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const save = async () => {
    setBusy(true); setErr(""); setNote("");
    try {
      const r = await api<{ when: { label: string; picked: boolean }; message?: string }>(`/api/webinar/${slug}/schedule`, variant === "on_demand" ? { variant, tz } : { date: val, tz, variant });
      onSaved({ iso: val || when.iso, label: r.when.label, picked: true }); setNote(r.message || ""); setEdit(false);
    } catch (e) {
      const m = e instanceof Error ? e.message : "";
      if (/not found/i.test(m) && variant !== "on_demand") {   // a webinar page with no event behind it: the page date only
        try { const r = await api<Site>(`${ASK_API}/sites/${slug}/when`, { when: val }); if (r.when) onSaved(r.when); setEdit(false); }
        catch (e2) { setErr(e2 instanceof Error ? e2.message : "Couldn't save that date"); }
      } else setErr(m || "Couldn't save that date");
    }
    finally { setBusy(false); }
  };
  return (
    <div className="mx-5 mt-3 flex flex-wrap items-center gap-x-3 gap-y-2 rounded-[10px] bg-muted/60 px-3 py-2 text-[12.5px]">
      <CalendarClock size={14} className="shrink-0 text-muted-foreground" />
      {edit ? (
        <>
          {!when.picked && <span className="w-full font-medium">Pick a date and time</span>}
          <select aria-label="Kind of session" value={variant} onChange={(e) => setVariant(e.target.value)} className="rounded-[8px] border border-border bg-background px-2 py-1 text-[12.5px]">
            {VARIANT_OPTS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          {variant !== "on_demand" && <input type="datetime-local" aria-label="Webinar date and time" value={val} onChange={(e) => setVal(e.target.value)} className="rounded-[8px] border border-border bg-background px-2 py-1 text-[12.5px]" />}
          <input aria-label="Timezone" value={tz} onChange={(e) => setTz(e.target.value)} className="w-[140px] rounded-[8px] border border-border bg-background px-2 py-1 text-[12.5px]" />
          <button disabled={busy || (!val && variant !== "on_demand")} onClick={save} className="rounded-full bg-foreground px-3 py-1 font-medium text-background disabled:opacity-50">{busy ? "Saving" : "Save"}</button>
          {when.picked && <button onClick={() => { setEdit(false); setErr(""); }} className="text-muted-foreground hover:text-foreground">Cancel</button>}
          {err && <span className="w-full text-[12px] text-destructive">{err}</span>}
        </>
      ) : (
        <>
          <span><span className="font-medium">{when.label}</span></span>
          <button onClick={() => setEdit(true)} className="ml-auto font-medium underline decoration-rule underline-offset-2 hover:text-signal">Change date</button>
          {note && <span role="status" className="w-full text-[12px] text-muted-foreground">{note}</span>}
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
  const local = site.local_calculation === true;
  const pages = local ? site.pages.filter(p => p.key !== "thanks") : site.pages;
  const page = pages[sel] ?? pages[0];
  const [entriesError, setEntriesError] = React.useState(false);
  const revision = React.useRef(0);
  const [count, setCount] = React.useState<number | null>(typeof site.submissions === "number" ? site.submissions : null);
  const fetchSubs = React.useCallback(() => {
    const seq = ++revision.current;
    return api<{ submissions: Sub[]; site?: Site }>(`${ASK_API}/sites/${site.slug}/submissions`).then((r) => {
    if (seq !== revision.current) return null;
    if (r.site?.slug === site.slug) {
      const { published, unpublished_at, local_calculation } = r.site;
      setSite(cur => ({ ...cur, published, unpublished_at, local_calculation }));
    }
    setEntriesError(false);
    setCount(r.submissions.length);
    // The chat message holds the date as it was at build time; the server holds any later "Change date".
    const w = r.site?.when;
    if (w) setWhen((cur) => { if (cur && cur.iso !== w.iso) setVer((v) => v + 1); return cur && cur.iso === w.iso ? cur : w; });
    return r.submissions;
  }); }, [site.slug]);
  const loadSubs = () => (subs !== null ? setSubs(null) : fetchSubs().then(setSubs).catch(() => setEntriesError(true)));
  React.useEffect(() => {   // live count: refresh when the owner comes back from testing the form in the other tab
    const on = () => { if (document.visibilityState === "visible") fetchSubs().then((l) => setSubs((cur) => (cur === null || !l ? cur : l))).catch(() => undefined); };
    on(); window.addEventListener("focus", on); document.addEventListener("visibilitychange", on);
    return () => { ++revision.current; window.removeEventListener("focus", on); document.removeEventListener("visibilitychange", on); };
  }, [fetchSubs]);
  return (
    <div className="mt-3 overflow-hidden rounded-[14px] border border-border bg-card">
      <div className="flex flex-wrap items-center justify-between gap-2 px-5 pt-4">
        <div className="min-w-0">
          <p className="flex items-center gap-1.5 text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase"><Globe size={12} /> {siteKindLabel(site)} · {site.published?.url ? "live" : site.unpublished_at ? "offline" : "draft preview"} · {pages.length} {pages.length === 1 ? "page" : "pages"}</p>
          <p className="mt-0.5 truncate text-[15px] font-medium">{site.title}</p>
        </div>
      </div>
      <div className="mt-3"><LiveBar url={site.published?.url ?? site.pages[0]?.url ?? site.url} live={!!site.published?.url} kind={site.kind} /></div>
      {site.kind === "webinar" && when && <WhenRow slug={site.slug} when={when} onSaved={(w) => { setWhen(w); setVer((v) => v + 1); }} />}
      <div className="mt-3 flex gap-1.5 overflow-x-auto px-5">
        {pages.length > 1 && pages.map((p, i) => (
          <button key={p.key} onClick={() => setSel(i)} className={cn("shrink-0 rounded-full border px-3 py-1 text-[12px]", i === sel ? "border-foreground bg-foreground text-background" : "border-border text-muted-foreground hover:text-foreground")}>{p.label}</button>
        ))}
      </div>
      <div className="grid gap-3 px-5 pt-3 pb-4 sm:grid-cols-[1fr_120px]">
        <a href={page.url} target="_blank" rel="noreferrer" aria-label={`Open ${page.label} (new tab)`} className="group block"><PageThumb key={`d${ver}`} url={ver ? `${page.url}?v=${ver}` : page.url} label={page.label} className="aspect-[16/10] transition group-hover:border-foreground/40" /></a>
        <a href={page.url} target="_blank" rel="noreferrer" aria-label={`Open ${page.label} on a phone (new tab)`} className="hidden sm:block"><PageThumb key={`m${ver}`} url={ver ? `${page.url}?v=${ver}` : page.url} label={`${page.label} on a phone`} className="aspect-[9/19] w-[120px]" /></a>
      </div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-border/70 px-5 py-3 text-[12.5px]">
        <a href={page.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 font-medium underline decoration-rule underline-offset-2 hover:text-signal"><ExternalLink size={12} /> Open {page.label.toLowerCase()}</a>
        {site.domain && <span className="text-[11.5px]">{site.domain.name}: <b className={site.domain.status === "live" ? "text-ok" : "text-muted-foreground"}>{site.domain.status === "live" ? "connected" : "waiting for DNS"}</b></span>}
        {!local && <button onClick={loadSubs} className="inline-flex items-center gap-1 text-muted-foreground hover:text-foreground"><Inbox size={12} /> Form entries{count !== null ? ` (${count})` : ""}</button>}
        {entriesError && <span role="alert">Couldn’t load entries. Try again.</span>}
        {!site.published?.url && <PublishButton slug={site.slug} onLive={(url) => { ++revision.current; setSite(s => ({ ...s, unpublished_at: null, published: { url, where: "hosted", at: Date.now() / 1000 } })); }} />}
        {site.kind !== "tool" && site.fields && <EditText slug={site.slug} fields={site.fields} onSaved={(s2) => { setSite((s) => ({ ...s, ...s2 })); setVer((v) => v + 1); }} />}
        {site.kind !== "tool" && <SiteCustomise slug={site.slug} versions={site.versions ?? []} onSaved={(s2) => { setSite(s2); setVer((v) => v + 1); }} />}
        {site.published?.url && <OfflineToggle slug={site.slug} onOffline={() => { ++revision.current; setSite(s => ({ ...s, published: null, unpublished_at: Date.now()/1000 })); }} />}
        <span className="text-[11.5px] text-muted-foreground">{local ? "Your numbers stay on this device." : label ?? (site.published?.url ? "Live on your public link. Entries land in your workspace; nothing is emailed." : "Entries stay in your workspace; nothing is emailed.")}</span>
      </div>
      {site.kind !== "tool" && <FunnelConnections slug={site.slug} live={!!site.published?.url} landing={site.pages.some(p=>p.url.endsWith("/landing") || p.label==="Landing page")} onSave={()=>{setVer(v=>v+1); void fetchSubs();}} />}
      {site.kit ? <KitPanel kit={site.kit} kind={site.kind} local={local} /> : <details className="border-t border-border/70 px-5 py-2.5 text-[12px] text-muted-foreground"><summary className="cursor-pointer"><Download size={12} className="inline" aria-hidden /> Download your own copy{!local && " (forms stay connected)"}</summary><a href={site.zip} download className="mt-1 inline-block font-medium underline">HTML (.zip)</a></details>}
      {!local && subs !== null && (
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
