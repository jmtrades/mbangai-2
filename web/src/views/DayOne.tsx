import * as React from "react";
import { api, type Me } from "@/lib/api";
import { n } from "@/lib/format";
import { PRODUCT_BRAND } from "@/lib/brand";
import { Badge, Button, Card, CardHeader, Demo, ErrorBox, PageHeader, Skeleton, useAsync } from "@/components/ui";
import { Tour } from "@/components/media";

type Metric = { v: number; provisional: boolean } | null | undefined;
interface Handover {
  brand: string; library: { lessons: number; sops: number; passages: number };
  coach: { answered: number; hit5: Metric; nc: Metric };
  sales: { leads: number; closer: number; setter: number; nurture: number; replies_waiting: number; held_by_rules: number };
  onboarding: { plans: number; waiting: number };
  accountability: { students: number; high: number; medium: number; nudges_waiting: number };
  webinar: { followups_waiting: number };
  ads: { executed: number; awaiting: number; rolled_back: number };
  approvals: { pending: number; approved: number; blocked: number };
}
const pc = (m: Metric) => (m ? `${Math.round(m.v * 100)}%${m.provisional ? " (provisional)" : ""}` : "–");

function Lane({ who, title, what, stats, control, open, go }: { who: string; title: string; what: string; stats: [React.ReactNode, string][]; control: React.ReactNode; open?: string; go: (k: string) => void }) {
  return (
    <Card className="flex flex-col">
      <p className="text-[12px] font-medium text-muted-foreground">{who}</p>
      <h3 className="mt-1 text-[15px] font-semibold tracking-[-0.01em]">{title}</h3>
      <p className="mt-1.5 text-[13px] leading-[1.55] text-muted-foreground">{what}</p>
      <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-3">
        {stats.map(([v, l], i) => <div key={i}><dd className="text-[20px] leading-none font-semibold tabular-nums">{v}</dd><dt className="mt-1 text-[11.5px] text-muted-foreground">{l}</dt></div>)}
      </dl>
      <div className="mt-auto flex items-end justify-between gap-3 border-t border-border pt-3 text-[12.5px]" style={{ marginTop: "1rem" }}>
        <p className="text-muted-foreground"><span className="font-medium text-foreground">You control: </span>{control}</p>
        {open && <Button size="sm" onClick={() => go(open)}>Open</Button>}
      </div>
    </Card>
  );
}

