/* Beyond parity (SPEC §14): 13 owner features on Junior's real data. Real owner only (never the pitch demo, screenshots or students).
   Rules only at AI budget 0; anything that needs a model says "needs AI budget". Drafts go to the approval queue; nothing is sent. */
import * as React from "react";
import { api, fileToB64, when, type Me } from "@/lib/api";
import { n } from "@/lib/format";
import { cn } from "@/lib/utils";
import { Badge, Button, Card, CardHeader, Empty, ErrorBox, LiveBadge, PageHeader, Skeleton, Stat, useAsync } from "@/components/ui";
import { Field, Input, Select, TextArea } from "@/components/form";

const FEATURES: [string, string, string][] = [
  ["roast", "Review-doc roast", "Score a doc against the copy rules, fix, resubmit, see what improved."],
  ["openers", "DM opener lab", "Reply rate by opener type, version and length, from your send log."],
  ["funnel", "Weekly funnel", "Every stage, week by week, with the leak."],
  ["ladder", "Booking-to-show ladder", "Show-up reminders for booked calls, as drafts."],
  ["skool", "Skool engine", "This week's Skool posts for you to post."],
  ["rehearsal", "Webinar rehearsal", "Pace, fillers and structure from a rehearsal."],
  ["goal", "Revenue-goal calculator", "From a monthly goal back to sends a day."],
  ["drills", "Objection drills", "Spaced practice on objections."],
  ["league", "Setter league", "Points per sender, first 5 sends a day only."],
  ["star", "Retention Star", "Community health in five checks."],
  ["digest", "Weekly digest", "One summary, to the approval queue only."],
  ["provenance", "Provenance and licences", "What the knowledge base holds and under which label."],
  ["links", "Caption deep links", "Find a caption passage and open the video at that second."],
];
const AiNote = ({ s }: { s?: { status: string; reason: string } }) => s ? <p className="mt-3 text-[12px] text-muted-foreground"><Badge className="mr-1.5">{s.status}</Badge>{s.reason}</p> : null;
const Flags = ({ g }: { g?: { blocked: boolean; flags: { rule: string; match: string }[] } }) => !g || !g.flags.length ? null :
  <p className={cn("mt-1 text-[11.5px]", g.blocked ? "text-bad" : "text-warn")}>{g.blocked ? "Held by copy rules: " : "Check: "}{g.flags.map((f) => `${f.rule} ("${f.match}")`).join("; ")}</p>;
const pct = (v: number | null | undefined) => (v == null ? "–" : `${v}%`);

export default function Beyond(_: { me: Me; go: (k: string) => void }) {
  const [tab, setTab] = React.useState(() => new URLSearchParams(location.hash.split("?")[1] ?? "").get("f") ?? "roast");
  const cur = FEATURES.find((f) => f[0] === tab) ?? FEATURES[0];
  return (
    <>
      <PageHeader title="Growth lab" subtitle="Thirteen tools beyond the original spec, on your own data: lead tracker, send log, Skool log, your calls and your knowledge base. Rules only; drafts wait in the approval queue." actions={<LiveBadge />} />
      <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-[220px_minmax(0,1fr)]">
        <nav aria-label="Growth lab tools" className="flex gap-1 overflow-x-auto border-b border-rule pb-2 lg:border-b-0 lg:border-r lg:pr-3 lg:pb-0 lg:sticky lg:top-6 lg:grid lg:gap-0.5">
          {FEATURES.map(([k, l], i) => (
            <button key={k} onClick={() => setTab(k)} aria-current={k === cur[0] ? "page" : undefined}
              className={cn("flex items-center gap-2 rounded-[10px] px-2.5 py-1.5 text-left text-[13px] whitespace-nowrap outline-none focus-visible:ring-2 focus-visible:ring-ring",
                k === cur[0] ? "bg-[var(--color-bg-secondary)] font-medium text-foreground ring-1 ring-border" : "text-muted-foreground hover:text-foreground")}>
              <span className="w-4 text-right text-[11px] tabular-nums text-muted-foreground">{i + 1}</span>{l}</button>))}
        </nav>
        <div className="grid min-w-0 gap-4">
          <p className="text-[12.5px] text-muted-foreground"><span className="font-medium text-foreground">{cur[1]}. </span>{cur[2]}</p>
          {cur[0] === "roast" && <Roast />}{cur[0] === "openers" && <Openers />}{cur[0] === "funnel" && <Funnel />}{cur[0] === "ladder" && <Ladder />}
          {cur[0] === "skool" && <Skool />}{cur[0] === "rehearsal" && <Rehearsal />}{cur[0] === "goal" && <Goal />}{cur[0] === "drills" && <Drills />}
          {cur[0] === "league" && <League />}{cur[0] === "star" && <Star />}{cur[0] === "digest" && <Digest />}{cur[0] === "provenance" && <Provenance />}{cur[0] === "links" && <Links />}
        </div>
      </div>
    </>
  );
}

