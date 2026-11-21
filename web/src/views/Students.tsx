import { ASK_FEATURE, ov } from "@/lib/brand";
import { EmptyCanvas, GhostRows } from "@/components/EmptyCanvas";
import * as React from "react";
import { api, type Me } from "@/lib/api";
import { Badge, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, Skeleton, useAsync } from "@/components/ui";
import { Sparkline } from "@/components/ui/revenue-charts-kpi";
import { ago, n } from "@/lib/format";
import { scrub } from "@/lib/scrub";
import { cn } from "@/lib/utils";

interface Checkin { week: string; outreach: number; calls_booked: number; calls_shown: number; clients: number; mood: number }
interface Student {
  id: number; name: string; email: string; niche: string; offer: string; joined: string; stage: string; goal: string; last_checkin: string | null;
  coach: string | null; demo: number; risk: number; level: "high" | "medium" | "low"; flags: string[]; trend: string | null; checkins: Checkin[];
}
const LEVEL = { high: ["High risk", "bad"], medium: ["Watch", "warn"], low: ["On track", "ok"] } as const;
const coachName = (c: string | null) => (c ? c.replace(/_demo_?/, " ").replace(/^\w/, (x) => x.toUpperCase()) : "Unassigned");
const days = (iso: string | null) => (iso ? Math.round((Date.now() - new Date(iso + "T12:00:00").getTime()) / 86400000) : null);
const plain = (name: string) => name.replace(/\s*\(DEMO\)$/, "");

export default function Students({ me, go }: { me: Me; go: (k: string) => void }) {
  const { data, error, loading } = useAsync(() => api<{ total: number; rows: Student[] }>("/api/students?detail=1&limit=200"));
  const isCoach = me.user.role === "coach";
  const [mine, setMine] = React.useState(isCoach);
  const [level, setLevel] = React.useState<"all" | "high" | "medium" | "low">("all");
  const [q, setQ] = React.useState("");
  const [sel, setSel] = React.useState<number | null>(null);
  const ref = React.useRef<HTMLDivElement>(null);
  const rows = (data?.rows ?? [])
    .filter((s) => !mine || s.coach === me.user.username)
    .filter((s) => level === "all" || s.level === level)
    .filter((s) => !q || `${s.name} ${s.niche}`.toLowerCase().includes(q.toLowerCase()))
    .sort((a, b) => b.risk - a.risk || a.name.localeCompare(b.name));
  const scope = (data?.rows ?? []).filter((s) => !mine || s.coach === me.user.username);
  const current = rows.find((s) => s.id === sel) ?? rows[0];
  const pick = (id: number) => { setSel(id); if (matchMedia("(max-width: 1279px)").matches) requestAnimationFrame(() => ref.current?.scrollIntoView({ block: "start" })); };

  return (
    <>
      <PageHeader title="Students" subtitle={ov("Everyone in the programme, the ones slipping at the top. Missed check-ins, low outreach, calls not showing, confidence dropping: you see it before they quit.", "Everyone in the programme, sorted by who needs attention first. Risk comes from the weekly check-ins: missed check-ins, low outreach, calls not showing, falling activity and low confidence.")} actions={<Demo title="Fictional students and check-ins" />} />
      {error !== undefined ? <ErrorBox error={error} /> : data && data.rows.length === 0 ? <StudentsEmpty me={me} go={go} /> : (
        <>
          <div className="mb-4 flex flex-wrap items-center gap-2">
            {isCoach && <Seg value={mine ? "mine" : "all"} onChange={(v) => setMine(v === "mine")} options={[["mine", "My students"], ["all", "Everyone"]]} />}
            <Seg value={level} onChange={(v) => setLevel(v as typeof level)} options={[["all", `All ${scope.length || ""}`], ["high", `High risk ${scope.filter((s) => s.level === "high").length}`], ["medium", `Watch ${scope.filter((s) => s.level === "medium").length}`], ["low", `On track ${scope.filter((s) => s.level === "low").length}`]]} />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name or niche" aria-label="Search students"
              className="ml-auto h-8 w-full rounded-[10px] bg-card px-2.5 text-[13px] ring-1 ring-border outline-none focus:ring-2 focus:ring-[var(--color-focus)] sm:w-56" />
          </div>
          <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,1fr)_360px]">
            <Card className="overflow-hidden p-0">
              {loading && !data ? <div className="p-4"><Skeleton className="h-80" /></div> : rows.length === 0 ? <div className="p-4">{(data?.rows ?? []).length === 0 ? <Empty title="No students yet" hint={ov("When someone joins your programme they show up here with their numbers, check-ins and risk flags. Add your first one from Team or the invite link.", "Students appear here when they join, with their numbers, check-ins and risk flags.")} /> : <Empty title="No students match" hint="Clear the filter or search to see everyone." />}</div> : (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[640px] text-left text-[13px]">
                    <thead><tr className="bg-[var(--color-bg-secondary)] text-[11.5px] text-muted-foreground">
                      <th className="px-4 py-2 font-medium">Student</th><th className="px-2 py-2 font-medium">Coach</th><th className="px-2 py-2 font-medium">Last check-in</th>
                      <th className="px-2 py-2 text-right font-medium">Outreach / wk</th><th className="px-2 py-2 text-right font-medium">Calls shown</th><th className="px-4 py-2 text-right font-medium">Status</th></tr></thead>
                    <tbody>{rows.map((s) => {
                      const c = s.checkins[0]; const d = days(s.last_checkin);
                      return (
                        <tr key={s.id} aria-selected={current?.id === s.id} className={cn("border-t border-border align-top hover:bg-muted/60", current?.id === s.id && "bg-muted")}>
                          <td className="px-4 py-2.5"><button className="text-left font-medium outline-none focus-visible:underline" onClick={() => pick(s.id)}>{plain(s.name)}</button><span className="block text-[12px] text-muted-foreground">{s.niche}</span></td>
                          <td className="px-2 py-2.5 text-muted-foreground">{coachName(s.coach)}</td>
                          <td className={cn("px-2 py-2.5", d !== null && d > 10 ? "text-bad" : "text-muted-foreground")}>{d === null ? "None yet" : d === 0 ? "Today" : `${d} d ago`}</td>
                          <td className="px-2 py-2.5 text-right tabular-nums">{c ? n(c.outreach) : "–"}</td>
                          <td className="px-2 py-2.5 text-right tabular-nums">{c ? `${c.calls_shown}/${c.calls_booked}` : "–"}</td>
                          <td className="px-4 py-2.5 text-right"><Badge tone={LEVEL[s.level][1]}>{LEVEL[s.level][0]}</Badge></td>
                        </tr>);
                    })}</tbody>
                  </table>
                </div>
              )}
            </Card>
            <div ref={ref} className="scroll-mt-4 xl:sticky xl:top-6">{current ? <Detail s={current} /> : !loading && <Card><Empty title="Pick a student" /></Card>}</div>
          </div>
        </>
      )}
    </>
  );
}

