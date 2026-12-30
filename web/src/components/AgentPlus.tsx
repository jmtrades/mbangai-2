import { tell, refreshFailed, copyTextToClipboard } from "@/components/ActionNotice";
import { renderedWords } from "@/lib/scrub";
import { ASK_API } from "@/lib/brand";
/* Hand-built (31 Oct): richer agent cards. Ad video cut plans, the 90-day scaling plan, chat-made schedules and one-sentence assistants. */
import * as React from "react";
import { Bot, CalendarClock, Check, Circle, X, Clapperboard, Copy, Loader2, Mic, Pause, Play, Sparkles, Trash2, Zap } from "lucide-react";
import { api, ApiError, send } from "@/lib/api";
import { cn } from "@/lib/utils";
import { amount, sym, hasSymbol } from "@/lib/currency";

type Any = Record<string, unknown>;
const eyebrow = "text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase";
export const shell = "rounded-[16px] border border-border bg-card px-5 py-4 shadow-[0_1px_0_rgba(0,0,0,0.02),0_8px_24px_-18px_rgba(0,0,0,0.25)]";

export function CopyBtn({ text, label = "Copy" }: { text: string; label?: string }) {
  const [ok, setOk] = React.useState(false);
  return <button type="button" onClick={() => { copyTextToClipboard(text, () => { setOk(true); setTimeout(() => setOk(false), 1400); }); }}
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
    const t = setInterval(() => api<Cut>(`${ASK_API}/agent/cuts/${cut.id}`).then(setCut).catch(() => refreshFailed("The edit status could not be refreshed. Retrying automatically.")), 5000);
    return () => clearInterval(t);
  }, [cut.status, cut.id]);
  const render = async () => {
    setErr("");
    try { setCut(await api<Cut>(`${ASK_API}/agent/cuts/${cut.id}/render`, {})); } catch (e) { setErr(e instanceof ApiError ? e.message : "That didn't start. Try again in a moment."); }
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
        <div className="flex items-center justify-between"><p className="inline-flex items-center gap-1.5 text-[12px] font-medium text-muted-foreground"><Mic size={12} /> Voice-over · {renderedWords(p.vo_script)} words · neutral stock voice</p><CopyBtn text={p.vo_script} /></div>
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
              <span className="text-[11.5px] text-muted-foreground">{p.shots.length} professional renders{per ? ` (about ${per * p.shots.length} credits)` : ""}, then stitched here for free</span></>
          : <span className="text-[12px] text-muted-foreground">The workspace owner can render this plan.</span>}
        {cut.status !== "planned" && cut.status !== "rendering" && cut.status !== "done" && cut.message && <span className="text-[12px] text-muted-foreground">{cut.message}</span>}
        {err && <span className="text-[12px] text-muted-foreground">{err}</span>}
      </div>
    </div>
  );
}

export const Spark = () => <Sparkles size={14} className={cn("text-signal")} />;

/* ---------- 90-day scaling plan ---------- */
interface Field { key: string; label: string; unit: string; required: boolean; value?: number | null }
export function ScalingForm({ c, onReply, submittedBefore }: { c: Any; submittedBefore?: boolean; onReply?: (t: string) => void }) {
  const fields = (c.fields as Field[]) ?? [];
  const [v, setV] = React.useState<Record<string, string>>(() => Object.fromEntries(fields.map((f) => [f.key, f.value != null ? String(f.value) : ""])));
  const [submitted, setSubmitted] = React.useState(Boolean(submittedBefore));
  if (submitted) return <div className={shell}>Numbers submitted <button onClick={() => setSubmitted(false)}>Edit</button></div>;
  const ok = fields.filter((f) => f.required).every((f) => Number(v[f.key]) > 0);
  const submit = () => {
    if (!ok || !onReply) return;
    const say: Record<string, string> = { revenue: `revenue ${sym()}`, price: `price ${sym()}`, goal: `goal ${sym()}`, calls: "", show: "", close: "close rate ", hours: "" };
    const parts = fields.filter((f) => v[f.key]).map((f) => f.key === "calls" ? `${v.calls} calls a month` : f.key === "show" ? `${v.show}% show up` : f.key === "close" ? `close rate ${v.close}%` : f.key === "hours" ? `${v.hours} hours a week` : `${say[f.key]}${v[f.key]}`);
    setSubmitted(true);
    onReply(`My scaling numbers: ${parts.join(", ")}. Build my 90-day scaling plan.`);
  };
  return (
    <form className={shell} onSubmit={(e) => { e.preventDefault(); submit(); }}>
      <p className={eyebrow}>Your numbers · about 60 seconds</p>
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        {fields.map((f) => (
          <label key={f.key} className="grid gap-1 text-[12.5px]"><span className="text-muted-foreground">{f.label}{f.required || /\(optional\)/i.test(f.label) ? "" : " (optional)"}</span>
            <span className="flex items-center rounded-[10px] border border-border bg-background px-3 focus-within:border-foreground/40">
              {f.unit === "£" && sym() && <span className="text-muted-foreground">{sym()}</span>}
              <input inputMode="decimal" value={v[f.key]} onChange={(e) => setV({ ...v, [f.key]: e.target.value.replace(/[^\d.]/g, "") })} className="h-9 w-full bg-transparent px-1.5 text-[14px] outline-none" aria-label={f.label} />
              {f.unit === "%" && <span className="text-muted-foreground">%</span>}
            </span></label>))}
      </div>
      <div className="mt-4 flex items-center gap-3"><button type="submit" disabled={!ok || !onReply} className="rounded-full bg-foreground px-4 py-1.5 text-[13px] font-medium text-background disabled:opacity-40">Build my plan</button>
        <span className="text-[11.5px] text-muted-foreground">Rough numbers are fine. Nothing leaves this workspace.</span></div>
    </form>
  );
}

interface Lever { reason?: string; key: string; label: string; from: number; to: number; unit: string; uplift: number }
interface Week { week: number; focus: string; kpi: string; unit: string; target: number; actual: number | null; note: string }
interface Plan { currency?: string; calls_needed_today?: number; calls_needed_target?: number; shortfall?: number; week12_revenue?: number; tied_constraints?: string[]; sales_now: number; sales_needed: number; gap: number; calls_needed: number; funnel: Record<string, number>; levers: Lever[]; constraint: Lever; weeks: Week[]; mistake: string; assumed: string[] }
const unitMoney = (n: number, u?: string) => u && hasSymbol(u) ? u + n.toLocaleString("en-GB") : amount(n);
const fmt = (n: number, u: string) => (hasSymbol(u) ? unitMoney(n, u) : `${n}${u}`);

