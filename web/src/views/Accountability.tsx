import { api, type Me } from "@/lib/api";
import { n } from "@/lib/format";
import { neutral } from "@/lib/scrub";
import { cn } from "@/lib/utils";
import { Badge, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, Skeleton, Stat, useAsync } from "@/components/ui";
import { OwnerAccountability } from "@/components/liveops";
import { AiOffNote, EvidenceList, Md, RunButton, RunLabel, plain, useLatestRun, useStart, type Evidence } from "@/components/agent";

interface St { id: number; name: string; coach: string | null; risk: number; level: "high" | "medium" | "low"; flags: string[]; trend: string | null }
interface AccOut {
  distribution: { high: number; medium: number; low: number; by_signal: Record<string, number> };
  interventions: Record<string, { intervention: string; students: number; refs: string[] }>;
  students: St[]; at_risk: number; digest: string; queued: number[]; escalations?: { tasks: number }; evidence: Evidence[];
}
const LEVEL = { high: ["High risk", "bad"], medium: ["Watch", "warn"], low: ["On track", "ok"] } as const;
const SIGNAL: Record<string, string> = { gap: "Missed check-ins", outreach: "Low outreach", show: "Calls not showing", mood: "Low confidence", stall: "Activity falling" };
const coachName = (c: string | null) => (c ? c.replace(/_demo_?/, " ").replace(/^\w/, (x) => x.toUpperCase()) : "Unassigned");

export default function Accountability({ me, go }: { me: Me; go: (k: string) => void }) {
  if (!me.user.demo && !me.tenant && me.user.role === "owner") return <><PageHeader title="Accountability" subtitle="Your own week: sends, replies and bookings from your send log and lead tracker, plus Skool, against the targets you set." /><OwnerAccountability /></>;
  return <CohortAccountability me={me} go={go} />;
}

function CohortAccountability({ me, go }: { me: Me; go: (k: string) => void }) {
  const sum = useAsync(() => api<{ students: number; high_risk: number; medium_risk: number }>("/api/accountability/summary"));
  const latest = useLatestRun<AccOut>("accountability");
  const { start, busy, error } = useStart<AccOut>("/api/accountability", (r) => { latest.setRun(r); sum.reload?.(); });
  const run = latest.run, o = run?.output;
  const mine = me.user.role === "coach";
  const s = sum.data;
  return (
    <>
      <PageHeader title="Accountability" subtitle="The weekly sweep checks every student's numbers, flags who's slipping and why, drafts the nudge and gives each coach their list. Nudges wait for approval." actions={<Demo title="Fictional students" />} />
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        {s ? <>
          <Card className="p-4"><Stat label="Students" value={n(s.students)} /></Card>
          <Card className="p-4"><Stat label="High risk" value={n(s.high_risk)} tone="bad" /></Card>
          <Card className="p-4"><Stat label="Watch" value={n(s.medium_risk)} tone="warn" /></Card>
          <Card className="p-4"><Stat label="On track" value={n(Math.max(0, s.students - s.high_risk - s.medium_risk))} tone="ok" /></Card>
        </> : [0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-[74px]" />)}
      </div>
      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 xl:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
        <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-4 self-start">
          <Card>
            <CardHeader title="Latest sweep" subtitle={run ? <RunLabel run={run} /> : "Not run yet"} actions={<RunButton label="Run the weekly sweep" busyLabel="Sweeping…" busy={busy} onClick={() => start({})} />} />
            <AiOffNote what="Running the sweep" />
            {error !== undefined && <div className="mt-2"><ErrorBox error={error} /></div>}
            {latest.error !== undefined ? <ErrorBox error={latest.error} /> : latest.loading ? <Skeleton className="mt-3 h-32" /> : !o ? <Empty title="No sweep yet" hint="Run the weekly sweep to score every student." /> : (
              <div className="mt-3 overflow-x-auto">
                <table className="w-full min-w-[520px] text-[13px]">
                  <thead><tr className="text-left text-[12px] text-muted-foreground"><th className="py-2 font-medium">Student</th><th className="font-medium">Coach</th><th className="font-medium">Why</th><th className="text-right font-medium">Risk</th></tr></thead>
                  <tbody className="divide-y divide-border">
                    {o.students.slice().sort((a, b) => b.risk - a.risk).map((st) => (
                      <tr key={st.id} className={cn(mine && st.coach === me.user.username && "bg-[var(--color-bg-secondary)]")}>
                        <td className="py-2 pr-3 font-medium whitespace-nowrap">{plain(st.name)}</td>
                        <td className="pr-3 whitespace-nowrap text-muted-foreground">{coachName(st.coach)}</td>
                        <td className="pr-3 text-muted-foreground">{neutral(st.flags.join(" · "))}</td>
                        <td className="text-right whitespace-nowrap"><span className="mr-1.5 tabular-nums">{st.risk}</span><Badge tone={LEVEL[st.level][1]}>{LEVEL[st.level][0]}</Badge></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <p className="mt-2 text-[12px] text-muted-foreground">Showing the students the sweep flagged{mine ? "; yours are shaded" : ""}. Everyone else is on track.{me.features.includes("students") && <> <button className="underline underline-offset-2" onClick={() => go("students")}>See all students</button></>}</p>
              </div>
            )}
          </Card>
          {o && (
            <Card>
              <CardHeader title="Owner digest" subtitle="What the sweep found and what to do about it" />
              <Md text={o.digest} />
            </Card>
          )}
        </div>
        {o && (
          <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-4 self-start">
            <Card>
              <CardHeader title="Why students are slipping" subtitle="Students per signal (one student can have several)" />
              <ul className="grid gap-2.5">
                {Object.entries(o.distribution.by_signal).sort((a, b) => b[1] - a[1]).map(([k, v]) => {
                  const max = Math.max(1, ...Object.values(o.distribution.by_signal));
                  return (
                    <li key={k} className="grid gap-1 text-[13px]">
                      <div className="flex justify-between"><span>{SIGNAL[k] ?? k}</span><span className="tabular-nums text-muted-foreground">{v}</span></div>
                      <div className="h-1.5 rounded-full bg-muted"><div className="h-full rounded-full bg-foreground" style={{ width: `${(100 * v) / max}%` }} /></div>
                      {o.interventions[k] ? <span className="text-[12px] text-muted-foreground">Next step: {neutral(o.interventions[k].intervention)}</span> : null}
                    </li>
                  );
                })}
              </ul>
            </Card>
            <Card>
              <CardHeader title="Drafted for approval" />
              <p className="text-[13px]">{n(o.queued.length)} nudge{o.queued.length === 1 ? "" : "s"} waiting in the approval queue{o.escalations?.tasks ? `, ${n(o.escalations.tasks)} coach task${o.escalations.tasks === 1 ? "" : "s"} created` : ""}. Nothing is sent automatically.</p>
              {me.features.includes("queue") && o.queued.length ? <button className="mt-2 text-[12.5px] underline underline-offset-2" onClick={() => go("queue")}>Open the approval queue</button> : null}
            </Card>
            <Card>
              <CardHeader title="Course passages behind the next steps" />
              <EvidenceList items={o.evidence} max={5} />
            </Card>
          </div>
        )}
      </div>
    </>
  );
}
