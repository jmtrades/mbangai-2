import { FunnelAssets } from "./FunnelAssets";
import { FunnelConnections } from "./FunnelConnections";
/* vslfn: the done-for-you VSL funnel. The intake card (one form, prefilled; only the first four answers needed) and the funnel card:
   phone preview, quality check with fixes, one "Approve & go live" tap, then the live link (Open / Copy / Share), the lead inbox and the
   optional setup (business name, booking link, video, pixel, real proof). The download is a small optional link: the pages already run on the member's link. */
import * as React from "react";
import { Check, Copy, ExternalLink, Inbox, Loader2, Monitor, Rocket, Share2, Smartphone, Upload, Video } from "lucide-react";
import { api } from "@/lib/api";
import { Button, ErrorBox } from "@/components/ui";
import { ASK_API } from "@/lib/brand";
import { cn } from "@/lib/utils";
import { CostLines } from "@/components/credits";
import { creditsChanged } from "@/lib/credits";
import { example } from "@/lib/currency";

type Any = Record<string, unknown>;
const card = "rounded-[16px] border border-border bg-card shadow-[0_1px_0_rgba(0,0,0,0.02),0_8px_24px_-18px_rgba(0,0,0,0.25)]";
const eyebrow = "text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase";
const pill = "inline-flex items-center gap-1.5 rounded-full border border-border px-3 py-1.5 text-[12.5px] font-medium hover:bg-muted disabled:opacity-40";
const input = "h-9 w-full rounded-[10px] border border-border bg-background px-3 text-[13.5px] outline-none focus:border-foreground/40";
const API = `${ASK_API}/vslfunnel`;

interface Field { key: string; q: number; label: string; ph?: string; required?: boolean; default?: string; options?: string[]; value?: string }
const SAY: Record<string, string> = { offer: "Offer", price: "Price", who: "Who", result: "Result", not_for: "Not for", proof: "Proof", booking: "Booking", video: "Video" };

export function VslIntakeCard({ c, onReply }: { c: Any; onReply?: (t: string) => void }) {
  const fields = (c.fields as Field[]) ?? [];
  const [v, setV] = React.useState<Record<string, string>>(() => Object.fromEntries(fields.map((f) => [f.key, String(f.value ?? "") || (f.options ? f.options[0] : "")])));
  const [sent, setSent] = React.useState(false);
  const req = fields.filter((f) => f.required);
  const ok = req.every((f) => (v[f.key] ?? "").trim());
  const send = (t: string) => { if (!onReply) return; setSent(true); onReply(t); };
  const submit = () => ok && send([String(c.submit_header ?? "VSL funnel answers"), ...fields.map((f) => `${SAY[f.key] ?? f.label}: ${(v[f.key] ?? "").trim()}`)].join("\n"));
  const rest = fields.filter((f) => !f.required);
  return (
    <form data-testid="vsl-intake" className={cn(card, "px-5 py-4")} onSubmit={(e) => { e.preventDefault(); submit(); }}>
      <p className={eyebrow}>VSL funnel · about a minute</p>
      <p className="mt-1 text-[15px] font-semibold">{String(c.title ?? "Your VSL funnel")}</p>
      <p className="mt-1 text-[12.5px] text-muted-foreground">{String(c.intro ?? "")}</p>
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        {req.map((f) => (
          <label key={f.key} className="grid gap-1 text-[12.5px]"><span className="text-muted-foreground">{f.label}</span>
            <input className={input} value={v[f.key]} placeholder={f.ph} onChange={(e) => setV({ ...v, [f.key]: e.target.value })} aria-label={f.label} /></label>))}
      </div>
      <details className="mt-3 rounded-[10px] border border-border/70 px-3 py-2 text-[12.5px]">
        <summary className="cursor-pointer text-muted-foreground">Optional: who it's not for, real results, booking link, video (defaults are fine)</summary>
        <div className="mt-2 grid gap-3">
          {rest.map((f) => (
            <label key={f.key} className="grid gap-1"><span className="text-muted-foreground">{f.label}</span>
              {f.options ? <select className={input} value={v[f.key]} onChange={(e) => setV({ ...v, [f.key]: e.target.value })}>{f.options.map((o) => <option key={o}>{o}</option>)}</select>
                : <input className={input} value={v[f.key]} placeholder={f.ph} onChange={(e) => setV({ ...v, [f.key]: e.target.value })} aria-label={f.label} />}
              {f.default && !v[f.key] && <span className="text-[11px] text-muted-foreground">Blank: {f.default}</span>}</label>))}
        </div>
      </details>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <button data-testid="vsl-intake-submit" type="submit" disabled={!ok || !onReply || sent} className="rounded-full bg-foreground px-4 py-1.5 text-[13px] font-medium text-background disabled:opacity-40">Build my funnel</button>
        <span className="text-[11.5px] text-muted-foreground">I write it, build it and host it on your link. Nothing goes live until you approve.</span>
      </div>
    </form>
  );
}