export function ScalingPlanCard({ c }: { c: Any }) {
  const [p, setP] = React.useState<Plan>(c.plan as Plan);
  const money = (n: number) => unitMoney(n, p.currency);
  const [week, setWeek] = React.useState<number>(1);
  const [err, setErr] = React.useState("");
  React.useEffect(() => { api<{ plan: Plan | null; week: number | null }>(`${ASK_API}/agent/scaling-plan`).then((r) => { if (r.plan) { setP(r.plan); setWeek(r.week ?? 1); } }).catch(() => null); }, []);
  const save = async (w: number, body: Record<string, unknown>) => {
    setErr("");
    try { const r = await sendJson<{ plan: Plan }>(`${ASK_API}/agent/scaling-plan/weeks/${w}`, body); setP(r.plan); } catch (e) { setErr(e instanceof ApiError ? e.message : "Couldn't save that. Try again."); }
  };
  const max = Math.max(1, ...p.levers.map((l) => l.uplift));
  return (
    <div className={shell}>
      <p className={eyebrow}>90-day scaling plan</p>
      <div className="mt-3 grid grid-cols-2 gap-2.5 sm:grid-cols-4">
        {([["Sales now / mo", String(p.sales_now), "from your numbers"], ["Sales needed / mo", String(p.sales_needed), "to hit the goal"], ["Gap / mo", p.gap > 0 ? money(p.gap) : "None", p.gap > 0 ? "to close" : "on track"], ["Calls needed / mo", String(p.calls_needed_today ?? "Unknown"), "at today's rates"], ["Calls needed / mo", String(p.calls_needed_target ?? p.calls_needed), "at target rates"]] as const).map(([k, v, hint]) => (
          <div key={k} className="rounded-[14px] border border-border/70 bg-card px-3.5 py-3">
            <p className="text-[10.5px] font-medium tracking-[0.08em] text-muted-foreground uppercase">{k}</p>
            <p className="mt-1 font-display text-[24px] leading-none tabular-nums tracking-[-0.02em]">{v}</p>
            <p className="mt-1.5 text-[11px] text-muted-foreground">{hint}</p>
          </div>))}
      </div>
      <p className="mt-2 text-[11px] text-muted-foreground">Built from <em>your</em> revenue, price and funnel — not a shared template.</p>
      <div className="mt-4 rounded-[12px] border border-signal/30 bg-signal/[0.05] px-4 py-3">
        <p className="text-[11px] font-medium tracking-[0.12em] text-signal uppercase">{p.tied_constraints?.length ? `Top tied constraints (tie at ${money(p.constraint.uplift)}/mo): ${p.tied_constraints.join(", ")}` : "The one constraint"}</p>
        <p className="mt-0.5 text-[15px] font-medium">{p.constraint.label}: {fmt(p.constraint.from, p.constraint.unit)} → {fmt(p.constraint.to, p.constraint.unit)}</p>
        {!p.tied_constraints?.length && <p className="text-[12.5px] text-muted-foreground">Worth about {money(p.constraint.uplift)} a month on today's numbers.</p>}
      </div>
      <p className="mt-4 text-[12px] font-medium text-muted-foreground">Levers, ranked by what they're worth</p>
      <div className="mt-1.5 grid gap-1.5">{p.levers.map((l, i) => (
        <div key={l.key} className="grid grid-cols-[18px_minmax(0,1fr)_120px_70px] items-center gap-2 text-[12.5px]"><span className="text-muted-foreground tabular-nums">{i + 1}</span><span className="truncate">{l.label} <span className="text-muted-foreground">{fmt(l.from, l.unit)} → {fmt(l.to, l.unit)}</span></span>
          <span className="h-1.5 overflow-hidden rounded-full bg-muted"><span className={cn("block h-full rounded-full", i === 0 ? "bg-signal" : "bg-foreground/40")} style={{ width: `${(100 * l.uplift) / max}%` }} /></span><span className="text-right tabular-nums">{l.uplift ? money(l.uplift) : l.reason || "–"}</span></div>))}</div>
      {!!p.shortfall && <p>Week 12 projection {money(p.week12_revenue!)} per month, {money(p.shortfall)} short of your goal.</p>}
      <p className="mt-4 text-[12px] font-medium text-muted-foreground">12 weeks · targets are editable · log each week's actual</p>
      <div className="mt-1.5 max-h-[360px] overflow-auto rounded-[12px] border border-border/70">
        <table className="w-full text-left text-[12.5px]"><thead className="sticky top-0 bg-card text-muted-foreground"><tr><th className="px-3 py-2 font-medium">Wk</th><th className="px-2 py-2 font-medium">Focus</th><th className="px-2 py-2 font-medium">Target</th><th className="px-2 py-2 font-medium">Actual</th></tr></thead>
          <tbody>{p.weeks.map((w) => (
            <tr key={w.week} className={cn("border-t border-border/60", w.week === week && "bg-primary-soft/40")}>
              <td className="px-3 py-1.5 tabular-nums">{w.week} {w.week === week && <span className="ml-1 text-[10px] text-signal">now</span>}</td>
              <td className="px-2 py-1.5"><span className="block">{w.focus}</span><span className="text-[11px] text-muted-foreground">{w.kpi}</span></td>
              <td className="px-2 py-1.5"><NumIn v={w.target} unit={w.unit} label={`Week ${w.week} target`} onSave={(n) => save(w.week, { target: n })} /></td>
              <td className="px-2 py-1.5"><NumIn v={w.actual} unit={w.unit} label={`Week ${w.week} actual`} onSave={(n) => save(w.week, { actual: n ?? "" })} hit={w.actual != null ? w.actual >= w.target : undefined} /></td>
            </tr>))}</tbody></table>
      </div>
      <p className="mt-4 text-[13px]"><span className="font-medium">Mistake to avoid: </span>{p.mistake}</p>
      {p.assumed?.length > 0 && <p className="mt-1 text-[11.5px] text-muted-foreground">Assumed for now ({p.assumed.join(", ")}): add the real number and I'll redo the maths.</p>}
      <p className="mt-1 text-[11.5px] text-muted-foreground">Planning targets, not promises. {err}</p>
    </div>
  );
}
function NumIn({ v, unit, label, onSave, hit }: { v: number | null; unit: string; label: string; onSave: (n: number | null) => void; hit?: boolean }) {
  const [s, setS] = React.useState(v == null ? "" : String(v));
  React.useEffect(() => setS(v == null ? "" : String(v)), [v]);
  const commit = () => { const n = s.trim() === "" ? null : Number(s); if ((n ?? null) !== (v ?? null) && (n == null || !Number.isNaN(n))) onSave(n); };
  return <span className={cn("inline-flex w-[84px] items-center rounded-[8px] border bg-background px-1.5 focus-within:ring-2 focus-within:ring-ring", hit === true ? "border-ok/50" : hit === false ? "border-warn/50" : "border-border")}>
    {unit === "£" && sym() && <span className="text-muted-foreground">{sym()}</span>}<input aria-label={label} inputMode="decimal" value={s} onChange={(e) => setS(e.target.value.replace(/[^\d.]/g, ""))} onBlur={commit} onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()} className="h-7 w-full bg-transparent px-1 text-[12.5px] tabular-nums outline-none" placeholder="–" />{unit === "%" && <span className="text-muted-foreground">%</span>}</span>;
}
const sendJson = <T,>(url: string, body: unknown) => send<T>("PUT", url, body);

/* ---------- home: the scaling-plan welcome card ---------- */
export function ScalingWelcome({ onPick }: { onPick: (t: string) => void }) {
  const [s, setS] = React.useState<{ plan: Plan | null; week: number | null } | null>(null);
  React.useEffect(() => { api<{ plan: Plan | null; week: number | null }>(`${ASK_API}/agent/scaling-plan`).then(setS).catch(() => setS({ plan: null, week: null })); }, []);
  const has = !!s?.plan;
  const wk = has ? s!.plan!.weeks.find((w) => w.week === s!.week) : undefined;
  return (
    <button type="button" onClick={() => onPick(has ? "Show my 90-day scaling plan" : "Build my 90-day scaling plan")}
      className="group relative mt-8 flex w-full items-center gap-4 overflow-hidden rounded-[18px] border border-foreground/10 bg-primary-soft px-5 py-4 text-left transition hover:-translate-y-px hover:shadow-[0_14px_36px_-18px_rgba(23,22,15,0.35)]">
      <span className="grid size-11 shrink-0 place-items-center rounded-[12px] bg-foreground text-background"><Sparkles size={18} /></span>
      <span className="min-w-0 flex-1">
        <span className="block text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase">{has ? `Week ${s!.week} of 12` : "Start here"}</span>
        <span className="block text-[15.5px] font-medium">{has ? `Your scaling plan: ${s!.plan!.constraint.label.toLowerCase()}` : "Your 90-day scaling plan"}</span>
        <span className="block text-[12.5px] text-muted-foreground">{has && wk ? `This week: ${wk.focus}. Target ${fmt(wk.target, wk.unit)}${wk.actual != null ? `, logged ${fmt(wk.actual, wk.unit)}` : ""}.` : "Six numbers in, then the maths, your one constraint, ranked levers and 12 weeks of KPIs. Grounded in the method."}</span>
      </span>
      <span className="hidden text-[12.5px] font-medium sm:block">{has ? "Open" : "Build it"} →</span>
    </button>
  );
}

/* ---------- schedules (in-app only) ---------- */
interface Run { at: number; status: string; thread_id?: number; manual?: boolean }
interface Sched { id: string; title: string; kind: string; prompt: string; label: string; active: boolean; next_run: number | null; thread_id?: number; runs: Run[] }
const when = (t: number) => new Date(t * 1000).toLocaleString("en-GB", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Europe/London" });
export const ago = (t: number) => { const s = Math.max(0, Date.now() / 1000 - t); return s < 60 ? "just now" : s < 3600 ? `${Math.round(s / 60)}m ago` : s < 86400 ? `${Math.round(s / 3600)}h ago` : `${Math.round(s / 86400)}d ago`; };

export function ScheduleCard({ c }: { c: Any }) {
  const [s, setS] = React.useState<Sched | null>(c.schedule as Sched);
  const [busy, setBusy] = React.useState(""); const [note, setNote] = React.useState("");
  const act = async (k: string, f: () => Promise<{ schedule?: Sched } | unknown>) => {
    setBusy(k); setNote("");
    try { const r = (await f()) as { schedule?: Sched; deleted?: string }; if (r?.deleted) setS(null); else if (r?.schedule) setS(r.schedule); if (k === "run") setNote("Running now. It lands in its own chat; the bell pings when it's ready."); }
    catch (e) { setNote(e instanceof ApiError ? e.message : "That didn't go through. Try again in a moment."); }
    finally { setBusy(""); }
  };
  if (!s) return <div className={cn(shell, "text-[13px] text-muted-foreground")}>Schedule deleted. Nothing else will run.</div>;
  return (
    <div className={shell}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0"><p className={eyebrow}>Schedule · in-app only</p>
          <p className="font-display mt-1 text-[20px] leading-[1.2] tracking-[-0.01em]">{s.title}</p>
          <p className="mt-0.5 text-[12.5px] text-muted-foreground">{s.label}</p></div>
        <CalendarClock size={20} className="mt-1 shrink-0 text-foreground/40" />
      </div>
      <div className="mt-3 grid gap-2 sm:grid-cols-2">
        <div className="rounded-[12px] bg-background px-3.5 py-2.5"><p className="text-[11px] text-muted-foreground">Next run</p>
          <p className="mt-0.5 text-[14px] font-medium tabular-nums">{s.active && s.next_run ? when(s.next_run) : "Paused"}</p></div>
        <div className="rounded-[12px] bg-background px-3.5 py-2.5"><p className="text-[11px] text-muted-foreground">Recent runs</p>
          {s.runs.length === 0 ? <p className="mt-0.5 text-[13px] text-muted-foreground">None yet</p> :
            <ul className="mt-0.5 grid gap-0.5">{s.runs.slice(0, 3).map((r, i) => (
              <li key={i} className="flex items-center justify-between gap-2 text-[12.5px]">
                <a className="truncate hover:underline" href={r.thread_id ? `#/agent?t=${r.thread_id}` : undefined}>{when(r.at)}{r.manual ? " · run now" : ""}</a>
                <span className={cn("shrink-0", r.status === "done" ? "text-ok" : r.status === "error" ? "text-muted-foreground" : "text-signal")}>{r.status === "done" ? "Ready" : r.status === "running" ? "Working" : r.status === "skipped" ? "Skipped" : "Not finished"}</span>
              </li>))}</ul>}
        </div>
      </div>
      <p className="mt-2.5 text-[11.5px] text-muted-foreground">Arrives in its own chat here. Never emailed, texted or posted.</p>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button type="button" disabled={!!busy} onClick={() => act("run", () => api(`${ASK_API}/agent/schedules/${s.id}/run`, {}))}
          className="inline-flex items-center gap-1.5 rounded-full bg-foreground px-3.5 py-1.5 text-[12.5px] font-medium text-background disabled:opacity-60">{busy === "run" ? <Loader2 size={13} className="animate-spin" /> : <Zap size={13} />}Run now</button>
        <button type="button" disabled={!!busy} onClick={() => act("pause", () => send("PATCH", `${ASK_API}/agent/schedules/${s.id}`, { active: !s.active }))}
          className="inline-flex items-center gap-1.5 rounded-full border border-border px-3.5 py-1.5 text-[12.5px] disabled:opacity-60">{s.active ? <Pause size={13} /> : <Play size={13} />}{s.active ? "Pause" : "Resume"}</button>
        <button type="button" disabled={!!busy} onClick={() => window.confirm(`Delete schedule ${s.title}?`) && act("del", () => send("DELETE", `${ASK_API}/agent/schedules/${s.id}`))}
          className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-1.5 text-[12.5px] text-muted-foreground hover:text-foreground disabled:opacity-60"><Trash2 size={13} />Delete</button>
        {s.thread_id && <a href={`#/agent?t=${s.thread_id}`} className="ml-auto text-[12.5px] text-muted-foreground hover:text-foreground">Open its chat →</a>}
      </div>
      {note && <p className="mt-2 text-[12px] text-muted-foreground">{note}</p>}
    </div>
  );
}

export function NumbersCard({ c }: { c: Any }) {
  const tiles = (c.tiles as { label: string; value: string | number; hint: string }[]) ?? [];
  return (
    <div className={shell}>
      <div className="flex flex-wrap items-center gap-2">
        <p className={eyebrow}>Your numbers · last 7 days</p>
        {c.demo ? <span className="rounded-full bg-amber-500/15 px-2 py-0.5 text-[10.5px] font-semibold uppercase tracking-wide text-amber-700 dark:text-amber-300">Demo data</span> : null}
      </div>
      <div className={cn("mt-2.5 grid gap-2", tiles.length > 4 ? "grid-cols-2 sm:grid-cols-5" : "grid-cols-2 sm:grid-cols-4")}>
        {tiles.map((t, i) => (
          <div key={i} className={cn("rounded-[12px] bg-background px-3 py-2.5", i === 0 && tiles.length > 4 && "col-span-2 sm:col-span-1")}>
            <p className="truncate text-[11px] text-muted-foreground" title={t.label}>{t.label}</p>
            <p className="font-display mt-0.5 text-[22px] leading-none tabular-nums">{t.value}</p>
            <p className="mt-1 truncate text-[11px] text-muted-foreground">{t.hint}</p>
          </div>))}
      </div>
      {Number(c.excluded) > 0 ? <p className="mt-2 text-[11.5px] text-muted-foreground">Real work only: {String(c.excluded)} test or scheduled chat{Number(c.excluded) === 1 ? "" : "s"} left out.</p> : null}
      {c.constraint ? <p className="mt-2.5 text-[12px] text-muted-foreground">Your one constraint right now: <span className="text-foreground">{String(c.constraint)}</span></p> : null}
    </div>
  );
}

/* ---------- chat list: one row with rename / folder / share / delete ---------- */
export interface ThreadRowT { id: number; title: string; updated: number; status?: string; project?: string; shared?: number | boolean }
const AG = `${ASK_API}/agent`;
function useOutside(ref: React.RefObject<HTMLElement | null>, on: () => void, active: boolean) {
  React.useEffect(() => {
    if (!active) return;
    const h = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) on(); };
    const k = (e: KeyboardEvent) => { if (e.key === "Escape") on(); };
    document.addEventListener("mousedown", h); document.addEventListener("keydown", k);
    return () => { document.removeEventListener("mousedown", h); document.removeEventListener("keydown", k); };
  }, [active, on, ref]);
}
export const shareUrl = (tok: string) => `${location.origin}${location.pathname}#/agent?share=${tok}`;