function useAction<T>() {
  const [res, setRes] = React.useState<T | null>(null); const [err, setErr] = React.useState<unknown>(); const [busy, setBusy] = React.useState(false);
  const run = async (f: () => Promise<T>) => { setErr(undefined); setBusy(true); try { setRes(await f()); } catch (e) { setErr(e); } finally { setBusy(false); } };
  return { res, err, busy, run, setRes };
}

interface RoastOut { title: string; version: number; score: number; issues: { rule: string; label: string; quote: string; weight: number }[]; top_fix: string | null; delta: { score_change: number; fixed: string[]; new: string[]; from_version: number } | null; history: { version: number; score: number; created: number }[]; rewrite: { status: string; reason: string }; words: number }
function Roast() {
  const docs = useAsync(() => api<{ strategy: { name: string; kb: number }[]; history: { title: string; v: number }[] }>("/api/beyond/roast/docs"), []);
  const [title, setTitle] = React.useState(""); const [text, setText] = React.useState(""); const [doc, setDoc] = React.useState("");
  const a = useAction<RoastOut>();
  const go = () => a.run(() => api<RoastOut>("/api/beyond/roast", doc && !text ? { doc, title: title || doc } : { text, title: title || "Untitled" }));
  return (
    <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
      <Card>
        <CardHeader title="Document" subtitle="Paste it, or pick one of your strategy docs. Same title = next version, so you can see what the fix changed." />
        <div className="grid gap-3">
          <Field label="Title"><Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Offer page v1" /></Field>
          <Field label="From your strategy folder (read-only)"><Select value={doc} onChange={(e) => { setDoc(e.target.value); setText(""); }}><option value="">Paste instead</option>{(docs.data?.strategy ?? []).map((d) => <option key={d.name} value={d.name}>{d.name} ({d.kb} KB)</option>)}</Select></Field>
          {!doc && <Field label="Text"><TextArea rows={10} value={text} onChange={(e) => setText(e.target.value)} /></Field>}
          <div><Button variant="primary" size="sm" onClick={go} disabled={a.busy || (!doc && text.trim().length < 40)}>{a.busy ? "Roasting…" : "Roast it"}</Button></div>
          {a.err !== undefined && <ErrorBox error={a.err} />}
        </div>
      </Card>
      {!a.res ? <Card><Empty title="Nothing roasted yet" hint="Every issue names the rule it breaks; the score only moves when you fix the text." /></Card> : (
        <Card>
          <CardHeader title={`${a.res.title} · v${a.res.version}`} subtitle={`${n(a.res.words)} words${a.res.top_fix ? ` · fix first: ${a.res.top_fix}` : ""}`} actions={<Badge tone={a.res.score >= 80 ? "ok" : a.res.score >= 50 ? "warn" : "bad"}>{a.res.score}/100</Badge>} />
          {a.res.delta && <p className="mb-3 text-[12.5px]"><span className={a.res.delta.score_change >= 0 ? "text-ok" : "text-bad"}>{a.res.delta.score_change >= 0 ? "+" : ""}{a.res.delta.score_change} since v{a.res.delta.from_version}</span>{a.res.delta.fixed.length ? ` · fixed: ${a.res.delta.fixed.join(", ")}` : ""}{a.res.delta.new.length ? ` · new: ${a.res.delta.new.join(", ")}` : ""}</p>}
          {!a.res.issues.length ? <p className="text-[13px] text-ok">No rule broken.</p> : <ul className="grid gap-2">{a.res.issues.map((i, k) => (
            <li key={k} className="border-l-2 border-[var(--warn)] pl-2.5 text-[13px]"><span className="font-medium">{i.label}</span> <span className="text-[11.5px] text-muted-foreground">-{i.weight}</span>{i.quote && <span className="block text-[12px] text-muted-foreground">"{i.quote}"</span>}</li>))}</ul>}
          {a.res.history.length > 1 && <p className="mt-3 text-[12px] text-muted-foreground">Versions: {a.res.history.map((h) => `v${h.version} ${h.score}`).join(" → ")}</p>}
          <AiNote s={a.res.rewrite} />
        </Card>)}
    </div>
  );
}

