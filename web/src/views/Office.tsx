/* The office layer (operator_ai/office.py via /api/office): Today, Usage, Playbooks, Approval rules, Pipeline, Finance, Workspace data, Tools.
   Every empty state is honest: no sample numbers, no invented people. */
import * as React from "react";
import { ArrowRight, BookMarked, Check, ExternalLink, Lock, Plus, Sparkles, Trash2, X } from "lucide-react";
import { api, ApiError, newClientId, send, type Me } from "@/lib/api";
import { ASK_API } from "@/lib/brand";
import { DRAFT_FOLLOWUP } from "@/lib/labels";
import { cn } from "@/lib/utils";
import { allowAsk } from "@/lib/ask";
import { Badge, Button, Card, CardHeader, Empty, ErrorBox, PageHeader, Skeleton, Stat, TableScroll, preloadViewRead, useAsync } from "@/components/ui";
import { DATA_COPY, DeletionQueue, PendingDelete, type Pending } from "@/components/DeletionRequests";
import { FileButtons, PlanList, Tiles, eyebrow, type PlanItem, type Tile } from "@/components/OfficeCards";
import { example, sym } from "@/lib/currency";
import { localGreeting, todayLabel } from "@/lib/format";

type P = { me: Me; go: (k: string) => void };
const O = "/api/office";
const ask = (t: string) => { allowAsk(t); location.hash = `/agent?ask=${encodeURIComponent(t)}`; };
const files = (what: string, q = "") => ["pdf", "xlsx", "csv"].map((f) => ({ fmt: f.toUpperCase(), url: `${O}/export/${what}.${f}${q}` }));
const errText = (e: unknown) => (e instanceof Error ? e.message : String(e));
const input = "h-9 w-full rounded-[10px] bg-card px-3 text-[13.5px] ring-1 ring-border outline-none focus-visible:ring-2 focus-visible:ring-ring";

/* ------------------------------------------------------------------ Today */
interface Sug { id: string; kind: string; title: string; why: string; prompt?: string; href?: string; minutes?: number }
interface FeedItem { at: number; kind: string; title: string; body: string; href: string; unread: boolean; ago: string }
interface TodayT { greeting: string; caught_up: boolean; headline: string; waiting: { kind: string; count: number; label: string; href: string }[]; feed: FeedItem[]; suggestions: Sug[]; date: string; demo: boolean }
interface PulseT { date: string; tiles: Tile[]; moved: string[]; why: string[]; sources: Record<string, string>; demo: boolean }

export function Today(_: P) {
  const t = useAsync(() => api<TodayT>(`${O}/today`));
  const p = useAsync(() => api<PulseT>(`${O}/pulse`));
  const [plan, setPlan] = React.useState<{ items: PlanItem[]; minutes: number } | null>(null);
  const [planning, setPlanning] = React.useState(false);
  const [gone, setGone] = React.useState<string[]>([]);
  const [planErr, setPlanErr] = React.useState<unknown>();   // sweep t981u: "Plan my day" failing used to do nothing at all
  if (t.error !== undefined) return <ErrorBox error={t.error} />;
  const d = t.data;
  const doPlan = async () => { if (planning) return; setPlanning(true); setPlanErr(undefined); try { setPlan(await api(`${O}/plan-day`, {})); } catch (e) { setPlanErr(e); } finally { setPlanning(false); } };
  const dismiss = async (id: string) => { setGone((g) => [...g, id]); await api(`${O}/suggestions/${id}/dismiss`, {}).catch(() => null); };
  const sugs = (d?.suggestions ?? []).filter((s) => !gone.includes(s.id));
  return (
    <>
      {d?.demo ? <p className="mb-4"><Badge tone="warn">Demo data</Badge></p> : null}
      <PageHeader eyebrow={todayLabel()} title={d ? `${localGreeting(d.greeting).replace(/[.\s]+$/, "")}.` : "Today"} subtitle={d ? d.headline : undefined}
        actions={<Button variant="primary" onClick={doPlan} disabled={planning}><Sparkles size={15} /> {planning ? "Planning…" : "Plan my day"}</Button>} />
      {planErr !== undefined && <div className="mb-4"><ErrorBox error={planErr} onRetry={doPlan} /></div>}
      {!d ? <Skeleton className="h-40" /> : (
        <div className="grid gap-10 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
          <div className="grid content-start gap-10">
            {plan && <Card><CardHeader title="Your plan for today" subtitle={`About ${plan.minutes} minutes. Most important first; tap one to start it.`} actions={<button aria-label="Close plan" onClick={() => setPlan(null)} className="text-muted-foreground hover:text-foreground"><X size={16} /></button>} /><PlanList items={plan.items} onReply={ask} /></Card>}
            <Card>
              <CardHeader title={d.caught_up ? "All caught up" : "Waiting on you"} subtitle={d.caught_up ? "Nothing needs your approval right now. Anything I draft lands here first." : "Nothing goes out until you approve it."} />
              {d.caught_up ? <div className="flex items-center gap-3 rounded-[14px] bg-[color-mix(in_oklab,var(--ok)_8%,transparent)] px-4 py-3 text-[13.5px] text-ok"><Check size={16} /> Nothing is waiting for your approval.</div>
                : <ul className="grid gap-1.5">{d.waiting.map((w) => <li key={w.kind}><a href={w.href} className="flex items-center justify-between rounded-[12px] bg-card px-4 py-3 text-[14px] ring-1 ring-border hover:ring-foreground/30"><span>{w.label}</span><ArrowRight size={15} className="text-muted-foreground" /></a></li>)}</ul>}
            </Card>
            <Card>
              <CardHeader title="Business pulse" subtitle={p.data ? `As of ${p.data.date}. Real figures only; gaps say what isn't connected.` : undefined} actions={<FileButtons files={files("pulse")} />} />
              {p.error !== undefined ? <ErrorBox error={p.error} /> : !p.data ? <Skeleton className="h-28" /> : <>
                <Tiles tiles={p.data.tiles} />
                {p.data.moved.length ? <ul className="mt-4 grid gap-1 text-[13.5px] text-muted-foreground">{p.data.moved.map((m, i) => <li key={i} className="flex gap-2"><span aria-hidden className="mt-[8px] h-1 w-1 shrink-0 rounded-full bg-signal" />{m}</li>)}</ul> : <p className="mt-4 text-[13px] text-muted-foreground">Nothing moved enough to call out since last week.</p>}
                <button className="mt-4 text-[12.5px] font-medium underline underline-offset-2" onClick={() => ask("Every weekday at 8am send me my business pulse")}>Get this every weekday at 8am</button>
              </>}
            </Card>
          </div>
          <div className="grid content-start gap-10">
            <Card>
              <CardHeader title="Suggested for you" subtitle="Spotted from your workspace. Nothing runs until you tap it." />
              {!sugs.length ? <p className="text-[13px] text-muted-foreground">No suggestions right now.</p> : <ul className="grid gap-2">{sugs.map((s) => (
                <li key={s.id} className="rounded-[14px] bg-card px-4 py-3 ring-1 ring-border">
                  <div className="flex items-start gap-2"><p className="flex-1 text-[13.5px] font-medium">{s.title}</p><button aria-label="Dismiss" onClick={() => dismiss(s.id)} className="text-muted-foreground hover:text-foreground"><X size={14} /></button></div>
                  <p className="mt-0.5 text-[12.5px] text-muted-foreground">{s.why}</p>
                  <button className="mt-2 inline-flex items-center gap-1 text-[12.5px] font-medium text-signal" onClick={() => (s.prompt ? ask(s.prompt) : s.href ? (s.href.startsWith("#") ? (location.hash = s.href.slice(1)) : window.open(s.href, "_blank")) : null)}>Do it <ArrowRight size={12} /></button>
                </li>))}</ul>}
            </Card>
            <Card>
              <CardHeader title="Latest" subtitle="What happened in your workspace, newest first." />
              {!d.feed.length ? <p className="text-[13px] text-muted-foreground">Nothing yet. Things you build, runs that finish and alerts show up here.</p> : <ul className="divide-y divide-border">{d.feed.map((f, i) => (
                <li key={i}><a href={f.href || undefined} className="flex items-start gap-3 py-2.5 text-[13px] hover:text-signal">{f.unread ? <span aria-label="unread" className="mt-[7px] h-1.5 w-1.5 shrink-0 rounded-full bg-signal" /> : <span className="w-1.5 shrink-0" />}<span className="min-w-0 flex-1 truncate">{f.title}</span><span className="shrink-0 text-[11.5px] text-muted-foreground">{f.ago}</span></a></li>))}</ul>}
            </Card>
          </div>
        </div>
      )}
    </>
  );
}

/* ------------------------------------------------------------------ Usage */
interface UsageT { charged: boolean; days: number; total: number; by_feature: { key: string; label: string; credits: number; share: number }[]; by_day: { day: string; credits: number }[]; by_user: { user: string; credits: number }[];
  forecast: { daily_rate: number; days_left: number | null; runs_out_before_renewal: boolean; too_early?: boolean; projected_cycle?: number; days_to_renewal?: number; spent_this_cycle?: number; basis: string };
  balance: number | null; allowance?: number; allowance_left?: number; topup_left?: number; plan_label?: string; policy: { text: string; topups_expire: boolean; allowance_rollover_months: number } }