export function ThreadItem({ t, active, ago, onOpen, onChanged, onDeleted, folders }: { t: ThreadRowT; active: boolean; ago: string; onOpen: () => void; onChanged: (title?: string) => void; onDeleted: () => void; folders: string[] }) {
  const [menu, setMenu] = React.useState(false);
  const [edit, setEdit] = React.useState(false);
  const [name, setName] = React.useState(t.title);
  const saving = React.useRef(false);
  React.useEffect(() => { if (!edit && !saving.current) setName(t.title); }, [t.title, edit]);
  const [note, setNote] = React.useState("");
  const box = React.useRef<HTMLDivElement>(null);
  const close = React.useCallback(() => setMenu(false), []);
  useOutside(box, close, menu);
  const flash = (s: string) => { setNote(s); setTimeout(() => setNote(""), 2600); };
  const save = async () => {
    if (saving.current) return;
    setEdit(false); const v = name.trim();
    if (!v || v === t.title) { setName(t.title); return; }
    saving.current = true;
    try { await send("PATCH", `${AG}/threads/${t.id}`, { title: v }); onChanged(v); } catch { setName(t.title); flash("Couldn't rename. Try again."); } finally { saving.current = false; }
  };
  const move = async (p: string) => { setMenu(false); try { await send("PATCH", `${AG}/threads/${t.id}`, { project: p }); onChanged(); flash(p === "general" ? "Moved to All chats" : `Moved to ${p}`); } catch { flash("Couldn't move it. Try again."); } };
  const share = async () => {
    setMenu(false);
    try { const r = await api<{ token: string }>(`${AG}/threads/${t.id}/share`, {}); await navigator.clipboard.writeText(shareUrl(r.token)); onChanged(); flash("Read-only link copied"); }
    catch { flash("Couldn't make a link. Try again."); }
  };
  const unshare = async () => { setMenu(false); try { await send("DELETE", `${AG}/threads/${t.id}/share`); onChanged(); flash("Link turned off"); } catch { flash("Couldn’t turn off the link. Try again."); } };
  const del = async () => { setMenu(false); if (!window.confirm("Archive this chat?")) return; try { await send("DELETE", `${AG}/threads/${t.id}`); onDeleted(); } catch { flash("Couldn’t archive this chat. Try again."); } };
  const item = "flex w-full items-center gap-2 rounded-[7px] px-2.5 py-1.5 text-left text-[12.5px] hover:bg-muted";
  return (
    <div ref={box} className={cn("group relative flex items-center rounded-[8px] transition", active ? "bg-sidebar-hover" : "hover:bg-white/[0.04]")}>
      {active && <span className="absolute top-2 bottom-2 left-0 w-[2px] rounded-full bg-signal" />}
      {edit ? (
        <input autoFocus value={name} onChange={(e) => setName(e.target.value)} onBlur={save} aria-label="Chat name"
          onKeyDown={(e) => { if (e.key === "Enter" && !e.nativeEvent.isComposing) { e.preventDefault(); e.currentTarget.blur(); } if (e.key === "Escape") { setName(t.title); setEdit(false); } }}
          className="mx-1.5 my-1 min-w-0 flex-1 rounded-[6px] border border-white/20 bg-white/[0.06] px-2 py-1 text-[13px] text-sidebar-foreground outline-none focus:border-signal" />
      ) : (
        <button onClick={onOpen} onDoubleClick={() => setEdit(true)} className="min-w-0 flex-1 px-3 py-2 text-left">
          <span title={note || t.title || "New chat"} className={cn("block truncate text-[13px]", active ? "text-sidebar-foreground" : "text-sidebar-foreground/80")}>{note || t.title || "New chat"}</span>
        </button>
      )}
      {!edit && (t.status === "running" ? <Loader2 size={13} className="mr-3 animate-spin text-signal" /> : <span className={cn("mr-3 text-[11px] text-sidebar-muted group-hover:hidden", menu && "hidden")}>{t.shared ? "Shared · " : ""}{ago}</span>)}
      {!edit && <button onClick={() => setMenu((x) => !x)} className={cn("mr-1.5 rounded p-1 text-sidebar-muted hover:text-sidebar-foreground group-hover:block", menu ? "block" : "hidden")} aria-label="Chat options" title="Options"><MoreH /></button>}
      {menu && (
        <div className="absolute top-full right-1 z-30 mt-1 w-[210px] rounded-[10px] border border-border bg-card p-1 text-foreground shadow-[0_16px_40px_-12px_rgba(0,0,0,0.35)]" role="menu">
          <button className={item} onClick={() => { setMenu(false); setEdit(true); }}><PenLine2 /> Rename</button>
          <button className={item} onClick={share}><LinkI /> {t.shared ? "Copy read-only link" : "Share read-only link"}</button>
          {t.shared ? <button className={item} onClick={unshare}><LinkOff /> Turn link off</button> : null}
          {folders.length > 0 && <><p className="px-2.5 pt-2 pb-1 text-[10.5px] tracking-[0.1em] text-muted-foreground uppercase">Move to folder</p>
          {["general", ...folders].map((f) => (
            <button key={f} className={cn(item, (t.project || "general") === f && "font-medium")} onClick={() => move(f)}>
              <FolderI />{f === "general" ? "All chats" : f}{(t.project || "general") === f && <Check size={12} className="ml-auto text-ok" />}
            </button>))}</>}
          <div className="my-1 h-px bg-border" />
          <button className={cn(item, "text-foreground/80")} onClick={del}><Trash2 size={13} /> Archive chat</button>
        </div>
      )}
    </div>
  );
}
const MoreH = () => <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" aria-hidden><circle cx="5" cy="12" r="1.8" /><circle cx="12" cy="12" r="1.8" /><circle cx="19" cy="12" r="1.8" /></svg>;
const ic = { width: 13, height: 13, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 2, strokeLinecap: "round" as const, strokeLinejoin: "round" as const, "aria-hidden": true };
const PenLine2 = () => <svg {...ic}><path d="M12 20h9" /><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z" /></svg>;
const LinkI = () => <svg {...ic}><path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7" /><path d="M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7" /></svg>;
const LinkOff = () => <svg {...ic}><path d="M9 17H7A5 5 0 0 1 7 7" /><path d="M15 7h2a5 5 0 0 1 4 8" /><line x1="2" y1="2" x2="22" y2="22" /></svg>;
const FolderI = () => <svg {...ic}><path d="M4 20h16a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.7-.9l-.8-1.2A2 2 0 0 0 7.9 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z" /></svg>;