interface OpRow { dimension: string; value: string; sent: number; replied: number; quality: number; booked: number; reply_rate: number; ci95: [number | null, number | null]; enough_data: boolean }
function Openers() {
  const d = useAsync(() => api<{ rows: OpRow[]; best: OpRow | null; sent: number; note: string; next_test: string }>("/api/beyond/openers"), []);
  if (d.error) return <ErrorBox error={d.error} />; if (!d.data) return <Skeleton className="h-64" />;
  const dims: [string, string][] = [["type", "By opener type"], ["version", "By outreach version"], ["length", "By length"]];
  return (
    <>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3">
        <Card className="p-4"><Stat label="Sends with a first DM" value={n(d.data.sent)} /></Card>
        <Card className="p-4"><Stat label="Best opener type (10+ sends)" value={d.data.best ? `${d.data.best.value.replace(/_/g, " ")} ${d.data.best.reply_rate}%` : "not yet"} tone={d.data.best ? "ok" : undefined} /></Card>
        <Card className="p-4 col-span-2 md:col-span-1"><p className="text-[12px] text-muted-foreground">Next test</p><p className="mt-1 text-[13px]">{d.data.next_test}</p></Card>
      </div>
      {dims.map(([k, l]) => { const rows = d.data!.rows.filter((r) => r.dimension === k); return (
        <Card key={k}><CardHeader title={l} subtitle={k === "type" ? d.data!.note : undefined} />
          <div className="overflow-x-auto"><table className="w-full min-w-[520px] text-[13px]"><thead><tr className="text-left text-[11.5px] text-muted-foreground"><th className="py-2 font-medium">Group</th>{["Sent", "Replies", "Reply rate", "95% range", "Booked"].map((h) => <th key={h} className="py-2 text-right font-medium">{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-border">{rows.map((r) => <tr key={r.value} className={cn(!r.enough_data && "text-muted-foreground")}><td className="py-2">{r.value.replace(/_/g, " ")}{!r.enough_data && <span className="ml-1.5 text-[11px]">(under 10)</span>}</td>
              <td className="text-right tabular-nums">{n(r.sent)}</td><td className="text-right tabular-nums">{n(r.replied)}</td><td className="text-right tabular-nums">{pct(r.reply_rate)}</td><td className="text-right tabular-nums">{r.ci95[0] == null ? "–" : `${r.ci95[0]}-${r.ci95[1]}%`}</td><td className="text-right tabular-nums">{n(r.booked)}</td></tr>)}</tbody></table></div>
        </Card>); })}
    </>
  );
}

interface FW { week: string; first_dms: number; sends_logged: number; replied: number; quality_conversation: number; link_sent: number; booked: number; showed: number; closed: number; conversion: Record<string, number | null>; leak: string | null; wow: Record<string, number> | null }
function Funnel() {
  const d = useAsync(() => api<{ weeks: FW[]; note: string }>("/api/beyond/funnel"), []);
  if (d.error) return <ErrorBox error={d.error} />; if (!d.data) return <Skeleton className="h-64" />;
  const L: Record<string, string> = { "first_dms->replied": "DM to reply", "replied->quality_conversation": "Reply to conversation", "quality_conversation->link_sent": "Conversation to link", "link_sent->booked": "Link to booked", "booked->showed": "Booked to showed", "showed->closed": "Showed to closed" };
  return (
    <Card><CardHeader title="Week by week" subtitle={d.data.note} />
      {!d.data.weeks.length ? <Empty title="No weeks yet" /> : <div className="overflow-x-auto"><table className="w-full min-w-[720px] text-[13px]">
        <thead><tr className="text-left text-[11.5px] text-muted-foreground"><th className="py-2 font-medium">Week</th>{["First DMs", "Replies", "Convos", "Links", "Booked", "Showed", "Closed"].map((h) => <th key={h} className="py-2 text-right font-medium">{h}</th>)}<th className="py-2 pl-3 font-medium">Leak</th></tr></thead>
        <tbody className="divide-y divide-border">{d.data.weeks.slice().reverse().map((w) => <tr key={w.week}><td className="py-2">{w.week}</td>
          {[w.first_dms, w.replied, w.quality_conversation, w.link_sent, w.booked, w.showed, w.closed].map((v, i) => <td key={i} className="text-right tabular-nums">{n(v)}</td>)}
          <td className="pl-3">{w.leak ? <Badge tone="warn">{L[w.leak] ?? w.leak} {pct(w.conversion[w.leak])}</Badge> : <span className="text-muted-foreground">–</span>}</td></tr>)}</tbody></table></div>}
    </Card>
  );
}

interface LadderOut { booked: { id: string; call_at: string | null; showed: boolean; drafts: { when: string; text: string; guard: { blocked: boolean; flags: { rule: string; match: string }[] } }[]; queued?: number[] }[]; steps: string[]; rule: string; show_rate: number | null }
function Ladder() {
  const d = useAsync(() => api<LadderOut>("/api/beyond/ladder"), []); const a = useAction<LadderOut>();
  if (d.error) return <ErrorBox error={d.error} />; if (!d.data) return <Skeleton className="h-48" />;
  const q = a.res ? a.res.booked.reduce((s, b) => s + (b.queued?.length ?? 0), 0) : null;
  return (
    <Card><CardHeader title="Booked calls" subtitle={d.data.rule} actions={<Button size="sm" onClick={() => a.run(() => api<LadderOut>("/api/beyond/ladder/queue", {}))} disabled={a.busy || !d.data.booked.some((b) => b.drafts.length)}>Draft to approval queue</Button>} />
      {q != null && <p className="mb-2 text-[12.5px] text-ok">{q} drafts in the approval queue. Nothing sent.</p>}
      {a.err !== undefined && <ErrorBox error={a.err} />}
      <p className="mb-3 text-[12px] text-muted-foreground">Steps: {d.data.steps.join(" → ")}</p>
      {!d.data.booked.length ? <Empty title="No booked calls in your tracker yet" hint="When a prospect books, their reminder ladder appears here (anonymous id)." /> :
        <ul className="grid gap-3">{d.data.booked.map((b) => <li key={b.id} className="border-t border-rule py-3"><p className="text-[13px] font-medium">{b.id} <span className="font-normal text-muted-foreground">{b.call_at ?? "time not logged"}{b.showed ? " · showed" : ""}</span></p>
          <ul className="mt-2 grid gap-1.5">{b.drafts.map((x) => <li key={x.when} className="text-[12.5px]"><span className="text-muted-foreground">{x.when}: </span>{x.text}<Flags g={x.guard} /></li>)}</ul></li>)}</ul>}
    </Card>
  );
}

interface SkoolOut { plan: { day: string; type: string; text: string; guard: { blocked: boolean; flags: { rule: string; match: string }[] } }[]; queued: number[]; cadence: number; why: string; trend: { at: string; members: number | null; engagement_pct: number | null }[]; rule: string }
function Skool() {
  const d = useAsync(() => api<SkoolOut>("/api/beyond/skool"), []); const a = useAction<SkoolOut>();
  if (d.error) return <ErrorBox error={d.error} />; if (!d.data) return <Skeleton className="h-48" />;
  return (
    <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,7fr)_minmax(0,4fr)]">
      <Card><CardHeader title={`This week: ${d.data.cadence} posts`} subtitle={`${d.data.why} ${d.data.rule}`} actions={<Button size="sm" onClick={() => a.run(() => api<SkoolOut>("/api/beyond/skool/queue", {}))} disabled={a.busy}>Draft to approval queue</Button>} />
        {a.res && <p className="mb-2 text-[12.5px] text-ok">{a.res.queued.length} drafts in the approval queue. You post them yourself.</p>}
        {a.err !== undefined && <ErrorBox error={a.err} />}
        <ul className="grid gap-2.5">{d.data.plan.map((p) => <li key={p.day} className="grid grid-cols-[44px_minmax(0,1fr)] gap-2 text-[13px]"><span className="text-muted-foreground">{p.day}</span><span><Badge className="mr-1.5">{p.type}</Badge>{p.text}<Flags g={p.guard} /></span></li>)}</ul>
      </Card>
      <Card><CardHeader title="Skool trend" subtitle="Last readings from the level log" />
        <ul className="grid gap-1 text-[12.5px]">{d.data.trend.slice().reverse().map((t) => <li key={t.at} className="flex justify-between gap-2"><span className="text-muted-foreground">{t.at}</span><span className="tabular-nums">{t.members ?? "–"} members · {pct(t.engagement_pct)}</span></li>)}</ul>
      </Card>
    </div>
  );
}