export function Usage({ go }: P) {
  const [days, setDays] = React.useState(30);
  const u = useAsync(() => api<UsageT>(`${O}/usage?days=${days}`), [days]);
  if (u.error !== undefined) return <ErrorBox error={u.error} />;
  const d = u.data; const max = Math.max(1, ...(d?.by_day ?? []).map((x) => x.credits));
  return (
    <>
      <PageHeader title="Usage" subtitle="Where your credits went, by feature, and when they'll run out at today's pace." actions={<><FileButtons files={files("usage")} />{d?.charged && <Button onClick={() => go("credits")}>Top up</Button>}</>} />
      {!d ? <Skeleton className="h-64" /> : <div className="grid gap-10">
        <div className="grid grid-cols-2 gap-8 sm:grid-cols-4">
          {d.charged ? <Stat label={`Credits left${d.plan_label ? ` · ${d.plan_label}` : ""}`} value={Math.round(d.balance ?? 0).toLocaleString()} tone={d.forecast.runs_out_before_renewal ? "warn" : undefined} /> : <Stat label="Workspace" value="Unmetered" />}
          <Stat label="Per day (7-day average)" value={d.forecast.daily_rate.toLocaleString()} />
          <Stat label={`Used, last ${d.days} days`} value={Math.round(d.total).toLocaleString()} />
          <Stat label="Days left at this pace" value={d.forecast.too_early ? <span className="block font-sans text-base leading-5">Too early to say</span> : d.forecast.days_left == null ? "n/a" : d.forecast.days_left < 1 ? "Nearly out" : Math.floor(d.forecast.days_left)} tone={d.forecast.runs_out_before_renewal ? "warn" : undefined} />
        </div>
        {d.forecast.runs_out_before_renewal && <div role="note" className="border-l-2 border-warn py-1 pl-4 text-[13.5px]"><span className="font-medium text-warn">Heads up.</span> {(d.forecast.days_left ?? 0) < 1 ? "You're nearly out of credits" : `At this pace you'll run out in about ${Math.floor(d.forecast.days_left ?? 0)} day${Math.floor(d.forecast.days_left ?? 0) === 1 ? "" : "s"}`}, before your renewal in {Math.ceil(d.forecast.days_to_renewal ?? 0)} days.</div>}
        <Card>
          <CardHeader title="By feature" subtitle={d.charged ? "From your credit ledger." : d.forecast.basis} actions={<div role="tablist" className="flex gap-1">{[7, 30, 90].map((n) => <button key={n} role="tab" aria-selected={days === n} onClick={() => setDays(n)} className={cn("h-8 rounded-[10px] px-2.5 text-[12.5px] ring-1 ring-border", days === n ? "bg-foreground text-background ring-foreground" : "bg-card hover:bg-muted")}>{n}d</button>)}</div>} />
          {!d.by_feature.length ? <Empty title="No usage yet" hint="Once you chat, build or analyse, each feature's share shows up here." /> : <ul className="grid gap-2.5">{d.by_feature.map((f) => (
            <li key={f.key} className="grid grid-cols-[minmax(0,1fr)_minmax(0,2fr)_72px] items-center gap-4 text-[13.5px]"><span className="truncate">{f.label}</span><span className="h-1.5 overflow-hidden rounded-full bg-muted"><span className="block h-full rounded-full bg-signal" style={{ width: `${f.share}%` }} /></span><span className="text-right tabular-nums text-muted-foreground">{f.credits.toLocaleString()}</span></li>))}</ul>}
        </Card>
        {d.by_day.length > 0 && <Card><CardHeader title="By day" subtitle="UTC days." /><div className="flex h-28 items-end gap-[3px]">{d.by_day.map((x) => <div key={x.day} title={`${x.day}: ${x.credits}`} className="min-w-[4px] flex-1 rounded-t-[3px] bg-[color-mix(in_oklab,var(--signal)_70%,transparent)]" style={{ height: `${(x.credits / max) * 100}%` }} />)}</div></Card>}
        {d.by_user.length > 1 && <Card><CardHeader title="By teammate" /><ul className="grid gap-1.5 text-[13.5px]">{d.by_user.map((x) => <li key={x.user} className="flex justify-between"><span>{x.user}</span><span className="tabular-nums text-muted-foreground">{x.credits.toLocaleString()}</span></li>)}</ul></Card>}
        <p className="text-[13px] text-muted-foreground">{d.policy.text} {d.charged ? `Forecast: ${d.forecast.basis}.` : ""}</p>
      </div>}
    </>
  );
}

/* ------------------------------------------------------------------ Playbooks + what I remember */
interface PB { id: string; name: string; prompt: string; steps?: string[]; uses?: number; created?: number; source?: string }
/* t1042u: ready-made playbooks, so the page is never an empty list. Each one says what it builds and runs in the AI chat with one tap. */
const STARTER_PB: { name: string; what: string; prompt: string }[] = [
  { name: "Offer builder", what: "Builds your offer: who it's for, the result, the mechanism, the price point and the guarantee.", prompt: "Build my offer: who it's for, the result, the unique mechanism, the price point and the guarantee, using my business profile." },
  { name: "Ad pack", what: "Writes 5 hooks, 3 primary texts, headlines and creative briefs ready for review.", prompt: "Write a full ad pack for my offer: 5 hooks, 3 primary texts, 5 headlines and creative briefs." },
  { name: "VSL funnel", what: "Builds an opt-in page, VSL script and booking page, hosted live with lead capture.", prompt: "Build me a VSL funnel for my offer: opt-in page, VSL script and booking page, hosted with lead capture." },
  { name: "Webinar build", what: "Plans the webinar and builds the registration and confirmation pages plus the reminder sequence.", prompt: "Build my webinar: title, registration page, confirmation page, slide outline and reminder sequence." },
  { name: "Bottleneck audit", what: "Scans your site, CRM, calls and numbers, then names the one bottleneck and the fix.", prompt: "Scan my site, CRM, calls and numbers and tell me the single biggest bottleneck, the exact fix, the test, what to ignore, and the weekly cost of leaving it." },
  { name: "Cold outreach", what: "Writes a cold call script and a DM sequence; anything that sends waits in the Approval queue.", prompt: "Write a cold call script and a 4-message DM sequence for my ideal buyer." },
  { name: "Sales call script", what: "Discovery questions, the pitch and objection handling for your sales calls.", prompt: "Write my sales call script: discovery questions, the pitch and objection handling for my offer." },
  { name: "Weekly plan", what: "Turns your goals into this week's prioritised action plan.", prompt: "Turn my goals into this week's prioritised action plan with daily tasks." },
];