/* ---------- folders + search above the chat list ---------- */
export function ChatFilters({ q, setQ, folder, setFolder, folders, reload }: { q: string; setQ: (s: string) => void; folder: string; setFolder: (s: string) => void; folders: { name: string; threads: number }[]; reload: () => void }) {
  const [adding, setAdding] = React.useState(false); const [n, setN] = React.useState("");
  const add = async () => {
    const v = n.trim(); setAdding(false); setN(""); if (!v) return;
    try { const r = await api<{ name: string }>(`${AG}/projects`, { name: v }); reload(); setFolder(r.name); } catch { /* quiet: the name was invalid */ }
  };
  const chip = (on: boolean) => cn("shrink-0 rounded-full px-2.5 py-1 text-[11.5px] transition", on ? "bg-white/[0.12] text-sidebar-foreground" : "text-sidebar-muted hover:bg-white/[0.06] hover:text-sidebar-foreground");
  return (
    <div className="px-3 pt-4">
      <label className="flex items-center gap-2 rounded-[9px] border border-sidebar-border bg-white/[0.03] px-2.5 py-1.5 focus-within:border-white/25">
        <svg {...ic} className="text-sidebar-muted"><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></svg>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search chats" aria-label="Search chats" className="min-w-0 flex-1 bg-transparent text-[12.5px] text-sidebar-foreground outline-none placeholder:text-sidebar-muted" />
        {q && <button onClick={() => setQ("")} className="text-[11px] text-sidebar-muted hover:text-sidebar-foreground" aria-label="Clear search">Clear</button>}
      </label>
      <div className="mt-2.5 flex flex-wrap items-center gap-1">
        <button className={chip(folder === "")} onClick={() => setFolder("")}>All chats</button>
        {folders.map((f) => <button key={f.name} className={chip(folder === f.name)} onClick={() => setFolder(f.name)}>{f.name}<span className="ml-1 opacity-60">{f.threads}</span></button>)}
        {adding ? <input autoFocus value={n} onChange={(e) => setN(e.target.value)} onBlur={add} onKeyDown={(e) => { if (e.key === "Enter") add(); if (e.key === "Escape") { setAdding(false); setN(""); } }}
          placeholder="Folder name" aria-label="New folder name" className="w-[110px] rounded-full border border-white/20 bg-white/[0.06] px-2.5 py-1 text-[11.5px] text-sidebar-foreground outline-none focus-visible:ring-2 focus-visible:ring-ring" />
          : <button className={chip(false)} onClick={() => setAdding(true)} title="New folder">+ Folder</button>}
      </div>
    </div>
  );
}