interface Reh { title: string; words: number; minutes: number; wpm: number | null; pace: string; fillers: number; filler_rate_pct: number; checks: { key: string; label: string; pass: boolean }[]; offer_at_pct: number | null; offer_target_pct: number; score: number; delivery_feedback: { status: string; reason: string }; transcribed: string; history: { id: number; title: string; minutes: number; wpm: number; score: number; created: number }[]; guard: { blocked: boolean; flags: { rule: string; match: string }[] } }
function Rehearsal() {
  const [title, setTitle] = React.useState(""); const [text, setText] = React.useState(""); const [mins, setMins] = React.useState(""); const [file, setFile] = React.useState<File | null>(null);
  const a = useAction<Reh>();
  const go = () => a.run(async () => api<Reh>("/api/beyond/rehearsal", file ? { title, audio_b64: await fileToB64(file), audio_name: file.name } : { title, transcript: text, minutes: mins ? Number(mins) : undefined }));
  return (
    <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
      <Card><CardHeader title="Rehearsal" subtitle="Upload a recording (transcribed on this server at low priority, one at a time) or paste the transcript." />
        <div className="grid gap-3">
          <Field label="Title"><Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Workshop run-through 2" /></Field>
          <Field label="Recording"><input type="file" accept="audio/*,video/*,.m4a,.mp3,.wav" onChange={(e) => setFile(e.target.files?.[0] ?? null)} className="text-[12.5px]" /></Field>
          {!file && <><Field label="Or the transcript"><TextArea rows={8} value={text} onChange={(e) => setText(e.target.value)} /></Field>
            <Field label="Length in minutes (for pace)"><Input inputMode="decimal" value={mins} onChange={(e) => setMins(e.target.value)} /></Field></>}
          <div><Button variant="primary" size="sm" onClick={go} disabled={a.busy || (!file && text.split(/\s+/).length < 60)}>{a.busy ? (file ? "Transcribing…" : "Scoring…") : "Score it"}</Button></div>
          {a.err !== undefined && <ErrorBox error={a.err} />}
        </div>
      </Card>
      {!a.res ? <Card><Empty title="No rehearsal scored yet" hint="Checks the structure from the webinar SOP: promise, who it's for, story, framework, permission, offer, one CTA, Q&A." /></Card> : (
        <Card><CardHeader title={a.res.title} subtitle={`${n(a.res.words)} words · ${a.res.minutes} min · ${a.res.transcribed}`} actions={<Badge tone={a.res.score >= 75 ? "ok" : "warn"}>{a.res.score}/100</Badge>} />
          <div className="mb-3 grid grid-cols-3 gap-3"><Stat label={`Pace: ${a.res.pace}`} value={a.res.wpm ? `${a.res.wpm} wpm` : "–"} tone={a.res.pace.startsWith("in") ? "ok" : "warn"} /><Stat label="Fillers per 100 words" value={a.res.filler_rate_pct} tone={a.res.filler_rate_pct > 3 ? "warn" : "ok"} /><Stat label={`Offer at (target ~${a.res.offer_target_pct}%)`} value={a.res.offer_at_pct == null ? "–" : `${a.res.offer_at_pct}%`} /></div>
          <ul className="grid gap-1 text-[13px]">{a.res.checks.map((c) => <li key={c.key} className="flex items-center gap-2"><Badge tone={c.pass ? "ok" : "warn"}>{c.pass ? "Yes" : "Missing"}</Badge>{c.label}</li>)}</ul>
          <Flags g={a.res.guard} /><AiNote s={a.res.delivery_feedback} />
          {a.res.history.length > 1 && <p className="mt-3 text-[12px] text-muted-foreground">Recent: {a.res.history.slice(0, 5).map((h) => `${h.score}`).join(", ")}</p>}
        </Card>)}
    </div>
  );
}