interface Qa { score: number; grade: string; can_publish: boolean; hard_fails: { label: string; match: string }[]; fixes: { label: string; fix: string; lost: number }[] }
interface Lead { token: string; name: string; email: string; phone: string; route: string; route_label: string; status: string; when: string; booked?: number; booked_at?: string; booking?: { booked?: boolean }; windows?: string[]; partial?: number; wait_mins: number; answers?: Record<string, string> }
export interface Funnel { story_count?: number; slug: string; title: string; brand: string; demo: boolean; preview: string; pages: { key: string; label: string; url: string }[]; published: Any | null; live_url: string;
  qa: Qa; todo: { key: string; label: string }[]; copy: Any; script: { short: { n: number; section: string; say: string }[]; long: { n: number; section: string; say: string }[] } | null;
  stats: { applications: number; qualified: number; booked: number; owner_reported?: number }; embed: { button: string; link: string; iframe: string | null } | null; download: string; script_txt: string }

function copyText(t: string, done: () => void) { navigator.clipboard?.writeText(t).then(done).catch(() => null); }

export function LiveBar({ url }: { url: string }) {
  const [cp, setCp] = React.useState(false);
  const share = () => (navigator.share ? navigator.share({ url }).catch(() => null) : copyText(url, () => setCp(true)));
  return (
    <div data-testid="vsl-live" className="flex flex-wrap items-center gap-2 rounded-[12px] border border-ok/30 bg-ok/[0.06] px-4 py-3">
      <Check size={16} className="text-ok" /><span className="text-[13.5px] font-semibold">Your funnel is live</span>
      <span className="min-w-0 flex-1 truncate text-[12.5px] text-muted-foreground">{url}</span>
      <a href={url} target="_blank" rel="noreferrer" className={pill}><ExternalLink size={13} /> Open</a>
      <button type="button" className={pill} onClick={() => copyText(url, () => { setCp(true); setTimeout(() => setCp(false), 1500); })}><Copy size={13} /> {cp ? "Copied" : "Copy"}</button>
      <button type="button" className={pill} onClick={share}><Share2 size={13} /> Share</button>
    </div>
  );
}