/* ---------- message actions: thumbs + regenerate ---------- */
/** C3: the reason codes operator_ai/reply_reports.py knows. One tap sends the reason with the thumbs-down. */
const WRONG: [string, string][] = [["made_up_number", "Made-up number"], ["wrong_person", "Wrong person"], ["said_it_did_something", "Said it did something"],
  ["wrong_language", "Wrong language"], ["cut_off", "Cut off"], ["other", "Other"]];
export function MsgActions({ tid, mid, feedback, canRegen, onRegen }: { tid: number; mid: number; feedback?: { rating: number } | null; canRegen: boolean; onRegen: () => void }) {
  const [r, setR] = React.useState<number>(feedback?.rating ?? 0);
  const [thanks, setThanks] = React.useState("");
  const [ask, setAsk] = React.useState(""); const [note, setNote] = React.useState("");   // P9 #20: one optional question after a bare down-vote
  const [saving, setSaving] = React.useState(false);
  const clearThanks = React.useRef<number | undefined>(undefined);
  React.useEffect(() => () => window.clearTimeout(clearThanks.current), []);
  const rate = async (v: number, n = "", reason = "") => {
    if (saving) return;
    const nv = n || reason ? v : r === v ? 0 : v;
    window.clearTimeout(clearThanks.current);
    setSaving(true); setThanks("");
    try {
      const res = await api<{ feedback: { ask?: string; preference?: { text: string; scope?: string }; notice?: string } | null }>(
        `${AG}/threads/${tid}/messages/${mid}/feedback`, { rating: nv, note: n, ...(reason ? { reason } : {}) });
      const f = res.feedback ?? {};
      setR(nv); setAsk(reason ? "" : f.ask ?? ""); setNote("");
      setThanks(f.notice ?? (f.preference
        ? (f.preference.scope === "client" ? "Saved only in this client’s notes." : "Saved to Memory. You can delete it there.")
        : nv === 1 ? "Thanks for the feedback." : nv === 0 ? "Rating removed." : f.ask && !reason ? "" : "Thanks for letting me know."));
      clearThanks.current = window.setTimeout(() => setThanks(""), 5000);
    } catch {
      setThanks("Couldn’t save feedback. Try again.");
    } finally { setSaving(false); }
  };
  const b = (on: boolean) => cn("inline-flex items-center rounded-md p-1.5 text-muted-foreground transition hover:bg-muted hover:text-foreground", on && "text-foreground");
  return (
    <span className="inline-flex min-w-0 max-w-full flex-wrap items-center gap-0.5" aria-busy={saving}>
      <button disabled={saving} className={b(r === 1)} onClick={() => rate(1)} aria-label="Good answer" aria-pressed={r === 1} title="Good answer"><Thumb up filled={r === 1} /></button>
      <button disabled={saving} className={b(r === -1)} onClick={() => rate(-1)} aria-label="Bad answer" aria-pressed={r === -1} title="Needs work"><Thumb filled={r === -1} /></button>
      {canRegen && <button className={b(false)} onClick={onRegen} aria-label="Regenerate" title="Answer again"><svg {...ic}><path d="M21 12a9 9 0 1 1-2.6-6.4L21 8" /><path d="M21 3v5h-5" /></svg></button>}
      {thanks && <span role="status" className="ml-1 text-[11.5px] text-muted-foreground">{thanks}</span>}
      {ask && <form className="my-1 flex w-full min-w-0 flex-wrap items-center gap-1" onSubmit={(e) => { e.preventDefault(); if (note.trim()) void rate(-1, note.trim()); }}>
        <input aria-label={ask} value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} placeholder={`${ask} (optional)`}
          className="h-8 min-w-0 basis-36 flex-1 rounded-md bg-card px-2 text-[12px] ring-1 ring-border outline-none focus-visible:ring-2 focus-visible:ring-ring" />
        <button disabled={saving || !note.trim()} type="submit" className="rounded-md px-2 py-1 text-[12px] ring-1 ring-border hover:bg-muted">Send</button>
        <button type="button" onClick={() => { setAsk(""); setNote(""); }} className="rounded-md px-1.5 py-1 text-[12px] text-muted-foreground hover:bg-muted" aria-label="Skip">Skip</button>
        <span className="flex w-full flex-wrap gap-1">
          {["Wrong client", "Repeated script", "Wrong numbers", "Missed my file"].map(label => (
            <button key={label} type="button" disabled={saving} onClick={() => setNote(label)}
              className="rounded-full border px-2 py-1 text-xs hover:bg-muted">{label}</button>
          ))}
        </span>
        <span className="flex w-full flex-wrap items-center gap-1" role="group" aria-label="Something looks wrong">
          <span className="text-xs text-muted-foreground">Something looks wrong:</span>
          {WRONG.map(([code, label]) => (
            <button key={code} type="button" disabled={saving} onClick={() => void rate(-1, note.trim(), code)}
              className="rounded-full border px-2 py-1 text-xs hover:bg-muted">{label}</button>
          ))}
        </span>
        <span className="w-full text-xs text-muted-foreground">Style preferences may be saved for this business. Leave out private details.</span>
      </form>}
    </span>
  );
}
const Thumb = ({ up, filled }: { up?: boolean; filled?: boolean }) => (
  <svg {...ic} fill={filled ? "currentColor" : "none"} style={up ? undefined : { transform: "rotate(180deg)" }}><path d="M7 10v11" /><path d="M15 5.9 14 10h5.8a2 2 0 0 1 2 2.3l-1.4 7A2 2 0 0 1 18.5 21H7V10l4.3-7.4A2.1 2.1 0 0 1 15 5.9Z" /></svg>
);

/* ---------- notification bell (in-app only) ---------- */
interface Note { id: string; title: string; body?: string; href?: string; kind: string; at: number; read: boolean }
export function NotificationBell() {
  const [d, setD] = React.useState<{ items: Note[]; unread: number }>({ items: [], unread: 0 });
  const [open, setOpen] = React.useState(false);
  const box = React.useRef<HTMLDivElement>(null);
  const close = React.useCallback(() => setOpen(false), []);
  useOutside(box, close, open);
  const load = React.useCallback(() => { api<{ items: Note[]; unread: number }>(`${AG}/notifications`).then(setD).catch(() => refreshFailed("Could not load notifications. Please try again.")); }, []);
  React.useEffect(() => {   // hidden tabs don't poll (each poll is a tunnel request); catch up the moment the tab is visible again
    load(); const t = setInterval(() => { if (document.visibilityState === "visible") load(); }, 60000);
    const vis = () => { if (document.visibilityState === "visible") load(); };
    document.addEventListener("visibilitychange", vis); return () => { clearInterval(t); document.removeEventListener("visibilitychange", vis); };
  }, [load]);
  const toggle = () => { const o = !open; setOpen(o); if (o && d.unread) api(`${AG}/notifications/read`, {}).then(() => setD((x) => ({ ...x, unread: 0 }))).catch(() => tell("Could not mark notifications as read. Please try again.")); };
  return (
    <div ref={box} className="relative">
      <button onClick={toggle} aria-label={d.unread ? `${d.unread} new notifications` : "Notifications"} className="relative grid size-8 place-items-center rounded-full text-muted-foreground hover:bg-muted hover:text-foreground">
        <svg {...ic} width={16} height={16}><path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9" /><path d="M10.3 21a1.9 1.9 0 0 0 3.4 0" /></svg>
        {d.unread > 0 && <span className="absolute top-1 right-1 grid min-w-[15px] place-items-center rounded-full bg-signal px-1 text-[9.5px] leading-[15px] font-semibold text-[var(--signal-foreground,white)]">{d.unread > 9 ? "9+" : d.unread}</span>}
      </button>
      {open && (
        <div className="absolute top-full right-0 z-40 mt-2 w-[min(340px,calc(100vw-24px))] rounded-[14px] border border-border bg-card p-1.5 shadow-[0_24px_60px_-20px_rgba(0,0,0,0.35)]">
          <p className="px-3 pt-2 pb-1.5 text-[10.5px] font-medium tracking-[0.14em] text-muted-foreground uppercase">Notifications</p>
          {d.items.length === 0 ? <p className="px-3 pb-3 text-[12.5px] leading-[1.5] text-muted-foreground">Nothing yet. Scheduled reports and finished renders show up here. Try “Every Monday send me my numbers summary”.</p> :
            <ul className="max-h-[360px] overflow-y-auto">{d.items.map((n) => (
              <li key={n.id}><a href={n.href || undefined} onClick={() => setOpen(false)} className="flex gap-2.5 rounded-[9px] px-3 py-2 hover:bg-muted">
                <span className={cn("mt-1.5 size-1.5 shrink-0 rounded-full", n.read ? "bg-border" : "bg-signal")} />
                <span className="min-w-0"><span className="block truncate text-[13px]">{n.title}</span>{n.body && <span className="block truncate text-[11.5px] text-muted-foreground">{n.body}</span>}<span className="block text-[11px] text-muted-foreground">{ago(n.at)}</span></span>
              </a></li>))}</ul>}
        </div>
      )}
    </div>
  );
}