export function Playbooks(_: P) {
  const d = useAsync(() => api<{ playbooks: PB[]; facts: { fact: string; at?: number }[]; profile?: { data: Record<string, unknown>; updated?: number | null } }>(`${O}/playbooks`));
  const [name, setName] = React.useState(""); const [prompt, setPrompt] = React.useState(""); const [err, setErr] = React.useState("");
  if (d.error !== undefined) return <ErrorBox error={d.error} />;
  const add = async () => { setErr(""); try { await api(`${O}/playbooks`, { name, prompt }); setName(""); setPrompt(""); d.reload(); } catch (e) { setErr(errText(e)); } };
  const del = async (id: string) => { await send("DELETE", `${O}/playbooks/${id}`); d.reload(); };
  const forget = async (fact: string) => { await api(`${O}/memory/forget`, { fact }); d.reload(); };
  return (
    <>
      <PageHeader title="Playbooks" subtitle="One-tap jobs. Press Run playbook and it starts in the AI chat, builds the work, and shows you each step. Save your own from any chat." />
      <Card className="mb-8" data-testid="starter-playbooks">
        <CardHeader title="Ready-made playbooks" subtitle="What each one builds, in one line. Run it and review the result in the chat." />
        <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{STARTER_PB.map((p) => (
          <li key={p.name} className="flex min-w-0 flex-col gap-2 rounded-[14px] bg-card px-4 py-3 ring-1 ring-border">
            <p className="flex items-center gap-2 text-[14px] font-medium"><BookMarked size={15} className="shrink-0 text-signal" />{p.name}</p>
            <p className="flex-1 text-[12.5px] leading-[1.5] text-muted-foreground">{p.what}</p>
            <div><Button size="sm" variant="primary" onClick={() => ask(p.prompt)}><Sparkles size={13} /> Run playbook</Button></div>
          </li>))}</ul>
      </Card>
      {!d.data ? <Skeleton className="h-48" /> : <div className="grid gap-10 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <Card>
          <CardHeader title="Saved playbooks" subtitle="In any chat, after a task you like, say “save this as a playbook”." />
          {!d.data.playbooks.length ? <Empty title="No playbooks yet" hint="Do something once in the AI chat, then say “save this as a playbook”." /> : <ul className="grid gap-2">{d.data.playbooks.map((p) => (
            <li key={p.id} className="rounded-[14px] bg-card px-4 py-3 ring-1 ring-border">
              <div className="flex items-start gap-3"><BookMarked size={15} className="mt-0.5 shrink-0 text-signal" /><div className="min-w-0 flex-1"><p className="text-[14px] font-medium">{p.name}</p><p className="mt-0.5 line-clamp-2 text-[12.5px] text-muted-foreground">{p.prompt}</p>
                {p.steps?.length ? <p className="mt-1 text-[11.5px] text-muted-foreground">{p.steps.length} step{p.steps.length === 1 ? "" : "s"} · used {p.uses ?? 0}×</p> : null}</div>
                <Button size="sm" onClick={() => ask(p.prompt)}>Run playbook</Button><button aria-label={`Delete ${p.name}`} onClick={() => del(p.id)} className="mt-1.5 text-muted-foreground hover:text-bad"><Trash2 size={15} /></button></div>
            </li>))}</ul>}
          <div className="mt-6 grid gap-2 sm:grid-cols-[1fr_2fr_auto]"><input className={input} placeholder="Name" value={name} onChange={(e) => setName(e.target.value)} aria-label="Playbook name" /><input className={input} placeholder="What should I do? e.g. Audit my ads and list what to cut" value={prompt} onChange={(e) => setPrompt(e.target.value)} aria-label="Playbook instructions" /><Button onClick={add} disabled={!name.trim() || !prompt.trim()}><Plus size={14} /> Add</Button></div>
          {err && <p className="mt-2 text-[12.5px] text-bad">{err}</p>}
        </Card>
        <div className="grid content-start gap-10">
        <BusinessNow data={d.data.profile?.data} />
        <Card>
          <CardHeader title="What I remember" subtitle="Facts you've taught me. They shape everything I write." />
          {!d.data.facts.length ? <p className="text-[13px] text-muted-foreground">Nothing yet. Say “remember my offer is …” in the chat.</p> : <ul className="divide-y divide-border">{d.data.facts.map((f) => <li key={f.fact} className="flex items-start gap-3 py-2.5 text-[13.5px]"><span className="flex-1">{f.fact}</span><button aria-label="Forget" onClick={() => forget(f.fact)} className="text-muted-foreground hover:text-bad"><Trash2 size={14} /></button></li>)}</ul>}
        </Card>
        </div>
      </div>}
    </>
  );
}

/* B6 (248be6d9 retest): the business as it stands now, read live from the Business profile on every visit (never a stored copy). */
const BIZ_ROWS: [string, string][] = [["offer", "What you sell"], ["price", "Price"], ["avatar", "Who you help"], ["result", "Result they get"], ["timeframe_days", "Timeframe (days)"], ["channels", "Main channels"]];
function BusinessNow({ data }: { data?: Record<string, unknown> }) {
  const rows = BIZ_ROWS.filter(([k]) => data && data[k] !== undefined && data[k] !== null && String(data[k]).trim() !== "");
  return (
    <Card>
      <CardHeader title="Your business" subtitle="Live from your Business profile. Change it there and every answer uses the new version." />
      {!rows.length ? <p className="text-[13px] text-muted-foreground">Your Business profile is empty. <a className="underline" href="#/profile">Fill it in</a> so every answer fits your business.</p>
        : <dl className="grid gap-1.5 text-[13.5px]">{rows.map(([k, l]) => <div key={k} className="flex gap-2"><dt className="w-32 shrink-0 text-muted-foreground">{l}</dt><dd className="min-w-0 flex-1 break-words">{String(data![k])}</dd></div>)}</dl>}
    </Card>
  );
}

/* ------------------------------------------------------------------ Per-action automation (automation.py) */
interface AutoRow { id: string; label: string; hint: string; mode: string; locked?: boolean; why?: string }
function preferenceDeadline() {
  return typeof AbortSignal.timeout === "function" ? AbortSignal.timeout(8000) : undefined;
}

function Automation() {
  const d = useAsync(signal => api<{ internal: AutoRow[]; locked: AutoRow[] }>(`${O}/automation`, undefined, undefined, signal));
  const [err, setErr] = React.useState("");
  const pending = React.useRef(false);
  const [saving, setSaving] = React.useState(false);
  const set = async (id: string, mode: string) => {
    if (pending.current || d.loading) return;
    pending.current = true;
    setSaving(true);
    setErr("");
    try {
      await send("PUT", `${O}/automation/${id}`, { mode }, preferenceDeadline());
      d.reload();
    } catch (e) {
      setErr(errText(e));
    } finally {
      pending.current = false;
      setSaving(false);
    }
  };
  if (d.error !== undefined) return <ErrorBox error={d.error} onRetry={d.reload} />;
  return (
    <Card className="mb-10" data-testid="automation-settings">
      <CardHeader title="Automation" subtitle="Choose which internal tasks can start automatically. Messages, posts, bookings and purchases always need your approval." />
      {err && <p className="mb-3 text-[12.5px] text-bad">{err}</p>}
      {!d.data ? <Skeleton className="h-40" /> : <div className="grid gap-8 md:grid-cols-2">
        <div className="grid content-start">
          <p className="mb-2 text-[11.5px] font-medium tracking-[0.08em] text-muted-foreground uppercase">Your internal tasks</p>
          {d.data.internal.map((r) => (
            <div key={r.id} className="flex flex-wrap items-center justify-between gap-3 border-b border-rule/60 py-3 last:border-0">
              <div className="min-w-0 flex-1"><p className="text-[14px] font-medium">{r.label}</p><p className="text-[12.5px] text-muted-foreground">{r.hint}</p></div>
              <div role="radiogroup" aria-label={`${r.label} automation`} className="inline-flex shrink-0 gap-1 rounded-full bg-[color-mix(in_oklab,var(--foreground)_5%,transparent)] p-1">
                {([["auto", "Just do it"], ["ask", "Ask me first"]] as const).map(([k, l]) => (
                  <button key={k} role="radio" aria-checked={r.mode === k} disabled={saving || d.loading} onClick={() => r.mode !== k && set(r.id, k)} className={cn("h-7 rounded-full px-3 text-[12px]", r.mode === k ? "bg-background text-foreground shadow-sm" : "text-muted-foreground")}>{l}</button>))}
              </div>
            </div>))}
        </div>
        <div className="grid content-start">
          <p className="mb-2 text-[11.5px] font-medium tracking-[0.08em] text-muted-foreground uppercase">Outward: always your approval</p>
          {d.data.locked.map((r) => (
            <div key={r.id} title={r.why} className="flex flex-wrap items-center justify-between gap-3 border-b border-rule/60 py-3 last:border-0">
              <div className="min-w-0 flex-1"><p className="text-[14px] font-medium">{r.label}</p><p className="text-[12.5px] text-muted-foreground">{r.hint}</p></div>
              <Badge tone="warn"><Lock className="mr-1 inline size-3" aria-hidden />Locked to approval</Badge>
            </div>))}
          <p className="mt-3 text-[12px] text-muted-foreground">{d.data.locked[0]?.why}</p>
        </div>
      </div>}
    </Card>
  );
}

/* ------------------------------------------------------------------ Approval rules + audit */
interface RuleRow { id: string; label: string; gated_ops: string[]; rule: string; standing: boolean; mode: string }
interface AutonomyCfg { standing: boolean; channels: string[]; ad_cap_month: number; credits_cap: number; paused: boolean; pause_pending?: boolean; mode: string; standing_pending?: boolean; note?: string; confirm_word?: string; limits?: { ad_cap_month: number; credits_cap: number; credits_cap_why?: string } | null }
/** Launch v2 CP-03 / AU-01: one-time autonomy setup (caps, channels, standing approval) and the kill switch. Sandbox only. */
// Format only generated tool labels. A member's own text and the API's action IDs stay unchanged.
function toolLabel(label: string) {
  return label.replace(/^your CRM\b/, "Your CRM");
}

const approvalActions: Record<string, string> = {
  book: "booking appointments",
  enroll: "enrolling contacts",
  message: "sending messages",
  tag: "tagging contacts",
};

function approvalAction(op: string) {
  return approvalActions[op] || op.replace(/_/g, " ");
}

type PracticeTool = Pick<RuleRow, "id" | "label">;

const readAutonomy = async (signal: AbortSignal) => {
  const cfg = await api<AutonomyCfg>(`${ASK_API}/autonomy`, undefined, undefined, signal);
  if (typeof cfg?.paused !== "boolean" || !Array.isArray(cfg.channels) || typeof cfg.standing !== "boolean") {
    throw new Error("We couldn’t check your automatic actions. Please try again.");
  }
  // A missing or incomplete balance is never permission to edit or resume.
  if (!cfg.limits || !Number.isFinite(cfg.limits.credits_cap) || !Number.isFinite(cfg.limits.ad_cap_month)) {
    return { ...cfg, limits: null };
  }
  return cfg;
};
const readTools = (signal: AbortSignal) => api<{ rules: PracticeTool[] }>(`${O}/rules?choices_only=1`, undefined, undefined, signal);

