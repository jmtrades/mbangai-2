import { ASK_API, PRODUCT_BRAND } from "@/lib/brand";
import * as React from "react";
import { AlertTriangle, Download, Film, Loader2, Play, RotateCcw, Scissors, X, Zap } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { cn } from "@/lib/utils";
import { CopyBtn, shell } from "@/components/AgentPlus";

type Any = Record<string, unknown>;
interface Hook { n: number; s: number; e: number; text: string; overlay?: string; reason: string; music?: boolean }
interface Part { from: number; to: number; source: "yours" | "ai" | "yours+ai"; what: string }
interface Variant { key: string; hook: number; aspect: string; length: number; duration: number; status: string; url?: string | null; thumb?: string | null; error?: string | null;
  copy?: { headline: string; text: string; cta: string; source?: string }; reason?: string; hook_text?: string; parts?: Part[]; parts_summary?: string; final_duration?: number }
interface Finish { opening?: string; logo: boolean; end_card: boolean; cta: string | null; website?: string; music: "none" | "generated" | "library"; music_id?: string | null;
  broll: "none" | "library"; broll_ids?: string[]; intro: "none" | "frame" }
interface Quote { ads: number; per_ad: number; credits: number; list_credits: number; charged: boolean; balance: number | null; balance_after: number | null; note: string }
interface Limits { max_bytes: number; max_minutes: number; min_seconds: number; formats: string[]; note: string }
interface Pkg { id: string; status: string; stage?: string; name?: string; kind?: string; hooks: Hook[]; skipped?: { text: string; why: string }[]; warnings?: string[]; error?: string; fix?: string;
  words?: number; speech_secs?: number; source?: { duration: number; width: number; height: number }; variants: Variant[]; done: number; total: number; demo?: boolean;
  finish?: Finish | null; quote?: Quote | null; limits?: Limits | null }
interface Lib { video: { id: string; name: string; secs?: number }[]; audio: { id: string; name: string; secs?: number }[]; logo: boolean }

const eyebrow = "text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase";
const ASPECT_CLS: Record<string, string> = { "9:16": "aspect-[9/16]", "1:1": "aspect-square", "4:5": "aspect-[4/5]" };
const busy = (s: string) => s === "analysing" || s === "rendering";
const SRC_LABEL: Record<Part["source"], string> = { yours: "Yours", ai: `Made by ${PRODUCT_BRAND}`, "yours+ai": `Yours + ${PRODUCT_BRAND}` };
const SRC_CLS: Record<Part["source"], string> = { yours: "bg-ok/10 text-ok", ai: "bg-signal/10 text-signal", "yours+ai": "bg-muted text-foreground" };
const errMsg = (e: unknown, d: string) => {
  if (!(e instanceof ApiError)) return d;
  const det = e.body?.detail as { message?: string } | string | undefined;
  return typeof det === "string" ? det : det?.message || e.message || d;
};

function Toggle({ on, set, label, hint, disabled }: { on: boolean; set: (v: boolean) => void; label: string; hint?: string; disabled?: boolean }) {
  return (
    <label className={cn("flex items-start gap-2 text-[12.5px]", disabled && "opacity-50")}>
      <input type="checkbox" checked={on} disabled={disabled} onChange={(e) => set(e.target.checked)} className="mt-0.5 size-3.5 accent-[hsl(var(--signal))]" />
      <span><span className="font-medium">{label}</span>{hint && <span className="block text-[11.5px] text-muted-foreground">{hint}</span>}</span>
    </label>
  );
}

