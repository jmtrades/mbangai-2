/* Real-owner panels for rows 31, 32 and 37: built on Junior's own files (send log, lead tracker, Skool log). Counts and anonymous ids only. */
import * as React from "react";
import { api } from "@/lib/api";
import { n } from "@/lib/format";
import { Badge, Button, Card, CardHeader, Empty, ErrorBox, Skeleton, Stat, useAsync } from "@/components/ui";
import { Field, Input } from "@/components/form";

export interface Week { week: string; sends_logged: number; first_dms: number; replied: number; quality_conversation: number; link_sent: number; booked: number; showed: number; closed: number; reply_rate: number | null; skool_members?: number | null; skool_engagement_pct?: number | null }
interface Acc { week: string; level: "high" | "medium" | "low" | "none"; risk: number; flags: string[]; weeks: Week[]; targets: Record<string, number>; source: string; note: string }
// P9 addendum O2: a fresh owner week comes back as level "none" (nothing logged); LV[d.level] was undefined and crashed the screen.
const LV = { high: ["Behind", "bad"], medium: ["Watch", "warn"], low: ["On track", "ok"], none: ["Nothing logged yet", "neutral"] } as const;
const TL: Record<string, string> = { sends_per_week: "Sends a week", replies_per_week: "Replies a week", booked_per_week: "Calls booked a week", skool_engagement_pct: "Skool engagement %" };

export function WeekTable({ weeks }: { weeks: Week[] }) {
  if (!weeks.length) return <Empty title="No weeks logged yet" hint="The send log and lead tracker fill this in as you work." />;
  return (
    <div className="overflow-x-auto"><table className="w-full min-w-[560px] text-[13px]">
      <thead><tr className="text-left text-[11.5px] text-muted-foreground"><th className="py-2 font-medium">Week</th>{["Sends", "First DMs", "Replies", "Reply rate", "Links", "Booked", "Showed", "Skool members"].map((h) => <th key={h} className="py-2 text-right font-medium">{h}</th>)}</tr></thead>
      <tbody className="divide-y divide-border">{weeks.slice().reverse().map((w) => (
        <tr key={w.week}><td className="py-2">{w.week}</td>{[w.sends_logged, w.first_dms, w.replied].map((v, i) => <td key={i} className="text-right tabular-nums">{n(v)}</td>)}
          <td className="text-right tabular-nums">{w.reply_rate == null ? "–" : `${w.reply_rate}%`}</td>{[w.link_sent, w.booked, w.showed].map((v, i) => <td key={i} className="text-right tabular-nums">{n(v)}</td>)}
          <td className="text-right tabular-nums">{w.skool_members == null ? "–" : n(w.skool_members)}</td></tr>))}</tbody>
    </table></div>
  );
}

export function OwnerAccountability() {
  const a = useAsync(() => api<Acc>("/api/live/accountability"), []);
  const [t, setT] = React.useState<Record<string, string>>({}); const [err, setErr] = React.useState<unknown>();
  React.useEffect(() => { if (a.data) setT(Object.fromEntries(Object.entries(a.data.targets).map(([k, v]) => [k, String(v)]))); }, [a.data]);
  if (a.error) return <ErrorBox error={a.error} />;
  if (!a.data) return <Skeleton className="h-64" />;
  const d = a.data; const [lab, tone] = LV[d.level] ?? LV.none;
  const save = async () => { setErr(undefined); try { await api("/api/live/targets", Object.fromEntries(Object.entries(t).map(([k, v]) => [k, Number(v)]))); a.reload(); } catch (e) { setErr(e); } };
  return (
    <div className="grid gap-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Card className="p-4"><Stat label={`This week (${d.week})`} value={lab} tone={tone} /></Card>
        <Card className="p-4"><Stat label="Sends this week" value={n(d.weeks.at(-1)?.week === d.week ? Math.max(d.weeks.at(-1)!.sends_logged, d.weeks.at(-1)!.first_dms) : 0)} /></Card>
        <Card className="p-4"><Stat label="Replies this week" value={n(d.weeks.at(-1)?.week === d.week ? d.weeks.at(-1)!.replied : 0)} /></Card>
        <Card className="p-4"><Stat label="Flags" value={n(d.flags.length)} tone={d.flags.length ? "warn" : "ok"} /></Card>
      </div>
      <Card>
        <CardHeader title="Your week" subtitle={`${d.source}. ${d.level === "none" ? "" : d.note}`} />
        {d.flags.length ? <ul className="grid gap-1.5 text-[13px]">{d.flags.map((f, i) => <li key={i} className="border-l-2 border-[var(--warn)] pl-2.5">{f}</li>)}</ul> : <p className="text-[13px] text-ok">{d.level === "none" ? "Log your first check-in to track pace." : "On pace against every target."}</p>}
      </Card>
      <Card><CardHeader title="Week by week" subtitle="Sends from the send log; replies, links, bookings and shows from the lead tracker; members from the Skool log." /><WeekTable weeks={d.weeks} /></Card>
      <Card>
        <CardHeader title="Your targets" subtitle="Yours to set. They drive the flags above; they are not general benchmarks." actions={<Button size="sm" variant="primary" onClick={save}>Save targets</Button>} />
        <div className="grid gap-2.5 sm:grid-cols-4">{Object.keys(TL).map((k) => <Field key={k} label={TL[k]}><Input inputMode="decimal" value={t[k] ?? ""} onChange={(e) => setT({ ...t, [k]: e.target.value })} /></Field>)}</div>
        {err !== undefined && <div className="mt-3"><ErrorBox error={err} /></div>}
      </Card>
    </div>
  );
}