export function preloadAutonomy() {
  preloadViewRead("settings-autonomy", readAutonomy);
  preloadViewRead("settings-tools", readTools);
}

function AutonomyCard({ tools, toolsErr, retryTools, onInitialRead, compact = false }: { tools: PracticeTool[] | undefined; toolsErr?: unknown; retryTools: () => void; onInitialRead?: () => void; compact?: boolean }) {   // t984u: undefined = still loading (narrow showed "Connect a tool first" while the list loaded)
  const d = useAsync(readAutonomy, [], compact ? undefined : "settings-autonomy", { retryReadTimeout: true, initialView: !compact });
  const [expanded, expand] = React.useState(!compact);
  const [saving, setSaving] = React.useState(false);
  const sending = React.useRef(false);
  const panel = React.useId();
  const [f, setF] = React.useState<AutonomyCfg | null>(null);
  const [toolQuery, setToolQuery] = React.useState("");
  const [showAll, setShowAll] = React.useState(false);
  React.useEffect(() => {
    if (f || d.error !== undefined) onInitialRead?.();
  }, [!!f, d.error, onInitialRead]);
  const [err, setErr] = React.useState(""); const [saved, setSaved] = React.useState(false);
  const [pw, setPw] = React.useState(""); const [word, setWord] = React.useState("");
  React.useLayoutEffect(() => { if (d.data) { setF(d.data); setPw(""); setWord(""); } }, [d.data]);
  const denied = d.error instanceof ApiError && [401, 402, 403, 404].includes(d.error.status);
  if (denied || (compact && d.error !== undefined)) return <ErrorBox error={d.error} onRetry={d.reload} />;
  if (compact && !f) return <Card className="mb-4"><Skeleton className="h-12" /></Card>;
  const go = async (action: "save" | "kill" | "resume", body?: unknown) => {
    if (sending.current) return;
    sending.current = true;
    setSaving(true);
    setErr("");
    setSaved(false);
    const controller = new AbortController();
    const deadline = window.setTimeout(() => controller.abort(), 8000);
    try {
      // A read initiated before Stop may still report that practice is running.
      // Cancel the attempt and its retry, then verify against a fresh snapshot.
      if (action === "kill") await d.cancelRead();
      const url = `${ASK_API}/autonomy` + (action === "save" ? "" : "/" + action);
      // Distinct decisions may have identical payloads within five seconds
      // (Stop → Resume → Stop). The local lock absorbs duplicate taps.
      const next = await api<AutonomyCfg>(url, body ?? {}, newClientId(), controller.signal);
      if (typeof next?.paused !== "boolean" || !Array.isArray(next.channels) ||
          (action === "save" ? !f || f.standing !== next.standing || f.ad_cap_month !== next.ad_cap_month ||
            f.credits_cap !== next.credits_cap || f.channels.length !== next.channels.length ||
            f.channels.some(id => !next.channels.includes(id)) : next.paused !== (action === "kill"))) {
        throw new Error("We couldn't confirm the change. Refresh to check before trying again.");
      }
      // Stop and Resume return just the updated policy. A fresh read supplies the caps.
      setF({ ...next, limits: next.limits ?? null });
      setSaved(action === "save");
      d.reload();
    } catch (e) {
      setErr(errText(e));
    } finally {
      window.clearTimeout(deadline);
      setPw("");
      setWord("");
      sending.current = false;
      setSaving(false);
    }
  };
  const stop = <Button disabled={saving} onClick={() => go("kill")}>Stop everything now</Button>;
  if (!f || (d.error !== undefined && !f.paused)) return (
    <Card className="mb-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-sm font-medium">Automatic actions</span>
        {stop}
      </div>
      {err && <ErrorBox error={err} />}
      <p role="status" className="mt-3 text-[13px] text-muted-foreground">
        {saving ? "Requesting a pause…" : d.loading ? "Checking your limits. You can stop automatic actions now."
          : "We couldn’t check your current settings. You can still stop automatic actions."}
      </p>
      {!saving && !d.loading && <Button size="sm" onClick={() => { setErr(""); d.reload(); }}>Retry limits</Button>}
    </Card>
  );
  const capError = !Number.isSafeInteger(f.credits_cap) || f.credits_cap < 0 ? "Enter a whole number of credits, zero or more."
    : !Number.isFinite(f.ad_cap_month) || f.ad_cap_month < 0 || Number(f.ad_cap_month.toFixed(2)) !== f.ad_cap_month
      ? "Enter a monthly cap of zero or more, with up to two decimal places." : "";
  const query = toolQuery.trim().toLocaleLowerCase();
  const matches = tools?.filter(t => toolLabel(t.label).toLocaleLowerCase().includes(query)) ?? [];
  // Search the entire list. Keep current selections and any unsaved
  // removals in view when returning to the shorter list.
  const shortlist = matches.filter((t, i) => i < 6 || f.channels.includes(t.id) || d.data?.channels.includes(t.id));
  const canShorten = !query && matches.length > 10 && shortlist.length < matches.length;
  const visibleTools = canShorten && !showAll ? shortlist : matches;
  const tick = (id: string) => setF({ ...f, channels: f.channels.includes(id) ? f.channels.filter((x) => x !== id) : [...f.channels, id] });
  // F-041: turning standing approval on, or adding an area to it, needs the password and the typed word
  const was = d.data; const cw = f.confirm_word || "ALLOW";
  const needsConfirm = f.standing && (!was?.standing || f.channels.some((x) => !(was?.channels || []).includes(x)));
  const confirmOk = !needsConfirm || (pw.length > 0 && word.trim().toUpperCase().split(/\s+/, 1)[0] === cw);
  return (
    <Card className="mb-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-sm font-medium">Automatic actions</span>
          <Badge tone={f.paused ? "warn" : "neutral"}>{f.pause_pending ? "Check needed" : f.paused ? "Paused" : "Practice only"}</Badge>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {compact && <Button aria-expanded={expanded} aria-controls={panel} onClick={() => {
            expand(!expanded); setPw(""); setWord("");
          }}>Limits and tools</Button>}
          {f.paused && !f.pause_pending ? <Button disabled={saving || d.loading || !f.limits || !!d.error} onClick={() => go("resume")}>Resume</Button>
            : stop}
        </div>
      </div>
      {err && <ErrorBox error={err} />}
      {f.pause_pending ? <p role="alert" className="mt-3 text-sm">Automatic actions are paused. We couldn’t confirm that all running jobs stopped. Press Stop everything now again to check.</p>
        : f.paused && <p role="status" className="mt-3 text-[13px]">Automatic actions are paused. Jobs already paused will stay on hold when you resume.</p>}
      {d.loading && !f.limits && <p role="status" className="mt-3 text-sm">Checking your limits…</p>}
      {!d.loading && (!f.limits || !!d.error) && <div role="alert" className="mt-3 flex flex-wrap items-center gap-2 text-sm">
        We couldn’t verify your credit limit. {f.paused ? "Check your limits before resuming." : "You can still stop automatic actions."}
        <Button size="sm" disabled={d.loading} onClick={d.reload}>Retry limits</Button>
      </div>}
      <div id={panel}>
      {expanded && <fieldset className="mt-4 min-w-0" disabled={saving || d.loading || !f.limits || !!d.error} onChange={() => setSaved(false)}>
      <legend className="mb-3 text-[13px] text-muted-foreground">Choose which tasks can run in practice. Sending, posting and spending still require your approval.</legend>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="text-[13px]">Monthly ad-spend cap ({sym() || "your currency"}{f.limits ? `, up to ${f.limits.ad_cap_month.toLocaleString("en-GB")}` : ""})<input type="number" min={0} step="0.01" max={f.limits?.ad_cap_month} value={f.ad_cap_month} onChange={(e) => setF({ ...f, ad_cap_month: Number(e.target.value) })} className={cn(input, "mt-1 w-full")} /></label>
        <label className="text-[13px]">Credits cap{f.limits ? ` (up to ${f.limits.credits_cap.toLocaleString("en-GB")}${f.limits.credits_cap_why ? `: ${f.limits.credits_cap_why}` : ""})` : ""}<input type="number" min={0} max={f.limits?.credits_cap} value={f.credits_cap} onChange={(e) => setF({ ...f, credits_cap: Number(e.target.value) })} className={cn(input, "mt-1 w-full")} /></label>
      </div>
      <p className="mt-4 text-[12.5px] font-medium text-muted-foreground">Practice tools · {f.channels.length} selected · limit 40</p>
      {tools && tools.length > 10 && <input type="search" aria-label="Find a practice tool" placeholder="Find a practice tool"
        value={toolQuery} onChange={e => setToolQuery(e.target.value)} className={cn(input, "mt-2 w-full")} />}
      <div id={panel + "-tools"} className="mt-2 flex flex-wrap gap-x-4 gap-y-1">{toolsErr !== undefined ? <span className="text-[13px] text-muted-foreground">Couldn't load your tools. <button type="button" className="min-h-[44px] px-2 underline" onClick={retryTools}>Retry tools</button></span>
        : tools === undefined ? <span role="status" className="text-[13px] text-muted-foreground">Loading your tools…</span>
        : tools.length && !matches.length ? <span role="status" className="text-sm">No matching tools. <button type="button" className="min-h-[44px] px-2 underline" onClick={() => setToolQuery("")}>Clear search</button></span>
        : tools.length ? visibleTools.map((t) => (
        <label key={t.id} className="flex min-h-[44px] cursor-pointer items-center gap-2.5 py-1 pr-2 text-[14px]"><input type="checkbox" className="h-5 w-5 shrink-0" disabled={f.channels.length >= 40 && !f.channels.includes(t.id)} checked={f.channels.includes(t.id)} onChange={() => tick(t.id)} />{toolLabel(t.label)}</label>
      )) : <span className="text-[13px] text-muted-foreground">Connect a tool first.</span>}</div>
      {toolsErr === undefined && canShorten && <button type="button" aria-expanded={showAll} aria-controls={panel + "-tools"}
        className="min-h-[44px] text-sm font-medium underline underline-offset-4" onClick={() => setShowAll(v => !v)}>
        {showAll ? "Show fewer tools" : "Show all " + matches.length + " practice tools"}
      </button>}
      <label className="mt-4 flex min-h-[44px] cursor-pointer items-start gap-2.5 py-1 text-[14px]"><input type="checkbox" className="mt-0.5 h-5 w-5 shrink-0" checked={f.standing} onChange={(e) => setF({ ...f, standing: e.target.checked })} />
        <span>Allow practice runs within these limits without asking each time.</span></label>
      {was?.standing_pending && <p className="mt-3 rounded-md border border-border p-3 text-[13px]">Standing approval is confirmed and starts 24 hours after you turned it on. Until then every action waits for your approval.</p>}
      {needsConfirm && (
        <div className="mt-3 rounded-md border border-border p-3">
          <p className="text-[13px]">Practice runs can start automatically 24 hours after confirmation. Sending, posting and spending still need your approval. Enter your password and type {cw} to confirm.</p>
          <div className="mt-2 grid gap-3 sm:grid-cols-2">
            <label className="text-[13px]">Your password<input type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} className={cn(input, "mt-1 w-full")} /></label>
            <label className="text-[13px]">Type {cw}<input type="text" autoComplete="off" value={word} onChange={(e) => setWord(e.target.value)} className={cn(input, "mt-1 w-full")} /></label>
          </div>
        </div>
      )}
      <div className="mt-4 flex flex-wrap items-center gap-2">
        {capError && <span role="alert" className="text-sm text-bad">{capError}</span>}
        <Button disabled={!!capError || !confirmOk || toolsErr !== undefined || !tools} onClick={() => go("save", { standing: f.standing, channels: f.channels, ad_cap_month: f.ad_cap_month, credits_cap: f.credits_cap, ...(needsConfirm ? { password: pw, confirm: word } : {}) })}>Save setup</Button>
        {saved && <span role="status" className="text-[12.5px] text-muted-foreground"><Check className="inline h-3.5 w-3.5" /> Saved</span>}
      </div>
      </fieldset>}
      </div>
    </Card>
  );
}