interface GoalOut { need_per_month: Record<string, number>; sends_per_day: number; rates: Record<string, { rate: number; source: string }>; senders: number; cap_per_sender_per_day: number; feasible: boolean; verdict: string; note: string }
function Goal() {
  const [g, setG] = React.useState(""); const [v, setV] = React.useState(""); const [days, setDays] = React.useState("20"); const a = useAction<GoalOut>();
  const order = ["sends", "replies", "quality", "links", "booked", "shows", "deals"];
  return (
    <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,4fr)_minmax(0,7fr)]">
      <Card><CardHeader title="Your goal" subtitle="Owner-only numbers. The deal value never goes into outreach." />
        <div className="grid gap-3"><Field label="Monthly revenue goal"><Input inputMode="decimal" value={g} onChange={(e) => setG(e.target.value)} /></Field>
          <Field label="Average deal value"><Input inputMode="decimal" value={v} onChange={(e) => setV(e.target.value)} /></Field>
          <Field label="Working days a month"><Input inputMode="numeric" value={days} onChange={(e) => setDays(e.target.value)} /></Field>
          <div><Button variant="primary" size="sm" disabled={a.busy || !g || !v} onClick={() => a.run(() => api<GoalOut>("/api/beyond/goal", { monthly_goal: Number(g), deal_value: Number(v), working_days: Number(days) || 20 }))}>Work it back</Button></div>
          {a.err !== undefined && <ErrorBox error={a.err} />}</div>
      </Card>
      {!a.res ? <Card><Empty title="Enter a goal" hint="Rates come from your tracker; where you have under 10 of a stage, a stated assumption is used and labelled." /></Card> : (
        <Card><CardHeader title={`${a.res.sends_per_day} sends a day`} subtitle={a.res.verdict} actions={<Badge tone={a.res.feasible ? "ok" : "warn"}>{a.res.feasible ? "Fits the cap" : "Over the cap"}</Badge>} />
          <div className="grid grid-cols-3 gap-3 sm:grid-cols-7">{order.map((k) => <Stat key={k} label={k} value={n(a.res!.need_per_month[k])} />)}</div>
          <ul className="mt-4 grid gap-1 text-[12.5px] text-muted-foreground">{Object.entries(a.res.rates).map(([k, r]) => <li key={k}><span className="text-foreground">{k}: {Math.round(r.rate * 1000) / 10}%</span> · {r.source}</li>)}</ul>
          <p className="mt-3 text-[12px] text-muted-foreground">{a.res.note}</p>
        </Card>)}
    </div>
  );
}