function Seg({ value, onChange, options }: { value: string; onChange: (v: string) => void; options: [string, string][] }) {
  return (
    <div role="radiogroup" className="border-l-2 border-rule pl-4 inline-flex p-0.5">
      {options.map(([k, l]) => (
        <button key={k} role="radio" aria-checked={value === k} onClick={() => onChange(k)}
          className={cn("h-7 rounded-[8px] px-2.5 text-[12.5px] whitespace-nowrap transition-colors", value === k ? "bg-foreground text-background" : "text-muted-foreground hover:text-foreground")}>{l}</button>
      ))}
    </div>
  );
}

function Detail({ s }: { s: Student }) {
  const weeks = [...s.checkins].reverse();
  const tot = s.checkins.reduce((t, c) => ({ b: t.b + c.calls_booked, sh: t.sh + c.calls_shown, cl: t.cl + c.clients }), { b: 0, sh: 0, cl: 0 });
  return (
    <Card>
      <CardHeader title={plain(s.name)} subtitle={`${s.niche} · ${s.offer}`} actions={s.demo ? <Demo /> : undefined} />
      <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-[13px]">
        <div><dt className="text-[12px] text-muted-foreground">Goal</dt><dd>{scrub(s.goal)}</dd></div>
        <div><dt className="text-[12px] text-muted-foreground">Coach</dt><dd>{coachName(s.coach)}</dd></div>
        <div><dt className="text-[12px] text-muted-foreground">Joined</dt><dd>{new Date(s.joined + "T12:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short" })} · {s.stage}</dd></div>
        <div><dt className="text-[12px] text-muted-foreground">Risk score</dt><dd className="tabular-nums">{s.risk}/100{s.trend ? ` · outreach ${s.trend}` : ""}</dd></div>
      </dl>
      {s.flags.length > 0 && (
        <div className="mt-4"><p className="mb-1.5 text-[12px] font-medium">Why</p>
          <ul className="grid gap-1 text-[13px]">{s.flags.map((f) => <li key={f} className="flex gap-2"><span aria-hidden className={cn("mt-2 size-1.5 shrink-0 rounded-full", s.level === "high" ? "bg-bad" : "bg-warn")} />{f}</li>)}</ul>
        </div>
      )}
      {weeks.length > 0 ? (
        <div className="mt-4 border-t border-border pt-4">
          <div className="mb-2 flex items-end justify-between gap-3">
            <p className="text-[12px] font-medium">Outreach, last {weeks.length} week{weeks.length === 1 ? "" : "s"}</p>
            {weeks.length > 1 && <Sparkline data={weeks.map((c) => c.outreach)} className="w-28" slot={1} height={28} />}
          </div>
          <div className="overflow-x-auto"><table className="w-full text-[12.5px]">
            <thead><tr className="text-[11.5px] text-muted-foreground"><th className="py-1 text-left font-medium">Week of</th><th className="py-1 text-right font-medium">Outreach</th><th className="py-1 text-right font-medium">Calls</th><th className="py-1 text-right font-medium">Clients</th><th className="py-1 text-right font-medium">Mood</th></tr></thead>
            <tbody>{s.checkins.map((c) => (
              <tr key={c.week} className="border-t border-border"><td className="py-1">{new Date(c.week + "T12:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short" })}</td>
                <td className="py-1 text-right tabular-nums">{c.outreach}</td><td className="py-1 text-right tabular-nums">{c.calls_shown}/{c.calls_booked}</td>
                <td className="py-1 text-right tabular-nums">{c.clients || "–"}</td><td className="py-1 text-right tabular-nums">{c.mood}/5</td></tr>))}</tbody>
          </table></div>
          <p className="mt-2 text-[12px] text-muted-foreground">{tot.sh} of {tot.b} booked calls showed · {tot.cl} client{tot.cl === 1 ? "" : "s"} won in this period.</p>
        </div>
      ) : <p className="mt-4 border-t border-border pt-4 text-[13px] text-muted-foreground">No check-ins yet. The first one is due at the end of their first week.</p>}
      <p className="mt-3 text-[11.5px] text-muted-foreground">Last check-in {s.last_checkin ? ago(new Date(s.last_checkin + "T12:00:00").getTime() / 1000) : "not yet"}.</p>
    </Card>
  );
}