/** Fix prompt v2: the same autonomy setup on Settings (#/settings/autonomy), owner only, so caps are never API-only. */
export function AutonomySection({ onInitialRead }: { onInitialRead?: () => void }) {
  const d = useAsync(readTools, [], "settings-tools", { retryReadTimeout: true, initialView: true });
  return <div id="autonomy" className="scroll-mt-20"><AutonomyCard onInitialRead={onInitialRead} tools={d.data?.rules} toolsErr={d.error} retryTools={d.reload} /></div>;
}

const ruleLabels: Record<string, string> = {
  ask: "Ask before sending",
  always_ask: "Ask every time",
  block: "Block tool",
};

export function Rules({ go }: P) {
  const d = useAsync(signal => api<{ rules: RuleRow[]; choices: { id: string; label: string }[] }>(
    `${O}/rules`, undefined, undefined, signal,
  ));
  const [filter, setFilter] = React.useState("");
  const [err, setErr] = React.useState("");
  const [pending, setPending] = React.useState("");
  const saving = React.useRef(false);
  const field = React.useRef<HTMLInputElement>(null);
  const [jobsOpen, showJobs] = React.useState(false);
  const jobsPanel = React.useId();
  const term = filter.trim().toLowerCase();
  const rows = d.data?.rules.filter(r =>
    !term || [r.label, ...r.gated_ops, ...r.gated_ops.map(approvalAction)].join(" ").replace(/_/g, " ").toLowerCase().includes(term)
  );
  const set = async (id: string, rule: string) => {
    if (saving.current || d.loading) return;
    saving.current = true;
    setErr("");
    setPending(id);
    try {
      await send("PUT", `${O}/rules/${id}`, { rule }, preferenceDeadline());
      d.reload();
    } catch (e) {
      setErr(errText(e));
    } finally {
      setPending("");
      saving.current = false;
    }
  };
  return (
    <>
      <PageHeader title="Approval rules" subtitle="Sends, spend and posts always need your approval. You can also require approval for reads or block a tool." actions={
        <>
          <Button onClick={() => field.current?.focus()}>Find a tool</Button>
          <FileButtons files={files("audit")} />
          <Button onClick={() => go("audit")}>Audit log</Button>
        </>
      } />
      <AutonomyCard compact tools={d.data?.rules} toolsErr={d.error} retryTools={d.reload} />
      <div className="mb-4">
        <button type="button" aria-expanded={jobsOpen} aria-controls={jobsPanel} className="flex min-h-11 w-full items-center justify-between gap-3 rounded-lg border border-border px-4 text-left text-sm font-medium"
          onClick={() => showJobs(!jobsOpen)}>
          Internal tasks and approvals <span aria-hidden="true">{jobsOpen ? "−" : "+"}</span>
        </button>
        <div id={jobsPanel}>{jobsOpen && <Automation />}</div>
      </div>
      <Card>
        <CardHeader title="Per tool" subtitle="Choose when each tool needs your approval." />
        <div className="flex items-center gap-3">
          <input ref={field} type="search" aria-label="Filter tools" placeholder="Filter tools or actions"
            className={cn(input, "min-w-0 min-h-11 scroll-mt-28 text-base md:text-sm")} value={filter} onChange={e => setFilter(e.target.value)} />
          {filter && <button type="button" className="min-h-11 text-sm underline" onClick={() => {setFilter(""); field.current?.focus();}}>Clear</button>}
        </div>
        {err && <ErrorBox error={err} />}
        {d.error !== undefined ? <ErrorBox error={d.error} onRetry={d.reload} /> : !rows ? <div className="p-5"><Skeleton className="h-64" /></div> : (
          <>
            <p role="status" className="py-3 text-[13px] text-muted-foreground">
              {!rows.length ? "No tools match. Try a different name or action." : `${rows.length} ${rows.length === 1 ? "tool" : "tools"}`}
            </p>
            <TableScroll className="p-1">
              <table className="block w-full text-[13.5px] xl:table xl:table-fixed">
                <thead className="sr-only xl:not-sr-only">
                  <tr className="border-b border-border text-left text-xs text-muted-foreground">
                    <th scope="col" className="w-[22%] py-2 font-medium">Tool</th>
                    <th scope="col" className="w-[18%] font-medium">Status</th>
                    <th scope="col" className="font-medium">Always waits for you</th>
                    <th scope="col" className="w-[205px] font-medium">Rule</th>
                  </tr>
                </thead>
                <tbody className="block divide-y divide-border xl:table-row-group">{rows.map(r => (
                  <tr key={r.id} className="grid min-w-0 grid-cols-[minmax(0,1fr)_auto] items-center gap-2 py-4 xl:table-row">
                    <th scope="row" className="min-w-0 text-left font-medium [overflow-wrap:anywhere] xl:py-3 xl:pr-3">{toolLabel(r.label)}</th>
                    <td className="xl:pr-3">
                      <Badge tone={r.mode === "live" ? "ok" : "neutral"}>{r.mode === "live" ? "Live" : r.mode === "practice" ? "Practice" : "Not connected"}</Badge>
                      {r.standing && <div><Badge tone="warn">Standing OK on</Badge></div>}
                    </td>
                    <td className="col-span-2 text-[13px] text-muted-foreground [overflow-wrap:anywhere] xl:pr-3">
                      {r.gated_ops.length ? <><span className="xl:hidden">Needs approval</span><span className="block">{r.gated_ops.map(approvalAction).join(", ")}</span></> : "No outgoing actions"}
                    </td>
                    <td className="col-span-2 min-w-0 xl:py-3">
                      <select aria-label={`Rule for ${toolLabel(r.label)}`} value={r.rule} disabled={!!pending || d.loading}
                        onChange={e => set(r.id, e.target.value)} className={cn(input, "min-h-11 min-w-0 max-w-full pr-4 text-base disabled:opacity-60 md:text-sm")}>
                        {d.data!.choices.map(c => <option key={c.id} value={c.id} title={c.label}>{ruleLabels[c.id] ?? c.label}</option>)}
                      </select>
                      {pending === r.id && <span role="status" className="text-xs">Saving…</span>}
                    </td>
                  </tr>
                ))}</tbody>
              </table>
            </TableScroll>
          </>
        )}
      </Card>
      <p className="mt-6 text-[12.5px] text-muted-foreground">The audit log shows who changed each rule and when.</p>
    </>
  );
}