interface Card_ { id: number; objection: string; prompt: string; answer_rules: string[]; source: string; box: number; reps: number }
function Drills() {
  const d = useAsync(() => api<{ due: Card_[]; total: number; mastered: number; scoring: string; voice_practice: { status: string; reason: string } }>("/api/beyond/drills"), []);
  const [ans, setAns] = React.useState(""); const [msg, setMsg] = React.useState(""); const [err, setErr] = React.useState<unknown>();
  if (d.error) return <ErrorBox error={d.error} />; if (!d.data) return <Skeleton className="h-48" />;
  const c = d.data.due[0];
  const grade = async (gr: string) => { setErr(undefined); try { const r = await api<{ next_in_days: number; guard: { blocked: boolean } | null; rubric?: { score: number; max: number; next: string } }>(`/api/beyond/drills/${c.id}`, { grade: gr, answer: ans });
    setMsg((r.guard?.blocked ? "Your answer broke a copy rule (price or claim), so it comes back today." : `Next time in ${r.next_in_days} day(s).`) + (r.rubric ? ` Sales-call score ${r.rubric.score}/${r.rubric.max}. Next: ${r.rubric.next}` : "")); setAns(""); d.reload(); } catch (e) { setErr(e); } };
  return (
    <Card><CardHeader title={`${n(d.data.due.length)} due · ${n(d.data.mastered)} of ${n(d.data.total)} mastered`} subtitle={d.data.scoring} />
      {!c ? <Empty title="Nothing due" hint="Come back tomorrow. Cards from your own reviewed calls join the deck automatically." /> : (
        <div className="grid gap-3"><p className="text-[12px] text-muted-foreground">{c.source} · {c.objection}</p><p className="text-[15px] font-medium">{c.prompt}</p>
          <TextArea rows={3} value={ans} onChange={(e) => setAns(e.target.value)} placeholder="Say it out loud, then type your line (optional)" />
          <ul className="grid gap-0.5 text-[12.5px] text-muted-foreground">{c.answer_rules.map((r) => <li key={r}>{r}</li>)}</ul>
          <div className="flex gap-2">{[["again", "Again"], ["good", "Good"], ["easy", "Easy"]].map(([k, l]) => <Button key={k} size="sm" variant={k === "good" ? "primary" : "default"} onClick={() => grade(k)}>{l}</Button>)}</div>
        </div>)}
      {msg && <p role="status" className="mt-3 text-[12.5px] text-ok">{msg}</p>}{err !== undefined && <div className="mt-3"><ErrorBox error={err} /></div>}
      <AiNote s={d.data.voice_practice} />
    </Card>
  );
}

