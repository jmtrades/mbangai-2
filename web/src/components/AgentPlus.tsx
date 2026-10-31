/* Hand-built (31 Oct): richer agent cards. Ad video cut plans, the 90-day scaling plan, chat-made schedules and one-sentence assistants. */
import * as React from "react";
import { CalendarClock, Check, Clapperboard, Copy, Loader2, Mic, Pause, Play, Sparkles, Trash2, Zap } from "lucide-react";
import { api, ApiError, send } from "@/lib/api";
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

/* ---------- 90-day scaling plan ---------- */
interface Field { key: string; label: string; unit: string; required: boolean; value?: number | null }
export function ScalingForm({ c, onReply }: { c: Any; onReply?: (t: string) => void }) {
  const fields = (c.fields as Field[]) ?? [];
  const [v, setV] = React.useState<Record<string, string>>(() => Object.fromEntries(fields.map((f) => [f.key, f.value != null ? String(f.value) : ""])));
  const ok = fields.filter((f) => f.required).every((f) => Number(v[f.key]) > 0);
  const submit = () => {
    if (!ok || !onReply) return;
    const say: Record<string, string> = { revenue: "revenue £", price: "price £", goal: "goal £", calls: "", show: "", close: "close rate ", hours: "" };
    const parts = fields.filter((f) => v[f.key]).map((f) => f.key === "calls" ? `${v.calls} calls a month` : f.key === "show" ? `${v.show}% show up` : f.key === "close" ? `close rate ${v.close}%` : f.key === "hours" ? `${v.hours} hours a week` : `${say[f.key]}${v[f.key]}`);
    onReply(`My scaling numbers: ${parts.join(", ")}. Build my 90-day scaling plan.`);
  };
  return (
    <form className={shell} onSubmit={(e) => { e.preventDefault(); submit(); }}>
      <p className={eyebrow}>Your numbers · about 60 seconds</p>
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        {fields.map((f) => (
          <label key={f.key} className="grid gap-1 text-[12.5px]"><span className="text-muted-foreground">{f.label}{f.required ? "" : " (optional)"}</span>
            <span className="flex items-center rounded-[10px] border border-border bg-background px-3 focus-within:border-foreground/40">
              {f.unit === "£" && <span className="text-muted-foreground">£</span>}
              <input inputMode="decimal" value={v[f.key]} onChange={(e) => setV({ ...v, [f.key]: e.target.value.replace(/[^\d.]/g, "") })} className="h-9 w-full bg-transparent px-1.5 text-[14px] outline-none" aria-label={f.label} />
              {f.unit === "%" && <span className="text-muted-foreground">%</span>}
            </span></label>))}
      </div>
      <div className="mt-4 flex items-center gap-3"><button type="submit" disabled={!ok || !onReply} className="rounded-full bg-foreground px-4 py-1.5 text-[13px] font-medium text-background disabled:opacity-40">Build my plan</button>
        <span className="text-[11.5px] text-muted-foreground">Rough numbers are fine. Nothing leaves this workspace.</span></div>
    </form>
  );
}

interface Lever { key: string; label: string; from: number; to: number; unit: string; uplift: number }
interface Week { week: number; focus: string; kpi: string; unit: string; target: number; actual: number | null; note: string }
interface Plan { sales_now: number; sales_needed: number; gap: number; calls_needed: number; funnel: Record<string, number>; levers: Lever[]; constraint: Lever; weeks: Week[]; mistake: string; assumed: string[] }
const money = (n: number) => `£${Math.round(n).toLocaleString("en-GB")}`;
const fmt = (n: number, u: string) => (u === "£" ? money(n) : `${n}${u}`);

