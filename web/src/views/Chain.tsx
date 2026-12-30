import * as React from "react";
import { useRead } from "@/lib/useRead";
import { api, runAgent, type Me, type RunDetail } from "@/lib/api";
import { Badge, Button, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, Skeleton, useAsync } from "@/components/ui";
import { SourceList, type Source } from "@/components/sources";
import { ago, when } from "@/lib/format";
import { neutral } from "@/lib/scrub";
import { cn } from "@/lib/utils";

interface Step {
  step: string; label: string; kind: string; method: string; body: string; preview: string | null; queue_id: number; queue_status: string;
  citations: Source[]; evidence: (Source & { kind?: string })[]; missing_citations: number;
  critique: { score: number; pass_bar: number; passed: boolean; status?: string; blocking: { label: string }[]; rules: { key: string; label: string; pass: boolean }[] };
  ai_slot: { status: string; reason: string; would_add: string }; excluded?: { title?: string; note: string }[];
}
interface Chain { student: string; demo: boolean; label: string; passed: number; needs_human: unknown[]; queued: number[]; sent: number; published: number; note: string; steps: Step[] }
interface RunRow { id: number; status: string; started: number; finished: number | null; title: string }
interface QItem { id: number; status: string }

const Q_STATUS: Record<string, [string, "neutral" | "ok" | "warn" | "bad"]> = {
  pending: ["Waiting for approval", "warn"], approved: ["Approved", "ok"], rejected: ["Rejected", "neutral"], blocked_guardrail: ["Held by copy rules", "bad"], archived_demo: ["Archived", "neutral"],
};

export default function ChainView({ me, go }: { me: Me; go: (k: string) => void }) {
  const runs = useRead(signal => api<RunRow[]>("/api/runs?agent=webinar_chain&limit=10", undefined, undefined, signal), []);
  const latest = (runs.data ?? []).find((r) => r.status === "done");
  const [run, setRun] = React.useState<RunDetail<Chain> | null>(null);
  const [err, setErr] = React.useState<unknown>();
  const [busy, setBusy] = React.useState(false);
  const canQueue = me.features.includes("queue") && me.user.role === "owner";
  const queue = useAsync(() => (canQueue ? api<QItem[]>("/api/queue?status=&limit=300") : Promise.resolve([] as QItem[])), [canQueue]);
  const detail = useRead(async signal => {
    const result = await api<RunDetail<Chain>>("/api/runs/" + latest!.id, undefined, undefined, signal);
    if (!result.output) throw new Error("This run has no completed output yet.");
    return result;
  }, [latest?.id], !!latest && !run);

  const again = async () => {
    setBusy(true); setErr(undefined);
    try { const r = await runAgent<Chain>("/api/chain/webinar", {}); setRun(r); runs.reload(); queue.reload(); } catch (e) { setErr(e); } finally { setBusy(false); }
  };
  const o = run?.output ?? detail.data?.output;
  const live = (s: Step) => (queue.data ?? []).find((q) => q.id === s.queue_id)?.status ?? s.queue_status;

  return (
    <>
      <PageHeader title="Webinar chain"
        subtitle="One student's webinar built end to end from your materials: offer and hook, slide script, registration page, thank-you page, show-up sequence, replay and follow-up. Each step is checked against your standards and waits in the approval queue. Nothing is published or sent."
        actions={<Button size="sm" onClick={again} disabled={busy}>{busy ? "Building…" : me.user.demo ? "Run again for the DEMO student" : "Build it for my offer"}</Button>} />
      {err !== undefined && <div className="mb-4"><ErrorBox error={err} /></div>}
      {runs.error !== undefined ? <ErrorBox error={runs.error} onRetry={runs.reload} /> : detail.error !== undefined ? <ErrorBox error={detail.error} onRetry={detail.reload} /> : runs.loading && !runs.data ? <Skeleton className="h-96" /> : !latest && !o ? (
        <Card><Empty title="No chain has run yet" hint={me.user.demo ? "Run it for the DEMO student to see each step, its check and its draft." : "Builds your own workshop from your offer doc and Live data. Every step is a draft in the approval queue; nothing is published."} /></Card>
      ) : !o ? <Skeleton className="h-96" /> : (
        <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,1fr)_300px]">
          <Card className="p-0">
            <div className="flex flex-wrap items-start justify-between gap-3 border-b border-border px-5 py-4">
              <div>
                <p className="text-[12px] text-muted-foreground">Student</p>
                <p className="text-[16px] font-semibold tracking-[-0.01em]">{neutral(o.student)}</p>
              </div>
              {o.demo && <Demo title={o.label} />}
            </div>
            <ol className="relative px-5 py-2">
              {o.steps.map((s, i) => <StepRow key={s.step} s={s} i={i} last={i === o.steps.length - 1} status={live(s)} onOpen={canQueue ? () => go(`queue?item=${s.queue_id}`) : undefined} />)}
            </ol>
          </Card>
          <div className="grid gap-4 xl:sticky xl:top-6">
            <Card>
              <CardHeader title="This run" subtitle={run ? `${when(run.started)} · ${ago(run.started)}` : undefined} />
              <dl className="grid grid-cols-2 gap-3">
                <Fact k="Steps passing" v={`${o.passed}/${o.steps.length}`} />
                <Fact k="Drafts queued" v={String(o.queued.length)} />
                <Fact k="Sent" v={String(o.sent)} />
                <Fact k="Published" v={String(o.published)} />
              </dl>
              <p className="mt-3 text-[12px] text-muted-foreground">{neutral(o.note)}</p>
              {run?.finished ? <p className="mt-2 text-[12px] text-muted-foreground">Built in {Math.max(0.1, run.finished - run.started).toFixed(1)}s from templates and your material. No AI used.</p> : null}
            </Card>
            {o.demo && <Card className="text-[12.5px] text-muted-foreground"><Demo className="mb-2" /><p>{neutral(o.label)}</p></Card>}
          </div>
        </div>
      )}
    </>
  );
}