function League() {
  const d = useAsync(() => api<{ league: { name: string; points: number; sends_counted: number; days_over_cap: number; replies: number; quality: number; links: number; booked: number; showed: number }[]; others: number; cap: number; scoring: string; note: string }>("/api/beyond/league"), []);
  if (d.error) return <ErrorBox error={d.error} />; if (!d.data) return <Skeleton className="h-48" />;
  return (
    <Card><CardHeader title="Setter league" subtitle={`${d.data.scoring} ${d.data.note}`} />
      {!d.data.league.length ? <Empty title="No sends recorded" /> : <div className="overflow-x-auto"><table className="w-full min-w-[560px] text-[13px]"><thead><tr className="text-left text-[11.5px] text-muted-foreground"><th className="py-2 font-medium">#</th><th className="py-2 font-medium">Sender</th>{["Points", "Sends counted", "Days over cap", "Replies", "Links", "Booked", "Showed"].map((h) => <th key={h} className="py-2 text-right font-medium">{h}</th>)}</tr></thead>
        <tbody className="divide-y divide-border">{d.data.league.map((r, i) => <tr key={r.name}><td className="py-2 tabular-nums text-muted-foreground">{i + 1}</td><td>{r.name}</td><td className="text-right font-medium tabular-nums">{n(r.points)}</td>
          {[r.sends_counted, r.days_over_cap, r.replies, r.links, r.booked, r.showed].map((v, k) => <td key={k} className={cn("text-right tabular-nums", k === 1 && v > 0 && "text-bad")}>{n(v)}</td>)}</tr>)}</tbody></table></div>}
      {d.data.others > 0 && <p className="mt-2 text-[12px] text-muted-foreground">{d.data.others} more not shown (top 5 only).</p>}
    </Card>
  );
}

function Star() {
  const d = useAsync(() => api<{ stars: number | null; of: number; points: { key: string; label: string; pass: boolean }[]; latest: Record<string, string | number | null>; note: string }>("/api/beyond/star"), []);
  if (d.error) return <ErrorBox error={d.error} />; if (!d.data) return <Skeleton className="h-40" />;
  return (
    <Card><CardHeader title={d.data.stars == null ? "No reading yet" : `${d.data.stars} of ${d.data.of} health checks`} subtitle={d.data.note} actions={d.data.stars != null ? <Badge tone={d.data.stars >= 4 ? "ok" : d.data.stars >= 2 ? "warn" : "bad"}>{d.data.stars >= 4 ? "Healthy" : d.data.stars >= 2 ? "Watch" : "At risk"}</Badge> : undefined} />
      <div className="mb-3 flex gap-1" aria-label={`${d.data.stars ?? 0} of ${d.data.of}`}>{d.data.points.map((p) => <span key={p.key} className={cn("h-2 flex-1 rounded-full", p.pass ? "bg-[var(--ok)]" : "bg-muted")} />)}</div>
      <ul className="grid gap-1 text-[13px]">{d.data.points.map((p) => <li key={p.key} className="flex items-center gap-2"><Badge tone={p.pass ? "ok" : "warn"}>{p.pass ? "Pass" : "Not yet"}</Badge>{p.label}</li>)}</ul>
      <p className="mt-3 text-[12px] text-muted-foreground">Latest reading {String(d.data.latest.at ?? "")}: {String(d.data.latest.members ?? "–")} members, {String(d.data.latest.engagement_pct ?? "–")}% engagement.</p>
    </Card>
  );
}

function Digest() {
  const d = useAsync(() => api<{ body: string; guard: { blocked: boolean; flags: { rule: string; match: string }[] } }>("/api/beyond/digest"), []); const a = useAction<{ queue_id: number }>();
  if (d.error) return <ErrorBox error={d.error} />; if (!d.data) return <Skeleton className="h-48" />;
  return (
    <Card><CardHeader title="This week's digest" subtitle="Built from the funnel, opener lab, Retention Star and alerts. It goes to the approval queue as an internal draft; it's never sent." actions={<Button size="sm" variant="primary" onClick={() => a.run(() => api<{ queue_id: number }>("/api/beyond/digest", {}))} disabled={a.busy}>Draft to approval queue</Button>} />
      {a.res && <p className="mb-2 text-[12.5px] text-ok">Drafted and waiting in the approval queue. Not sent.</p>}{a.err !== undefined && <ErrorBox error={a.err} />}
      <pre className="overflow-auto rounded-[12px] bg-[var(--color-bg-secondary)] p-3 text-[12.5px] leading-[1.6] whitespace-pre-wrap">{d.data.body}</pre><Flags g={d.data.guard} />
    </Card>
  );
}