export function ScalingPlanCard({ c }: { c: Any }) {
  const [p, setP] = React.useState<Plan>(c.plan as Plan);
  const [week, setWeek] = React.useState<number>(1);
  const [err, setErr] = React.useState("");
  React.useEffect(() => { api<{ plan: Plan | null; week: number | null }>("/api/mbang/agent/scaling-plan").then((r) => { if (r.plan) { setP(r.plan); setWeek(r.week ?? 1); } }).catch(() => null); }, []);
  const save = async (w: number, body: Record<string, unknown>) => {
    setErr("");
    try { const r = await sendJson<{ plan: Plan }>(`/api/mbang/agent/scaling-plan/weeks/${w}`, body); setP(r.plan); } catch (e) { setErr(e instanceof ApiError ? e.message : "Couldn't save that. Try again."); }
  };
  const max = Math.max(1, ...p.levers.map((l) => l.uplift));
  return (
    <div className={shell}>
      <p className={eyebrow}>90-day scaling plan</p>
      <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
        {[["Sales now / mo", String(p.sales_now)], ["Sales needed / mo", String(p.sales_needed)], ["Gap / mo", p.gap > 0 ? money(p.gap) : "None"], ["Calls needed / mo", String(p.calls_needed)]].map(([k, v]) => (
          <div key={k} className="rounded-[12px] bg-background px-3 py-2.5"><p className="text-[11px] text-muted-foreground">{k}</p><p className="font-display text-[22px] leading-tight tabular-nums">{v}</p></div>))}
      </div>
      <div className="mt-4 rounded-[12px] border border-signal/30 bg-signal/[0.05] px-4 py-3">
        <p className="text-[11px] font-medium tracking-[0.12em] text-signal uppercase">The one constraint</p>
        <p className="mt-0.5 text-[15px] font-medium">{p.constraint.label}: {fmt(p.constraint.from, p.constraint.unit)} → {fmt(p.constraint.to, p.constraint.unit)}</p>
        <p className="text-[12.5px] text-muted-foreground">Worth about {money(p.constraint.uplift)} a month on today's numbers.</p>
      </div>
      <p className="mt-4 text-[12px] font-medium text-muted-foreground">Levers, ranked by what they're worth</p>
      <div className="mt-1.5 grid gap-1.5">{p.levers.map((l, i) => (
        <div key={l.key} className="grid grid-cols-[18px_minmax(0,1fr)_120px_70px] items-center gap-2 text-[12.5px]"><span className="text-muted-foreground tabular-nums">{i + 1}</span><span className="truncate">{l.label} <span className="text-muted-foreground">{fmt(l.from, l.unit)} → {fmt(l.to, l.unit)}</span></span>
          <span className="h-1.5 overflow-hidden rounded-full bg-muted"><span className={cn("block h-full rounded-full", i === 0 ? "bg-signal" : "bg-foreground/40")} style={{ width: `${(100 * l.uplift) / max}%` }} /></span><span className="text-right tabular-nums">{l.uplift ? money(l.uplift) : "–"}</span></div>))}</div>
      <p className="mt-4 text-[12px] font-medium text-muted-foreground">12 weeks · targets are editable · log each week's actual</p>
      <div className="mt-1.5 max-h-[360px] overflow-auto rounded-[12px] border border-border/70">
        <table className="w-full text-left text-[12.5px]"><thead className="sticky top-0 bg-card text-muted-foreground"><tr><th className="px-3 py-2 font-medium">Wk</th><th className="px-2 py-2 font-medium">Focus</th><th className="px-2 py-2 font-medium">Target</th><th className="px-2 py-2 font-medium">Actual</th></tr></thead>
          <tbody>{p.weeks.map((w) => (
            <tr key={w.week} className={cn("border-t border-border/60", w.week === week && "bg-primary-soft/40")}>
              <td className="px-3 py-1.5 tabular-nums">{w.week}{w.week === week && <span className="ml-1 text-[10px] text-signal">now</span>}</td>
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
  return <span className={cn("inline-flex w-[84px] items-center rounded-[8px] border bg-background px-1.5", hit === true ? "border-ok/50" : hit === false ? "border-warn/50" : "border-border")}>
    {unit === "£" && <span className="text-muted-foreground">£</span>}<input aria-label={label} inputMode="decimal" value={s} onChange={(e) => setS(e.target.value.replace(/[^\d.]/g, ""))} onBlur={commit} onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()} className="h-7 w-full bg-transparent px-1 text-[12.5px] tabular-nums outline-none" placeholder="–" />{unit === "%" && <span className="text-muted-foreground">%</span>}</span>;
}
const sendJson = <T,>(url: string, body: unknown) => send<T>("PUT", url, body);

/* ---------- home: the scaling-plan welcome card ---------- */
export function ScalingWelcome({ onPick }: { onPick: (t: string) => void }) {
  const [s, setS] = React.useState<{ plan: Plan | null; week: number | null } | null>(null);
  React.useEffect(() => { api<{ plan: Plan | null; week: number | null }>("/api/mbang/agent/scaling-plan").then(setS).catch(() => setS({ plan: null, week: null })); }, []);
  const has = !!s?.plan;
  const wk = has ? s!.plan!.weeks.find((w) => w.week === s!.week) : undefined;
  return (
    <button type="button" onClick={() => onPick(has ? "Show my 90-day scaling plan" : "Build my 90-day scaling plan")}
      className="group relative mt-8 flex w-full items-center gap-4 overflow-hidden rounded-[18px] border border-foreground/10 bg-gradient-to-br from-primary-soft via-card to-card px-5 py-4 text-left transition hover:-translate-y-px hover:shadow-[0_14px_36px_-18px_rgba(23,22,15,0.35)]">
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
      <p className="mt-2.5 text-[11.5px] text-muted-foreground">Arrives in its own chat here, with a ping on the bell. Never emailed, texted or posted.</p>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button type="button" disabled={!!busy} onClick={() => act("run", () => api(`/api/mbang/agent/schedules/${s.id}/run`, {}))}
          className="inline-flex items-center gap-1.5 rounded-full bg-foreground px-3.5 py-1.5 text-[12.5px] font-medium text-background disabled:opacity-60">{busy === "run" ? <Loader2 size={13} className="animate-spin" /> : <Zap size={13} />}Run now</button>
        <button type="button" disabled={!!busy} onClick={() => act("pause", () => send("PATCH", `/api/mbang/agent/schedules/${s.id}`, { active: !s.active }))}
          className="inline-flex items-center gap-1.5 rounded-full border border-border px-3.5 py-1.5 text-[12.5px] disabled:opacity-60">{s.active ? <Pause size={13} /> : <Play size={13} />}{s.active ? "Pause" : "Resume"}</button>
        <button type="button" disabled={!!busy} onClick={() => act("del", () => send("DELETE", `/api/mbang/agent/schedules/${s.id}`))}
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
      <p className={eyebrow}>Your numbers · last 7 days</p>
      <div className={cn("mt-2.5 grid gap-2", tiles.length > 4 ? "grid-cols-2 sm:grid-cols-5" : "grid-cols-2 sm:grid-cols-4")}>
        {tiles.map((t, i) => (
          <div key={i} className={cn("rounded-[12px] bg-background px-3 py-2.5", i === 0 && tiles.length > 4 && "col-span-2 sm:col-span-1")}>
            <p className="truncate text-[11px] text-muted-foreground" title={t.label}>{t.label}</p>
            <p className="font-display mt-0.5 text-[22px] leading-none tabular-nums">{t.value}</p>
            <p className="mt-1 truncate text-[11px] text-muted-foreground">{t.hint}</p>
          </div>))}
      </div>
      {c.constraint ? <p className="mt-2.5 text-[12px] text-muted-foreground">Your one constraint right now: <span className="text-foreground">{String(c.constraint)}</span></p> : null}
    </div>
  );
}