export function VslFunnelCard({ c }: { c: Any }) {
  const [f, setF] = React.useState<Funnel>(c.funnel as Funnel);
  const [busy, setBusy] = React.useState(""); const [err, setErr] = React.useState(""); const [tab, setTab] = React.useState<"assets" | "setup" | "leads" | "script" | "share" | "">(c.open_assets ? "assets" : "");
  const [rev, setRev] = React.useState(0);
  const [view, setView] = React.useState<"phone" | "desktop">("phone"); const [page, setPage] = React.useState("watch");
  // One chat can have a build card and later a file-placement card for the
  // same page. Keep both previews current, even if the first GET returns late.
  const pending = React.useRef<AbortController | null>(null);
  React.useEffect(() => {
    const controller = new AbortController();
    pending.current = controller;
    const sync = (event: Event) => {
      const update = (event as CustomEvent<Funnel>).detail;
      if (update?.slug !== f.slug) return;
      controller.abort();
      setF(update);
      setRev(x => x + 1);
    };
    window.addEventListener("workspace:funnel-updated", sync);
    api<Funnel>(`${API}/${f.slug}`, undefined, undefined, controller.signal).then(r => {
      if (!controller.signal.aborted && Array.isArray(r?.pages)) setF(r);
    }).catch(() => null);
    return () => { controller.abort(); window.removeEventListener("workspace:funnel-updated", sync); };
  }, [f.slug]);
  const run = async (k: string, p: () => Promise<Funnel>) => {
    pending.current?.abort();
    setBusy(k); setErr("");
    try {
      const updated = await p();
      if (Array.isArray(updated?.pages)) {
        window.dispatchEvent(new CustomEvent("workspace:funnel-updated", { detail: updated }));
      } else {
        setF(o => ({ ...o, ...(updated as Partial<Funnel>), pages: o.pages }));
        setRev(x => x + 1);
      }
    } catch (e) { setErr((e as Error).message); }
    finally { setBusy(""); }
  };
  const live = !!f.live_url; const qa = f.qa;
  const src = ((f.pages ?? []).find((p) => p.key === page)?.url ?? f.preview);
  return (
    <div data-testid="vsl-funnel" className={card}>
      <div className="px-5 pt-4">
        <p className={eyebrow}>VSL funnel{f.demo ? " · demo" : ""} · 5 pages · hosted for you</p>
        <p className="mt-1 text-[15px] font-semibold">{f.title}</p>
        {live && <div className="mt-3"><LiveBar url={f.live_url} /></div>}
      </div>
      <div className="grid gap-4 px-5 py-4 md:grid-cols-[minmax(0,300px)_1fr]">
        <div>
          <div className="mb-2 flex flex-wrap items-center gap-1.5 text-[12px]">
            {(f.pages ?? []).map((p) => <button key={p.key} type="button" onClick={() => setPage(p.key)} className={cn("rounded-full px-2.5 py-1", page === p.key ? "bg-foreground text-background" : "border border-border")}>{p.label}</button>)}
          </div>
          <div className={cn("mx-auto overflow-hidden rounded-[22px] border-[6px] border-foreground/85 bg-background", view === "phone" ? "h-[520px] w-[270px]" : "h-[360px] w-full")}>
            <iframe key={src + view + rev} title="Funnel preview" src={src} className={cn("origin-top-left border-0", view === "phone" ? "h-[520px] w-[270px]" : "h-[720px] w-[200%] scale-50")} />
          </div>
          <div className="mt-2 flex justify-center gap-1.5">
            <button type="button" className={pill} onClick={() => setView("phone")}><Smartphone size={13} /> Mobile</button>
            <button type="button" className={pill} onClick={() => setView("desktop")}><Monitor size={13} /> Desktop</button>
            <a className={pill} href={src} target="_blank" rel="noreferrer"><ExternalLink size={13} /> Full page</a>
          </div>
        </div>
        <div className="min-w-0 text-[13px]">
          <div className="flex items-center gap-3">
            <div data-testid="vsl-qa" className={cn("grid h-14 w-14 place-items-center rounded-full text-[18px] font-semibold", qa.grade === "ready" ? "bg-ok/10 text-ok" : qa.grade === "fix" ? "bg-amber-100 text-amber-900" : "bg-red-100 text-red-800")}>{qa.score}</div>
            <div><p className="font-semibold">Quality check: {qa.score}/100</p>
              <p className="text-[12px] text-muted-foreground">{qa.grade === "ready" ? "Ready to go live." : qa.grade === "fix" ? "Good to go live; a few things would make it better." : "Not ready yet: fix the items below."}</p></div>
          </div>
          {!!qa.hard_fails.length && <ul className="mt-2 grid gap-1 text-red-800">{qa.hard_fails.map((h, i) => <li key={i}>Fix: {h.label}{h.match ? `: “${h.match}”` : ""}</li>)}</ul>}
          {!!qa.fixes.length && <details className="mt-2"><summary className="cursor-pointer text-muted-foreground">{qa.fixes.length} way{qa.fixes.length === 1 ? "" : "s"} to score higher</summary>
            <ul className="mt-1 grid gap-1">{qa.fixes.map((x, i) => <li key={i}>• {x.fix} <span className="text-muted-foreground">(+{x.lost})</span></li>)}</ul></details>}
          {!live && <button data-testid="vsl-approve" type="button" disabled={!qa.can_publish || !!busy} onClick={() => run("pub", () => api<Funnel>(`${API}/${f.slug}/publish`, {}))}
            className="mt-3 inline-flex items-center gap-2 rounded-full bg-foreground px-4 py-2 text-[13.5px] font-medium text-background disabled:opacity-40">
            {busy === "pub" ? <Loader2 size={14} className="animate-spin" /> : <Rocket size={14} />} Approve &amp; go live</button>}
          {!live && <p className="mt-1.5 text-[11.5px] text-muted-foreground">One tap puts all 5 pages live on your link. Emails and texts to leads stay as drafts in your approval queue.</p>}
          {live && <p className="mt-2 text-[12px] text-muted-foreground">{f.stats.applications} applications · {f.stats.qualified} qualified · {f.stats.booked} confirmed by your calendar{f.stats.owner_reported ? ` · ${f.stats.owner_reported} time set by you` : ""}</p>}
          {!!f.todo.length && <div className="mt-3 rounded-[10px] border border-border/70 px-3 py-2"><p className="text-[12px] font-medium">To make it even better (optional)</p>
            <ul className="mt-1 grid gap-0.5 text-[12px] text-muted-foreground">{f.todo.map((t) => <li key={t.key}>• {t.label}</li>)}</ul></div>}
          <button type="button" data-testid="vsl-chat-assets" aria-expanded={tab === "assets"} disabled={!!busy}
            onClick={() => setTab(tab === "assets" ? "" : "assets")} className={cn(pill, "mt-3 min-h-10 w-full justify-center")}>
            <Video size={16} /> Videos &amp; testimonials{f.story_count ? " (" + f.story_count + ")" : ""}
          </button>
          <button data-testid="vsl-media-open" type="button" onClick={() => setTab(tab === "setup" ? "" : "setup")}
            className={cn("mt-3 flex w-full items-center gap-3 rounded-[12px] border-2 border-dashed border-signal/60 px-3 py-2.5 text-left hover:bg-muted", tab === "setup" && "bg-muted")}>
            <Video size={18} className="shrink-0" />
            <span className="min-w-0"><span className="block text-[13.5px] font-semibold">Your videos &amp; client results</span>
              <span className="block text-[11.5px] text-muted-foreground">{vslMediaLine(f)}</span></span>
            <span className="ml-auto shrink-0 text-[12px] font-medium underline underline-offset-2">{tab === "setup" ? "Close" : "Add / edit"}</span></button>
          <div className="mt-3 flex flex-wrap gap-1.5">
            {(["setup", "leads", "script", "share"] as const).map((k) => <button key={k} type="button" onClick={() => setTab(tab === k ? "" : k)} className={cn(pill, tab === k && "bg-muted")}>
              {k === "setup" ? "Set up" : k === "leads" ? <><Inbox size={13} /> Leads</> : k === "script" ? <><Video size={13} /> Video script</> : <><Share2 size={13} /> Put it on your site</>}</button>)}
          </div>
          {err && <p className="mt-2 text-[12px] text-red-700">{err}</p>}
        </div>
      </div>
      {tab === "assets" && <FunnelAssets funnel={f} run={run} busy={busy} close={() => setTab("")} />}
      {!f.demo && <FunnelConnections slug={f.slug} live={live} />}
      {tab === "setup" && <Setup f={f} busy={busy} run={run} />}
      {tab === "leads" && <Leads slug={f.slug} />}
      {tab === "script" && <Script f={f} />}
      {tab === "share" && <ShareTab f={f} />}
      <div className="border-t border-border/70 px-5 py-2 text-[11.5px] text-muted-foreground">
        Your pages already run on your link, no files needed. <a href={f.download} download className="underline underline-offset-2">Download a copy</a> (optional, for your own website).
      </div>
    </div>
  );
}