function ConfirmPanel({ p, onDone }: { p: Pkg; onDone: (x: Pkg) => void }) {
  const [f, setF] = React.useState<Finish>(p.finish as Finish);
  const [lib, setLib] = React.useState<Lib | null>(null);
  const [going, setGoing] = React.useState(false);
  const [err, setErr] = React.useState("");
  React.useEffect(() => { api<Lib>(`${ASK_API}/agent/video_ads/${p.id}/library`).then(setLib).catch(() => setLib({ video: [], audio: [], logo: false })); }, [p.id]);
  const q = p.quote;
  const set = <K extends keyof Finish>(k: K, v: Finish[K]) => setF((x) => ({ ...x, [k]: v }));
  const missingMedia = (f.broll === "library" && !f.broll_ids?.length) || (f.music === "library" && !f.music_id);
  const go = async () => {
    setErr(""); setGoing(true);
    try { onDone(await api<Pkg>(`${ASK_API}/agent/video_ads/${p.id}/render`, { options: f })); }
    catch (e) { setErr(errMsg(e, "That didn't start.")); }
    finally { setGoing(false); }
  };
  const cancel = async () => { try { onDone(await api<Pkg>(`${ASK_API}/agent/video_ads/${p.id}/cancel`, {})); } catch (e) { setErr(errMsg(e, "Couldn't cancel.")); } };
  const sel = "min-w-0 w-full rounded-[8px] border border-border bg-background px-2 py-1 text-[12.5px]";
  return (
    <div className="mt-4 rounded-[12px] border border-border/70 bg-background px-3.5 py-3" data-testid="footage-confirm">
      <p className="text-[12px] font-medium text-muted-foreground">Around your footage</p>
      <label className="mt-2 grid gap-1 text-[12.5px]">
        <span className="font-medium">Opening line · optional</span>
        <input className={sel} maxLength={60} value={f.opening ?? ""} onChange={e => set("opening", e.target.value)}
          placeholder={p.kind === "speech" ? "Keep the spoken hook" : "Leave blank to keep your opening frame"} />
        <span className="text-[11.5px] text-muted-foreground">Applies to the cuts in this clip only.</span>
      </label>
      <div className="mt-2 grid gap-2.5 sm:grid-cols-2">
        <label className="grid gap-1 text-[12.5px]"><span className="font-medium">Intro</span>
          <select className={sel} value={f.intro} onChange={(e) => set("intro", e.target.value as Finish["intro"])}>
            <option value="frame">Opening line on a still frame</option><option value="none">Start on the footage</option>
          </select></label>
        <label className="grid gap-1 text-[12.5px]"><span className="font-medium">Music</span>
          <select className={sel} value={f.music} onChange={(e) => set("music", e.target.value as Finish["music"])}>
            <option value="none">None</option><option value="generated">Soft generated bed (AI-made, quiet under your voice)</option>
            {(lib?.audio.length ?? 0) > 0 && <option value="library">A track from your uploads</option>}
          </select>
          {f.music === "library" && lib && lib.audio.length > 0 && <select className={sel} aria-label="Your track" value={f.music_id ?? ""} onChange={(e) => set("music_id", e.target.value)}>
            <option value="">Choose a track</option>
            {lib.audio.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select>}
        </label>
        <div className="grid min-w-0 content-start gap-1 text-[12.5px]">
          <label className="grid gap-1"><span className="font-medium">B-roll</span>
            <select className={sel} value={f.broll} onChange={e => set("broll", e.target.value as Finish["broll"])}>
              <option value="none">Use only this clip</option>
              {!!lib?.video.length && <option value="library">Choose up to two cutaways</option>}
            </select>
          </label>
          {f.broll === "library" && lib?.video.map(clip => {
            const ids = f.broll_ids ?? [];
            const checked = ids.includes(clip.id);
            return <label key={clip.id} className="flex min-h-9 min-w-0 items-center gap-2">
              <input type="checkbox" checked={checked} disabled={!checked && ids.length >= 2}
                onChange={() => set("broll_ids", checked ? ids.filter(id => id !== clip.id) : [...ids, clip.id])}/>
              <span className="min-w-0 break-all">{clip.name}</span>
            </label>;
          })}
          {lib && !lib.video.length && <span className="text-[11px] text-muted-foreground">Attach product or screen footage in this chat to add a cutaway.</span>}
        </div>
        <label className="grid gap-1 text-[12.5px]"><span className="font-medium">End-card button text</span>
          <input className={sel} maxLength={40} placeholder="e.g. Book a free call" value={f.cta ?? ""} onChange={(e) => set("cta", e.target.value || null)} /></label>
        <Toggle on={f.end_card} set={(v) => set("end_card", v)} label="End card" hint={f.website ? `With ${f.website}` : "Your call to action at the end"} />
        <Toggle on={f.logo} set={(v) => set("logo", v)} disabled={lib ? !lib.logo : false} label="Your logo" hint={lib && !lib.logo ? "Upload an image named 'logo' to use it" : "Corner of your footage and on the end card"} />
      </div>
      <p className="mt-3 text-[11.5px] text-muted-foreground">Your voice and face stay exactly as filmed. I only cut (hook first, fillers and pauses out) and add labelled extras around it; nothing is re-voiced or re-generated.</p>
      <div className="mt-3 flex flex-wrap items-center gap-3 border-t border-border/70 pt-3">
        <button type="button" onClick={go} disabled={going || missingMedia} data-testid="footage-go"
          className="inline-flex items-center gap-1.5 rounded-full bg-foreground px-3.5 py-1.5 text-[12.5px] font-medium text-background hover:opacity-90 disabled:opacity-60">
          {going ? <Loader2 size={12} className="animate-spin" /> : <Play size={12} />} Go ahead{q ? ` · ${q.ads} ads` : ""}{q?.charged ? ` · ${q.credits.toLocaleString()} credits` : ""}</button>
        <button type="button" onClick={cancel} className="inline-flex items-center gap-1 text-[12.5px] text-muted-foreground hover:text-foreground"><X size={12} /> Cancel</button>
        {q && <span className="text-[11.5px] text-muted-foreground">{q.charged ? `${q.per_ad.toLocaleString()} credits per ad${q.balance != null ? ` · balance ${q.balance.toLocaleString()} → ${(q.balance_after ?? 0).toLocaleString()}` : ""}. ` : ""}{q.note}</span>}
        {err && <span className="w-full text-[12px] text-warn">{err}</span>}
      </div>
    </div>
  );
}

function Parts({ v }: { v: Variant }) {
  if (!v.parts?.length) return null;
  return (
    <details className="text-[11px]">
      <summary className="cursor-pointer text-muted-foreground">What's yours, what's AI</summary>
      <ul className="mt-1 grid gap-1">{v.parts.map((x, i) => (
        <li key={i} className="flex items-start gap-1.5">
          <span className={cn("shrink-0 rounded-full px-1.5 py-0.5 text-[10px] font-medium", SRC_CLS[x.source])}>{SRC_LABEL[x.source]}</span>
          <span className="text-muted-foreground"><span className="font-mono tabular-nums">{x.from.toFixed(1)}–{x.to.toFixed(1)}s</span> {x.what}</span>
        </li>))}</ul>
    </details>
  );
}

export function VideoAdsCard({ c, onReply }: { c: Any; onReply?: (t: string) => void }) {
  const [p, setP] = React.useState<Pkg>(c.pkg as Pkg);
  const [hook, setHook] = React.useState<number | "all">("all");
  const [err, setErr] = React.useState("");
  React.useEffect(() => {
    if (!p || !busy(p.status)) return;
    const t = setInterval(() => api<Pkg>(`${ASK_API}/agent/video_ads/${p.id}`).then(setP).catch(() => null), 4000);
    return () => clearInterval(t);
  }, [p?.status, p?.id]);
  if (!p) return null;
  const retry = async () => { setErr(""); try { setP(await api<Pkg>(`${ASK_API}/agent/video_ads/${p.id}/retry`, {})); } catch (e) { setErr(errMsg(e, "That didn't start.")); } };
  const vs = p.variants.filter((v) => hook === "all" || v.hook === hook);
  const failed = p.variants.filter((v) => v.status === "failed").length;
  const waiting = p.status === "awaiting_confirm" && !!p.finish;
  const pct = p.total ? Math.round((p.done / p.total) * 100) : 0;
  return (
    <div className={shell} data-testid="video-ads-card">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className={eyebrow}>Video ads · {p.total} ad{p.total === 1 ? "" : "s"} from {p.name || "your video"}{p.source ? ` · ${Math.round(p.source.duration)}s source` : ""}</p>
          <p className="mt-1 text-[13px] text-muted-foreground">
            {p.status === "failed" && !p.total ? "Stopped" : waiting ? "Ready to edit. Check the options and tap Go ahead." : p.status === "cancelled" ? p.stage
              : busy(p.status) ? <span className="inline-flex items-center gap-1.5"><Loader2 size={13} className="animate-spin" /> {p.stage} · {p.done}/{p.total} ready</span>
              : `${p.done} of ${p.total} ready`}
            {p.kind === "speech" && p.words ? ` · ${p.words} words transcribed` : ""}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          {p.demo && <span className="rounded-full bg-warn/10 px-2 py-0.5 text-[11px] font-medium text-warn">DEMO test footage</span>}
          <Scissors size={18} className="text-foreground/40" />
        </div>
      </div>

      {p.status === "rendering" && p.total > 0 && (
        <div className="mt-3" role="progressbar" aria-valuemin={0} aria-valuemax={p.total} aria-valuenow={p.done} aria-label="Ads edited" data-testid="footage-progress">
          <div className="h-1.5 w-full overflow-hidden rounded-full bg-muted"><div className="h-full rounded-full bg-signal transition-all" style={{ width: `${Math.max(pct, 4)}%` }} /></div>
          <p className="mt-1 text-[11px] text-muted-foreground tabular-nums">{p.done} of {p.total} ads · {pct}%{p.quote?.charged ? " · you're charged only for ads that finish" : ""}</p>
        </div>
      )}

      {p.error && <div className="mt-3 flex items-start gap-2 rounded-[12px] border border-warn/30 bg-warn/[0.06] px-3.5 py-2.5 text-[13px]"><AlertTriangle size={15} className="mt-0.5 shrink-0 text-warn" /><span><span className="font-medium">{p.error}</span> {p.fix}</span></div>}
      {(p.warnings ?? []).length > 0 && <ul className="mt-3 grid gap-1 text-[12.5px] text-muted-foreground">{p.warnings!.map((w, i) => <li key={i} className="flex gap-1.5"><AlertTriangle size={12} className="mt-0.5 shrink-0 text-warn" />{w}</li>)}</ul>}

      {p.hooks.length > 0 && <div className="mt-4">
        <p className="text-[12px] font-medium text-muted-foreground">Hook moments, strongest first</p>
        <ol className="mt-1.5 grid gap-2">{p.hooks.map((h) => (
          <li key={h.n}><button type="button" onClick={() => setHook(hook === h.n ? "all" : h.n)}
            className={cn("grid w-full grid-cols-[28px_minmax(0,1fr)_auto] items-start gap-3 rounded-[12px] px-3 py-2.5 text-left", hook === h.n ? "bg-signal/[0.08] ring-1 ring-signal/30" : "bg-background hover:bg-muted/60")}>
            <span className="font-display text-[18px] leading-none text-signal">{h.n}</span>
            <span className="min-w-0"><span className="block text-[13.5px] font-medium">{h.text ? `“${h.text}”` : `Original footage · ${h.s.toFixed(1)}s`}</span><span className="mt-0.5 block text-[12px] text-muted-foreground">{h.reason}</span></span>
            <span className="font-mono text-[11px] text-muted-foreground tabular-nums">{h.s.toFixed(1)}s</span>
          </button></li>))}</ol>
        {(p.skipped ?? []).length > 0 && <p className="mt-1.5 text-[11.5px] text-muted-foreground">Left out {p.skipped!.length} line{p.skipped!.length === 1 ? "" : "s"} that read like income or results claims.</p>}
      </div>}

      {waiting && <ConfirmPanel p={p} onDone={setP} />}

      {!waiting && p.status !== "cancelled" && vs.length > 0 && <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3">{vs.map((v) => (
        <figure key={v.key} className="flex flex-col overflow-hidden rounded-[12px] border border-border/70 bg-background" data-variant={v.key}>
          <div className={cn("relative w-full bg-black/90", ASPECT_CLS[v.aspect] ?? "aspect-video")}>
            {v.status === "done" && v.url ? <video src={v.url} poster={v.thumb ?? undefined} controls playsInline preload="none" className="absolute inset-0 h-full w-full object-cover" />
              : v.status === "failed" ? <div className="absolute inset-0 grid place-items-center px-3 text-center text-[12px] text-white/80">{v.error || "This cut failed."}</div>
              : <div className="absolute inset-0 grid place-items-center text-white/70"><span className="inline-flex items-center gap-1.5 text-[12px]">{v.status === "rendering" ? <><Loader2 size={13} className="animate-spin" /> Editing…</> : <><Film size={13} /> Queued</>}</span></div>}
          </div>
          <figcaption className="flex flex-1 flex-col gap-1 px-2.5 py-2">
            <div className="flex flex-wrap items-center gap-1 text-[10.5px] font-medium">
              <span className="rounded-full bg-signal/10 px-1.5 py-0.5 text-signal">Hook {v.hook}</span>
              <span className="rounded-full bg-muted px-1.5 py-0.5">{v.aspect}</span>
              <span className="rounded-full bg-muted px-1.5 py-0.5 tabular-nums">{Math.round(v.final_duration ?? v.duration)}s</span>
              {p.kind === "speech" && <span className="rounded-full bg-muted px-1.5 py-0.5">captions</span>}
            </div>
            {v.parts_summary && <p className="text-[11px] text-muted-foreground">{v.parts_summary}</p>}
            <Parts v={v} />
            {v.copy?.source === "needs_brief" && <p className="text-xs text-muted-foreground">Add the offer to your business profile before generating ad copy.</p>}
            {v.copy?.headline && <><p className="text-[12.5px] font-medium leading-snug">{v.copy.headline}</p><p className="line-clamp-3 text-[11.5px] leading-snug text-muted-foreground">{v.copy.text}</p></>}
            <div className="mt-auto flex items-center gap-3 pt-1">
              {v.copy?.headline && <CopyBtn text={`${v.copy.headline}\n\n${v.copy.text}\n\nCTA: ${v.copy.cta}`} label="Copy text" />}
              {v.status === "done" && v.url && <a href={v.url} download={`${v.key}.mp4`} className="inline-flex items-center gap-1 text-[12px] text-muted-foreground hover:text-foreground"><Download size={12} /> MP4</a>}
            </div>
          </figcaption>
        </figure>))}</div>}

      {!waiting && p.status !== "cancelled" && <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-border/70 pt-3">
        {p.done >= 2 && onReply && <button type="button" onClick={() => onReply("Launch the A/B hook test")} className="inline-flex items-center gap-1.5 rounded-full bg-foreground px-3.5 py-1.5 text-[12.5px] font-medium text-background hover:opacity-90"><Zap size={12} /> Build the A/B hook test</button>}
        {!busy(p.status) && failed > 0 && <button type="button" onClick={retry} className="inline-flex items-center gap-1.5 text-[12.5px] font-medium underline decoration-rule underline-offset-2"><RotateCcw size={12} /> Retry {failed} failed</button>}
        <span className="text-[11.5px] text-muted-foreground">{p.done >= 2 ? "One ad set per hook, queued for your approval. Nothing is uploaded or spent before you tap Approve." : "Ads appear here as each one finishes."}</span>
        {err && <span className="text-[12px] text-muted-foreground">{err}</span>}
      </div>}
    </div>
  );
}