/* ---------- read-only shared chat ---------- */
interface SharedT { title: string; created: number; mine: boolean; brand: string; disclosure: string; messages: { role: string; text: string; created: number; deliverables: { title?: string; kind?: string }[] }[] }
export function SharedView({ tok, Md }: { tok: string; Md: React.ComponentType<{ text: string }> }) {
  const [d, setD] = React.useState<SharedT | null>(null); const [err, setErr] = React.useState("");
  React.useEffect(() => { setD(null); setErr(""); api<SharedT>(`${AG}/shared/${encodeURIComponent(tok)}`).then(setD).catch((e) => setErr(e instanceof ApiError && e.message ? e.message : "This link isn't valid in your workspace.")); }, [tok]);
  if (err) return <div className="mx-auto max-w-[620px] px-6 py-24 text-center"><p className="font-display text-[26px]">Link not available</p><p className="mt-2 text-[14px] text-muted-foreground">{err}</p><a href="#/agent" className="mt-5 inline-block rounded-full bg-foreground px-4 py-2 text-[13px] text-background">Back to chat</a></div>;
  if (!d) return <div className="mx-auto max-w-[780px] px-6 py-10"><div className="h-28 animate-pulse rounded-2xl bg-muted" /></div>;
  return (
    <div className="mx-auto w-full max-w-[780px] px-4 pt-8 pb-16 sm:px-6">
      <div className="mb-8 rounded-[14px] border border-border bg-card px-4 py-3">
        <p className={eyebrow}>Shared chat · read-only</p>
        <p className="font-display mt-1 text-[24px] leading-[1.15]">{d.title}</p>
        <p className="mt-1 text-[12px] text-muted-foreground">{d.mine ? "You shared this. Anyone signed in to this workspace with the link can read it; nobody can reply or change it." : "Shared with you inside this workspace. You can read it; you can't reply or change it."} {d.disclosure}</p>
      </div>
      {d.messages.map((m, i) => m.role === "user" ? (
        <div key={i} className="mb-7 flex justify-end"><div className="max-w-[85%] rounded-[18px] rounded-br-[6px] bg-primary-soft px-4 py-2.5 text-[14.5px] leading-[1.6] whitespace-pre-wrap">{m.text}</div></div>
      ) : (
        <div key={i} className="mb-9"><p className="mb-1.5 flex items-center gap-2 text-[12px] font-medium text-muted-foreground">{d.brand}<span className="rounded-full border border-border px-1.5 py-px text-[10px] font-normal tracking-wide uppercase">AI</span></p>
          <div className="agent-prose text-[15px] leading-[1.7]"><Md text={m.text} /></div>
          {m.deliverables.length > 0 && <div className="mt-2 flex flex-wrap gap-1.5">{m.deliverables.map((x, j) => <span key={j} className="rounded-full border border-border bg-card px-2.5 py-1 text-[11.5px] text-muted-foreground">{x.title || "Document"}</span>)}</div>}
        </div>))}
    </div>
  );
}

type Helper = { id: string; name: string; job: string; instructions: string; starters: string[]; chats?: number };
export function AssistantCard({ c, onReply }: { c: Any; onReply?: (t: string) => void }) {
  const [a, setA] = React.useState<Helper | null>(c.assistant as Helper);
  const [edit, setEdit] = React.useState(false); const [nm, setNm] = React.useState(a?.name ?? ""); const [note, setNote] = React.useState("");
  if (!a) return <div className={cn(shell, "text-[13px] text-muted-foreground")}>Assistant deleted.</div>;
  const rename = async () => {
    setNote("");
    try { const r = (await send("PATCH", `${ASK_API}/agent/assistants/${a.id}`, { name: nm })) as Helper; setA(r); setEdit(false); }
    catch (e) { setNote(e instanceof ApiError ? e.message : "That didn't save. Try again in a moment."); }
  };
  const del = async () => { if (!window.confirm(`Delete assistant ${a.name}?`)) return; try { await send("DELETE", `${ASK_API}/agent/assistants/${a.id}`); setA(null); } catch { setNote("That didn't go through. Try again in a moment."); } };
  return (
    <div className={shell}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0"><p className={eyebrow}>Your assistant · AI</p>
          {edit ? <form className="mt-1 flex items-center gap-2" onSubmit={(e) => { e.preventDefault(); rename(); }}>
              <input autoFocus value={nm} onChange={(e) => setNm(e.target.value)} maxLength={40} aria-label="Assistant name" className="w-48 rounded-[8px] border border-border bg-background px-2 py-1 text-[15px]" />
              <button type="submit" className="text-[12.5px] font-medium">Save</button><button type="button" onClick={() => setEdit(false)} className="text-[12.5px] text-muted-foreground">Cancel</button></form>
            : <p className="font-display mt-1 text-[20px] leading-[1.2] tracking-[-0.01em]">@{a.name}</p>}
          <p className="mt-0.5 text-[13px] text-muted-foreground">It {a.job}.</p></div>
        <Bot size={20} className="mt-1 shrink-0 text-foreground/40" />
      </div>
      {a.starters?.length > 0 && <div className="mt-3 flex flex-wrap gap-1.5">{a.starters.map((s) => (
        <button key={s} type="button" disabled={!onReply} onClick={() => onReply?.(`@${a.name} ${s}`)}
          className="rounded-full border border-border bg-background px-3 py-1 text-[12.5px] transition hover:border-foreground/30 disabled:opacity-60">{s}</button>))}</div>}
      <p className="mt-2.5 text-[11.5px] text-muted-foreground">Uses your business profile. Always says it's an AI; anything outgoing waits for your approval.</p>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button type="button" onClick={() => dispatchEvent(new CustomEvent("agent:draft", { detail: `@${a.name} ` }))} className="inline-flex items-center gap-1.5 rounded-full bg-foreground px-3.5 py-1.5 text-[12.5px] font-medium text-background"><Sparkles size={13} />Start a chat</button>
        <button type="button" onClick={() => { setNm(a.name); setEdit(true); }} className="rounded-full border border-border px-3.5 py-1.5 text-[12.5px]">Rename</button>
        <button type="button" onClick={del} className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-1.5 text-[12.5px] text-muted-foreground hover:text-foreground"><Trash2 size={13} />Delete</button>
      </div>
      {note && <p className="mt-2 text-[12px] text-muted-foreground">{note}</p>}
    </div>
  );
}

