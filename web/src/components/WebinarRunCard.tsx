import { refreshFailed } from "@/components/ActionNotice";
import { PhotoPlacement } from "./PhotoPlacement";
import { FunnelConnections } from "./FunnelConnections";
/* webrun: the done-for-you webinar. Intake card (two answers needed), then the webinar card: page preview, quality check, one
   "Approve & go live" tap, the live registration link, host controls on the day (open the room, slides, show the offer, end, replay),
   the chat with replies, registrants with attendance and show rate, and setup (time, how you present, links, uploads). Nothing is sent
   without approval: reminders and follow-ups wait in the approval queue as drafts. */
import * as React from "react";
import { CalendarClock, ExternalLink, FileDown, Loader2, Monitor, Radio, Rocket, Smartphone, Upload, Users, Video } from "lucide-react";
import { api } from "@/lib/api";
import { Button, ErrorBox, Skeleton } from "@/components/ui";
import { ASK_API } from "@/lib/brand";
import { cn } from "@/lib/utils";
import { LiveBar } from "@/components/VslFunnelCard";
import { Inline, NeedsInput } from "@/components/agent";
import { CostLines } from "@/components/credits";
import { creditsChanged } from "@/lib/credits";
import { example } from "@/lib/currency";

type Any = Record<string, unknown>;
const card = "rounded-[16px] border border-border bg-card shadow-[0_1px_0_rgba(0,0,0,0.02),0_8px_24px_-18px_rgba(0,0,0,0.25)]";
const eyebrow = "text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase";
const pill = "inline-flex items-center gap-1.5 rounded-full border border-border px-3 py-1.5 text-[12.5px] font-medium hover:bg-muted disabled:opacity-40";
const input = "h-9 w-full rounded-[10px] border border-border bg-background px-3 text-[13.5px] outline-none focus:border-foreground/40";
const API = `${ASK_API}/webinarrun`;

interface Field { key: string; label: string; ph?: string; required?: boolean; default?: string; options?: string[]; value?: string }

export function WebinarIntakeCard({ c, onReply }: { c: Any; onReply?: (t: string) => void }) {
  const fields = (c.fields as Field[]) ?? [];
  const [v, setV] = React.useState<Record<string, string>>(() => Object.fromEntries(fields.map((f) => [f.key, String(f.value ?? "") || (f.options ? f.options[0] : "")])));
  const [sent, setSent] = React.useState(false);
  const req = fields.filter((f) => f.required); const rest = fields.filter((f) => !f.required);
  const ok = req.every((f) => (v[f.key] ?? "").trim());
  const submit = () => { if (!ok || !onReply) return; setSent(true); onReply([String(c.submit_header ?? "Webinar answers"), ...fields.map((f) => `${f.label}: ${(v[f.key] ?? "").trim()}`)].join("\n")); };
  const one = (f: Field) => (
    <label key={f.key} className="grid gap-1 text-[12.5px]"><span className="text-muted-foreground">{f.label}</span>
      {f.options ? <select className={input} value={v[f.key]} onChange={(e) => setV({ ...v, [f.key]: e.target.value })}>{f.options.map((o) => <option key={o}>{o}</option>)}</select>
        : <input className={input} value={v[f.key]} placeholder={f.ph} onChange={(e) => setV({ ...v, [f.key]: e.target.value })} aria-label={f.label} />}
      {f.default && !v[f.key] && !f.options && <span className="text-[11px] text-muted-foreground">Blank: {f.default}</span>}</label>);
  return (
    <form data-testid="webinar-intake" className={cn(card, "px-5 py-4")} onSubmit={(e) => { e.preventDefault(); submit(); }}>
      <p className={eyebrow}>Webinar · about a minute</p>
      <p className="mt-1 text-[15px] font-semibold">{String(c.title ?? "Your webinar")}</p>
      <p className="mt-1 text-[12.5px] text-muted-foreground">{String(c.intro ?? "")}</p>
      <div className="mt-3 grid gap-3 sm:grid-cols-2">{req.map(one)}</div>
      <details className="mt-3 rounded-[10px] border border-border/70 px-3 py-2 text-[12.5px]">
        <summary className="cursor-pointer text-muted-foreground">Optional: date, offer, price, how you present (defaults are fine)</summary>
        <div className="mt-2 grid gap-3 sm:grid-cols-2">{rest.map(one)}</div>
      </details>
      {/* A21: the hosted build's cost and any shortfall, before the member presses Build */}
      <CostLines className="mt-3" items={[{ key: "webinar_build", label: "Hosted webinar" }, { key: "webinar_script", label: "Script and slides only", note: "Webinar ops, Build my webinar" }]} />
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <button data-testid="webinar-intake-submit" type="submit" disabled={!ok || !onReply || sent} className="rounded-full bg-foreground px-4 py-1.5 text-[13px] font-medium text-background disabled:opacity-40">Build my webinar</button>
        <span className="text-[11.5px] text-muted-foreground">I build it, host it on your link and run it on the day. Nothing goes live or gets sent until you approve.</span>
      </div>
      <p data-testid="webinar-intake-media-note" className="mt-3 rounded-[10px] border border-border/70 bg-muted/40 px-3 py-2 text-[12px] text-muted-foreground">
        <b className="text-foreground">Your own videos and client testimonials:</b> once it's built, press <b className="text-foreground">“Your videos &amp; testimonials”</b> on the webinar card. Paste a YouTube, Vimeo or Loom link (or upload a file) and add real client testimonials; they go straight onto your page.</p>
    </form>
  );
}

interface Qa { score: number; grade: string; can_publish: boolean; hard_fails: { label: string; match: string }[]; fixes: { label: string; fix: string; lost: number }[] }
interface Stats { registered: number; attended: number; show_rate: number; watched_replay: number; offer_clicks: number; applied: number; booked: number; call_requests?: number }
export interface Webinar { slug: string; title: string; brand: string; demo: boolean; preview: string; pages: { key: string; label: string; url: string }[]; published: Any | null; live_url: string;
  qa: Qa; todo: { key: string; label: string }[]; phase: string; log: { what: string; when: string }[]; host_url: string; sms: boolean; modes: Record<string, string>;
  event: { starts: number; starts_label: string; picked?: boolean; ends_label: string; replay_until: string; duration_min: number; replay_hours: number; mode: string; mode_label: string;
    stream_url?: string; recording_file?: string; why_video?: string; show_video?: string; group_url?: string };
  copy: Record<string, string | undefined>; headline: string; slides: { title: string; at: number; seg: string; tip: string; say: string }[]; stats: Stats;
  testimonials?: Testi[]; media?: { why_video: string; why_file: boolean; show_video: string; show_file: boolean } }