function StudentsEmpty({ me, go }: { me: Me; go: (k: string) => void }) {
  const has = (f: string) => me.features.includes(f);
  return (
    <EmptyCanvas eyebrow="Students"
      title={ov("No students in yet. The moment someone joins, you'll see who's winning and who's about to drop.", "No students yet. When someone joins you'll see who is on track and who needs attention.")}
      hint={ov("Every student lands here with their numbers and weekly check-ins, sorted so the ones slipping are at the top. You catch them before they quit, not after.", "Each student appears with their numbers and weekly check-ins, sorted so anyone slipping is at the top.")}
      actions={[...(has("team") || has("settings") ? [{ label: "Invite your first student", onClick: () => go("team"), primary: true }] : []), ...(has("checkin") ? [{ label: "See the weekly check-in", onClick: () => go("checkin") }] : [])]}
      steps={[
        { title: "Invite them", body: "Send the invite link from Team. They get their own login and only see their own work." },
        { title: "Weekly check-in", body: "Outreach, calls booked, calls shown, clients and confidence: two minutes a week." },
        { title: "Risk flagged early", body: "Missed check-ins, low outreach or falling activity push them to the top with a reason." },
      ]}
      prompts={has(ASK_FEATURE) ? ["Write a weekly check-in form for my students", "How do I spot a student about to quit?", "Draft a nudge for a student who missed a check-in"] : []}
      preview={<GhostRows cols={["Student", "Last check-in", "Outreach / wk", "Status"]} rows={[["Jordan M.", "12 d ago", "8", "High risk"], ["Chris P.", "3 d ago", "41", "Watch"], ["Dana W.", "Today", "96", "On track"], ["Lee S.", "Today", "120", "On track"]]} />} />
  );
}