function Provenance() {
  const d = useAsync(() => api<{ corpora: { corpus: string; label: string; licence: string; third_party: boolean; docs_ok: number; live: number; words: number; skipped: number; superseded: number }[]; snapshot: { promoted: string | null; docs: number }; labels: Record<string, string>; exclusions: Record<string, string | number>; note: string }>("/api/beyond/provenance"), []);
  if (d.error) return <ErrorBox error={d.error} />; if (!d.data) return <Skeleton className="h-64" />;
  return (
    <>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3"><Card className="p-4"><Stat label="Documents live" value={n(d.data.snapshot.docs)} /></Card><Card className="p-4"><Stat label="Snapshot promoted" value={d.data.snapshot.promoted?.replace("T", " ") ?? "–"} /></Card><Card className="p-4"><Stat label="Superseded (kept out)" value={n(Number(d.data.exclusions.superseded_docs))} /></Card></div>
      <Card><CardHeader title="Sources and licences" subtitle={d.data.note} />
        <div className="overflow-x-auto"><table className="w-full min-w-[640px] text-[13px]"><thead><tr className="text-left text-[11.5px] text-muted-foreground"><th className="py-2 font-medium">Corpus</th><th className="py-2 font-medium">Label</th>{["Docs", "Live", "Words", "Skipped", "Superseded"].map((h) => <th key={h} className="py-2 text-right font-medium">{h}</th>)}</tr></thead>
          <tbody className="divide-y divide-border">{d.data.corpora.map((c) => <tr key={c.corpus}><td className="py-2">{c.label}</td><td><Badge tone={c.third_party ? "warn" : "neutral"}>{c.licence}</Badge></td>
            {[c.docs_ok, c.live, c.words, c.skipped, c.superseded].map((v, i) => <td key={i} className="text-right tabular-nums">{n(v)}</td>)}</tr>)}</tbody></table></div>
        <ul className="mt-3 grid gap-1 text-[12px] text-muted-foreground">{Object.entries(d.data.labels).map(([k, v]) => <li key={k}><span className="text-foreground">{k}</span>: {v}</li>)}<li><span className="text-foreground">Exclusions</span>: Kajabi exclusions {String(d.data.exclusions.kajabi_exclusions)}; Base44 {String(d.data.exclusions.base44)}.</li></ul>
      </Card>
    </>
  );
}

function Links() {
  const [q, setQ] = React.useState(""); const a = useAction<{ results: { title: string; at: string | null; quote: string; licence: string; link: string | null }[]; note: string }>();
  return (
    <Card><CardHeader title="Caption passages" subtitle="Search the Mac caption lane. Each result opens the video at the cited second (owner only; students see mm:ss and the neutral method label)." />
      <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); a.run(() => api(`/api/beyond/captions?q=${encodeURIComponent(q)}`)); }}><Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. webinar show-up rate" aria-label="Search captions" /><Button type="submit" size="sm" variant="primary" disabled={a.busy || q.trim().length < 3}>Search</Button></form>
      {a.err !== undefined && <div className="mt-3"><ErrorBox error={a.err} /></div>}
      {a.res && (!a.res.results.length ? <div className="mt-3"><Empty title="No caption passage matched" hint="Captions arrive from the Mac lane; try other words." /></div> :
        <ul className="mt-3 grid gap-2.5">{a.res.results.map((r, i) => <li key={i} className="border-t border-border pt-2 text-[13px]"><p className="font-medium">{r.title} <span className="font-normal text-muted-foreground">{r.at ?? ""} · {r.licence}</span></p><p className="mt-0.5 text-muted-foreground">{r.quote}</p>
          {r.link && <a className="mt-1 inline-block text-[12.5px] underline underline-offset-2" href={r.link} target="_blank" rel="noreferrer noopener">Open at {r.at}</a>}</li>)}</ul>)}
      <p className="mt-3 text-[11.5px] text-muted-foreground">Last searched {when(Date.now() / 1000)}</p>
    </Card>
  );
}
