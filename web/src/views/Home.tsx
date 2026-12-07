import { ov } from "@/lib/brand";
import { ASK_FEATURE } from "@/lib/brand";
/* Student portal home (22 Oct): this week at a glance. Their own check-ins only (GET /api/checkin ignores ids for students),
   the stage to work on, the three things to do next, and their recent questions. No programme or source names. */
import { AskHero } from "@/components/askbar";
import { ArrowRight, CalendarCheck, FileCheck2, GraduationCap, MessagesSquare } from "lucide-react";
import { api, greetName, type Me } from "@/lib/api";
import { cn } from "@/lib/utils";
import { neutral } from "@/lib/scrub";
import { Badge, Button, Card, CardHeader, Demo, ErrorBox, Skeleton, useAsync } from "@/components/ui";

interface Ck { week: string; outreach: number; calls_booked: number; calls_shown: number; clients: number; mood: number }
interface Mine { student: { name: string; niche: string; goal: string; joined: string }; checkins: Ck[]; risk: { level: string; flags: string[]; trend: string } }
interface RunRow { id: number; title: string; started: number }

function focus(c?: Ck) {
  if (!c) return { stage: "Getting started", tip: "Send your first check-in so the plan can point at the right stage.", go: "checkin" };
  if (c.outreach < 50) return { stage: "Volume", tip: ov("Under 50 outreach a week. That's your bottleneck. Block a daily slot and hit warm contacts first.", "Outreach is under 50 a week. Block a daily slot and send to warm contacts first."), go: "coach" };
  if (!c.calls_booked) return { stage: "Conversations to calls", tip: ov("Messages go out, nothing books. Get a small yes before you offer the call.", "Messages go out but nothing books. Earn a small yes before offering a call."), go: "reviewer" };
  if (c.calls_booked && c.calls_shown / c.calls_booked < 0.65) return { stage: "Show rate", tip: ov("Under 65% of booked calls show. Short video after booking plus a text reminder. Every single time.", "Fewer than 65% of booked calls show. Add a short video after booking and a text reminder."), go: "coach" };
  if (!c.clients) return { stage: "Closing", tip: ov("Calls show, nothing closes. Take one call to your coach and drill the objection that came up.", "Calls show but don't close yet. Bring one call to your coach and practise the objection that came up."), go: "coach" };
  return { stage: "Keep the rhythm", tip: ov("Numbers are moving. Change one thing at a time and keep logging. That's the game.", "Your numbers are moving. Change one thing at a time and keep logging."), go: "checkin" };
}