export interface Testi { name: string; result: string; quote: string; video: string; video_url?: string }
interface Reg { token: string; name: string; email: string; status: string; live_min: number; replay_min: number; offer_click: boolean; applied: boolean; application: string; booked: boolean; call_requested?: boolean; watched_replay?: boolean; when: string; survey: string[] }
interface Chat { id: number; name: string; text: string; host: boolean; hidden?: boolean }

const PHASE: Record<string, string> = { scheduled: "Scheduled", open: "Room open (waiting)", live: "Running now", replay: "Replay open", closed: "Finished" };

/* launch FINAL A-6: a list row can arrive without event/copy/qa (unscheduled, older or partial records); every optional field gets a safe value */
function safeWebinar(x: unknown): Webinar {
  const o = (x ?? {}) as Record<string, any>;  // eslint-disable-line @typescript-eslint/no-explicit-any
  return { ...o, event: { starts_label: "Not scheduled yet", ends_label: "", replay_until: "", duration_min: 0, replay_hours: 0, mode: "recorded", mode_label: "", ...(o.event ?? {}) },
           copy: { ...(o.copy ?? {}) }, pages: Array.isArray(o.pages) ? o.pages : [],
           // Launch ONE A-6: a webinar with no quality check yet, no stats, no log must still render (it crashed on qa.grade)
           qa: { score: 0, grade: "pending", can_publish: false, ...(o.qa ?? {}), hard_fails: Array.isArray(o.qa?.hard_fails) ? o.qa.hard_fails : [], fixes: Array.isArray(o.qa?.fixes) ? o.qa.fixes : [] },
           stats: { registered: 0, attended: 0, show_rate: 0, watched_replay: 0, offer_clicks: 0, applied: 0, booked: 0, ...(o.stats ?? {}) },
           todo: Array.isArray(o.todo) ? o.todo : [], log: Array.isArray(o.log) ? o.log : [], slides: Array.isArray(o.slides) ? o.slides : [],
           modes: { ...(o.modes ?? {}) }, brand: o.brand ?? "Your business", title: o.title ?? "Webinar" } as Webinar;
}