function vslMediaLine(f: Funnel): string {
  const cp = (f.copy ?? {}) as Record<string, unknown>; const n = (Array.isArray(cp.proof) ? cp.proof.length : 0) + (f.story_count ?? 0);
  const v = [cp.video || cp.video_file ? "main video added" : "", cp.confirm_video || cp.confirm_video_file ? "confirmation video added" : ""].filter(Boolean);
  return `${v.length ? v.join(" · ") : "No videos yet"} · ${n ? `${n} client result${n === 1 ? "" : "s"} added` : "no client results yet"}. Review placement before sharing.`;
}

function Setup({ f, busy, run }: { f: Funnel; busy: string; run: (k: string, p: () => Promise<Funnel>) => Promise<void> }) {
  const cp = f.copy as Record<string, unknown>;
  const [v, setV] = React.useState<Record<string, string>>({ brand: f.brand === "Your business" ? "" : f.brand, booking_url: String(cp.booking_url ?? ""), video: String(cp.video ?? ""), confirm_video: String(cp.confirm_video ?? ""), pixel: String(cp.pixel ?? "") });
  const [proof, setProof] = React.useState(""); const [real, setReal] = React.useState(false); const [errs, setErrs] = React.useState<string[]>([]);
  const confirmChange = () => !f.live_url || window.confirm("This changes your live page immediately. Apply the update?");
  const save = (p: Record<string, unknown>) => confirmChange() && run("set", async () => { const r = await api<Funnel & { errors?: string[] }>(`${API}/${f.slug}/settings`, p); setErrs(r.errors ?? []); return r; });
  const upload = (which: string, file?: File | null) => file && confirmChange() && run("up", async () => {
    const r = await fetch(`${API}/${f.slug}/video?which=${which}&name=${encodeURIComponent(file.name)}`, { method: "POST", credentials: "same-origin", headers: { "Content-Type": file.type || "application/octet-stream" }, body: file });
    const j = await r.json(); if (!r.ok) throw new Error(String(j.detail ?? "Upload failed")); return j as Funnel; });
  const row = (k: string, label: string, ph: string, help: string) => (
    <label className="grid gap-1"><span className="font-medium">{label}</span>
      <span className="flex gap-2"><input className={input} value={v[k]} placeholder={ph} onChange={(e) => setV({ ...v, [k]: e.target.value })} />
        <button type="button" className={pill} disabled={!!busy} onClick={() => save({ [k]: v[k] })}>Save</button></span>
      <span className="text-[11px] text-muted-foreground">{help}</span></label>);
  return (
    <div data-testid="vsl-setup" className="grid gap-4 border-t border-border/70 px-5 py-4 text-[12.5px] sm:grid-cols-2">
      {row("brand", "Business name", "e.g. Dad Strong Coaching", "Shown at the top of every page.")}
      {row("booking_url", "Booking link", "https://calendly.com/you/call", "Your booking page or calendar. Blank: people pick 3 times and you confirm.")}
      <div className="grid gap-1"><span className="font-medium">Main VSL video (watch page)</span>{(cp.video || cp.video_file) ? <span className="text-[11.5px] text-ok">Added: your video is on the page.</span> : null}
        <span className="flex gap-2"><input className={input} value={v.video} aria-label="Main page video link" placeholder="Paste a YouTube, Vimeo or Loom link" onChange={(e) => setV({ ...v, video: e.target.value })} />
          <button type="button" className={pill} disabled={!!busy} onClick={() => save({ video_url: v.video.trim() })}>Save video</button></span>
        <label className={cn(pill, "w-fit cursor-pointer")}><Upload size={13} /> {busy === "up" ? "Uploading…" : "Choose a video"}
          <input type="file" disabled={!!busy} accept="video/mp4,video/quicktime,video/webm" className="hidden" onChange={(e) => upload("watch", e.target.files?.[0])} /></label>
        <label className={cn(pill, "w-fit cursor-pointer sm:hidden")}>Record a video
          <input type="file" capture="user" disabled={!!busy} accept="video/*" className="hidden"
            onChange={(e) => upload("watch", e.target.files?.[0])} /></label>
        <span className="text-[11px] text-muted-foreground">Until you add one, the page runs as a text page. The script is under “Video script”.</span></div>
      <div className="grid gap-1"><span className="font-medium">Confirmation / thank-you page video (optional)</span>{(cp.confirm_video || cp.confirm_video_file) ? <span className="text-[11.5px] text-ok">Added: your video is on the page.</span> : null}
        <span className="flex gap-2"><input className={input} value={v.confirm_video} aria-label="Welcome video link (optional)" placeholder="Paste a YouTube, Vimeo or Loom link" onChange={(e) => setV({ ...v, confirm_video: e.target.value })} />
          <button type="button" className={pill} disabled={!!busy} onClick={() => save({ confirm_video_url: v.confirm_video.trim() })}>Save video</button></span>
        <label className={cn(pill, "w-fit cursor-pointer")}><Upload size={13} /> Choose a video<input type="file" disabled={!!busy} accept="video/mp4,video/quicktime,video/webm" className="hidden" onChange={(e) => upload("confirm", e.target.files?.[0])} /></label>
        <label className={cn(pill, "w-fit cursor-pointer sm:hidden")}>Record a video
          <input type="file" capture="user" disabled={!!busy} accept="video/*" className="hidden"
            onChange={(e) => upload("confirm", e.target.files?.[0])} /></label></div>
      {row("pixel", "Meta pixel ID (optional)", "15-16 digits", "Fires a booking event only when a qualified lead books, so ads find more people like them.")}
      {!!(Array.isArray(cp.proof) && cp.proof.length && !cp.proof_confirmed) &&
        <div className="grid gap-2 rounded-xl border border-border p-3 sm:col-span-2">
          <strong>Waiting for your permission</strong>
          <p>These results are hidden from visitors. Check every line before sharing.</p>
          {(cp.proof as {name:string;outcome:string;timeframe?:string}[]).map((item,i) =>
            <p key={i}>{item.name} · {item.outcome} {item.timeframe}</p>)}
          <button className={pill} type="button" disabled={!!busy} onClick={() => save({proof_confirmed: true})}>I have permission to share all these results</button>
          <button className={pill} type="button" disabled={!!busy} onClick={() => save({proof: []})}>Discard unconfirmed results</button>
        </div>}
      <div className="grid gap-1"><span className="font-medium">Your client testimonials / results (optional)</span>
        <span className="text-[11px] text-muted-foreground">Real clients only, with permission. Saving replaces the list on your page.{Array.isArray(cp.proof) && cp.proof.length ? ` On your page now: ${(cp.proof as { name?: string }[]).map((x) => x.name ?? "").filter(Boolean).join(", ")}.` : " None on your page yet; nothing is made up for you."}</span>
        <textarea className={cn(input, "h-20 py-2")} value={proof} aria-label="Real client results, one per line" placeholder={"One client per line. Enter the approved name, then their result."} onChange={(e) => { setProof(e.target.value); setReal(false); }} />
        <label className="flex items-center gap-2"><input type="checkbox" checked={real} onChange={(e) => setReal(e.target.checked)} /> These are real results, shared with permission</label>
        <button type="button" className={cn(pill, "w-fit")} disabled={!proof.trim() || !real || !!busy} onClick={() => save({ proof: proof, proof_confirmed: true })}>Save to my page</button></div>
      {!!errs.length && <ul className="text-red-700 sm:col-span-2">{errs.map((x) => <li key={x}>{x}</li>)}</ul>}
    </div>
  );
}