const ANGLE_LABEL: Record<string, string> = { mistake: "Common mistake", story: "Your story", myth: "Myth", steps: "3 steps", objection: "Objection" };
interface Shot { n: number; shot: string; line: string; secs?: string }
interface Script { title: string; angle: string; brief?: string; script: string[]; shots: Shot[]; tips: string[]; note?: string }

export function FilmingScriptCard({ c, onReply }: { c: Any; onReply?: (t: string) => void }) {
  const [s, setS] = React.useState<Script>(c.script as Script);
  const angles = (c.angles as string[] | undefined) ?? [];
  const pick = async (a: string) => { try { setS(await api<Script>(`${ASK_API}/agent/footage/script?angle=${encodeURIComponent(a)}`)); } catch { /* keep the current one */ } };
  if (!s) return null;
  return (
    <div className={shell} data-testid="filming-script-card">
      <p className={eyebrow}>Filming script · {ANGLE_LABEL[s.angle] ?? s.angle}</p>
      <p className="mt-1 text-[15px] font-medium">{s.title}</p>
      {angles.length > 1 && <div className="mt-2 flex flex-wrap gap-1.5">{angles.map((a) => (
        <button key={a} type="button" onClick={() => pick(a)} className={cn("rounded-full px-2.5 py-1 text-[11.5px]", a === s.angle ? "bg-foreground text-background" : "bg-muted hover:bg-muted/70")}>{ANGLE_LABEL[a] ?? a}</button>))}</div>}
      {s.brief && <p className="mt-1 text-[12.5px] text-muted-foreground">{s.brief}</p>}
      <ol className="mt-3 grid list-decimal gap-1.5 pl-5 text-[13px]">{(s.script ?? []).map((l, i) => <li key={i}>{l}</li>)}</ol>
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <div><p className="text-[12px] font-medium text-muted-foreground">Shot list</p><ol className="mt-1 grid gap-1.5 text-[12.5px]">{(s.shots ?? []).map((x) => <li key={x.n}><span className="font-medium">{x.n}. {x.shot}</span>{x.secs ? <span className="text-muted-foreground"> · {x.secs}s</span> : null}<span className="block text-[11.5px] text-muted-foreground">{x.line}</span></li>)}</ol></div>
        <div><p className="text-[12px] font-medium text-muted-foreground">Filming tips</p><ul className="mt-1 grid list-disc gap-1 pl-4 text-[12.5px]">{(s.tips ?? []).map((x, i) => <li key={i}>{x}</li>)}</ul></div>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-3 border-t border-border/70 pt-3">
        <CopyBtn text={[s.title, "", ...(s.script ?? []), "", "Shots:", ...(s.shots ?? []).map((x) => `${x.n}. ${x.shot} (${x.secs ?? ""}s): ${x.line}`)].join("\n")} label="Copy script" />
        {onReply && <button type="button" onClick={() => onReply("I've filmed it. Cut my video into ads.")} className="text-[12.5px] font-medium underline decoration-rule underline-offset-2">I've filmed it</button>}
        {s.note && <span className="text-[11.5px] text-muted-foreground">{s.note}</span>}
      </div>
    </div>
  );
}