export default function Home({ me, go }: { me: Me; go: (k: string) => void }) {
  const mine = useAsync(() => api<Mine>("/api/checkin"));
  const runs = useAsync(() => api<RunRow[]>("/api/runs?agent=coach&limit=30"));
  const first = greetName({ ...me, user: { ...me.user, display: neutral(me.user.display) || "" } });
  const last = mine.data?.checkins[0]; const f = focus(last);
  const actions = [
    { k: "coach", I: GraduationCap, t: me.tenant ? "Ask the coach" : "Ask the course", b: me.tenant ? "A straight answer from your programme's material." : "A straight answer in the method, linked to the lesson behind it where one applies." },
    { k: "reviewer", I: FileCheck2, t: "Get work reviewed", b: "Paste an ad, page or script; get the fixes that matter most." },
    { k: "checkin", I: CalendarCheck, t: "Weekly check-in", b: "Four numbers and one blocker. Two minutes." },
  ];
  return (
    <div>
      <div className="mb-10">
        <p className="mb-2 flex items-center gap-2 text-[12px] font-medium text-muted-foreground">Your week <Demo /></p>
        <h1 className="font-display text-[36px] leading-[1.08] font-semibold tracking-[-0.03em] sm:text-[42px]">{first ? `Good to see you, ${first}.` : "Your week"}</h1>
        {mine.data && (mine.data.student.niche || mine.data.student.goal) && <p className="mt-3 max-w-[48ch] text-[15px] text-muted-foreground">{[mine.data.student.niche, mine.data.student.goal && `goal: ${mine.data.student.goal}`].filter(Boolean).join(" · ")}</p>}
      </div>
      {me.features.includes(ASK_FEATURE) && <div className="mb-12"><AskHero /></div>}
      {mine.error ? <ErrorBox error={mine.error} /> : !mine.data ? <Skeleton className="h-40" /> : <>
        <div className="grid gap-5 lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
          <Card>
            <CardHeader title="Work on this next" subtitle="One stage at a time, from your last check-in." actions={mine.data.checkins.length === 0 ? <Badge>No check-ins yet</Badge> : <Badge tone={mine.data.risk.level === "high" ? "bad" : mine.data.risk.level === "medium" ? "warn" : "ok"}>{mine.data.risk.level === "low" ? "On track" : `${mine.data.risk.level} risk`}</Badge>} />
            <p className="font-display text-[26px] font-semibold tracking-[-0.025em]">{f.stage}</p>
            <p className="mt-2 max-w-[52ch] text-[15px] leading-[1.5] text-muted-foreground">{f.tip}</p>
            <Button variant="primary" size="sm" className="mt-4" onClick={() => go(f.go)}>Start<ArrowRight size={13} /></Button>
          </Card>
          <Card>
            <CardHeader title="Last check-in" subtitle={last ? `Week of ${new Date(last.week).toLocaleDateString("en-GB", { day: "numeric", month: "short" })}` : "None yet"} />
            {last ? <dl className="grid grid-cols-4 gap-3">{([["Outreach", last.outreach], ["Booked", last.calls_booked], ["Showed", last.calls_shown], ["Clients", last.clients]] as const).map(([l, v]) => (
              <div key={l}><dd className="font-display text-[40px] leading-[0.9] tabular-nums">{v}</dd><dt className="mt-1.5 text-[12px] text-muted-foreground">{l}</dt></div>))}</dl>
              : <p className="text-[13px] text-muted-foreground">Send your first check-in to see your numbers here.</p>}
            {mine.data.checkins.length > 1 && <Spark data={mine.data.checkins.slice().reverse().map((c) => c.outreach)} />}
          </Card>
        </div>
        <div className="mt-12 grid border-y border-rule md:grid-cols-3">
          {actions.filter((a) => me.features.includes(a.k === "reviewer" ? "review" : a.k)).map(({ k, I, t, b }, i) => (
            <button key={k} onClick={() => go(k)} className={`group flex items-start gap-3.5 py-6 text-left transition-colors hover:bg-[color-mix(in_oklab,var(--foreground)_2.5%,transparent)] md:px-6 ${i ? "border-t border-rule md:border-t-0 md:border-l" : "md:pl-0"}`}>
              <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-signal-soft text-signal"><I size={16} aria-hidden /></span>
              <span className="min-w-0"><span className="flex items-center gap-1 text-[13.5px] font-medium">{t}<ArrowRight size={13} className="opacity-0 transition-opacity group-hover:opacity-100" aria-hidden /></span><span className="mt-0.5 block text-[12.5px] leading-[1.45] text-muted-foreground">{b}</span></span>
            </button>))}
        </div>
        <Card className="mt-12">
          <CardHeader title="Your recent questions" subtitle="Only you and your coach see these." actions={<Button size="sm" onClick={() => go("chat")}><MessagesSquare size={13} />Open chat</Button>} />
          {runs.data?.length ? <ul className="divide-y divide-border">{runs.data.filter((r, i, a) => a.findIndex((x) => x.title === r.title) === i).slice(0, 5).map((r) => <li key={r.id} className="flex items-center justify-between gap-3 py-2 text-[13px]"><span className="truncate">{r.title.replace(/^Coach:\s*/, "")}</span><span className="shrink-0 text-[12px] text-muted-foreground">{new Date(r.started * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short" })}</span></li>)}</ul>
            : runs.error !== undefined ? <p role="alert" className="text-[13px] text-muted-foreground">Your recent questions didn't load. <button type="button" className="underline underline-offset-2" onClick={() => runs.reload()}>Try again</button></p>
            : runs.loading ? <p className="text-[13px] text-muted-foreground">Loading…</p>
            : <p className="text-[13px] text-muted-foreground">No questions yet.</p>}
        </Card>
      </>}
    </div>
  );
}

function Spark({ data }: { data: number[] }) {
  const max = Math.max(...data, 1), w = 240, h = 40, step = w / Math.max(data.length - 1, 1);
  const pts = data.map((v, i) => `${(i * step).toFixed(1)},${(h - (v / max) * (h - 4) - 2).toFixed(1)}`).join(" ");
  return <div className="mt-4"><p className="mb-1 text-[11.5px] text-muted-foreground">Outreach, last {data.length} weeks</p><svg viewBox={`0 0 ${w} ${h}`} className={cn("h-10 w-full")} role="img" aria-label="Outreach trend"><polyline points={pts} fill="none" stroke="var(--primary)" strokeWidth="1.75" strokeLinejoin="round" strokeLinecap="round" /></svg></div>;
}
