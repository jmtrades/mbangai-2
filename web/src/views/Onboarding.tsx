import * as React from "react";
import { type Me } from "@/lib/api";
import { neutral } from "@/lib/scrub";
import { Badge, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, Skeleton } from "@/components/ui";
import { SkoolOnboarding } from "@/components/liveops";
import { OnboardingSteps } from "@/components/media";
import { AiOffNote, EvidenceList, Inline, Md, Pre, RunButton, RunLabel, Section, plain, useLatestRun, useStart, type Evidence } from "@/components/agent";

interface Phase { id: string; title: string; owner: string; status: string; tasks: string[]; missing?: string[]; unknown?: string[]; blocked_reason?: string | null; after?: string | null }
interface Roadmap { phases: Phase[]; first_phase: string | null; first_owner: string | null; blocked: { phase: string; reason: string }[] }
interface Plan { summary: string; days_30: string[]; days_60: string[]; days_90: string[]; weekly_kpis: string[]; welcome_message: string; roadmap?: Roadmap }
const STATUS: Record<string, string> = { done: "Done", ready: "Ready", needs_input: "Needs input", blocked: "Blocked" };
interface OnbOut { student_id: number; gaps: string[]; assignment: { coach: string; tasks: number }; plan: Plan; queued: number[]; evidence: Evidence[] }
const FIELDS: [string, string][] = [["name", "Name"], ["email", "Email"], ["niche", "Niche"], ["offer", "Offer"], ["goal", "Goal"], ["experience", "Experience"], ["hours_per_week", "Hours a week"]];
const DEMO_INTAKE: Record<string, string> = { name: "Noah Grant (DEMO)", email: "noah.demo@example.invalid", niche: "online fitness coaches", offer: "webinar-to-call funnel",
  goal: "first client in 45 days", experience: "ran ads for own side project", hours_per_week: "20" };
const coachName = (c: string | null) => (c ? c.replace(/_demo_?/, " ").replace(/^\w/, (x) => x.toUpperCase()) : "Unassigned");

