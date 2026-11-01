import { ASK_API } from "@/lib/brand";
import * as React from "react";
import { AlertTriangle, Download, Film, Loader2, RotateCcw, Scissors, Zap } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { cn } from "@/lib/utils";
import { CopyBtn, shell } from "@/components/AgentPlus";

type Any = Record<string, unknown>;
interface Hook { n: number; s: number; e: number; text: string; overlay?: string; reason: string; music?: boolean }
interface Variant { key: string; hook: number; aspect: string; length: number; duration: number; status: string; url?: string | null; thumb?: string | null; error?: string | null;
  copy?: { headline: string; text: string; cta: string; source?: string }; reason?: string; hook_text?: string }
interface Pkg { id: string; status: string; stage?: string; name?: string; kind?: string; hooks: Hook[]; skipped?: { text: string; why: string }[]; warnings?: string[]; error?: string; fix?: string;
  words?: number; speech_secs?: number; source?: { duration: number; width: number; height: number }; variants: Variant[]; done: number; total: number; demo?: boolean }

const eyebrow = "text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase";
const ASPECT_CLS: Record<string, string> = { "9:16": "aspect-[9/16]", "1:1": "aspect-square", "4:5": "aspect-[4/5]" };
const busy = (s: string) => s === "analysing" || s === "rendering";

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
  const retry = async () => { setErr(""); try { setP(await api<Pkg>(`${ASK_API}/agent/video_ads/${p.id}/retry`, {})); } catch (e) { setErr(e instanceof ApiError ? e.message : "That didn't start."); } };
  const vs = p.variants.filter((v) => hook === "all" || v.hook === hook);
  const failed = p.variants.filter((v) => v.status === "failed").length;
  return (
    <div className={shell} data-testid="video-ads-card">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className={eyebrow}>Video ads · {p.total} variant{p.total === 1 ? "" : "s"} from {p.name || "your video"}{p.source ? ` · ${Math.round(p.source.duration)}s source` : ""}</p>
          <p className="mt-1 text-[13px] text-muted-foreground">
            {p.status === "failed" && !p.total ? "Stopped" : busy(p.status) ? <span className="inline-flex items-center gap-1.5"><Loader2 size={13} className="animate-spin" /> {p.stage} · {p.done}/{p.total} ready</span>
              : `${p.done} of ${p.total} ready`}
            {p.kind === "speech" && p.words ? ` · ${p.words} words transcribed · fillers and dead air cut` : ""}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          {p.demo && <span className="rounded-full bg-warn/10 px-2 py-0.5 text-[11px] font-medium text-warn">DEMO test footage</span>}
          <Scissors size={18} className="text-foreground/40" />
        </div>
      </div>

      {p.error && <div className="mt-3 flex items-start gap-2 rounded-[12px] border border-warn/30 bg-warn/[0.06] px-3.5 py-2.5 text-[13px]"><AlertTriangle size={15} className="mt-0.5 shrink-0 text-warn" /><span><span className="font-medium">{p.error}</span> {p.fix}</span></div>}
      {(p.warnings ?? []).length > 0 && <ul className="mt-3 grid gap-1 text-[12.5px] text-muted-foreground">{p.warnings!.map((w, i) => <li key={i} className="flex gap-1.5"><AlertTriangle size={12} className="mt-0.5 shrink-0 text-warn" />{w}</li>)}</ul>}

      {p.hooks.length > 0 && <div className="mt-4">
        <p className="text-[12px] font-medium text-muted-foreground">Hook moments, strongest first</p>
        <ol className="mt-1.5 grid gap-2">{p.hooks.map((h) => (
          <li key={h.n}><button type="button" onClick={() => setHook(hook === h.n ? "all" : h.n)}
            className={cn("grid w-full grid-cols-[28px_minmax(0,1fr)_auto] items-start gap-3 rounded-[12px] px-3 py-2.5 text-left", hook === h.n ? "bg-signal/[0.08] ring-1 ring-signal/30" : "bg-background hover:bg-muted/60")}>
            <span className="font-display text-[18px] leading-none text-signal">{h.n}</span>
            <span className="min-w-0"><span className="block text-[13.5px] font-medium">“{h.text}”</span><span className="mt-0.5 block text-[12px] text-muted-foreground">{h.reason}</span></span>
            <span className="font-mono text-[11px] text-muted-foreground tabular-nums">{h.s.toFixed(1)}s</span>
          </button></li>))}</ol>
        {(p.skipped ?? []).length > 0 && <p className="mt-1.5 text-[11.5px] text-muted-foreground">Left out {p.skipped!.length} line{p.skipped!.length === 1 ? "" : "s"} that read like income or results claims.</p>}
      </div>}

      {vs.length > 0 && <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3">{vs.map((v) => (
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
              <span className="rounded-full bg-muted px-1.5 py-0.5 tabular-nums">{Math.round(v.duration)}s</span>
              {p.kind === "speech" && <span className="rounded-full bg-muted px-1.5 py-0.5">captions</span>}
            </div>
            {v.copy && <><p className="text-[12.5px] font-medium leading-snug">{v.copy.headline}</p><p className="line-clamp-3 text-[11.5px] leading-snug text-muted-foreground">{v.copy.text}</p></>}
            <div className="mt-auto flex items-center gap-3 pt-1">
              {v.copy && <CopyBtn text={`${v.copy.headline}\n\n${v.copy.text}\n\nCTA: ${v.copy.cta}`} label="Copy text" />}
              {v.status === "done" && v.url && <a href={v.url} download={`${v.key}.mp4`} className="inline-flex items-center gap-1 text-[12px] text-muted-foreground hover:text-foreground"><Download size={12} /> MP4</a>}
            </div>
          </figcaption>
        </figure>))}</div>}

      <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-border/70 pt-3">
        {p.done >= 2 && onReply && <button type="button" onClick={() => onReply("Launch the A/B hook test")} className="inline-flex items-center gap-1.5 rounded-full bg-foreground px-3.5 py-1.5 text-[12.5px] font-medium text-background hover:opacity-90"><Zap size={12} /> Build the A/B hook test</button>}
        {!busy(p.status) && failed > 0 && <button type="button" onClick={retry} className="inline-flex items-center gap-1.5 text-[12.5px] font-medium underline decoration-rule underline-offset-2"><RotateCcw size={12} /> Retry {failed} failed</button>}
        <span className="text-[11.5px] text-muted-foreground">{p.done >= 2 ? "One ad set per hook, queued for your approval. Nothing is uploaded or spent before you tap Approve." : "Variants appear here as each one finishes."}</span>
        {err && <span className="text-[12px] text-muted-foreground">{err}</span>}
      </div>
    </div>
  );
}