function Leads({ slug }: { slug: string }) {
  const [d, setD] = React.useState<{ leads: Lead[]; statuses: string[]; note: string } | null>(null);
  const load = React.useCallback(() => api<{ leads: Lead[]; statuses: string[]; note: string }>(`${API}/${slug}/leads`).then(setD).catch(() => null), [slug]);
  React.useEffect(() => { load(); const t = setInterval(load, 20000); return () => clearInterval(t); }, [load]);
  const set = (tok: string, p: Record<string, unknown>) => api(`${API}/${slug}/leads/${tok}`, p).then(load).catch(() => null);
  if (!d) return <div className="border-t border-border/70 px-5 py-4"><Loader2 size={14} className="animate-spin" /></div>;
  return (
    <div data-testid="vsl-leads" className="border-t border-border/70 px-5 py-4 text-[12.5px]">
      <div className="flex items-center justify-between"><p className="text-muted-foreground">{d.note}</p><a className="underline underline-offset-2" href={`${API}/${slug}/leads.csv`} download>Export CSV</a></div>
      {!d.leads.length ? <p className="mt-2">No applications yet. They land here the moment someone applies.</p> :
        <ul className="mt-2 grid gap-2">{d.leads.map((l) => (
          <li key={l.token} className="rounded-[10px] border border-border/70 px-3 py-2">
            <div className="flex flex-wrap items-center gap-2"><span className="font-semibold">{l.name || "(no name)"}</span>
              <span className={cn("rounded-full px-2 py-0.5 text-[11px]", l.route === "Q" ? "bg-ok/10 text-ok" : "bg-muted")}>{l.route_label}</span>
              <span className="text-muted-foreground">{l.when}</span>
              {l.status === "New" && l.route === "Q" && <span className="text-[11px] text-amber-800">Waiting {l.wait_mins} min: call them fast</span>}
              <select aria-label="Lead status" className="ml-auto rounded-[8px] border border-border bg-background px-2 py-1" value={l.status} onChange={(e) => set(l.token, { status: e.target.value })}>{d.statuses.map((s) => <option key={s}>{s}</option>)}</select></div>
            <p className="mt-1 text-muted-foreground">{[l.email, l.phone].filter(Boolean).join(" · ")}{l.booked_at ? (l.booking?.booked ? ` · calendar confirmed ${l.booked_at}` : ` · time set by you, not calendar-confirmed: ${l.booked_at}`) : l.windows?.length ? ` · asked for: ${l.windows.join("; ")}` : ""}</p>
            {l.answers && <p className="mt-1">{Object.values(l.answers).filter(Boolean).join(" · ")}</p>}
          </li>))}</ul>}
    </div>
  );
}