/* ------------------------------------------------------------------ Pipeline (lightweight CRM) */
interface Deal { id: string; name: string; company?: string; email?: string; value?: number; currency?: string; stage: string; next_step?: string; due?: string; notes?: string; updated: number }
const money = (v?: number, c = "GBP") => new Intl.NumberFormat("en-GB", { style: "currency", currency: c || "GBP", maximumFractionDigits: 0 }).format(v || 0);
export function Pipeline(_: P) {
  const d = useAsync(() => api<{ deals: Deal[]; stages: { id: string; label: string }[]; summary: { status: string; open?: number; open_value?: number; won_value_30d?: number; stale?: number } }>(`${O}/deals`));
  const [f, setF] = React.useState({ name: "", company: "", value: "", next_step: "", due: "" }); const [err, setErr] = React.useState("");
  if (d.error !== undefined) return <ErrorBox error={d.error} />;
  const add = async () => { setErr(""); try { await api(`${O}/deals`, { ...f, value: Number(f.value || 0) }); setF({ name: "", company: "", value: "", next_step: "", due: "" }); d.reload(); } catch (e) { setErr(errText(e)); } };
  const move = async (id: string, stage: string) => { await send("PATCH", `${O}/deals/${id}`, { stage }); d.reload(); };
  const del = async (id: string) => { await send("DELETE", `${O}/deals/${id}`); d.reload(); };
  // G19: "Draft follow-up" writes ONE draft into the approval queue (nothing is sent) and says where it is
  const [drafted, setDrafted] = React.useState<Record<string, { ok: boolean; msg: string }>>({});
  const [drafting, setDrafting] = React.useState("");
  const draft = async (id: string) => {
    setDrafting(id);
    try { const r = await api<{ ok: boolean; message: string }>("/api/inbox/draft", { deal_id: id }); setDrafted((m) => ({ ...m, [id]: { ok: r.ok !== false, msg: r.message } })); }
    catch (e) { setDrafted((m) => ({ ...m, [id]: { ok: false, msg: errText(e) } })); }
    finally { setDrafting(""); }
  };
  const s = d.data?.summary;
  return (
    <>
      <PageHeader title="Pipeline" subtitle="A simple deal board for your calls and proposals. Follow-ups are drafted for your approval; nothing is sent." actions={<FileButtons files={files("pipeline")} />} />
      {!d.data ? <Skeleton className="h-64" /> : <div className="grid gap-10">
        {s?.status === "ok" && <div className="grid grid-cols-2 gap-8 sm:grid-cols-4"><Stat label="Open deals" value={s.open ?? 0} /><Stat label="Open value" value={money(s.open_value)} /><Stat label="Won, last 30 days" value={money(s.won_value_30d)} tone="ok" /><Stat label="Quiet 7+ days" value={s.stale ?? 0} tone={s.stale ? "warn" : undefined} /></div>}
        <Card>
          <CardHeader title="Add a deal" />
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-[1.2fr_1fr_0.7fr_1.4fr_0.9fr_auto]">
            <input className={input} placeholder="Name" aria-label="Name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
            <input className={input} placeholder="Company" aria-label="Company" value={f.company} onChange={(e) => setF({ ...f, company: e.target.value })} />
            <input className={input} placeholder={`Value ${sym()}`.trim()} aria-label="Value" inputMode="decimal" value={f.value} onChange={(e) => setF({ ...f, value: e.target.value })} />
            <input className={input} placeholder="Next step" aria-label="Next step" value={f.next_step} onChange={(e) => setF({ ...f, next_step: e.target.value })} />
            <input className={input} type="date" aria-label="Follow-up date" value={f.due} onChange={(e) => setF({ ...f, due: e.target.value })} />
            <Button onClick={add} disabled={!f.name.trim()}><Plus size={14} /> Add</Button>
          </div>
          {err && <p className="mt-2 text-[12.5px] text-bad">{err}</p>}
        </Card>
        {!d.data.deals.length ? <Empty title="No deals yet" hint="Add your first deal above. Booked calls and proposals you're chasing belong here." /> : (
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 md:grid-cols-3 xl:grid-cols-6" data-testid="pipeline-board">
            {d.data.stages.map((st) => { const ds = d.data!.deals.filter((x) => x.stage === st.id); return (
              <div key={st.id} className="min-w-0"><p className={cn(eyebrow, "mb-2 flex justify-between text-muted-foreground")}><span>{st.label}</span><span>{ds.length}</span></p>
                <ul className="grid gap-2">{ds.map((x) => (
                  <li key={x.id} className="rounded-[12px] bg-card px-3 py-2.5 text-[13px] ring-1 ring-border">
                    <div className="flex items-start gap-2"><p className="min-w-0 flex-1 truncate font-medium">{x.name}</p><button aria-label={`Delete ${x.name}`} onClick={() => del(x.id)} className="text-muted-foreground hover:text-bad"><Trash2 size={13} /></button></div>
                    {x.company ? <p className="truncate text-[12px] text-muted-foreground">{x.company}</p> : null}
                    <p className="font-display mt-1 text-[18px] leading-none tabular-nums">{money(x.value, x.currency)}</p>
                    {x.next_step ? <p className="mt-1 text-[12px] text-muted-foreground">Next: {x.next_step}{x.due ? ` · ${x.due}` : ""}</p> : null}
                    <div className="mt-2 flex flex-wrap items-center gap-2"><select aria-label="Stage" value={x.stage} onChange={(e) => move(x.id, e.target.value)} className="h-7 min-w-0 flex-1 rounded-[8px] bg-background px-1.5 text-[12px] ring-1 ring-border">{d.data!.stages.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}</select>
                      {!["won", "lost"].includes(x.stage) && <button className="text-[12px] font-medium text-signal disabled:opacity-60" disabled={drafting === x.id} onClick={() => draft(x.id)}>{drafting === x.id ? "Drafting…" : DRAFT_FOLLOWUP}</button>}</div>
                    {drafted[x.id] ? <p className={cn("mt-1.5 text-[12px]", drafted[x.id].ok ? "text-muted-foreground" : "text-bad")} role="status">{drafted[x.id].msg}{drafted[x.id].ok ? <> <a href="#/queue" className="font-medium text-signal hover:underline">Open the approval queue</a></> : null}</p> : null}
                  </li>))}</ul></div>); })}
          </div>)}
      </div>}
    </>
  );
}

/* ------------------------------------------------------------------ Finance (Stripe, read-only) */
interface Fin { status: string; note?: string; source?: string; livemode?: boolean; balance?: { currency: string; available: string }[]; revenue_30d_label?: string; revenue_prev_label?: string; payments_30d?: number; refunds_30d?: number; mrr_label?: string; active_subscriptions?: number; moved?: string[]; missing?: string[] }
export function Finance({ go }: P) {
  const [n, setN] = React.useState(0);
  const d = useAsync(() => api<Fin>(`${O}/finance${n ? "?refresh=1" : ""}`), [n]);
  if (d.error !== undefined) return <ErrorBox error={d.error} />;
  const f = d.data;
  return (
    <>
      <PageHeader title="Finance" subtitle="Revenue, recurring income and balance straight from Stripe, read-only. No Stripe, no numbers: never estimates." actions={f?.status === "ok" ? <Button onClick={() => setN(n + 1)}>Refresh</Button> : undefined} />
      {!f ? <Skeleton className="h-48" /> : f.status !== "ok" ? (
        <Card><Empty title={f.status === "practice" ? "Stripe is in practice mode" : "Connect Stripe to see your money"} hint={f.note} /><div className="flex justify-center pb-6"><Button variant="primary" onClick={() => go("actions")}>Connect Stripe</Button></div></Card>
      ) : <div className="grid gap-10">
        {!f.livemode && <div role="note" className="border-l-2 border-warn py-1 pl-4 text-[13px]"><span className="font-medium text-warn">Stripe test mode.</span> <span className="text-muted-foreground">These are test payments, not real money.</span></div>}
        <div className="grid grid-cols-2 gap-8 sm:grid-cols-4">
          <Stat label="Revenue, last 30 days" value={f.revenue_30d_label ?? "n/a"} />
          <Stat label="Previous 30 days" value={f.revenue_prev_label ?? "n/a"} />
          <Stat label={`Recurring (MRR)${f.active_subscriptions != null ? ` · ${f.active_subscriptions} active` : ""}`} value={f.mrr_label ?? "n/a"} />
          <Stat label="Available balance" value={f.balance?.map((b) => b.available).join(" · ") || "n/a"} />
        </div>
        {f.moved?.length ? <p className="text-[14px]">{f.moved.join(" ")}</p> : null}
        <p className="text-[12.5px] text-muted-foreground">{f.payments_30d ?? 0} successful payments in 30 days. Source: {f.source}. {f.note ?? ""}</p>
      </div>}
    </>
  );
}