export function AssistantChips({ onPick }: { onPick: (t: string) => void }) {
  const [xs, setXs] = React.useState<Helper[]>([]);
  React.useEffect(() => { api<{ items: Helper[] }>(`${ASK_API}/agent/assistants`).then((r) => setXs(r.items ?? [])).catch(() => setXs([])); }, []);
  if (!xs.length) return null;
  return (
    <div className="mt-5 flex flex-wrap items-center gap-1.5 text-[12px]">
      <span className="mr-1 inline-flex items-center gap-1.5 text-muted-foreground"><Bot size={13} className="text-signal" /> Your assistants</span>
      {xs.slice(-6).map((a) => (
        <button key={a.id} type="button" title={`It ${a.job}`} onClick={() => onPick(`@${a.name}\u00a0`)}
          className="rounded-full border border-border bg-card px-3 py-1 font-medium transition hover:border-foreground/30">@{a.name}</button>))}
    </div>
  );
}

type Step = { id: string; title: string; hint: string; done: boolean; prompt?: string; href?: string };
export function Checklist({ onPick }: { onPick: (t: string) => void }) {
  const [d, setD] = React.useState<{ steps: Step[]; done: number; total: number } | null>(null);
  const [hide, setHide] = React.useState(() => { try { return localStorage.getItem("agent_checklist_hidden") === "1"; } catch { return false; } });
  React.useEffect(() => { if (!hide) api<{ steps: Step[]; done: number; total: number }>(`${ASK_API}/agent/checklist`).then(setD).catch(() => setD(null)); }, [hide]);
  if (hide || !d || d.done >= d.total) return null;
  const pct = Math.round((d.done / d.total) * 100);
  return (
    <div className={cn(shell, "mt-6")}>
      <div className="flex items-center justify-between gap-3">
        <div><p className={eyebrow}>Getting started</p><p className="mt-1 text-[14.5px] font-medium">{d.done} of {d.total} done</p></div>
        <div className="flex items-center gap-3">
          <span className="h-1.5 w-28 overflow-hidden rounded-full bg-muted"><span className="block h-full rounded-full bg-signal transition-all" style={{ width: `${pct}%` }} /></span>
          <button type="button" aria-label="Hide checklist" onClick={() => { try { localStorage.setItem("agent_checklist_hidden", "1"); } catch { /* ignore */ } setHide(true); }} className="text-muted-foreground hover:text-foreground"><X size={15} /></button>
        </div>
      </div>
      <ul className="mt-3 grid gap-1 sm:grid-cols-2">{d.steps.map((s) => (
        <li key={s.id}>
          <button type="button" disabled={s.done} onClick={() => { if (s.prompt) onPick(s.prompt.endsWith(": ") ? s.prompt : s.prompt + "\u00a0"); else if (s.href) location.hash = s.href; }}
            className={cn("flex w-full items-start gap-2.5 rounded-[10px] px-2.5 py-2 text-left transition", s.done ? "opacity-60" : "hover:bg-muted")}>
            {s.done ? <Check size={16} className="mt-0.5 shrink-0 text-ok" /> : <Circle size={16} className="mt-0.5 shrink-0 text-foreground/30" />}
            <span className="min-w-0"><span className={cn("block text-[13px] font-medium", s.done && "line-through decoration-foreground/30")}>{s.title}</span><span className="block text-[11.5px] leading-[1.4] text-muted-foreground">{s.hint}</span></span>
          </button>
        </li>))}</ul>
    </div>
  );
}