export function WebinarRunCard({ c }: { c: Any }) {
  const [w, setW0] = React.useState<Webinar>(() => safeWebinar(c.webinar));
  const setW = (v: Webinar | ((o: Webinar) => Webinar)) => setW0((o) => safeWebinar(typeof v === "function" ? (v as (o: Webinar) => Webinar)(o) : v));
  const [busy, setBusy] = React.useState(""); const [err, setErr] = React.useState(""); const [tab, setTab] = React.useState<"" | "media" | "host" | "people" | "setup" | "slides">("");
  const [rev, setRev] = React.useState(0);
  const [slide, setSlide] = React.useState<number>(Number(c.photoPosition) || 0);
  const plan = `/s/${w.slug}/plan${slide ? "#slide-" + slide : ""}`;
  const [view, setView] = React.useState<"phone" | "desktop">("phone"); const [page, setPage] = React.useState(slide ? "plan" : "register");
  React.useEffect(() => { api<Webinar>(`${API}/${w.slug}`).then((r) => { if (r && Array.isArray(r.pages)) setW(r); }).catch(() => refreshFailed("Showing the saved webinar. Reopen it to check for updates.")); }, [w.slug]);
  const run = async (k: string, p: () => Promise<Webinar>) => { setBusy(k); setErr(""); try { const r = await p(); if (r && Array.isArray(r.pages)) setW(r); else setW((o) => ({ ...o, ...(r as Partial<Webinar>), pages: o.pages })); } catch (e) { setErr((e as Error).message); } finally { setBusy(""); setRev((x) => x + 1); } };
  const live = !!w.live_url; const qa = w.qa; const src = page === "plan" ? plan : (w.pages ?? []).find((p) => p.key === page)?.url ?? w.preview;
  return (
    <div data-testid="webinar-run" className={card}>
      <div className="px-5 pt-4">
        <p className={eyebrow}>Webinar{w.demo ? " · demo" : ""} · run for you · {w.phase === "scheduled" ? (w.event.starts_label && w.event.starts_label !== "Not scheduled yet" ? "Scheduled for " + w.event.starts_label : "No date set") : PHASE[w.phase] ?? w.phase}</p>
        <p title={w.title} className="mt-1 text-[15px] font-semibold">{w.title}</p>
        <p className="mt-0.5 flex items-center gap-1.5 text-[12.5px] text-muted-foreground"><CalendarClock size={13} /> {[w.event.starts_label === "Not scheduled yet" ? "No date set yet" : w.event.starts_label, w.event.duration_min ? `${w.event.duration_min} min` : "", w.event.mode_label].filter(Boolean).join(" · ")}</p>
        {!live && <PhotoPlacement key={w.slug} target={`site:${w.slug}`} initialPosition={slide} slides={w.slides.length} labels={w.slides.map(s=>s.title)} disabled={!!busy}
          onSaved={pos => {setSlide(pos);setPage(pos ? "plan" : "register");setRev(n=>n+1);}} />}
        {live && <div className="mt-3"><LiveBar url={w.live_url} /></div>}
        {/* launch 11 Dec (Junior, t1054u): how to go live is impossible to miss: the status, one Publish live button, and the downloads */}
        <div data-testid="webinar-publish-bar" className="mt-3 flex flex-wrap items-center gap-2 rounded-[12px] border border-border bg-muted/40 px-3 py-2.5">
          <span className={cn("rounded-full px-2.5 py-0.5 text-[12px] font-semibold", live ? "bg-ok/15 text-ok" : "bg-amber-100 text-amber-900")}>{live ? "Live" : "Preview, not live yet"}</span>
          {!live && <button data-testid="webinar-publish-live" type="button" disabled={!qa.can_publish || !!busy} onClick={() => run("pub", () => api<Webinar>(`${API}/${w.slug}/publish`, {}))}
            className="inline-flex items-center gap-2 rounded-full bg-foreground px-4 py-1.5 text-[13.5px] font-semibold text-background disabled:opacity-40">
            {busy === "pub" ? <Loader2 size={14} className="animate-spin" /> : <Rocket size={14} />} Publish live</button>}
          {live && <a className="text-[12.5px] font-medium underline underline-offset-2 break-all" href={w.live_url} target="_blank" rel="noreferrer">{w.live_url}</a>}
          <a className={pill} href={`${API}/${w.slug}/slides.txt`} download><FileDown size={13} /> Download speaker notes</a>
          {!live && <a className={pill} href={plan} target="_blank" rel="noreferrer">View slides</a>}
          <a className={pill} href={`${API}/${w.slug}/regs.csv`} download><FileDown size={13} /> Download registrants</a>
          <p className="w-full text-[12px] text-muted-foreground">{live ? "Your registration page is live on this link. Registrations save straight to your Leads automatically." : qa.can_publish ? "Press Publish live and your registration page goes live on your own MBang AI link. Registrations save straight to your Leads automatically." : "Publish live unlocks when the quality check passes (it runs when the full webinar is built). Registrations then save straight to your Leads automatically."}</p>
        </div>
      </div>
      <div className="grid gap-4 px-5 py-4 md:grid-cols-[minmax(0,300px)_1fr]">
        <div>
          <div className="mb-2 flex flex-wrap items-center gap-1.5 text-[12px]">
            {(w.pages ?? []).map((p) => <button key={p.key} type="button" onClick={() => setPage(p.key)} className={cn("rounded-full px-2.5 py-1", page === p.key ? "bg-foreground text-background" : "border border-border")}>{p.label}</button>)}
          </div>
          <div className={cn("mx-auto overflow-hidden rounded-[22px] border-[6px] border-foreground/85 bg-background", view === "phone" ? "h-[520px] w-[270px]" : "h-[360px] w-full")}>
            <iframe key={src + view + rev} title="Webinar preview" src={src} className={cn("origin-top-left border-0", view === "phone" ? "h-[520px] w-[270px]" : "h-[720px] w-[200%] scale-50")} />
          </div>
          <div className="mt-2 flex justify-center gap-1.5">
            <button type="button" className={pill} onClick={() => setView("phone")}><Smartphone size={13} /> Mobile</button>
            <button type="button" className={pill} onClick={() => setView("desktop")}><Monitor size={13} /> Desktop</button>
            <a className={pill} href={src} target="_blank" rel="noreferrer"><ExternalLink size={13} /> Full page</a>
          </div>
        </div>
        <div className="min-w-0 text-[13px]">
          <div className="flex items-center gap-3">
            <div data-testid="webinar-qa" className={cn("grid h-14 w-14 place-items-center rounded-full text-[18px] font-semibold", qa.grade === "pending" ? "bg-muted text-muted-foreground" : qa.grade === "ready" ? "bg-ok/10 text-ok" : qa.grade === "fix" ? "bg-amber-100 text-amber-900" : "bg-red-100 text-red-800")}>{qa.grade === "pending" ? "–" : qa.score}</div>
            {/* addendum c87a9f85 E-10: a record that has not been through the quality check yet never shows a made-up 0/100 */}
            <div><p className="font-semibold">{qa.grade === "pending" ? "Quality check: not run yet" : `Quality check: ${qa.score}/100`}</p>
              <p className="text-[12px] text-muted-foreground">{qa.grade === "pending" ? "It runs when the full webinar is built. Going live waits for it." : qa.can_publish ? (qa.grade === "ready" ? "Ready to go live." : "Good to go live; a few things would make it better.") : "Not ready yet: fix the items below."}</p></div>
          </div>
          {!!qa.hard_fails.length && <ul className="mt-2 grid gap-1 text-red-800">{qa.hard_fails.map((h, i) => <li key={i}>Fix: {h.label}{h.match ? `: “${h.match}”` : ""}</li>)}</ul>}
          {!!qa.fixes.length && <details className="mt-2"><summary className="cursor-pointer text-muted-foreground">{qa.fixes.length} way{qa.fixes.length === 1 ? "" : "s"} to score higher</summary>
            <ul className="mt-1 grid gap-1">{qa.fixes.map((x, i) => <li key={i}>• {x.fix} <span className="text-muted-foreground">(+{x.lost})</span></li>)}</ul></details>}
          {!live && <button data-testid="webinar-approve" type="button" disabled={!qa.can_publish || !!busy} onClick={() => run("pub", () => api<Webinar>(`${API}/${w.slug}/publish`, {}))}
            className="mt-3 inline-flex items-center gap-2 rounded-full bg-foreground px-4 py-2 text-[13.5px] font-medium text-background disabled:opacity-40">
            {busy === "pub" ? <Loader2 size={14} className="animate-spin" /> : <Rocket size={14} />} Approve &amp; go live</button>}
          {!live && <p className="mt-1.5 text-[11.5px] text-muted-foreground">One tap opens registration on your link. I open the room 15 minutes before, run it, show the offer at the offer segment and open the replay after. Every email or text waits in your approval queue as a draft.</p>}
          {live && <p data-testid="webinar-stats" className="mt-2 text-[12px] text-muted-foreground">{w.stats.registered} registered · {w.stats.attended} attended ({w.stats.show_rate}% show rate) · {w.stats.offer_clicks} offer clicks · {w.stats.applied} applied · {w.stats.booked} booked{w.stats.call_requests ? ` · ${w.stats.call_requests} call requests` : ""}{w.stats.watched_replay ? ` · ${w.stats.watched_replay} watched the replay` : ""}</p>}
          {!!w.todo.length && <div className="mt-3 rounded-[10px] border border-border/70 px-3 py-2"><p className="text-[12px] font-medium">To do</p>
            <ul className="mt-1 grid gap-0.5 text-[12px] text-muted-foreground">{w.todo.map((t) => <li key={t.key}>• {t.label}</li>)}</ul></div>}
          <button data-testid="webinar-media-open" type="button" onClick={() => setTab(tab === "media" ? "" : "media")}
            className={cn("mt-3 flex w-full items-center gap-3 rounded-[12px] border-2 border-dashed border-signal/60 px-3 py-2.5 text-left hover:bg-muted", tab === "media" && "bg-muted")}>
            <Video size={18} className="shrink-0" />
            <span className="min-w-0"><span className="block text-[13.5px] font-semibold">Your videos &amp; testimonials</span>
              <span className="block text-[11.5px] text-muted-foreground">{mediaLine(w)}</span></span>
            <span className="ml-auto shrink-0 text-[12px] font-medium underline underline-offset-2">{tab === "media" ? "Close" : "Add / edit"}</span></button>
          <div className="mt-3 flex flex-wrap gap-1.5">
            {(["host", "people", "setup", "slides"] as const).map((k) => <button key={k} type="button" onClick={() => setTab(tab === k ? "" : k)} className={cn(pill, tab === k && "bg-muted")}>
              {k === "host" ? <><Radio size={13} /> Host controls</> : k === "people" ? <><Users size={13} /> Registrants</> : k === "setup" ? "Set up" : "Slides & run of show"}</button>)}
          </div>
          {err && <p className="mt-2 text-[12px] text-red-700">{err}</p>}
        </div>
      </div>
      {!w.demo && <FunnelConnections slug={w.slug} live={live} />}
      {tab === "media" && <Media w={w} busy={busy} run={run} />}
      {tab === "host" && <Host w={w} busy={busy} run={run} />}
      {tab === "people" && <People slug={w.slug} />}
      {tab === "setup" && <Setup w={w} busy={busy} run={run} />}
      {tab === "slides" && <Slides w={w} />}
      <div className="border-t border-border/70 px-5 py-2 text-[11.5px] text-muted-foreground">
        Everything runs on your link, no files needed. Replay available until {w.event.replay_until} after it ends.
      </div>
    </div>
  );
}