/* ------------------------------------------------------------------ Workspace data: wipe / delete */
interface WS { enabled: boolean; client: boolean; wipe_phrase: string; delete_phrase: string; rows: number; tables: Record<string, number>; keeps: string; note: string; pending_delete?: Pending | null }
export function WorkspaceData({ me }: P) {
  const d = useAsync(() => api<WS>(`${O}/workspace-data`));
  const [w, setW] = React.useState(""); const [x, setX] = React.useState(""); const [msg, setMsg] = React.useState(""); const [err, setErr] = React.useState(""); const [busy, setBusy] = React.useState(false);
  if (d.error !== undefined) return <ErrorBox error={d.error} />;
  const s = d.data;
  const wipe = async () => { setBusy(true); setErr(""); try { const r = await api<{ message: string }>(`${O}/workspace-data/wipe`, { confirm: w }); setMsg(r.message); setW(""); d.reload(); } catch (e) { setErr(errText(e)); } finally { setBusy(false); } };
  const del = async () => { setBusy(true); setErr(""); try { const r = await api<{ code: string; message?: string }>(`${O}/workspace-data/delete-account`, { confirm: x }); setMsg(r.message ?? DATA_COPY.deleteDone(r.code)); setX(""); d.reload(); } catch (e) { setErr(errText(e)); } finally { setBusy(false); } };
  return (
    <>
      <PageHeader title="Workspace data" subtitle="Download your data, wipe the workspace to start fresh, or request deletion of the account. Wiping and deleting ask you to type a phrase so nothing happens by accident." />
      {!s ? <Skeleton className="h-48" /> : <div className="grid gap-10">
        {msg && <div role="status" className="flex items-center gap-2 border-l-2 border-ok py-1 pl-4 text-[13.5px] text-ok"><Check size={15} /> {msg}</div>}
        {err && <ErrorBox error={err} />}
        {s.note && !s.client && <p className="text-[13.5px] text-muted-foreground">{s.note}</p>}
        {!s.client && me?.user.role === "owner" && !me?.user.demo && <DeletionQueue />}
        {s.client && <>
          <Card>
            <CardHeader title={DATA_COPY.exportTitle} subtitle={`${DATA_COPY.exportBody} The workspace owner can download it once an hour.`} />
            {me?.user.role === "owner"
              ? <a data-testid="download-my-data" href="/api/office/workspace-data/export" download className="inline-flex h-9 w-fit items-center justify-center rounded-[10px] px-3 text-[14px] font-medium ring-1 ring-border hover:bg-muted">{DATA_COPY.exportTitle}</a>
              : <p className="text-[13.5px] text-muted-foreground">Ask the workspace owner to download it.</p>}
          </Card>
          <Card>
            <CardHeader title="Wipe workspace" subtitle={`Clears your chats, builds, pages, leads, deals, memory and playbooks (${s.rows ? `${s.rows.toLocaleString()} item${s.rows === 1 ? "" : "s"} now` : "no items to clear yet"}). ${s.keeps}`} />
            {/* QA audit D34: when wiping is not switched on there is no box and no button, only the sentence that says how to ask for one */}
            {s.enabled
              ? <div className="flex flex-wrap items-center gap-2"><input className={cn(input, "max-w-xs")} placeholder={`Type ${s.wipe_phrase}`} aria-label="Type the phrase to confirm the wipe" value={w} onChange={(e) => setW(e.target.value)} /><Button variant="danger" onClick={wipe} disabled={busy || w.trim().toUpperCase() !== s.wipe_phrase}>Wipe workspace</Button></div>
              : <p className="text-[13.5px] text-muted-foreground">{s.note || "You can't wipe the workspace yourself yet. Ask support for a wipe and it's done for you within 30 days."}</p>}
          </Card>
          <Card>
            <CardHeader title="Delete account" subtitle={`${DATA_COPY.deleteBody} Billing stops with it.`} />
            {s.pending_delete ? <PendingDelete p={s.pending_delete} onDone={(m) => { setMsg(m); d.reload(); }} /> :
            <div className="flex flex-wrap items-center gap-2"><input className={cn(input, "max-w-xs")} placeholder={`Type ${s.delete_phrase}`} aria-label={DATA_COPY.deleteAria} value={x} onChange={(e) => setX(e.target.value)} /><Button variant="danger" onClick={del} disabled={busy || x.trim().toUpperCase() !== s.delete_phrase}>{DATA_COPY.deleteButton}</Button></div>}
          </Card>
        </>}
      </div>}
    </>
  );
}

