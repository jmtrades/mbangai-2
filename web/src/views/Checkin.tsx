import * as React from "react";
import { api, type Me } from "@/lib/api";
import { n } from "@/lib/format";
import { neutral } from "@/lib/scrub";
import { Badge, Button, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, Skeleton, useAsync } from "@/components/ui";
import { plain } from "@/components/agent";
import { CheckinReply } from "@/components/CheckinReply";

interface Ck { week: string; outreach: number; calls_booked: number; calls_shown: number; clients: number; mood: number; blockers: string | null; ts?: number }
interface Mine { student: { id: number; name: string; niche: string; goal: string; coach: string | null }; checkins: Ck[]; risk: { risk: number | null; level: "high" | "medium" | "low" | "none"; flags: string[] }; unlinked?: boolean; self?: boolean; status?: MemberStatus; weeks?: Wk[]; nudge?: { text: string } | null }
// B14: a member's own week: their numbers against their own targets (never a cohort risk score); a missed week reads "no record"
type Nums = { outreach: number; messages: number; calls_made: number; conversations: number; booked: number; shown: number; closed: number };
interface MemberStatus { level: "no_record" | "no_targets" | "behind" | "on_track"; label: string; flags: string[]; targets: Partial<Record<keyof Nums, number>>; targets_label?: string; assumptions: Record<string, string>; actual: Nums | null; week: string }
interface Wk { week: string; record?: string; outreach?: number; calls_made?: number; conversations?: number; booked?: number; shown?: number; closed?: number; mood?: number }
const ST_TONE = { no_record: "neutral", no_targets: "neutral", behind: "warn", on_track: "ok" } as const;
const ROWS: [keyof Nums, string][] = [["outreach", "Outreach (messages + calls)"], ["conversations", "Conversations"], ["booked", "Calls booked"], ["shown", "Calls held"], ["closed", "Clients closed"]];
const wkDate = (w: string) => new Date(w + "T12:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short" });
const LEVEL = { high: ["High risk", "bad"], medium: ["Watch", "warn"], low: ["On track", "ok"], none: ["Nothing scored", "neutral"] } as const;
// P9 #10: a member checks in on their own business (no student record needed)
const SELF_FIELDS: [string, string, string][] = [["outreach", "Outreach sent", "messages, DMs, emails"], ["calls_made", "Calls made", "cold or warm calls"], ["conversations", "Conversations", "real back-and-forth"], ["booked", "Calls booked", ""], ["shown", "Calls held", "can't be more than booked"], ["closed", "Clients closed", ""], ["cash", "Cash collected", "your own figure, optional"]];
const FIELDS: [keyof Ck, string, string][] = [["outreach", "Outreach messages sent", "this week"], ["calls_booked", "Calls booked", ""], ["calls_shown", "Calls that showed", "can't be more than booked"], ["clients", "New clients", ""]];