function Host({ w, busy, run }: { w: Webinar; busy: string; run: (k: string, p: () => Promise<Webinar>) => Promise<void> }) {
  const [chat, setChat] = React.useState<Chat[]>([]); const [reply, setReply] = React.useState("");
  const load = React.useCallback(() => api<{ chat: Chat[] }>(`${API}/${w.slug}/chat`).then((r) => setChat(r.chat)).catch(() => refreshFailed("Could not load the latest messages. Retrying automatically.")), [w.slug]);
  React.useEffect(() => { load(); const t = setInterval(load, 8000); return () => clearInterval(t); }, [load]);
  const act = (a: string, extra: Any = {}) => run(a, async () => { const r = await api<Webinar>(`${API}/${w.slug}/host`, { action: a, ...extra }); load(); return r; });
  if (!w.live_url) return <div className="border-t border-border/70 px-5 py-4 text-[12.5px]">Go live first. Then you run the day from here, or let me run it on the clock.</div>;
  const b = (a: string, label: string, ok = true) => <button key={a} type="button" className={pill} disabled={!!busy || !ok} onClick={() => act(a)}>{busy === a ? <Loader2 size={13} className="animate-spin" /> : null}{label}</button>;
  return (
    <div data-testid="webinar-host" className="grid gap-3 border-t border-border/70 px-5 py-4 text-[12.5px]">
      <p className="text-muted-foreground">I run it on the clock by default. Use these to take over. <a className="underline underline-offset-2" href={w.host_url} target="_blank" rel="noreferrer">Open the room as host</a></p>
      <div className="flex flex-wrap gap-1.5">
        {b("start", "Start now", w.phase === "scheduled" || w.phase === "open")}{b("prev", "Previous slide", w.phase === "live")}{b("next", "Next slide", w.phase === "live")}
        {b("offer", "Show the offer", w.phase === "live")}{b("end", "End and open the replay", w.phase === "live" || w.phase === "open")}{b("close_replay", "Close the replay", w.phase === "replay")}
      </div>
      <div>
        <p className="font-medium">Chat and questions</p>
        <ul className="mt-1 grid max-h-56 gap-1 overflow-auto">{chat.length ? chat.map((m) => (
          <li key={m.id} className={cn("flex items-start gap-2", m.hidden && "opacity-40")}><span className="font-semibold">{m.host ? "You" : m.name}:</span><span className="min-w-0 flex-1">{m.text}</span>
            {!m.host && !m.hidden && <button type="button" className="text-[11px] underline" onClick={() => act("hide", { id: m.id })}>Hide</button>}</li>)) : <li className="text-muted-foreground">No messages yet.</li>}</ul>
        <form className="mt-2 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (reply.trim()) { act("reply", { text: reply }); setReply(""); } }}>
          <input className={input} value={reply} aria-label="Reply to the room" placeholder="Reply to the room" onChange={(e) => setReply(e.target.value)} /><button className={pill} type="submit" disabled={!reply.trim()}>Send to room</button></form>
      </div>
      {!!w.log.length && <details><summary className="cursor-pointer text-muted-foreground">What I've done</summary><ul className="mt-1 grid gap-0.5">{w.log.map((l, i) => <li key={i}>{l.when}: {l.what}</li>)}</ul></details>}
    </div>
  );
}

function People({ slug }: { slug: string }) {
  const [d, setD] = React.useState<{ regs: Reg[]; stats: Stats; note: string } | null>(null);
  const load = React.useCallback(() => api<{ regs: Reg[]; stats: Stats; note: string }>(`${API}/${slug}/regs`).then(setD).catch(() => refreshFailed("Could not load registrations. Retrying automatically.")), [slug]);
  React.useEffect(() => { load(); const t = setInterval(load, 20000); return () => clearInterval(t); }, [load]);
  if (!d) return <div className="border-t border-border/70 px-5 py-4"><Loader2 size={14} className="animate-spin" /></div>;
  return (
    <div data-testid="webinar-people" className="border-t border-border/70 px-5 py-4 text-[12.5px]">
      <div className="flex items-center justify-between"><p className="text-muted-foreground">{d.note}</p><a className="underline underline-offset-2" href={`${API}/${slug}/regs.csv`} download>Export CSV</a></div>
      <p className="mt-1">{d.stats.registered} registered · {d.stats.attended} attended · show rate {d.stats.show_rate}% · {d.stats.applied} applied</p>
      {!d.regs.length ? <p className="mt-2">No registrations yet. They land here the moment someone signs up.</p> :
        <ul className="mt-2 grid gap-1.5">{d.regs.map((r) => (
          <li key={r.token} className="rounded-[10px] border border-border/70 px-3 py-2">
            <div className="flex flex-wrap items-center gap-2"><span className="font-semibold">{r.name || "(no name)"}</span>
              <span className={cn("rounded-full px-2 py-0.5 text-[11px]", r.status === "attended" ? "bg-ok/10 text-ok" : r.status === "no-show" ? "bg-amber-100 text-amber-900" : "bg-muted")}>{r.status}</span>
              {r.offer_click && <span className="rounded-full bg-muted px-2 py-0.5 text-[11px]">clicked offer</span>}
              {r.applied && <span className="rounded-full bg-muted px-2 py-0.5 text-[11px]">applied{r.application ? `: ${r.application}` : ""}</span>}
              <span className="ml-auto text-muted-foreground">{r.when}</span></div>
            <p className="mt-0.5 text-muted-foreground">{r.email}{r.live_min ? ` · watched ${r.live_min} min live` : ""}{r.replay_min ? ` · ${r.replay_min} min of replay` : ""}{r.survey.length ? ` · wants help with: ${r.survey[0]}` : ""}</p>
          </li>))}</ul>}
    </div>
  );
}

function Setup({ w, busy, run }: { w: Webinar; busy: string; run: (k: string, p: () => Promise<Webinar>) => Promise<void> }) {
  const [v, setV] = React.useState<Record<string, string>>({ brand: w.brand === "Your business" ? "" : w.brand, starts: "", stream_url: w.event.stream_url ?? "", offer: w.copy.offer ?? "", price: w.copy.price ?? "",
    booking_url: w.copy.booking_url ?? "", group_url: w.event.group_url ?? "", why_video_url: "", show_video_url: "", mode: w.event.mode });
  const [errs, setErrs] = React.useState<string[]>([]);
  const save = (p: Record<string, unknown>) => run("set", async () => { const r = await api<Webinar & { errors?: string[] }>(`${API}/${w.slug}/settings`, p); setErrs(r.errors ?? []); return r; });
  const upload = (which: string, file?: File | null) => file && run("up", async () => {
    const r = await fetch(`${API}/${w.slug}/video?which=${which}&name=${encodeURIComponent(file.name)}`, { method: "POST", credentials: "same-origin", headers: { "Content-Type": file.type || "application/octet-stream" }, body: file });
    const j = await r.json(); if (!r.ok) throw new Error(String(j.detail ?? "Upload failed")); return j as Webinar; });
  const row = (k: string, label: string, ph: string, help: string) => (
    <label className="grid gap-1"><span className="font-medium">{label}</span>
      <span className="flex gap-2"><input className={input} value={v[k]} placeholder={ph} onChange={(e) => setV({ ...v, [k]: e.target.value })} />
        <button type="button" className={pill} disabled={!!busy} onClick={() => save({ [k]: v[k] })}>Save</button></span>
      <span className="text-[11px] text-muted-foreground">{help}</span></label>);
  const up = (which: string, label: string) => <label className={cn(pill, "w-fit cursor-pointer")}><Upload size={13} /> {busy === "up" ? "Uploading…" : label}
    <input type="file" accept="video/*" className="hidden" onChange={(e) => upload(which, e.target.files?.[0])} /></label>;
  return (
    <div data-testid="webinar-setup" className="grid gap-4 border-t border-border/70 px-5 py-4 text-[12.5px] sm:grid-cols-2">
      {row("brand", "Business name", "e.g. Dad Strong Coaching", "Shown on every page.")}
      {row("starts", "Date and time (UK time)", w.event.starts_label, "e.g. Thursday 7pm or 2026-11-12T19:00. Locked once it starts.")}
      <label className="grid gap-1"><span className="font-medium">How you present</span>
        <span className="flex gap-2"><select className={input} value={v.mode} onChange={(e) => setV({ ...v, mode: e.target.value })}>{Object.entries(w.modes).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          <button type="button" className={pill} disabled={!!busy} onClick={() => save({ mode: v.mode })}>Save</button></span>
        <span className="text-[11px] text-muted-foreground">A recording is labelled as a scheduled showing, never as live.</span></label>
      {row("stream_url", "YouTube live or Zoom link", "https://youtube.com/live/... or https://zoom.us/j/...", "The room shows it at the start time.")}
      <div className="grid gap-1"><span className="font-medium">Your recorded presentation</span>{up("recording", w.event.recording_file ? "Replace recording" : "Upload recording")}
        <span className="text-[11px] text-muted-foreground">Needed if you present with a recording. It also becomes the replay.</span></div>
      <p className="text-[11.5px] text-muted-foreground sm:col-span-2">Page videos and client testimonials: use <b>“Your videos &amp; testimonials”</b> above.</p>
      {row("offer", "What you sell at the end", "e.g. 12-week 1:1 coaching", "Shown at the offer segment, with an apply button.")}
      {row("price", "Price", `e.g. ${example("3,000")}`, "")}
      {row("booking_url", "Booking link", "https://calendly.com/you/call", "Blank: applicants pick 3 times and you confirm.")}
      {row("group_url", "Community link (optional)", "WhatsApp, Telegram, Discord, Skool...", "Shown on the confirmation page.")}
      {!w.sms && <p className="text-[11.5px] text-muted-foreground sm:col-span-2">Text reminders are off until an SMS sender is connected. Email reminders are drafted for your approval.</p>}
      {!!errs.length && <ul className="text-red-700 sm:col-span-2">{errs.map((x) => <li key={x}>{x}</li>)}</ul>}
    </div>
  );
}

function mediaLine(w: Webinar): string {
  const m = w.media; const n = (w.testimonials ?? []).length;
  const v = [m && (m.why_video || m.why_file) ? "registration video added" : "", m && (m.show_video || m.show_file) ? "thank-you video added" : ""].filter(Boolean);
  return `${v.length ? v.join(" · ") : "No videos yet"} · ${n ? `${n} testimonial${n === 1 ? "" : "s"} added` : "no testimonials yet"}. They go straight onto your page.`;
}

/* Junior 11 Dec 2026 (t1037u): one clear place to add the member's own page videos and real client testimonials. Links are turned into a
   player server-side (YouTube, youtu.be, Vimeo, Loom); testimonials are only what the member typed, shown on the registration page. */
function Media({ w, busy, run }: { w: Webinar; busy: string; run: (k: string, p: () => Promise<Webinar>) => Promise<void> }) {
  const [errs, setErrs] = React.useState<string[]>([]); const [saved, setSaved] = React.useState("");
  const [why, setWhy] = React.useState(""); const [show, setShow] = React.useState("");
  const blank = (): Testi => ({ name: "", result: "", quote: "", video: "", video_url: "" });
  const [ts, setTs] = React.useState<Testi[]>(() => (w.testimonials ?? []).map((x) => ({ ...x, video_url: x.video || "" })));
  const [real, setReal] = React.useState((w.testimonials ?? []).length > 0);
  const m = w.media ?? { why_video: w.event.why_video ?? "", why_file: false, show_video: w.event.show_video ?? "", show_file: false };
  const save = (k: string, p: Record<string, unknown>, ok: string) => run(k, async () => {
    const r = await api<Webinar & { errors?: string[] }>(`${API}/${w.slug}/settings`, p); const e = r.errors ?? []; setErrs(e); setSaved(e.length ? "" : ok);
    if (!e.length && "testimonials" in p) setTs((r.testimonials ?? []).map((x) => ({ ...x, video_url: x.video || "" })));
    return r; });
  const upload = (which: string, file?: File | null) => file && run("up", async () => {
    const r = await fetch(`${API}/${w.slug}/video?which=${which}&name=${encodeURIComponent(file.name)}`, { method: "POST", credentials: "same-origin", headers: { "Content-Type": file.type || "application/octet-stream" }, body: file });
    const j = await r.json(); if (!r.ok) throw new Error(String(j.detail ?? "Upload failed")); setSaved("Video uploaded. It's on your page now."); return j as Webinar; });
  const vid = (key: "why" | "show", title: string, where: string, val: string, setVal: (s: string) => void) => {
    const cur = key === "why" ? m.why_video : m.show_video; const file = key === "why" ? m.why_file : m.show_file; const field = key === "why" ? "why_video_url" : "show_video_url";
    return (
      <div className="grid gap-1.5 rounded-[12px] border border-border/70 p-3">
        <span className="text-[13px] font-semibold">{title}</span>
        <span className="text-[11.5px] text-muted-foreground">{where}</span>
        {(cur || file) ? <span className="text-[12px] text-ok">Added: {file && !cur ? "your uploaded video is on the page." : "your video is on the page."}{" "}
          <button type="button" className="underline underline-offset-2 text-muted-foreground" disabled={!!busy} onClick={() => save("vid", { [field]: "", clear_upload: true }, "Video removed.")}>Remove</button></span>
          : <span className="text-[12px] text-muted-foreground">No video yet.</span>}
        <span className="flex gap-2"><input className={input} value={val} aria-label={title} placeholder="Paste a YouTube, Vimeo or Loom link" onChange={(e) => setVal(e.target.value)} />
          <button type="button" className={pill} disabled={!!busy || !val.trim()} onClick={() => save("vid", { [field]: val.trim() }, "Video saved. It's on your page now.")}>{busy === "vid" ? "Saving…" : "Save video"}</button></span>
        <label className={cn(pill, "w-fit cursor-pointer")}><Upload size={13} /> {busy === "up" ? "Uploading…" : "or upload a video file"}
          <input type="file" accept="video/*" className="hidden" onChange={(e) => upload(key, e.target.files?.[0])} /></label>
        <span className="text-[11px] text-muted-foreground">Any normal link works, e.g. youtube.com/watch?v=…, youtu.be/…, vimeo.com/…, loom.com/share/…</span>
      </div>);
  };
  const setT = (i: number, k: keyof Testi, val: string) => setTs(ts.map((x, j) => (j === i ? { ...x, [k]: val } : x)));
  const rows = ts.map((x) => ({ name: x.name, result: x.result, quote: x.quote, video_url: x.video_url ?? "" }));
  return (
    <div data-testid="webinar-media" className="grid gap-4 border-t border-border/70 px-5 py-4 text-[12.5px]">
      <div><p className="text-[14px] font-semibold">Your videos</p>
        <p className="text-muted-foreground">Add your own videos and they replace the empty video boxes on your pages. The preview on the left updates as soon as you save.</p></div>
      <div className="grid gap-3 sm:grid-cols-2">
        {vid("why", "Registration page video (main webinar page)", "A 2-4 minute “why you should attend” video at the top of your registration page.", why, setWhy)}
        {vid("show", "Confirmation / thank-you page video", "A 1-3 minute “how to get the most from the training” video people see right after they register.", show, setShow)}
      </div>
      <p className="text-[11.5px] text-muted-foreground">Your full presentation recording (what plays in the webinar room and the replay) is under “Set up”.</p>
      <div className="grid gap-2">
        <div><p className="text-[14px] font-semibold">Your client testimonials</p>
          <p className="text-muted-foreground">Add real clients only, with their permission. Each one goes straight onto your registration page under “What our clients say”. Nothing is ever made up for you: with none added, that section stays hidden.</p></div>
        {!ts.length && <p className="rounded-[10px] border border-dashed border-border px-3 py-3 text-muted-foreground">No testimonials yet. Press “+ Add testimonial” to add your first one.</p>}
        {ts.map((x, i) => (
          <div key={i} data-testid="webinar-testimonial" className="grid gap-2 rounded-[12px] border border-border/70 p-3 sm:grid-cols-2">
            <label className="grid gap-1"><span className="font-medium">Client name</span><input className={input} value={x.name} placeholder="e.g. Sam R." aria-label={`Testimonial ${i + 1} client name`} onChange={(e) => setT(i, "name", e.target.value)} /></label>
            <label className="grid gap-1"><span className="font-medium">Result or role (optional)</span><input className={input} value={x.result} placeholder="e.g. Fitness coach, first 3 clients in a month" aria-label={`Testimonial ${i + 1} result or role`} onChange={(e) => setT(i, "result", e.target.value)} /></label>
            <label className="grid gap-1 sm:col-span-2"><span className="font-medium">What they said</span>
              <textarea className={cn(input, "h-20 py-2")} value={x.quote} placeholder="Their words, as they said them" aria-label={`Testimonial ${i + 1} quote`} onChange={(e) => setT(i, "quote", e.target.value)} /></label>
            <label className="grid gap-1"><span className="font-medium">Video testimonial link (optional)</span><input className={input} value={x.video_url ?? ""} placeholder="YouTube, Vimeo or Loom link" aria-label={`Testimonial ${i + 1} video link`} onChange={(e) => setT(i, "video_url", e.target.value)} /></label>
            <span className="flex items-end"><button type="button" className={pill} onClick={() => setTs(ts.filter((_, j) => j !== i))}>Remove</button></span>
          </div>))}
        <div className="flex flex-wrap items-center gap-2">
          <button data-testid="webinar-testimonial-add" type="button" className={pill} disabled={ts.length >= 12} onClick={() => setTs([...ts, blank()])}>+ Add testimonial</button>
        </div>
        <label className="flex items-start gap-2 text-[12px]"><input type="checkbox" checked={real} onChange={(e) => setReal(e.target.checked)} className="mt-0.5" />
          These are real clients who agreed to be shown on my page.</label>
        <button data-testid="webinar-testimonials-save" type="button" className="w-fit rounded-full bg-foreground px-4 py-1.5 text-[13px] font-medium text-background disabled:opacity-40"
          disabled={!!busy || (ts.length > 0 && !real)} onClick={() => save("testi", { testimonials: rows, testimonials_confirmed: real }, ts.length ? "Testimonials saved. They're on your page now." : "Testimonials cleared.")}>
          {busy === "testi" ? "Saving…" : "Save testimonials to my page"}</button>
      </div>
      {saved && <p className="text-[12px] text-ok">{saved}</p>}
      {!!errs.length && <ul className="text-red-700">{errs.map((x) => <li key={x}>{x}</li>)}</ul>}
    </div>
  );
}

function Slides({ w }: { w: Webinar }) {
  return (
    <div data-testid="webinar-slides" className="border-t border-border/70 px-5 py-4 text-[13px]">
      <div className="flex items-center justify-between"><p className="font-medium">{w.slides.length} slides, shown in the room on the clock</p>
        <a className="underline underline-offset-2 text-[12px]" href={`${API}/${w.slug}/slides.txt`} target="_blank" rel="noreferrer">Speaker notes</a></div>
      <div className="mt-2"><NeedsInput text={w.slides.map((s) => `${s.title} ${s.say}`).join(" | ")} /></div>
      <ol className="mt-2 grid gap-2">{w.slides.map((s, i) => <li key={i}><p className="font-semibold">{i + 1}. <Inline text={s.title} /> <span className="font-normal text-muted-foreground">· minute {s.at} · {s.seg}</span></p>
        <p className="whitespace-pre-wrap text-muted-foreground"><Inline text={s.say} /></p></li>)}</ol>
    </div>
  );
}

/* MF-B10: the Build card on the Webinars page (A5 intake, A21 estimate and shortfall). "Script and slides only" is the default and runs the
   same metered build as Webinar ops; the hosted build (about 1,650 credits) runs only when the member picks it, through the normal cost
   confirmation. Either way nothing is published or sent: a hosted build is a private preview until "Approve & go live". */
interface RunState { status: string; output?: { deliverables?: { id: number; title?: string }[] } }
export function WebinarBuildCard({ onBuilt }: { onBuilt?: () => void }) {
  const [v, setV] = React.useState({ topic: "", who: "", offer: "" });
  const [choice, setChoice] = React.useState<"script" | "hosted">("script");
  const [busy, setBusy] = React.useState(false); const [msg, setMsg] = React.useState(""); const [err, setErr] = React.useState("");
  const ok = !!v.topic.trim() && !!v.who.trim();
  const go = async () => {
    if (!ok || busy) return;
    setBusy(true); setMsg(""); setErr("");
    try {
      const r = await api<{ build?: string; run_id?: number; paused?: boolean; message?: string; slug?: string }>(`${API}/build`, { topic: v.topic.trim(), who: v.who.trim(), offer: v.offer.trim(), build: choice });
      if (r.paused) setMsg(r.message ?? "Paused, nothing lost. Top up and it builds by itself.");
      else if (r.run_id) {
        setMsg("Writing your script and slides…");
        for (let i = 0; i < 400; i++) {
          await new Promise((z) => setTimeout(z, 1200));
          let run: RunState; try { run = await api<RunState>(`/api/runs/${r.run_id}`); } catch { continue; }
          if (run.status === "running") continue;
          setMsg(run.output?.deliverables?.length ? "Your script and slides are ready in Webinar ops. Want it hosted and run for you too? Pick Hosted and build again." : "The build didn't finish this time. Nothing was lost; press Build again.");
          break;
        }
      } else { setMsg("Built as a private preview below. Nothing is public until you tap Approve & go live."); onBuilt?.(); }
    } catch (e) { setErr((e as Error).message); }
    finally { setBusy(false); creditsChanged(); }
  };
  const opt = (k: "script" | "hosted", title: string, sub: string) => (
    <label className={cn("flex cursor-pointer items-start gap-2 rounded-[10px] border px-3 py-2", choice === k ? "border-foreground/50 bg-muted/50" : "border-border")}>
      <input type="radio" name="webinar-build-choice" className="mt-1" checked={choice === k} onChange={() => setChoice(k)} data-testid={`webinar-build-${k}`} />
      <span><span className="block font-medium">{title}</span><span className="block text-[11.5px] text-muted-foreground">{sub}</span></span></label>);
  return (
    <form data-testid="webinar-build" className={cn(card, "px-5 py-4")} onSubmit={(e) => { e.preventDefault(); go(); }}>
      <p className={eyebrow}>Build a webinar</p>
      <div className="mt-2 grid gap-3 sm:grid-cols-2">
        <label className="grid gap-1 text-[12.5px]"><span className="text-muted-foreground">What will people learn?</span>
          <input className={input} aria-label="What will people learn?" value={v.topic} placeholder="e.g. how busy dads lose 10 kg without living in the gym" onChange={(e) => setV({ ...v, topic: e.target.value })} /></label>
        <label className="grid gap-1 text-[12.5px]"><span className="text-muted-foreground">Who is it for?</span>
          <input className={input} aria-label="Who is it for?" value={v.who} placeholder="e.g. busy dads over 35" onChange={(e) => setV({ ...v, who: e.target.value })} /></label>
        <label className="grid gap-1 text-[12.5px] sm:col-span-2"><span className="text-muted-foreground">What do you sell at the end? (optional)</span>
          <input className={input} aria-label="What do you sell at the end?" value={v.offer} placeholder="e.g. 12-week 1:1 coaching" onChange={(e) => setV({ ...v, offer: e.target.value })} /></label>
      </div>
      <div className="mt-3 grid gap-2 text-[12.5px] sm:grid-cols-2">
        {opt("script", "Script and slides only", "The slide-by-slide script, the pitch and the close, ready in Webinar ops.")}
        {opt("hosted", "Hosted and run for you", "Registration page, room, slides, reminders and replay on your link, run on the day.")}
      </div>
      <CostLines className="mt-3" items={choice === "hosted" ? [{ key: "webinar_build", label: "Hosted webinar" }] : [{ key: "webinar_script", label: "Script and slides only", note: "charged by the AI work it takes" }]} />
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <button data-testid="webinar-build-submit" type="submit" disabled={!ok || busy} className="inline-flex items-center gap-2 rounded-full bg-foreground px-4 py-1.5 text-[13px] font-medium text-background disabled:opacity-40">
          {busy && <Loader2 size={14} className="animate-spin" />} Build</button>
        <span className="text-[11.5px] text-muted-foreground">{choice === "hosted" ? "You confirm the credits first. It's built as a private preview: nothing goes live or gets sent until you approve." : "Nothing is published or sent."}</span>
      </div>
      {msg && <p role="status" className="mt-2 text-[12.5px]">{msg}</p>}
      {err && <p className="mt-2 text-[12.5px] text-red-700">{err}</p>}
    </form>
  );
}

/* FIX_ALL P1-9 O2: a quick (light) webinar lives in the webinar system, not in the hosted builder, so its card reads /api/webinar/{id}
   (the entry's own `api`), never the hosted builder's route by the site slug (that answered 404). */
interface LightWebinar { depth: "light"; id: string; title: string; build_label?: string; when?: { label?: string; picked?: boolean }; status?: string; variant_label?: string;
  room?: string; next_step?: string | null; api?: string }
export function LightWebinarCard({ w }: { w: LightWebinar }) {
  const [d, setD] = React.useState<LightWebinar>(w);
  React.useEffect(() => { api<LightWebinar>(w.api ?? `/api/webinar/${w.id}`).then((r) => r && setD((o) => ({ ...o, ...r, depth: "light" }))).catch(() => refreshFailed("Showing the saved webinar. Reopen it to check for updates.")); }, [w.id, w.api]);
  return (
    <div data-testid="webinar-light" className={cn(card, "px-5 py-4 text-[13px]")}>
      <p className={eyebrow}>Webinar · {d.build_label ?? "quick setup"}</p>
      <p className="mt-1 text-[15px] font-semibold">{d.title}</p>
      <p className="mt-0.5 flex items-center gap-1.5 text-[12.5px] text-muted-foreground"><CalendarClock size={13} /> {d.when?.label ?? "Not scheduled yet"}{d.variant_label ? ` · ${d.variant_label}` : ""}</p>
      {d.next_step && <p className="mt-1 text-[12.5px]">{d.next_step} <a className="underline underline-offset-2" href="#/webinar">Open Webinar ops</a></p>}
      {d.room && <a className={cn(pill, "mt-2 w-fit")} href={d.room} target="_blank" rel="noreferrer"><ExternalLink size={13} /> Open the room</a>}
    </div>
  );
}

export function WebinarsScreen() {
  const [list, setList] = React.useState<(Webinar | LightWebinar)[] | null>(null);
  const [err, setErr] = React.useState<unknown>();   // F-099: a failed load says so (it used to read as "No webinars yet")
  const load = React.useCallback(() => { setErr(undefined); setList(null); api<{ webinars: (Webinar | LightWebinar)[] }>(API).then((r) => setList(r.webinars)).catch((e) => setErr(e)); }, []);
  React.useEffect(load, [load]);
  return (
    <div className="mx-auto grid max-w-[1000px] gap-4 px-4 py-6">
      <h1 className="text-[20px] font-semibold">Webinars</h1>
      <WebinarBuildCard onBuilt={load} />
      {err !== undefined ? <div className="grid gap-3"><ErrorBox error={err} /><div><Button onClick={load}>Try again</Button></div></div> :
        list === null ? <div className="grid gap-3" aria-busy="true"><p role="status" className="text-[13px] text-muted-foreground">Loading your webinars…</p><Skeleton className="h-24" /><Skeleton className="h-24" /></div> : !list.length ?   /* G33 */
        <p className="text-[13.5px] text-muted-foreground">No webinars yet. Build one above, or in the AI chat say “run a webinar for me”.</p> :
        list.map((w) => (w as LightWebinar).depth === "light" ? <LightWebinarCard key={`light-${(w as LightWebinar).id}`} w={w as LightWebinar} /> : <WebinarRunCard key={(w as Webinar).slug} c={{ webinar: w }} />)}
    </div>
  );
}