function Script({ f }: { f: Funnel }) {
  const [len, setLen] = React.useState<"short" | "long">("short"); const sc = f.script?.[len] ?? [];
  return (
    <div data-testid="vsl-script" className="border-t border-border/70 px-5 py-4 text-[13px]">
      <div className="flex flex-wrap items-center gap-2"><button type="button" className={cn(pill, len === "short" && "bg-muted")} onClick={() => setLen("short")}>Short (~8 min)</button>
        <button type="button" className={cn(pill, len === "long" && "bg-muted")} onClick={() => setLen("long")}>Long (~20 min)</button>
        <a className={pill} href={f.script_txt} target="_blank" rel="noreferrer">Teleprompter view</a></div>
      <ol className="mt-3 grid gap-2">{sc.map((s) => <li key={s.n}><p className="font-semibold">{s.n}. {s.section}</p><p className="whitespace-pre-wrap text-muted-foreground">{s.say}</p></li>)}</ol>
      <p className="mt-2 text-[11.5px] text-muted-foreground">Words in [brackets] are notes for you, not lines to read. Record on your phone and upload it under “Set up”.</p>
    </div>
  );
}

function ShareTab({ f }: { f: Funnel }) {
  const [cp, setCp] = React.useState("");
  if (!f.embed) return <div className="border-t border-border/70 px-5 py-4 text-[12.5px]">Go live first, then you can add a button to your own website here.</div>;
  const items: [string, string][] = [["Your link", f.embed.link], ["A button for your website", f.embed.button], ...(f.embed.iframe ? [["Embed the page", f.embed.iframe] as [string, string]] : [])];
  return (
    <div className="grid gap-3 border-t border-border/70 px-5 py-4 text-[12.5px]">
      {items.map(([k, t]) => <div key={k}><p className="font-medium">{k}</p><div className="mt-1 flex gap-2"><code className="min-w-0 flex-1 truncate rounded-[8px] bg-muted px-2 py-1.5">{t}</code>
        <button type="button" className={pill} onClick={() => copyText(t, () => setCp(k))}><Copy size={13} /> {cp === k ? "Copied" : "Copy"}</button></div></div>)}
      <p className="text-[11.5px] text-muted-foreground">Paste the button anywhere that accepts HTML (WordPress, Squarespace, Wix, Shopify). Or just share the link.</p>
    </div>
  );
}