export default function Checkin({ me }: { me: Me; go: (k: string) => void }) {
  const student = me.user.role === "student" || !!me.tenant;   // P9 #10: members check in on their own business
  const list = useAsync(() => (student ? Promise.resolve(null) : api<{ id: number; name: string }[]>("/api/students?limit=200")), []);
  const [sid, setSid] = React.useState(0);
  React.useEffect(() => { if (!sid && list.data?.length) setSid(list.data[0].id); }, [list.data]); // eslint-disable-line
  const none = !student && !!list.data && !list.data.length; // real workspace with no students yet: nothing to fetch
  const mine = useAsync(() => (student || sid ? api<Mine>(`/api/checkin${student ? "" : `?student_id=${sid}`}`) : Promise.resolve(undefined as unknown as Mine)), [sid]);
  const [f, setF] = React.useState<Record<string, string>>({ mood: "3" });
  const [busy, setBusy] = React.useState(false);
  const [err, setErr] = React.useState<unknown>();
  const [done, setDone] = React.useState<Mine["risk"] | null>(null);
  const [note, setNote] = React.useState<string>("");
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr(undefined);
    try { const r = await api<{ risk: Mine["risk"]; response?: { note: string } }>("/api/checkin", { ...f, ...(student ? {} : { student_id: sid }) }); setDone(r.risk); setNote(r.response?.note ?? ""); mine.reload?.(); } catch (x) { setErr(x); } finally { setBusy(false); }
  };
  const m = mine.data;
  return (
    <>
      <PageHeader title="Weekly check-in" subtitle={student ? "Two minutes a week: your numbers, how you feel and what's in the way. Your coach sees it and the plan adjusts." : "Students' weekly numbers, scored against their milestones. Enter one for a demo student here."} actions={<Demo title="Fictional students" />} />
      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 xl:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <Card className="self-start">
          {!student && (
            <label className="mb-3 grid gap-1 text-[12px] font-medium text-muted-foreground">Student
              <select value={sid} onChange={(e) => setSid(Number(e.target.value))} className="h-9 w-full min-w-0 rounded-[10px] bg-card px-2.5 text-[13px] font-normal text-foreground ring-1 ring-border">
                {(list.data ?? []).map((s) => <option key={s.id} value={s.id}>{plain(s.name)}</option>)}
              </select>
            </label>
          )}
          <form onSubmit={submit} className="grid gap-2.5">
            <div className="grid grid-cols-2 gap-2.5">
              {((me.tenant ? SELF_FIELDS : FIELDS) as [string, string, string][]).map(([k, l, h]) => (
                <label key={k} className="grid gap-1 text-[12px] font-medium text-muted-foreground">{l}
                  <input inputMode="numeric" value={f[k] ?? ""} onChange={(e) => setF({ ...f, [k]: e.target.value.replace(/\D/g, "") })} className="h-9 w-full min-w-0 rounded-[10px] bg-card px-2.5 text-[13px] font-normal text-foreground ring-1 ring-border outline-none focus-visible:ring-2 focus-visible:ring-ring" />
                  {h && <span className="font-normal">{h}</span>}
                </label>
              ))}
            </div>
            <fieldset className="grid gap-1 text-[12px] font-medium text-muted-foreground"><legend className="mb-1">How confident do you feel? (1-5)</legend>
              <div className="flex gap-1.5">{[1, 2, 3, 4, 5].map((v) => <Button key={v} type="button" size="sm" variant={f.mood === String(v) ? "primary" : "default"} onClick={() => setF({ ...f, mood: String(v) })} aria-pressed={f.mood === String(v)}>{v}</Button>)}</div>
            </fieldset>
            <label className="grid gap-1 text-[12px] font-medium text-muted-foreground">What's in the way?
              <textarea value={f.blockers ?? ""} onChange={(e) => setF({ ...f, blockers: e.target.value })} className="min-h-[72px] rounded-[12px] bg-card p-2.5 text-[13px] font-normal text-foreground ring-1 ring-border outline-none focus-visible:ring-2 focus-visible:ring-ring" />
            </label>
            <div className="flex items-center gap-2"><Button type="submit" variant="primary" disabled={busy || (!student && !sid) || !!mine.data?.unlinked}>{busy ? "Sending…" : "Submit check-in"}</Button><Demo /></div>
            {mine.data?.unlinked && <p className="text-[12px] text-muted-foreground">Your account isn't linked to a student record yet. Ask your coach to link it, then check in here.</p>}
          </form>
          {err !== undefined && <div className="mt-3"><ErrorBox error={err} /></div>}
          {done && me.tenant ? <p className="mt-3 text-[13px]">{note || "Saved."}</p> : done && <p className="mt-3 text-[13px]">Saved. Risk now <span className="tabular-nums">{done.risk}</span> <Badge tone={LEVEL[done.level][1]}>{LEVEL[done.level][0]}</Badge></p>}
        </Card>
        <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-4 self-start">
          {none ? <Card><Empty title="No students yet" hint="Check-ins show here once students are added on the Students screen." /></Card> : mine.error !== undefined ? <ErrorBox error={mine.error} /> : !m ? <Card><Skeleton className="h-40" /></Card> : m.self && m.status ? <MemberWeek m={m} st={m.status} /> : (
            <>
              <Card>
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div><p className="text-[12px] text-muted-foreground">{neutral(m.student.niche)} · goal: {neutral(m.student.goal)}</p><h2 className="text-[16px] font-semibold">{plain(m.student.name)}</h2></div>
                  <div className="flex items-center gap-1.5"><Demo /><span className="tabular-nums text-[13px]">{m.risk.risk}/100</span><Badge tone={LEVEL[m.risk.level][1]}>{LEVEL[m.risk.level][0]}</Badge></div>
                </div>
                {m.risk.flags.length ? <ul className="mt-3 grid list-disc gap-0.5 pl-5 text-[13px] text-muted-foreground marker:text-muted-foreground">{m.risk.flags.map((x, i) => <li key={i}>{neutral(x)}</li>)}</ul> : <p className="mt-3 text-[13px] text-muted-foreground">Nothing flagged.</p>}
              </Card>
              <Card>
                <CardHeader title={student ? "Your recent check-ins" : "Recent check-ins"} />
                {!m.checkins.length ? <Empty title="No check-ins yet" hint="The first one is due at the end of the first week." /> : (
                  <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Table (scrolls sideways)"><table className="w-full min-w-[460px] text-[13px]">
                    <thead><tr className="text-left text-[12px] text-muted-foreground"><th className="py-2 font-medium">Week of</th><th className="font-medium">Submitted</th><th className="text-right font-medium">Outreach</th><th className="text-right font-medium">Booked</th><th className="text-right font-medium">Showed</th><th className="text-right font-medium">Clients</th><th className="text-right font-medium">Mood</th></tr></thead>
                    <tbody className="divide-y divide-border">{m.checkins.map((c, i) => (
                      <tr key={i}><td className="py-2">{new Date(c.week + "T12:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short" })}</td><td className="text-muted-foreground">{c.ts ? new Date(c.ts * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short" }) : "–"}</td><td className="text-right tabular-nums">{n(c.outreach)}</td><td className="text-right tabular-nums">{c.calls_booked}</td><td className="text-right tabular-nums">{c.calls_shown}</td><td className="text-right tabular-nums">{c.clients}</td><td className="text-right tabular-nums">{c.mood}/5</td></tr>
                    ))}</tbody>
                  </table></div>
                )}
              </Card>
            </>
          )}
        </div>
      </div>
    </>
  );
}

function MemberWeek({ m, st }: { m: Mine; st: MemberStatus }) {
  const tg = st.targets, a = st.actual;
  return (
    <>
      <Card>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div><p className="text-[12px] text-muted-foreground">Week of {wkDate(st.week)}{m.student.goal ? ` · your goal: ${neutral(m.student.goal)}` : ""}</p><h2 className="text-[16px] font-semibold">This week</h2></div>
          <Badge tone={ST_TONE[st.level]}>{st.label}</Badge>
        </div>
        {a ? (
          <div className="mt-3 overflow-x-auto" tabIndex={0} role="region" aria-label="This week against your targets"><table className="w-full min-w-[320px] text-[13px]">
            <thead><tr className="text-left text-[12px] text-muted-foreground"><th className="py-1.5 font-medium">Stage</th><th className="text-right font-medium">You logged</th><th className="text-right font-medium">Your target</th></tr></thead>
            <tbody className="divide-y divide-border">{ROWS.map(([k, l]) => (
              <tr key={k}><td className="py-1.5">{l}{k === "outreach" && <span className="block text-[11.5px] text-muted-foreground">{a.messages} messages, {a.calls_made} calls made</span>}</td>
                <td className="text-right tabular-nums">{n(a[k])}</td><td className="text-right tabular-nums text-muted-foreground">{tg[k] != null ? n(tg[k] as number) : "not set"}</td></tr>
            ))}</tbody>
          </table></div>
        ) : <p className="mt-3 text-[13px] text-muted-foreground">No record for this week yet.</p>}
        {st.flags.length ? <ul className="mt-3 grid list-disc gap-0.5 pl-5 text-[13px] marker:text-muted-foreground">{st.flags.map((x, i) => <li key={i}>{neutral(x)}</li>)}</ul> : null}
        {Object.keys(st.assumptions).length ? <p className="mt-2 text-[12px] text-muted-foreground">Targets use these rates: {Object.entries(st.assumptions).map(([k, v]) => `${k.replace(/_/g, " ")} ${v}`).join("; ")}.</p> : null}
        {st.targets_label && <p className="mt-1 text-[12px] text-muted-foreground">{st.targets_label}</p>}
        {m.nudge?.text && st.level === "no_record" && <p className="mt-2 text-[13px]">{m.nudge.text}</p>}
        <div className="mt-4"><CheckinReply disabled={st.level === "no_record" && !m.checkins.length} /></div>
      </Card>
      <Card>
        <CardHeader title="Your recent weeks" subtitle="A week with no check-in reads no record, never zero." />
        <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Table (scrolls sideways)"><table className="w-full min-w-[520px] text-[13px]">
          <thead><tr className="text-left text-[12px] text-muted-foreground"><th className="py-2 font-medium">Week of</th><th className="text-right font-medium">Outreach</th><th className="text-right font-medium">Calls made</th><th className="text-right font-medium">Conversations</th><th className="text-right font-medium">Booked</th><th className="text-right font-medium">Held</th><th className="text-right font-medium">Closed</th><th className="text-right font-medium">Mood</th></tr></thead>
          <tbody className="divide-y divide-border">{(m.weeks ?? []).map((w) => w.record ? (
            <tr key={w.week}><td className="py-2">{wkDate(w.week)}</td><td colSpan={7} className="text-right text-muted-foreground">no record</td></tr>
          ) : (
            <tr key={w.week}><td className="py-2">{wkDate(w.week)}</td><td className="text-right tabular-nums">{n((w.outreach ?? 0) + (w.calls_made ?? 0))}</td><td className="text-right tabular-nums">{n(w.calls_made ?? 0)}</td><td className="text-right tabular-nums">{n(w.conversations ?? 0)}</td><td className="text-right tabular-nums">{n(w.booked ?? 0)}</td><td className="text-right tabular-nums">{n(w.shown ?? 0)}</td><td className="text-right tabular-nums">{n(w.closed ?? 0)}</td><td className="text-right tabular-nums">{w.mood ?? "–"}/5</td></tr>
          ))}</tbody>
        </table></div>
      </Card>
    </>
  );
}
