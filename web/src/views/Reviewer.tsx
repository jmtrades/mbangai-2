import { ov } from "@/lib/brand";
import * as React from "react";
import { api, type Me, type RunDetail } from "@/lib/api";
import { neutral } from "@/lib/scrub";
import { cn } from "@/lib/utils";
import { Badge, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, Skeleton, useAsync, useIsDemo } from "@/components/ui";
import { ExampleCreatives } from "@/components/media";
import { WorkDeep, type WorkDeepT } from "@/components/DeepReview";
import { AiOffNote, EvidenceList, Inline, Md, RunButton, RunLabel, Section, useElapsed, useLatestRun, useStart, type Evidence } from "@/components/agent";
import { CostLines } from "@/components/credits";

// G17: a criterion passes only on a line quoted from the work; with no evidence it is "not shown" (left out of the score)
interface Criterion { key: string; label: string; weight: number; score: number; issue: string; quote?: string; fix: string; refs?: string[]; status?: "pass" | "fail" | "not_assessable"; shown_as?: string; evidence?: string }
interface Counts { pass: number; fail: number; not_assessable: number; total: number; assessed: number }
interface Review {
  type: string; type_label: string; score: number | null; unfetchable?: boolean; not_reviewed?: boolean; blocked?: string | null; mode: string; criteria: Criterion[]; counts?: Counts; summary: string; top_fixes: string[]; rewrite?: string;
  checks: { words: number; guardrail_flags: string[] }; evidence: Evidence[]; deep?: WorkDeepT | null;
}
// retest 29b01706 #5 (G3/G16): a link is reviewed from what is AT the link (the server opens it); a valid http(s) link enables Review
const LINK = /https?:\/\/[^\s<>"')\]]+/i;
function reviewLink(t: string): string {
  const m = (t || "").match(LINK); if (!m) return "";
  try { const u = new URL(m[0].replace(/[.,;:!?]+$/, "")); return (u.protocol === "http:" || u.protocol === "https:") && /\.[a-z]{2,}$/i.test(u.hostname) ? u.href : ""; } catch { return ""; }
}
function reviewBlocker(t: string): string {
  if (reviewLink(t) || (t || "").trim().length >= 20) return "";
  if (!(t || "").trim()) return "Paste the work, or a link to the page or video, to review it.";
  if (/https?:|www\./i.test(t)) return "That link isn't complete. Paste the full address, starting with https://";
  return "Add a bit more: at least 20 characters of copy, or a full link starting with https://";
}
const SAMPLE = "(DEMO sample) Are you a business owner who wants to unlock more growth? Our agency helps businesses elevate their marketing with cutting-edge strategies. We run Facebook ads, Google ads and email. Click the link to learn more, or DM me, or book a call today!";

export default function Reviewer({ me }: { me: Me; go: (k: string) => void }) {
  const cfg = useAsync(() => api<{ rubrics: Record<string, string> }>("/api/config"));
  const latest = useLatestRun<Review>("reviewer");
  const [text, setText] = React.useState("");
  const [kind, setKind] = React.useState("auto");
  const pitch = useIsDemo();
  const { start, busy, error } = useStart<Review>("/api/review", (r) => latest.setRun(r));
  const secs = useElapsed(busy);
  const review = () => { latest.setRun(null); void start({ text, kind }); };   // G33: the old result goes as soon as a new review starts
  const run = latest.run;
  const o = run?.output;
  const link = reviewLink(text);
  const why = reviewBlocker(text);
  return (
    <>
      <PageHeader title="Work reviewer" subtitle={ov("Drop in a student's ad, VSL, funnel page, DM script or call. It scores it against the rules and tells them the fixes that actually move the needle, line by line.", "Scores a student's ad, VSL, funnel page, DM script or call transcript against the course's own rules, with the fixes that matter most and the lines they come from.")} />
      <div className="grid gap-4 xl:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <Card className="self-start">
          <label className="text-[12px] font-medium text-muted-foreground" htmlFor="rk">What is it?</label>
          <select id="rk" value={kind} onChange={(e) => setKind(e.target.value)} className="mt-1 mb-3 h-9 w-full rounded-[10px] bg-card px-2.5 text-[13px] ring-1 ring-border">
            <option value="auto">Auto-detect</option>
            {Object.entries(cfg.data?.rubrics ?? {}).map(([k, v]) => <option key={k} value={k}>{neutral(v)}</option>)}
          </select>
          <label className="text-[12px] font-medium text-muted-foreground" htmlFor="rt">The work</label>
          <textarea id="rt" value={text} onChange={(e) => setText(e.target.value)} placeholder="Paste ad copy, a VSL script, a funnel page, a DM script or a call transcript, or a link to the page or video"
            className="mt-1 min-h-[180px] w-full rounded-[12px] bg-card p-3 text-[13.5px] leading-[1.55] ring-1 ring-border outline-none focus-visible:ring-2 focus-visible:ring-ring" />
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <RunButton label="Review" busyLabel={link ? "Opening the link and reviewing…" : "Reviewing… (about 30 seconds)"} busy={busy} disabled={!!why} onClick={review} />
            {<button type="button" className="text-[12.5px] text-muted-foreground underline underline-offset-2" onClick={() => { setText(SAMPLE); setKind("ad"); }}>{pitch ? "Use the sample ad" : "Practice example (not your data)"}</button>}
            <Demo />
          </div>
          {why ? <p className="mt-2 text-[12.5px] text-muted-foreground" role="status" data-testid="review-why-disabled">{why}</p>
            : link ? <p className="mt-2 text-[12.5px] text-muted-foreground" data-testid="review-link-note">I'll open this link and review what's on it. If it can't be opened, nothing is scored and no credits are used.</p> : null}
          <CostLines className="mt-3" items={[{ key: "work_review", label: "A review", note: "nothing is charged if the link can't be opened or there's too little to review" }]} />
          <AiOffNote className="mt-3" what="Reviewing" />
          {error !== undefined && <div className="mt-3"><ErrorBox error={error} /></div>}
          {error instanceof Error && error.message.includes("Upload the video file instead") && (   /* G15: the working upload path */
            <a href="#/agent" className="mt-2 inline-flex text-[13px] font-medium text-signal underline underline-offset-2" data-testid="review-upload-video">Upload the video in the AI chat</a>)}
        </Card>
        <div className="grid min-w-0 gap-4">
          {latest.error !== undefined ? <ErrorBox error={latest.error} />
            : busy ? <Card aria-busy="true"><p role="status" className="mb-3 text-[13px] text-muted-foreground">{secs < 6 ? (link ? "Opening the link…" : "Reading your work…") : secs < 25 ? "Checking it against each rule…" : "Writing the fixes and the rewrite…"} {secs}s{secs > 120 ? ". Long pieces can take a few minutes." : ""}</p><Skeleton className="mb-3 h-8 w-40" /><Skeleton className="h-28" /></Card>
            : latest.loading ? <Card><Skeleton className="mb-3 h-8 w-40" /><Skeleton className="h-28" /></Card>
            : !o || !run ? <Card><Empty art title={me.user.role === "student" ? "No reviews yet" : "No reviews yet"} hint="Paste a piece of work and press Review." /></Card>
            : <ReviewView run={run} o={o} />}
        </div>
      </div>
      <div className="mt-4"><ExampleCreatives onUse={(c) => { setText(c); setKind("ad"); window.scrollTo({ top: 0, behavior: "smooth" }); }} /></div>
    </>
  );
}

function ReviewView({ run, o }: { run: RunDetail<Review>; o: Review }) {
  if (o.unfetchable || o.not_reviewed || !o.criteria?.length) return <Card><p className="text-[13.5px]">{neutral(o.summary || "I couldn't open this - paste the transcript and I'll review it. Nothing was scored and no credits were used.")}</p></Card>;
  const n = o.counts ?? countOf(o.criteria);
  return (
    <>
      <Card>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-[12px] text-muted-foreground">{neutral(o.type_label)}{o.mode !== "ai" ? " · scored by rules" : ""}</p>
            {o.score === null || o.score === undefined
              ? <p className="mt-1 text-[15px] font-medium" data-testid="review-no-score">No overall score: only {n.assessed} of {n.total} rules could be checked from what's in the work</p>
              : <p className="mt-1 flex items-baseline gap-2"><span className="text-[34px] leading-none font-semibold tabular-nums tracking-[-0.02em]">{o.score}</span><span className="text-[13px] text-muted-foreground">/100</span></p>}
          </div>
          <div className="flex items-center gap-1.5"><Demo /></div>
        </div>
        {o.blocked ? <p className="mt-2 text-[13px] font-medium text-bad">{neutral(o.blocked)}</p> : null}
        <div className="mt-2"><RunLabel run={run} /></div>
        {!o.deep && <Md text={o.summary} className="mt-3" />}
        {o.checks?.guardrail_flags?.length ? <p className="mt-3 text-[12.5px] text-bad">Copy-rule flags in the work: {neutral(o.checks.guardrail_flags.join("; "))}</p> : null}
      </Card>
      {!o.deep && o.top_fixes?.length ? (
        <Card>
          <CardHeader title="Top fixes" subtitle="Do these first" />
          <ol className="grid list-decimal gap-1.5 pl-5 text-[13.5px] leading-[1.55] marker:text-muted-foreground">{o.top_fixes.map((f, i) => <li key={i}><Inline text={neutral(f)} /></li>)}</ol>
          {o.rewrite ? <Section title="Suggested opening, rewritten" className="mt-4"><div className="border-l-2 border-rule pl-4 py-3 text-[13px] leading-[1.6]">{neutral(o.rewrite)}</div></Section> : null}
        </Card>
      ) : null}
      {o.deep ? <WorkDeep d={o.deep} /> : null}
      {o.deep && <p className="mt-2 text-[12px] font-medium uppercase tracking-wide text-muted-foreground">Rules check (scored criteria{o.evidence?.length ? ", cited" : ""})</p>}
      <Card>
        <CardHeader title="Criteria" subtitle={`${n.pass} of ${n.total} pass · ${n.fail} to fix${n.not_assessable ? ` · ${n.not_assessable} not shown (left out of the score)` : ""}`} />
        <ul className="grid gap-4">
          {o.criteria.map((c) => (
            <li key={c.key} className="grid gap-1.5 border-t border-border pt-3 first:border-0 first:pt-0">
              <div className="flex items-baseline justify-between gap-3"><p className="text-[13.5px] font-medium">{neutral(c.label)}</p>
                {c.status === "not_assessable" ? <Badge>{c.shown_as || "Not shown"}</Badge> : <span className="flex items-center gap-1.5"><Badge tone={st(c) === "pass" ? "ok" : "warn"}>{st(c) === "pass" ? "Pass" : "To fix"}</Badge><span className="text-[12.5px] tabular-nums text-muted-foreground">{c.score}/10</span></span>}</div>
              {c.status !== "not_assessable" && <div className="h-1.5 overflow-hidden rounded-full bg-muted"><div className={cn("h-full rounded-full", c.score >= 7 ? "bg-ok" : c.score >= 4 ? "bg-warn" : "bg-bad")} style={{ width: `${c.score * 10}%` }} /></div>}
              {!c.quote && c.evidence ? <p className="text-[12.5px] text-muted-foreground">{neutral(c.evidence)}</p> : null}
              {c.quote ? <blockquote className="border-l-2 border-border pl-2.5 text-[12.5px] text-muted-foreground">“{neutral(c.quote)}”</blockquote> : null}
              <p className="text-[13px]"><Inline text={neutral(c.issue)} /></p>
              {(c.fix || "").trim() ? <p className="text-[13px]"><span className="text-[12px] font-medium text-muted-foreground">Fix: </span><Inline text={neutral(c.fix)} /></p> : null /* P1-1: no blank "Fix:" row */}
            </li>
          ))}
        </ul>
      </Card>
      {o.evidence?.length ? (
        <Card>
          <CardHeader title="Course rules cited" subtitle="The passages the scores and fixes rest on" actions={<Badge>{o.evidence.length} passage{o.evidence.length === 1 ? "" : "s"}</Badge>} />
          <EvidenceList items={o.evidence} max={8} />
        </Card>
      ) : null}
    </>
  );
}

const st = (c: Criterion) => c.status ?? (c.score >= 7 ? "pass" : "fail");   // a review saved before G17 has no status
function countOf(cs: Criterion[]): Counts {
  const pass = cs.filter((c) => st(c) === "pass").length, na = cs.filter((c) => st(c) === "not_assessable").length;
  return { pass, fail: cs.length - pass - na, not_assessable: na, total: cs.length, assessed: cs.length - na };
}