/* MF-B10: the Build card on the VSL funnels page (A21 estimate and shortfall before the tap). It runs the same funnel build as the chat
   intake, through the normal cost confirmation, and builds a private preview: nothing is public until "Approve & go live" on its card. */
export function VslBuildCard({ onBuilt }: { onBuilt?: () => void }) {
  const [v, setV] = React.useState({ offer: "", price: "", who: "", result: "" });
  const [busy, setBusy] = React.useState(false); const [msg, setMsg] = React.useState(""); const [err, setErr] = React.useState("");
  const ok = (["offer", "price", "who", "result"] as const).every((k) => v[k].trim());
  const go = async () => {
    if (!ok || busy) return;
    setBusy(true); setMsg(""); setErr("");
    try {
      const r = await api<{ paused?: boolean; message?: string; slug?: string }>(`${API}/build`, Object.fromEntries(Object.entries(v).map(([k, x]) => [k, x.trim()])));
      if (r.paused) setMsg(r.message ?? "Paused, nothing lost. Top up and it builds by itself.");
      else { setMsg("Built as a private preview below. Nothing is public until you tap Approve & go live."); onBuilt?.(); }
    } catch (e) { setErr((e as Error).message); }
    finally { setBusy(false); creditsChanged(); }
  };
  const f = (k: keyof typeof v, label: string, ph: string) => (
    <label key={k} className="grid gap-1 text-[12.5px]"><span className="text-muted-foreground">{label}</span>
      <input className={input} aria-label={label} value={v[k]} placeholder={ph} onChange={(e) => setV({ ...v, [k]: e.target.value })} /></label>);
  return (
    <form data-testid="vsl-build" className={cn(card, "px-5 py-4")} onSubmit={(e) => { e.preventDefault(); go(); }}>
      <p className={eyebrow}>Build a VSL funnel</p>
      <div className="mt-2 grid gap-3 sm:grid-cols-2">
        {f("offer", "What do you sell?", "e.g. a 12-week 1:1 fat-loss coaching programme")}{f("price", "What does it cost?", `e.g. ${example("3,000")}`)}
        {f("who", "Who is it for?", "e.g. busy dads over 35")}{f("result", "What result do they get?", "e.g. lose 10 kg in 12 weeks")}
      </div>
      <CostLines className="mt-3" items={[{ key: "funnel_build", label: "VSL funnel", note: "script, every page, the emails and follow-ups" }]} />
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <button data-testid="vsl-build-submit" type="submit" disabled={!ok || busy} className="inline-flex items-center gap-2 rounded-full bg-foreground px-4 py-1.5 text-[13px] font-medium text-background disabled:opacity-40">
          {busy && <Loader2 size={14} className="animate-spin" />} Build</button>
        <span className="text-[11.5px] text-muted-foreground">You confirm the credits first. It's built as a private preview: nothing goes live or gets sent until you approve.</span>
      </div>
      {msg && <p role="status" className="mt-2 text-[12.5px]">{msg}</p>}
      {err && <p className="mt-2 text-[12.5px] text-red-700">{err}</p>}
    </form>
  );
}

export function VslFunnelsScreen() {
  const [list, setList] = React.useState<Funnel[] | null>(null);
  const [err, setErr] = React.useState<unknown>();   // F-099: a failed load says so (it used to read as "No funnels yet")
  const load = React.useCallback(() => { setErr(undefined); setList(null); api<{ funnels: Funnel[] }>(API).then((r) => setList(r.funnels)).catch((e) => setErr(e)); }, []);
  React.useEffect(load, [load]);
  return (
    <div className="mx-auto grid max-w-[1000px] gap-4 px-4 py-6">
      <h1 className="text-[20px] font-semibold">VSL funnels</h1>
      <VslBuildCard onBuilt={load} />
      {err !== undefined ? <div className="grid gap-3"><ErrorBox error={err} /><div><Button onClick={load}>Try again</Button></div></div> :
        list === null ? <Loader2 size={16} className="animate-spin" aria-label="Loading" /> : !list.length ?
        <p className="text-[13.5px] text-muted-foreground">No funnels yet. Build one above, or in the AI chat say “build me a VSL funnel”.</p> :
        list.map((f) => <VslFunnelCard key={f.slug} c={{ funnel: f }} />)}
    </div>
  );
}