export default function DayOne({ me, go }: { me: Me; go: (k: string) => void }) {
  const { data: d, error, loading } = useAsync(() => api<Handover>("/api/handover"));
  const can = (f: string) => me.features.includes(f);
  if (error !== undefined) return <><PageHeader title="Day one" /><ErrorBox error={error} /></>;
  if (loading || !d) return <><PageHeader title="Day one" /><Card aria-busy><p role="status" className="mb-3 text-[14px] text-muted-foreground">Loading your dashboard…</p><Skeleton className="mb-3 h-6 w-64" /><Skeleton className="h-24" /></Card></>;
  const B = PRODUCT_BRAND; /* platform name (addendum section 1): the stored brand setting can be the member's own business name */ const dm = me.user.demo ? "demo " : ""; const dt = me.user.demo ? " (demo)" : "";
  return (
    <>
      <PageHeader title={`Day one with ${B}`} subtitle={`From the first day, ${B} works through your follow-through: students, leads, onboarding, check-ins and ad tests, using your own course and SOPs. Everything it writes waits for your approval.`} actions={<Demo title="Counts from the fictional demo workspace" />} />
      <Card className="mb-4">
        <div className="flex flex-wrap gap-1.5">
          <Badge tone="ok" className="h-auto py-0.5 whitespace-normal">Your library: {n(d.library.lessons)} lessons and {n(d.library.sops)} SOPs ({n(d.library.passages)} passages), searchable with line citations</Badge>
          <Badge tone="ok" className="h-auto py-0.5 whitespace-normal">Nothing is sent without your approval</Badge>
          <Badge className="h-auto py-0.5 whitespace-normal">{me.user.demo ? "Ads: practice account only, no real ad account connected" : "Ads: needs Meta Business Manager admin login (Settings > Connections)"}</Badge>
        </div>
        {me.user.demo ? <p className="mt-3 text-[12px] text-muted-foreground"><Demo className="mr-1.5 align-middle" />Counts on this page come from the fictional demo workspace (made-up students and leads) so you can see the system working. They are not results. On handover your counts start from zero.</p> : <p className="mt-3 text-[12px] text-muted-foreground">Counts on this page come from your real workspace. Prospect and member details stay in Live (owner only).</p>}
      </Card>
      <Card className="mb-4">
        <CardHeader title="Product tour" subtitle="A short silent walkthrough, captioned. Recorded in the pitch demo workspace: every student, lead and number in it is fictional." actions={<Demo title="Screens from the fictional demo workspace" />} />
        <div className="mx-auto max-w-[880px]"><Tour /></div>
      </Card>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        <Lane who="Student Coach + Work Reviewer" title="Students get unstuck without waiting for a call" go={go} open={can("coach") ? "coach" : undefined}
          what="Answers from your lessons and SOPs, showing the line behind them where one applies, fills thin spots in the same method, and scores student work against your rules."
          stats={[[n(d.coach.answered), `questions asked${dt}`], [pc(d.coach.hit5), "right lesson in top 5 (tested)"], [pc(d.coach.nc), "off-course questions flagged, not guessed"]]}
          control="answers show their source where a passage backs them; coaches can check it in one click." />
        <Lane who="Sales Agent" title="Every enquiry answered, scored and routed" go={go} open={can("sales") ? "sales" : undefined}
          what="Scores each lead on your criteria, drafts a short reply in your voice, and routes it: hot to closers, warm to setters, the rest to nurture."
          stats={[[n(d.sales.leads), `${dm}leads scored`], [n(d.sales.closer), "to closers"], [n(d.sales.setter), "to setters"], [n(d.sales.nurture), "to nurture"]]}
          control={<>{n(d.sales.replies_waiting)} replies waiting for approval; {n(d.sales.held_by_rules)} held by your copy rules.</>} />
        <Lane who="Onboarding" title="New students start with a plan on day one" go={go} open={can("onboarding") ? "onboarding" : undefined}
          what="Builds each new student's 30/60/90-day plan from your lessons, with the lesson for each step, plus a welcome message."
          stats={[[n(d.onboarding.plans), `${dm}plans built`], [n(d.onboarding.waiting), "welcome messages waiting"]]}
          control="coaches review the plan before the student sees it." />
        <Lane who="Accountability + weekly check-in" title="Slipping students spotted before they cancel" go={go} open={can("accountability") ? "accountability" : undefined}
          what="Checks every student's weekly numbers, flags who's falling behind, drafts the nudge and gives each coach their list."
          stats={[[n(d.accountability.students), `${dm}students`], [n(d.accountability.high), "high risk"], [n(d.accountability.medium), "medium risk"], [n(d.accountability.nudges_waiting), "nudges drafted"]]}
          control="nudges are drafts in the approval queue, never sent automatically." />
        <Lane who="Webinar Ops" title="More registrants turn up and follow through" go={go} open={can("webinar") ? "webinar" : undefined}
          what="Forecasts show-up, drafts reminders and no-show follow-ups, and hands hot attendees straight to sales."
          stats={[[n(d.webinar.followups_waiting), `${dm}follow-ups waiting`]]}
          control="every reminder and follow-up waits for approval." />
        <Lane who="Ads Ops (practice account)" title="Ad tests built to your rules, behind your approval" go={go} open={can("ads") ? "ads" : undefined}
          what="Reads the account against your course's ad rules, builds test campaigns that start paused at zero budget, and queues budget changes for you."
          stats={[[n(d.ads.executed), "changes since reset"], [n(d.ads.awaiting), "waiting for you"], [n(d.ads.rolled_back), "rolled back"]]}
          control="going live is one tap from you; one tap puts it back." />
      </div>
      <div className="mt-4 grid gap-4 lg:grid-cols-[3fr_2fr]">
        <Card>
          <CardHeader title="The handover" />
          <ol className="grid gap-4 sm:grid-cols-3">
            {[["Day one", `Your course and SOPs loaded and searchable. Logins for your team: setters, closers, coaches, students. Your brand name on it (${B}).`],
              ["First weeks", "The agents draft, you decide. Messages wait in the approval queue; ad changes wait in Actions with a one-tap roll back."],
              ["Every week", "A weekly report, the risk list for each coach, and answer quality re-tested on 113 questions from your material (Evals)."]].map(([h, t], i) => (
              <li key={h} className="text-[13px] leading-[1.55]"><p className="mb-1 flex items-center gap-2 font-medium"><span className="grid h-5 w-5 place-items-center rounded-full bg-foreground text-[11px] text-background">{i + 1}</span>{h}</p><p className="text-muted-foreground">{t}</p></li>
            ))}
          </ol>
        </Card>
        <Card>
          <CardHeader title="Waiting for you now" />
          <dl className="grid grid-cols-3 gap-3">
            {[[d.approvals.pending, "drafts to approve"], [d.approvals.blocked, "held by copy rules"], [d.ads.awaiting, "ad changes"]].map(([v, l]) => (
              <div key={l as string}><dd className="text-[22px] leading-none font-semibold tabular-nums">{n(v as number)}</dd><dt className="mt-1 text-[11.5px] text-muted-foreground">{l}</dt></div>
            ))}
          </dl>
          <div className="mt-4 flex flex-wrap gap-2">
            {can("queue") && <Button size="sm" onClick={() => go("queue")}>Approval queue</Button>}
            {can("actions") && <Button size="sm" onClick={() => go("actions")}>Actions</Button>}
            {can("audit") && <Button size="sm" onClick={() => go("audit")}>Audit log</Button>}
          </div>
        </Card>
      </div>
    </>
  );
}