interface Onb { joins: { at: string; new_members: number; members_after: number }[]; members: number; pending_welcome: number; plan: string[]; welcome_draft: string; privacy: string; source: string }
export function SkoolOnboarding({ canQueue }: { canQueue: boolean }) {
  const o = useAsync(() => api<Onb>("/api/live/onboarding"), []);
  const [msg, setMsg] = React.useState(""); const [err, setErr] = React.useState<unknown>();
  if (o.error) return <ErrorBox error={o.error} />;
  if (!o.data) return <Skeleton className="h-40" />;
  const d = o.data;
  const queue = async () => { setErr(undefined); try { const r = await api<{ queue_id: number }>("/api/live/onboarding/queue", {}); setMsg(`Welcome post drafted (queue #${r.queue_id}). You post it in Skool yourself.`); } catch (e) { setErr(e); } };
  const seen = async () => { setErr(undefined); try { await api("/api/live/onboarding/seen", {}); o.reload(); setMsg("Marked as welcomed."); } catch (e) { setErr(e); } };
  return (
    <Card className="mb-4">
      <CardHeader title="New Skool members" subtitle={`${n(d.members)} members now. ${d.privacy}`}
        actions={<><Badge tone={d.pending_welcome ? "warn" : "ok"}>{d.pending_welcome ? `${n(d.pending_welcome)} to welcome` : "All welcomed"}</Badge>
          {canQueue && <Button size="sm" onClick={queue} disabled={!d.pending_welcome}>Draft welcome post</Button>}<Button size="sm" onClick={seen} disabled={!d.pending_welcome}>Mark welcomed</Button></>} />
      <div className="grid gap-4 md:grid-cols-2">
        <div><p className="mb-1.5 text-[12px] font-medium text-muted-foreground">Joins from the Skool log</p>
          {d.joins.length ? <ul className="grid gap-1 text-[13px]">{d.joins.slice().reverse().map((j) => <li key={j.at} className="flex justify-between gap-2"><span className="text-muted-foreground">{j.at}</span><span className="tabular-nums">+{j.new_members} (to {j.members_after})</span></li>)}</ul>
            : <p className="text-[13px] text-muted-foreground">No new members logged yet.</p>}</div>
        <div><p className="mb-1.5 text-[12px] font-medium text-muted-foreground">First week, for every new member</p>
          <ol className="grid list-decimal gap-1 pl-4 text-[13px]">{d.plan.map((p) => <li key={p}>{p}</li>)}</ol>
          <p className="mt-2 rounded-[10px] bg-[var(--color-bg-secondary)] p-2.5 text-[12.5px] leading-[1.55]">{d.welcome_draft}</p></div>
      </div>
      {msg && <p role="status" className="mt-3 text-[12.5px] text-ok">{msg}</p>}
      {err !== undefined && <div className="mt-3"><ErrorBox error={err} /></div>}
    </Card>
  );
}
