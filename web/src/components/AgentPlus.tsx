/* Hand-built (31 Oct): richer agent cards. Ad video cut plans, the 90-day scaling plan, chat-made schedules and one-sentence assistants. */
import * as React from "react";
import { Check, Clapperboard, Copy, Loader2, Mic, Play, Sparkles } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { cn } from "@/lib/utils";

type Any = Record<string, unknown>;
const eyebrow = "text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase";
export const shell = "rounded-[16px] border border-border bg-card px-5 py-4 shadow-[0_1px_0_rgba(0,0,0,0.02),0_8px_24px_-18px_rgba(0,0,0,0.25)]";

export function CopyBtn({ text, label = "Copy" }: { text: string; label?: string }) {
  const [ok, setOk] = React.useState(false);
  return <button type="button" onClick={() => { navigator.clipboard?.writeText(text).catch(() => null); setOk(true); setTimeout(() => setOk(false), 1400); }}
    className="inline-flex items-center gap-1 text-[12px] text-muted-foreground hover:text-foreground">{ok ? <Check size={12} className="text-ok" /> : <Copy size={12} />}{ok ? "Copied" : label}</button>;
}

interface Shot { n: number; secs: number; prompt: string; caption: string }
interface CutPlan { hook: string; angle: string; shots: Shot[]; duration: number; vo_script: string; vo_words: number; cta: string; variations: { angle: string; hook: string; vo_script: string }[]; aspect: string }
interface Cut { id: string; status: string; message?: string; plan: CutPlan; url?: string; duration?: number; voice?: boolean }

export function CutPlanCard({ c, owner, onReply }: { c: Any; owner: boolean; onReply?: (t: string) => void }) {
  const [cut, setCut] = React.useState<Cut>(c.cut as Cut);
  const [err, setErr] = React.useState("");
  const p = cut.plan;
  React.useEffect(() => {
    if (cut.status !== "rendering") return;
    const t = setInterval(() => api<Cut>(`/api/mbang/agent/cuts/${cut.id}`).then(setCut).catch(() => null), 5000);
    return () => clearInterval(t);
  }, [cut.status, cut.id]);
  const render = async () => {
    setErr("");
    try { setCut(await api<Cut>(`/api/mbang/agent/cuts/${cut.id}/render`, {})); } catch (e) { setErr(e instanceof ApiError ? e.message : "That didn't start. Try again in a moment."); }
  };
  const per = Number(c.credits_per_shot ?? 0);
  let t0 = 0;
  return (
    <div className={shell}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0"><p className={eyebrow}>Ad cut plan · {p.duration}s · {p.shots.length} shots · {p.aspect}</p>
          <p className="font-display mt-1 text-[22px] leading-[1.15] tracking-[-0.01em]">“{p.hook}”</p>
          {p.angle && <p className="mt-1 text-[12.5px] text-muted-foreground">Angle: {p.angle}</p>}</div>
        <Clapperboard size={20} className="mt-1 shrink-0 text-foreground/40" />
      </div>
      <ol className="mt-4 grid gap-2">
        {p.shots.map((s) => { const a = t0; t0 += s.secs; return (
          <li key={s.n} className="grid grid-cols-[64px_minmax(0,1fr)] gap-3 rounded-[12px] bg-background px-3 py-2.5">
            <span className="font-mono text-[11.5px] text-muted-foreground tabular-nums">{a}s–{t0}s</span>
            <div className="min-w-0"><p className="text-[13.5px] font-medium">{s.caption}</p><p className="mt-0.5 line-clamp-2 text-[12px] text-muted-foreground">{s.prompt}</p>
              {s.n === 1 && <p className="mt-1 text-[11.5px] text-signal">Hook on screen 0–2.5s</p>}</div>
          </li>); })}
      </ol>
      <div className="mt-4 rounded-[12px] border border-border/70 px-3.5 py-3">
        <div className="flex items-center justify-between"><p className="inline-flex items-center gap-1.5 text-[12px] font-medium text-muted-foreground"><Mic size={12} /> Voice-over · {p.vo_words} words · neutral stock voice</p><CopyBtn text={p.vo_script} /></div>
        <p className="mt-1.5 text-[13.5px] leading-[1.6]">{p.vo_script}</p>
        {p.cta && <p className="mt-1.5 text-[12px] text-muted-foreground">End card: {p.cta}</p>}
      </div>
      {p.variations?.length > 0 && <div className="mt-4"><p className="text-[12px] font-medium text-muted-foreground">3 variations to test</p>
        <div className="mt-1.5 grid gap-2 sm:grid-cols-3">{p.variations.map((v, i) => (
          <div key={i} className="flex flex-col rounded-[12px] border border-border/70 px-3 py-2.5"><p className="text-[10.5px] tracking-[0.1em] text-muted-foreground uppercase">{v.angle}</p>
            <p className="mt-0.5 text-[13.5px] font-medium">“{v.hook}”</p><p className="mt-1 line-clamp-3 text-[12px] text-muted-foreground">{v.vo_script}</p>
            <div className="mt-auto flex gap-3 pt-2"><CopyBtn text={`${v.hook}\n${v.vo_script}`} />{onReply && <button type="button" onClick={() => onReply(`Make the video ad with the hook "${v.hook}"`)} className="text-[12px] font-medium underline decoration-rule underline-offset-2">Use this</button>}</div>
          </div>))}</div></div>}
      <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-border/70 pt-3">
        {cut.status === "done" && cut.url ? <video src={cut.url} controls playsInline className="max-h-[420px] rounded-[10px]" />
          : cut.status === "rendering" ? <span className="inline-flex items-center gap-2 text-[13px]"><Loader2 size={14} className="animate-spin" /> Rendering {p.shots.length} shots, then stitching hook, captions and voice-over…</span>
          : owner ? <><button type="button" onClick={render} className="inline-flex items-center gap-1.5 rounded-full bg-foreground px-3.5 py-1.5 text-[12.5px] font-medium text-background hover:opacity-90"><Play size={12} /> Render the full {p.duration}s ad</button>
              <span className="text-[11.5px] text-muted-foreground">{p.shots.length} Higgsfield renders{per ? ` (about ${per * p.shots.length} credits)` : ""}, then stitched here for free</span></>
          : <span className="text-[12px] text-muted-foreground">The workspace owner can render this plan.</span>}
        {cut.status !== "planned" && cut.status !== "rendering" && cut.status !== "done" && cut.message && <span className="text-[12px] text-muted-foreground">{cut.message}</span>}
        {err && <span className="text-[12px] text-muted-foreground">{err}</span>}
      </div>
    </div>
  );
}

export const Spark = () => <Sparkles size={14} className={cn("text-signal")} />;