/* ------------------------------------------------------------------ Tools (built mini-apps) */
interface Login { mode: "off" | "invite" | "open"; users: { name: string; email: string; self: boolean }[] }
interface SiteRow { slug: string; kind: string; title: string; url: string; submissions?: number; zip: string; pages: { key: string; url: string; label: string }[]; login?: Login }
const MODES: [Login["mode"], string][] = [["off", "Anyone with the link"], ["invite", "Only people I add"], ["open", "Anyone, after they create a login"]];
/* Optional sign-in for one mini-app (operator_ai/app_logins.py). Access codes are shown once, here, and never emailed. */
function ToolAccess({ slug, initial }: { slug: string; initial?: Login }) {
  const [st, setSt] = React.useState<Login>(initial ?? { mode: "off", users: [] });
  const [name, setName] = React.useState("");
  const [code, setCode] = React.useState<{ name: string; code: string } | null>(null);
  const [err, setErr] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const post = async (body: object, who?: string) => {
    setBusy(true); setErr("");
    try { const r = await api<Login & { code?: string }>(`${ASK_API}/sites/${slug}/access`, body); setSt({ mode: r.mode, users: r.users }); if (r.code && who) { setCode({ name: who, code: r.code }); setName(""); } }
    catch (e) { setErr(errText(e)); } finally { setBusy(false); }
  };
  return (
    <div className="mt-3 w-full rounded-[12px] bg-muted/40 p-3 text-[13px]">
      <label className="flex flex-wrap items-center gap-2"><span className="text-muted-foreground">Who can use it</span>
        <select aria-label="Who can use it" value={st.mode} disabled={busy} onChange={(e) => post({ mode: e.target.value })} className="h-8 rounded-[8px] bg-card px-2 ring-1 ring-border">
          {MODES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
      {st.mode !== "off" && <>
        <p className="mt-2 text-muted-foreground">{st.mode === "invite" ? "Add each person; they sign in with their name and the code shown once below. You share it yourself." : "People create their own login on the app. Each person sees only their own entries; you see all of them."} Sign-in page: <a className="underline" href={`/s/${slug}/login`} target="_blank" rel="noreferrer">/s/{slug}/login</a></p>
        {st.mode === "invite" && <form className="mt-2 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (name.trim()) post({ add: { name } }, name.trim()); }}>
          <input aria-label="Person's name" className={input} placeholder="Their name, e.g. Sam Patel" value={name} onChange={(e) => setName(e.target.value)} />
          <Button type="submit" disabled={busy || name.trim().length < 2}><Plus size={14} /> Add</Button></form>}
        {code && <p role="status" className="mt-2 rounded-[8px] bg-card p-2 ring-1 ring-border">Code for <b>{code.name}</b>: <code className="font-mono">{code.code}</code> <span className="text-muted-foreground">(shown only now; copy it and send it to them yourself)</span></p>}
        {st.users.length ? <ul className="mt-2 flex flex-wrap gap-2">{st.users.map((u) => <li key={u.name} className="inline-flex items-center gap-1 rounded-full bg-card px-2.5 py-1 ring-1 ring-border">{u.name}{u.self ? <span className="text-muted-foreground"> · signed up</span> : null}
          <button aria-label={`Remove ${u.name}`} onClick={() => post({ remove: u.name })} className="text-muted-foreground hover:text-foreground"><X size={12} /></button></li>)}</ul>
          : <p className="mt-2 text-muted-foreground">No one has a login yet.</p>}
      </>}
      {err && <p role="alert" className="mt-2 text-destructive">{err}</p>}
    </div>
  );
}
const IDEAS = [`Build me an ROI calculator for my coaching offer at ${example("3000")}`, "Make me a lead quiz for my audience", "Build an ad budget planner", "Make a client intake form", "Build a weekly KPI tracker", "Make a launch checklist: offer, page, ads, emails, follow-up"];
export function Tools(_: P) {
  const d = useAsync(() => api<{ sites: SiteRow[] }>(`${ASK_API}/sites`));
  if (d.error !== undefined) return <ErrorBox error={d.error} />;
  const tools = (d.data?.sites ?? []).filter((s) => s.kind === "tool");
  return (
    <>
      <PageHeader title="Tools" subtitle="Ask for a calculator, quiz, checklist, intake form or tracker and get a working mini-app on its own live link, with every entry saved here. Download HTML gives you your own copy; its form keeps saving entries to this workspace." />
      <Card><CardHeader title="Build one" subtitle="Tap an idea or describe your own in the AI chat." />
        <div className="flex flex-wrap gap-2">{IDEAS.map((t) => <button key={t} onClick={() => ask(t)} className="rounded-full bg-card px-3.5 py-1.5 text-[13px] ring-1 ring-border hover:ring-foreground/30">{t}</button>)}</div></Card>
      <Card className="mt-10"><CardHeader title="Your tools" />
        {!d.data ? <Skeleton className="h-32" /> : !tools.length ? <Empty title="No tools yet" hint="Built tools appear here with their link and any entries." /> : <ul className="divide-y divide-border">{tools.map((t) => (
          <li key={t.slug} className="flex flex-wrap items-center gap-3 py-3 text-[13.5px]"><span className="min-w-0 flex-1 truncate font-medium">{t.title}</span>{t.submissions ? <Badge tone="ok">{t.submissions} {t.submissions === 1 ? "entry" : "entries"}</Badge> : null}
            <a href={t.pages[0]?.url ?? t.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 font-medium underline underline-offset-2"><ExternalLink size={13} /> Open</a><a href={t.zip} download className="text-muted-foreground underline underline-offset-2" title="Your own copy: the form keeps saving entries to this workspace">Download HTML</a>
            <ToolAccess slug={t.slug} initial={t.login} /></li>))}</ul>}
      </Card>
    </>
  );
}

/* ------------------------------------------------------------------ Board pack (monthly investor update, facts only, never sent) */
interface Board { empty: boolean; month?: string; subject?: string; markdown?: string; demo?: boolean; files?: { fmt: string; url: string }[]; price: { credits: number; label: string } }
export function BoardPack(_: P) {
  const d = useAsync(() => api<Board>(`${O}/board-pack`));
  const [busy, setBusy] = React.useState(false); const [err, setErr] = React.useState("");
  const [Md, setMd] = React.useState<React.ComponentType<{ text: string; className?: string }> | null>(null);
  React.useEffect(() => { import("@/components/agent").then((m) => setMd(() => m.Md)); }, []);
  if (d.error !== undefined) return <ErrorBox error={d.error} />;
  const b = d.data;
  // A-02: viewing is free; writing one is priced on the button and charged once per tap (idempotency key)
  const gen = async () => { setBusy(true); setErr(""); try { await api(`${O}/board-pack/generate`, { idempotency_key: `bp-${Date.now()}-${Math.random().toString(36).slice(2, 8)}` }); d.reload(); } catch (e) { setErr(errText(e)); } finally { setBusy(false); } };
  const genBtn = b ? <Button variant={b.empty ? "primary" : undefined} onClick={gen} disabled={busy}>{busy ? "Writing…" : b.empty ? b.price.label : b.price.label.replace("Generate", "Rewrite")}</Button> : null;
  return (
    <>
      <PageHeader title="Board pack" subtitle="Your monthly investor or partner update, written only from this workspace's numbers. Gaps are marked [add] for you to fill. Nothing is sent." actions={b ? <div className="flex flex-wrap gap-2">{!b.empty && b.files && <FileButtons files={b.files} />}{genBtn}</div> : undefined} />
      {err && <p className="mb-3 text-[12.5px] text-bad">{err}</p>}
      {!b ? <Skeleton className="h-72" /> : b.empty ? <Empty title="No board pack yet" hint={`Opening this page is free. ${b.price.label} writes this month's pack from your own numbers.`} /> : <Card>
        {b.demo && <Badge>DEMO data</Badge>}
        <p className={cn(eyebrow, "mt-2 text-muted-foreground")}>Subject</p><p className="mb-4 text-[15px] font-medium">{b.subject}</p>
        {Md ? <Md text={b.markdown ?? ""} className="text-[14px]" /> : <pre className="whitespace-pre-wrap text-[13.5px]">{b.markdown}</pre>}
        <div className="mt-6 flex flex-wrap gap-2"><Button variant="primary" onClick={() => ask("Make my board pack shorter and punchier")}><Sparkles size={14} /> Improve in chat</Button><Button onClick={() => ask("Every 1st of the month at 9am write my investor update")}>Do this monthly</Button></div>
      </Card>}
    </>
  );
}

/* ------------------------------------------------------------------ Team directory: who owns what, who's off */
interface Off { from: string; to: string; note?: string }
interface Person { name: string; username?: string; app_role?: string; title?: string; owns?: string; email?: string; off: Off[]; off_today: boolean; off_this_week: Off[] }
export function Directory({ me }: P) {
  const d = useAsync(() => api<{ people: Person[] }>(`${O}/team-directory`));
  const owner = me.user.role === "owner";
  const [f, setF] = React.useState({ name: "", title: "", owns: "" }); const [o, setO] = React.useState({ name: "", from: "", to: "" }); const [err, setErr] = React.useState("");
  if (d.error !== undefined) return <ErrorBox error={d.error} />;
  const post = async (body: Record<string, unknown>) => { setErr(""); try { await api(`${O}/team-directory`, body); d.reload(); return true; } catch (e) { setErr(errText(e)); return false; } };
  const ppl = d.data?.people ?? [];
  const away = ppl.filter((p) => p.off_this_week.length);
  return (
    <>
      <PageHeader title="Team directory" subtitle="Who's who, what each person owns and who's off. Ask in chat too: “who's off this week?” or “Sam is off next Friday”." />
      {!d.data ? <Skeleton className="h-64" /> : <div className="grid gap-10">
        <div className="grid grid-cols-2 gap-8 sm:grid-cols-3"><Stat label="People" value={ppl.length} /><Stat label="Off today" value={ppl.filter((p) => p.off_today).length} tone={ppl.some((p) => p.off_today) ? "warn" : undefined} /><Stat label="Away this week" value={away.length} /></div>
        {owner && <Card>
          <CardHeader title="Add or update a person" />
          <div className="grid gap-2 sm:grid-cols-[1fr_1fr_1.4fr_auto]">
            <input className={input} placeholder="Name" aria-label="Name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
            <input className={input} placeholder="Role, e.g. Setter" aria-label="Role" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} />
            <input className={input} placeholder="Owns, e.g. Instagram DMs" aria-label="Owns" value={f.owns} onChange={(e) => setF({ ...f, owns: e.target.value })} />
            <Button onClick={async () => { if (await post({ action: "upsert", ...f })) setF({ name: "", title: "", owns: "" }); }} disabled={f.name.trim().length < 2}><Plus size={14} /> Save</Button>
          </div>
          <CardHeader title="Log time off" />
          <div className="grid gap-2 sm:grid-cols-[1fr_0.8fr_0.8fr_auto]">
            <select className={input} aria-label="Person" value={o.name} onChange={(e) => setO({ ...o, name: e.target.value })}><option value="">Choose a person</option>{ppl.map((p) => <option key={p.name} value={p.name}>{p.name}</option>)}</select>
            <input className={input} type="date" aria-label="First day off" value={o.from} onChange={(e) => setO({ ...o, from: e.target.value })} />
            <input className={input} type="date" aria-label="Last day off" value={o.to} onChange={(e) => setO({ ...o, to: e.target.value })} />
            <Button onClick={async () => { if (await post({ action: "off", ...o, to: o.to || o.from })) setO({ name: "", from: "", to: "" }); }} disabled={!o.name || !o.from}>Log</Button>
          </div>
          {err && <p className="mt-2 text-[12.5px] text-bad">{err}</p>}
        </Card>}
        {!ppl.length ? <Empty title="No one here yet" hint="Add people above or say “add Sam Patel to my team directory as setter, handles DMs” in chat. Invite logins on the Team page." /> : (
          <ul className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">{ppl.map((p) => (
            <li key={p.name} className="rounded-[12px] bg-card px-4 py-3 text-[13.5px] ring-1 ring-border">
              <div className="flex items-start gap-2"><p className="min-w-0 flex-1 truncate font-medium">{p.name}</p>
                {p.off_today ? <Badge>Off today</Badge> : null}
                {owner && !p.username && <button aria-label={`Remove ${p.name}`} onClick={() => post({ action: "remove", name: p.name })} className="text-muted-foreground hover:text-bad"><Trash2 size={13} /></button>}</div>
              <p className="text-[12.5px] text-muted-foreground">{p.title || (p.app_role ? `${p.app_role} login` : "No role set")}</p>
              {p.owns ? <p className="mt-1 text-[12.5px]">Owns: {p.owns}</p> : null}
              {p.off.map((x) => <p key={x.from + x.to} className="mt-1 flex items-center gap-2 text-[12px] text-warn">Off {x.from}{x.to !== x.from ? ` to ${x.to}` : ""}{owner && <button aria-label="Clear time off" className="text-muted-foreground hover:text-bad" onClick={() => post({ action: "clear_off", name: p.name, from: x.from, to: x.to })}><X size={12} /></button>}</p>)}
            </li>))}</ul>)}
      </div>}
    </>
  );
}