export default function Onboarding({ go, me }: { me: Me; go: (k: string) => void }) {
  const latest = useLatestRun<OnbOut>("onboarding");
  const [form, setForm] = React.useState<Record<string, string>>({});
  const { start, busy, error } = useStart<OnbOut>("/api/onboarding", (r) => latest.setRun(r));
  const run = latest.run, o = run?.output;
  const name = (run?.input as { name?: string } | undefined)?.name;
  return (
    <>
      <PageHeader title="Onboarding" subtitle="Turns a new student's intake into a 30/60/90-day plan built from your training, a coach assignment and a welcome message for approval." />
      <OnboardingSteps />
      {!me.user.demo && !me.tenant && me.user.role === "owner" && <SkoolOnboarding canQueue={me.features.includes("queue")} />}
      <div className="grid gap-4 xl:grid-cols-[minmax(0,4fr)_minmax(0,8fr)]">
        <Card className="self-start">
          <CardHeader title="New student intake" actions={me.user.demo ? <button type="button" className="text-[12.5px] text-muted-foreground underline underline-offset-2" onClick={() => setForm(DEMO_INTAKE)}>Fill a demo student</button> : undefined} />
          <form className="grid gap-2.5" onSubmit={(e) => { e.preventDefault(); start({ ...form, demo: /DEMO/.test(form.name ?? "") }); }}>
            {FIELDS.map(([k, l]) => (
              <label key={k} className="grid gap-1 text-[12px] font-medium text-muted-foreground">{l}
                <input value={form[k] ?? ""} onChange={(e) => setForm({ ...form, [k]: e.target.value })} className="h-9 w-full min-w-0 rounded-[10px] bg-card px-2.5 text-[13px] font-normal text-foreground ring-1 ring-border outline-none focus-visible:ring-2 focus-visible:ring-ring" />
              </label>
            ))}
            <div className="mt-1 flex items-center gap-2"><RunButton label="Build the plan" busyLabel="Building…" busy={busy} disabled={!(form.name ?? "").trim()} onClick={() => start({ ...form, demo: /DEMO/.test(form.name ?? "") })} /><Demo /></div>
          </form>
          <AiOffNote className="mt-3" what="Building a plan" />
          {error !== undefined && <div className="mt-3"><ErrorBox error={error} /></div>}
        </Card>
        <div className="grid min-w-0 gap-4 self-start">
          {latest.error !== undefined ? <ErrorBox error={latest.error} /> : latest.loading ? <Card><Skeleton className="h-48" /></Card> : !o || !run ? <Card><Empty art title="No plans yet" hint="Fill in the intake and build the plan." /></Card> : (
            <>
              <Card>
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div><p className="text-[12px] text-muted-foreground">Latest plan</p><h2 className="text-[16px] font-semibold tracking-[-0.01em]">{plain(name) || `Student ${o.student_id}`}</h2></div>
                  <div className="flex flex-wrap items-center gap-1.5"><Demo /><Badge>Coach: {coachName(o.assignment.coach)}</Badge><Badge>{o.assignment.tasks} coach tasks</Badge></div>
                </div>
                <div className="mt-2"><RunLabel run={run} /></div>
                <Md text={o.plan.summary} className="mt-3" />
                {o.gaps?.length ? <p className="mt-3 text-[12.5px] text-muted-foreground">Gaps the plan focuses on: {o.gaps.join(", ")}</p> : null}
              </Card>
              {o.plan.roadmap?.phases?.length ? (
                <Card data-testid="onboarding-roadmap">
                  <CardHeader title="Roadmap by phase" subtitle={`No dates are invented: a phase finishes when its owner finishes it.${o.plan.roadmap.first_phase ? ` Start with “${o.plan.roadmap.phases.find((p) => p.id === o.plan.roadmap!.first_phase)?.title ?? o.plan.roadmap.first_phase}” (${o.plan.roadmap.first_owner}).` : ""}`} />
                  <ol className="grid gap-2 text-[13px]">
                    {o.plan.roadmap.phases.map((ph) => (
                      <li key={ph.id} className="rounded-[10px] border border-border/70 px-3 py-2">
                        <div className="flex flex-wrap items-center gap-2"><span className="font-semibold">{ph.title}</span><Badge>{STATUS[ph.status] ?? ph.status}</Badge><span className="text-muted-foreground">Owner: {ph.owner}</span></div>
                        {ph.status === "blocked" && ph.blocked_reason ? <p className="mt-1 text-[12.5px] text-amber-800">Blocked: {ph.blocked_reason}</p> : null}
                        {ph.missing?.length ? <p className="mt-1 text-[12.5px] text-muted-foreground">Missing from the intake: {ph.missing.join(", ")}</p> : null}
                        <ul className="mt-1 grid list-disc gap-0.5 pl-5 marker:text-muted-foreground">{ph.tasks.map((t, i) => <li key={i}><Inline text={neutral(t)} /></li>)}</ul>
                        {ph.unknown?.length ? <p className="mt-1 text-[12px] text-muted-foreground">Not given yet: {ph.unknown.join(", ")}</p> : null}
                      </li>
                    ))}
                  </ol>
                </Card>
              ) : null}
              <div className="grid gap-4 lg:grid-cols-3">
                {([["First 30 days", o.plan.days_30], ["Days 31-60", o.plan.days_60], ["Days 61-90", o.plan.days_90]] as [string, string[]][]).map(([t, items]) => (
                  <Card key={t}>
                    <CardHeader title={t} />
                    <ol className="grid list-decimal gap-2 pl-5 text-[13px] leading-[1.55] marker:text-muted-foreground">{(items ?? []).map((x, i) => <li key={i}><Inline text={neutral(x)} /></li>)}</ol>
                  </Card>
                ))}
              </div>
              <div className="grid gap-4 lg:grid-cols-2">
                <Card>
                  <CardHeader title="Weekly numbers to track" />
                  <ul className="grid list-disc gap-1 pl-5 text-[13px] marker:text-muted-foreground">{(o.plan.weekly_kpis ?? []).map((x, i) => <li key={i}><Inline text={neutral(x)} /></li>)}</ul>
                </Card>
                <Card>
                  <CardHeader title="Welcome message" subtitle="Draft, waiting for a coach to approve" actions={me.features.includes("queue") && o.queued?.length ? <button className="text-[12.5px] underline underline-offset-2" onClick={() => go(`queue?item=${o.queued[0]}`)}>Open in queue</button> : undefined} />
                  <Section title=""><Pre text={o.plan.welcome_message} /></Section>
                </Card>
              </div>
              {!me.tenant && (me.user.role === "owner" || me.user.role === "admin") && (
              <Card>
                <CardHeader title="Lessons the plan cites" />
                <EvidenceList items={o.evidence} max={6} />
              </Card>
              )}
            </>
          )}
        </div>
      </div>
    </>
  );
}