/* ---------- chat list: Today / Yesterday / Earlier, multi-select bulk archive with undo, archived view ---------- */
function dayGroup(t: number): "Today" | "Yesterday" | "Earlier" {
  const d = new Date(t * 1000), n = new Date();
  const start = new Date(n.getFullYear(), n.getMonth(), n.getDate()).getTime() / 1000;
  if (d.getTime() / 1000 >= start) return "Today";
  if (d.getTime() / 1000 >= start - 86400) return "Yesterday";
  return "Earlier";
}
export function ChatList({ threads, heading, emptyText, renderItem, onChanged }: {
  threads: ThreadRowT[] | null; heading: string; emptyText: string; renderItem: (t: ThreadRowT) => React.ReactNode; onChanged: () => void;
}) {
  const [sel, setSel] = React.useState<Set<number> | null>(null);
  const [undo, setUndo] = React.useState<{ ids: number[]; label: string } | null>(null);
  const [arch, setArch] = React.useState<ThreadRowT[] | null>(null);
  const timer = React.useRef<number | undefined>(undefined);
  const head = "px-3 pt-4 pb-1.5 text-[10.5px] font-medium tracking-[0.14em] text-sidebar-muted uppercase";
  const flashUndo = (ids: number[], label: string) => { setUndo({ ids, label }); window.clearTimeout(timer.current); timer.current = window.setTimeout(() => setUndo(null), 12000); };
  const archive = async (ids: number[]) => {
    if (!ids.length) return;
    try { const r = await api<{ archived: number[] }>(`${AG}/threads/archive`, { ids }); setSel(null); flashUndo(r.archived, `Archived ${r.archived.length} chat${r.archived.length === 1 ? "" : "s"}`); onChanged(); } catch { /* list stays as it was */ }
  };
  const restore = async (ids: number[]) => {
    try { await api(`${AG}/threads/unarchive`, { ids }); setUndo(null); onChanged(); if (arch) setArch(arch.filter((t) => !ids.includes(t.id))); } catch { /* quiet */ }
  };
  const openArchived = () => { setArch([]); api<{ items: ThreadRowT[] }>(`${AG}/archived-threads`).then((r) => setArch(r.items)).catch(() => { setArch(null); tell("Could not load archived chats. Please try again."); }); };
  const toggle = (id: number) => setSel((s) => { const n = new Set(s ?? []); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const list = threads ?? [];
  const groups = (["Today", "Yesterday", "Earlier"] as const).map((g) => ({ g, items: list.filter((t) => dayGroup(t.updated) === g) })).filter((x) => x.items.length);
  const chip = "rounded-full px-2 py-0.5 text-[11px] text-sidebar-muted transition hover:bg-white/[0.08] hover:text-sidebar-foreground";

  if (arch) return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex items-center px-6 pt-4 pb-2">
        <p className="text-[10.5px] font-medium tracking-[0.14em] text-sidebar-muted uppercase">Archived</p>
        <button className={cn(chip, "ml-auto")} onClick={() => setArch(null)}>Back to chats</button>
      </div>
      <nav aria-label="Archived chats" className="min-h-0 flex-1 overflow-y-auto px-3 pb-4">
        {arch.length === 0 ? <p className="px-3 py-2 text-[12.5px] text-sidebar-muted">Nothing archived.</p> :
          <>
            <button className={cn(chip, "mx-2 mb-1")} onClick={() => restore(arch.map((t) => t.id))}>Restore all {arch.length}</button>
            {arch.map((t) => (
              <div key={t.id} className="flex items-center gap-2 rounded-[8px] px-3 py-2 hover:bg-white/[0.04]">
                <span className="min-w-0 flex-1 truncate text-[13px] text-sidebar-foreground/70">{t.title || "New chat"}</span>
                <button className={chip} onClick={() => restore([t.id])}>Restore</button>
              </div>))}
          </>}
      </nav>
    </div>
  );

  return (
    <div className="relative flex min-h-0 flex-1 flex-col">
      <div className="flex items-center px-6 pt-4 pb-1">
        <p className="text-[10.5px] font-medium tracking-[0.14em] text-sidebar-muted uppercase">{heading}</p>
        {list.length > 0 && (sel ? (
          <span className="ml-auto flex items-center gap-1">
            <button className={chip} onClick={() => setSel(sel.size === list.length ? new Set() : new Set(list.map((t) => t.id)))}>{sel.size === list.length ? "None" : "All"}</button>
            <button className={cn(chip, sel.size ? "bg-white/[0.1] text-sidebar-foreground" : "opacity-50")} disabled={!sel.size} onClick={() => archive([...sel])}>Archive{sel.size ? ` ${sel.size}` : ""}</button>
            <button className={chip} onClick={() => setSel(null)}>Done</button>
          </span>
        ) : <button className={cn(chip, "ml-auto")} onClick={() => setSel(new Set())} title="Select chats to archive">Select</button>)}
      </div>
      <nav aria-label="Chats" className="min-h-0 flex-1 overflow-y-auto px-3 pb-4 [scrollbar-color:rgba(255,255,255,0.14)_transparent]">
        {threads === null ? [0, 1, 2].map((i) => <div key={i} className="mx-2 my-2 h-4 animate-pulse rounded bg-white/[0.06]" />) :
          list.length === 0 ? <p className="px-3 py-2 text-[12.5px] leading-[1.5] text-sidebar-muted">{emptyText}</p> :
          groups.map(({ g, items }) => (
            <div key={g}>
              <p className={head}>{g}</p>
              {items.map((t) => sel ? (
                <label key={t.id} className={cn("flex cursor-pointer items-center gap-2.5 rounded-[8px] px-3 py-2 hover:bg-white/[0.04]", sel.has(t.id) && "bg-white/[0.06]")}>
                  <input type="checkbox" checked={sel.has(t.id)} onChange={() => toggle(t.id)} className="size-3.5 accent-[var(--color-signal,#e5484d)]" aria-label={`Select ${t.title}`} />
                  <span className="min-w-0 flex-1 truncate text-[13px] text-sidebar-foreground/85">{t.title || "New chat"}</span>
                </label>
              ) : <React.Fragment key={t.id}>{renderItem(t)}</React.Fragment>)}
            </div>))}
        <button className={cn(chip, "mx-2 mt-3")} onClick={openArchived}>Archived chats</button>
      </nav>
      {undo && (
        <div role="status" className="mx-3 mb-2 flex items-center gap-2 rounded-[10px] border border-sidebar-border bg-white/[0.06] px-3 py-2 text-[12.5px] text-sidebar-foreground">
          <span className="min-w-0 flex-1 truncate">{undo.label}</span>
          <button className="font-semibold text-signal hover:underline" onClick={() => restore(undo.ids)}>Undo</button>
        </div>
      )}
    </div>
  );
}

/* agent8 (31 Oct): cards for the chat doing the job: a pipeline write, a live goal plan, what needs approval, a video transcript. */
export function CrmCard({ c }: { c: Any }) {
  const bulk = (c.bulk as string[] | undefined) ?? [];
  const live = c.mode === "live";
  return (
    <div className={shell}>
      <p className={eyebrow}>{live ? "CRM · waiting for your approval" : "Pipeline · DEMO practice CRM"}</p>
      {bulk.length > 0 ? (
        <>
          <p className="font-display mt-1 text-[20px] leading-[1.2] tracking-[-0.01em]">{bulk.length} lead{bulk.length === 1 ? "" : "s"} added as {String(c.stage)}</p>
          <ul className="mt-2 grid gap-1 text-[13px]">{bulk.map((n) => <li key={n} className="flex items-center gap-2"><Check size={13} className="text-ok" />{n}</li>)}</ul>
        </>
      ) : (
        <>
          <p className="font-display mt-1 text-[20px] leading-[1.2] tracking-[-0.01em]">{String(c.name)}</p>
          <div className="mt-2 grid gap-1 text-[13px]">
            <p><span className="text-muted-foreground">Stage: </span>{String(c.stage)}{c.existing ? " (updated)" : live ? "" : " (new contact)"}</p>
            {Boolean(c.when) && <p><span className="text-muted-foreground">Strategy call: </span>{String(c.when)} UK time, 30 min, practice calendar. No invite sent.</p>}
            {Boolean(c.note) && <p><span className="text-muted-foreground">Note saved: </span>{String(c.note)}</p>}
          </div>
        </>
      )}
      <p className="mt-3 text-[12px] text-muted-foreground">{String(c.label ?? "")}{c.switch_on ? ` ${String(c.switch_on)}` : ""}</p>
      <a href={live ? "#/queue" : "#/crm"} className="mt-2 inline-block text-[12.5px] font-medium text-signal hover:underline">{live ? "Open the approval queue" : "Open the pipeline"}</a>
    </div>
  );
}

interface PStep { key: string; label: string; status: string; detail?: string }
export function PlanCard({ c }: { c: Any }) {
  const steps = (c.steps as PStep[]) ?? [];
  const mx = c.maths as { clients: number; calls: number; booked: number; convos: number; per_day: number; close: number; show: number; reply: number } | null;
  const done = steps.filter((s) => s.status === "done").length;
  return (
    <div className={shell}>
      <div className="flex items-start justify-between gap-3">
        <div><p className={eyebrow}>Plan · runs every step it can</p>
          <p className="font-display mt-1 text-[20px] leading-[1.2] tracking-[-0.01em]">{String(c.goal)}</p></div>
        <span className="shrink-0 rounded-full border border-border px-2.5 py-0.5 text-[12px] tabular-nums text-muted-foreground">{done}/{steps.length} done</span>
      </div>
      {mx && (
        <div className="mt-3 grid grid-cols-4 gap-2 text-center">
          {[["clients", mx.clients], ["sales calls", mx.calls], ["booked", mx.booked], ["chats a day", mx.per_day]].map(([l, v]) => (
            <div key={String(l)} className="rounded-[10px] bg-muted/60 px-2 py-2"><p className="font-display text-[18px] tabular-nums">{String(v)}</p><p className="text-[11px] text-muted-foreground">{String(l)}</p></div>
          ))}
        </div>
      )}
      {mx && <p className="mt-1.5 text-[11.5px] text-muted-foreground">Planning targets, not promises: {mx.close}% close, {mx.show}% show-up, {mx.reply}% of conversations book. Send your real rates to redo it.</p>}
      <ol className="mt-3 grid gap-1.5">
        {steps.map((s, i) => (
          <li key={s.key} className="flex items-start gap-2 text-[13px]">
            <span className="mt-0.5 shrink-0">{s.status === "done" ? <Check size={14} className="text-ok" /> : s.status === "running" ? <Loader2 size={14} className="animate-spin text-signal" /> : s.status === "blocked" || s.status === "skipped" ? <X size={14} className="text-muted-foreground" /> : <Circle size={14} className="text-muted-foreground/50" />}</span>
            <span className="min-w-0"><span className={cn(s.status === "todo" && "text-muted-foreground")}>{i + 1}. {s.label}</span>
              {s.detail && <span className="block text-[12px] text-muted-foreground">{s.detail}</span>}</span>
          </li>
        ))}
      </ol>
    </div>
  );
}

export function ApprovalsCard({ c }: { c: Any }) {
  const items = (c.items as { what: string; state: string; needs: string; href?: string | null }[]) ?? [];
  return (
    <div className={shell}>
      <p className={eyebrow}>Needs your OK · nothing has been sent, posted or spent</p>
      <ul className="mt-2 grid gap-2.5">
        {items.map((x) => (
          <li key={x.what} className="text-[13px]"><p><span className="font-medium">{x.what}</span> <span className="text-muted-foreground">· {x.state}</span></p>
            <p className="text-[12.5px] text-muted-foreground">{x.needs}{x.href && <> <a href={x.href} className="font-medium text-signal hover:underline">Open</a></>}</p></li>
        ))}
      </ul>
    </div>
  );
}

export function TranscriptCard({ c }: { c: Any }) {
  const [open, setOpen] = React.useState(false);
  const text = String(c.text ?? "");
  return (
    <div className={shell}>
      <div className="flex items-center justify-between gap-3"><p className={eyebrow}>Video transcript · {Math.round(Number(c.duration ?? 0))} s</p><CopyBtn text={text} /></div>
      <p className={cn("mt-2 whitespace-pre-wrap text-[13px] leading-[1.55]", !open && "line-clamp-4")}>{text}</p>
      <button type="button" onClick={() => setOpen(!open)} className="mt-1 text-[12px] text-muted-foreground hover:text-foreground">{open ? "Show less" : "Show the full transcript"}</button>
    </div>
  );
}