function Fact({ k, v }: { k: string; v: string }) {
  return <div><dt className="text-[12px] text-muted-foreground">{k}</dt><dd className="text-[20px] leading-tight font-semibold tabular-nums">{v}</dd></div>;
}

// The chain mixes SOPs and lessons whose provenance isn't confirmed, so runs saved before 21 Oct 12:41 that say
// "Programme method" show the neutral label (operator_ai/provenance.py; no ownership claim).
const chainMethod = (m: string) => (m === "Programme method" ? "Proven approach" : neutral(m));

function StepRow({ s, i, last, status, onOpen }: { s: Step; i: number; last: boolean; status: string; onOpen?: () => void }) {
  // ?step=N in the hash opens that step instead of the first (deep link; read-only)
  const want = Number(new URLSearchParams(location.hash.split("?")[1] ?? "").get("step")) || 1;
  const [open, setOpen] = React.useState(i === want - 1);
  const pass = s.critique.passed ?? s.critique.score >= s.critique.pass_bar;
  const st = Q_STATUS[status] ?? [status, "neutral" as const];
  const lines = s.body.split("\n").filter(Boolean);
  return (
    <li className="relative grid grid-cols-[28px_minmax(0,1fr)] gap-x-3 py-3">
      {!last && <span aria-hidden className="absolute top-10 bottom-0 left-[13px] w-px bg-border" />}
      <span className={cn("z-[1] grid size-7 place-items-center rounded-full text-[12px] font-semibold ring-1", pass ? "bg-card text-foreground ring-border" : "bg-[color-mix(in_oklab,var(--bad)_8%,var(--card))] text-bad ring-[color-mix(in_oklab,var(--bad)_35%,var(--border))]")}>{i + 1}</span>
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <button onClick={() => setOpen((v) => !v)} aria-expanded={open} className="text-left text-[14px] font-semibold tracking-[-0.01em] hover:underline hover:underline-offset-2">{s.label}</button>
          <Badge tone={pass ? "ok" : "bad"}>Self-check {s.critique.score}/100</Badge>
          <Badge tone={st[1]}>{st[0]}</Badge>
        </div>
        <p className="mt-0.5 text-[12px] text-muted-foreground">{chainMethod(s.method)} · draft in the queue{s.citations.length ? ` · ${s.citations.length} check${s.citations.length === 1 ? "" : "s"}` : ""}</p>
        {!open ? (
          <p className="mt-1.5 line-clamp-2 text-[13px] text-muted-foreground">{neutral((lines.slice(1, 3).join(" ") || lines[0]).replace(/(^|\s)#{1,6}\s+/g, "$1").replace(/\*\*/g, ""))}</p>
        ) : (
          <div className="mt-3 grid gap-3">
            <pre className="max-h-80 overflow-auto rounded-[12px] bg-[var(--color-bg-secondary)] p-3 font-sans text-[13px] leading-[1.6] whitespace-pre-wrap">{neutral(s.body)}</pre>
            {!pass && s.critique.blocking?.length ? <p className="text-[12.5px] text-bad">Needs a human: {s.critique.blocking.map((b) => neutral(b.label)).join("; ")}</p> : null}
            <div className="grid gap-3 md:grid-cols-2">
              <div><p className="mb-1.5 text-[12px] font-medium">Rules it follows</p><SourceList items={s.citations} max={4} /></div>
              <div><p className="mb-1.5 text-[12px] font-medium">Checks</p>
                <ul className="grid gap-1 text-[12px]">{(s.critique.rules ?? []).slice(0, 6).map((r) => (
                  <li key={r.key} className="flex gap-2"><span className={cn("mt-1.5 size-1.5 shrink-0 rounded-full", r.pass ? "bg-ok" : "bg-bad")} aria-hidden /><span className={r.pass ? "text-muted-foreground" : ""}>{neutral(r.label)}<span className="sr-only">{r.pass ? " (passes)" : " (fails)"}</span></span></li>))}
                </ul>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {onOpen && <Button size="sm" onClick={onOpen}>Open draft in approval queue</Button>}
              {s.preview && <a className="inline-flex h-7 items-center rounded-[10px] px-2.5 text-[12.5px] ring-1 ring-border hover:bg-muted" href={`/api/chain/preview/${s.preview}`} target="_blank" rel="noopener noreferrer">Open page preview</a>}
              {s.excluded?.length ? <span className="block text-[12px] text-muted-foreground">{s.excluded.length} retrieved passage{s.excluded.length > 1 ? "s" : ""} left out: {s.excluded[0].note}</span> : null}
              <span className="text-[12px] text-muted-foreground">AI pass off (no budget). With AI: {neutral(s.ai_slot.would_add).replace(/^AI would /, "it would ")}</span>
            </div>
          </div>
        )}
      </div>
    </li>
  );
}
