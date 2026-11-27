import * as React from "react";
import { api, runAgent, type Me, type RunDetail } from "@/lib/api";
import { ago } from "@/lib/format";
import { scrub, shortLabel, sourceOnly } from "@/lib/scrub";
import { Button, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, Skeleton, useAsync, useMaterial } from "@/components/ui";
import { StillStrip, WhereFrom, type Source } from "@/components/sources";
import { CitationMarker, SourceCitationRail, type CitationSource } from "@/components/ui/source-citation-rail";

interface Cite { ref: string; title: string; kind: string; file?: string; lines?: string; quote?: string; doc_id?: string; label?: string; group?: string; preview?: string; note?: string; at?: string }
interface CoachAction { id: string; label: string; kind: string; needs_approval?: boolean; note?: string }
interface Answer { actions?: CoachAction[]; fallback?: boolean; stills?: string[]; answer: string; mode?: "rules"; best_practice?: boolean; covered: "yes" | "partial" | "no" | string; citations: Cite[]; related?: Cite[]; excluded?: { note: string }[]; budget_note?: string; replayed?: { label: string }; language?: { detected: string; note: string; searched_as: string } }
interface RunRow { id: number; agent: string; title: string; status: string; started: number; asked_by?: string | null; replayed_from?: number | null }

const KIND: Record<string, string> = { sop: "SOP", transcript: "Course lesson", lesson: "Course lesson", note: "Programme notes", reference: "Programme library" };
const EXAMPLES = ["How do I cut no-shows on booked calls?", "What are the parts of a VSL script?", "Should I run webinars weekly or monthly?"];

/** Course-relative label for a citation; never shows file paths or names from outside the programme. */
function toSource(c: Cite): CitationSource {
  const idx = Number(c.ref.replace(/\D/g, "")) || 0;
  if (c.group && c.label) return { id: c.ref, index: idx, title: shortLabel(c.label), type: c.kind?.toLowerCase() === "sop" ? "docs" : "article",
    domain: sourceOnly(c.group), location: c.at ? `at ${c.at}` : undefined, excerpt: sourceOnly(c.preview ?? "") };   // attribution-v1 member shape
  return { id: c.ref, index: idx, title: scrub(c.title), type: c.kind === "sop" ? "docs" : "article", domain: KIND[c.kind] ?? "Programme material",
    location: c.lines ? `lines ${c.lines}` : undefined, excerpt: scrub(c.quote).replace(/^…/, "").trim() };
}

/** Minimal, safe markdown: paragraphs, "- " bullets, **bold**, and [S#] citation markers. No HTML is ever injected. */
function Inline({ text, known }: { text: string; known: Set<string> }) {
  const parts = text.split(/(\*\*[^*]+\*\*|\[S\d+\])/g).filter(Boolean);
  return <>{parts.map((p, i) => {
    const m = p.match(/^\[(S\d+)\]$/);
    if (m) return known.has(m[1]) ? <CitationMarker key={i} source={m[1]} /> : null;
    if (p.startsWith("**") && p.endsWith("**")) return <strong key={i} className="font-semibold">{p.slice(2, -2)}</strong>;
    return <React.Fragment key={i}>{p}</React.Fragment>;
  })}</>;
}
function AnswerBody({ text, known }: { text: string; known: Set<string> }) {
  const blocks: { list: boolean; lines: string[] }[] = [];
  for (const raw of text.split("\n")) {
    const line = raw.trimEnd(); if (!line.trim()) { blocks.push({ list: false, lines: [] }); continue; }
    const li = /^\s*[-*]\s+/.test(line); const last = blocks[blocks.length - 1];
    if (last && last.list === li && last.lines.length && li) last.lines.push(line.replace(/^\s*[-*]\s+/, ""));
    else blocks.push({ list: li, lines: [li ? line.replace(/^\s*[-*]\s+/, "") : line] });
  }
  return <div className="grid gap-3 text-[14px] leading-[1.65]">{blocks.filter((b) => b.lines.length).map((b, i) => b.list
    ? <ul key={i} className="grid list-disc gap-1.5 pl-5 marker:text-muted-foreground">{b.lines.map((l, j) => <li key={j}><Inline text={l} known={known} /></li>)}</ul>
    : <p key={i}>{b.lines.map((l, j) => <Em key={j} text={l} known={known} />)}</p>)}</div>;
}
/** `_note_` segments (the engine's mode notes) render as quiet emphasis instead of raw underscores. */
function Em({ text, known }: { text: string; known: Set<string> }) {
  // live fix 11: a note anywhere on the line (not only at its start) renders as emphasis, never as raw underscores
  return <>{text.split(/((?<![A-Za-z0-9])_[^_\n]+_(?![A-Za-z0-9]))/).filter(Boolean).map((seg, k) => /^_[^_]+_$/.test(seg)
    ? <em key={k} className="text-[13px] text-muted-foreground not-italic">{seg.slice(1, -1)} </em> : <Inline key={k} text={seg} known={known} />)}</>;
}

/** The engine's mode line ("only partly covers this; below is what it does say") is replaced by the quiet coverage label above. */
function clean(t: string) {
  return scrub(t).replace(/^\s*_The course material only partly covers this;[^_]*_\s*/i, "").replace(/^\s*\*\*The course material doesn't cover this\.\*\*\s*/i, "");
}
const GAP_RX = /\n?\s*_Not from the lessons — best practice\._\s*\n?/;   // legacy saved answers only; new answers carry provenance as metadata
/** Answer body, with any best-practice part set apart in its own labelled panel so it can never be mistaken for the lessons. */
function AnswerWithGap({ text, known }: { text: string; known: Set<string> }) {
  const [main, gap] = text.split(GAP_RX);
  return <>
    {main.trim() && <AnswerBody text={main} known={known} />}
    {gap !== undefined && gap.trim() && (
      <section aria-label="Extra plays" className="mt-5 rounded-[12px] border border-border bg-[var(--color-bg-secondary)] px-4 py-3.5">
        <p className="mb-2 text-[11px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">Extra plays</p>
        <AnswerBody text={gap} known={new Set()} />
      </section>
    )}
  </>;
}
function CoverageDot({ covered }: { covered: null | "partly" | "not" }) {
  const c = covered === null ? "var(--ok, #2f8f5b)" : covered === "partly" ? "var(--warn, #c98a1b)" : "var(--muted-foreground)";
  return <span aria-hidden className="inline-block size-2 rounded-full" style={{ background: c }} />;
}

/** Delphi parity P1-1: the next job a covered answer offers. Starting one opens it in the AI chat; nothing is sent or spent from here. */
function NextSteps({ runId, actions, go }: { runId: number; actions: CoachAction[]; go: (k: string) => void }) {
  const [busy, setBusy] = React.useState(""); const [started, setStarted] = React.useState(""); const [err, setErr] = React.useState("");
  if (!actions.length) return null;
  const start = async (a: CoachAction) => {
    setBusy(a.id); setErr("");
    try { await api(`/api/coach/actions/${encodeURIComponent(a.id)}/start`, { run_id: runId }); setStarted(a.id); }
    catch (e) { setErr(e instanceof Error ? e.message : "That didn't start. Try again."); }
    finally { setBusy(""); }
  };
  return (
    <section aria-label="Next steps" className="mt-5 rounded-[12px] border border-border bg-[var(--color-bg-secondary)] px-4 py-3.5">
      <p className="mb-1 text-[11px] font-semibold uppercase tracking-[0.08em] text-muted-foreground">Next steps</p>
      <p className="mb-3 text-[12.5px] text-muted-foreground">{scrub(actions[0].note ?? "Anything that would send or spend waits in your approval queue until you approve it.")}</p>
      {started
        ? <div className="flex flex-wrap items-center gap-3 text-[13px]"><span role="status">Started in your AI chat. Nothing has been sent.</span><Button variant="primary" onClick={() => go("agent")}>Open the chat</Button></div>
        : <div className="flex flex-wrap gap-2">{actions.map((a) => <Button key={a.id} disabled={!!busy} onClick={() => start(a)}>{busy === a.id ? "Starting…" : scrub(a.label)}</Button>)}</div>}
      {err ? <p role="alert" className="mt-2 text-[12.5px] text-[var(--danger,#b42318)]">{scrub(err)}</p> : null}
    </section>
  );
}

function AnswerView({ question, a, staff = false, runId, go }: { question: string; a: Answer; staff?: boolean; runId?: number; go?: (k: string) => void }) {
  const sources = (a.citations ?? []).map(toSource).sort((x, y) => x.index - y.index);
  const known = new Set(sources.map((s) => s.id));
  const covered = a.covered === undefined || a.covered === "yes" ? null : a.covered === "no" ? "not" : "partly";   // members get no coverage field (F-022)
  const m = useMaterial();
  const related = (a.related ?? []).slice(0, 4).map(toSource);
  return (
    <Card>
      <p className="text-[12px] font-medium text-muted-foreground">Question</p>
      <h2 className="mt-0.5 mb-4 text-[16px] font-semibold tracking-[-0.01em]">{scrub(question)}</h2>
      <div className="mb-4 flex flex-wrap items-center gap-2 text-[12px] text-muted-foreground">
        <CoverageDot covered={covered} />
        <span>{sources.length ? `Answered from ${m.src}` : "Coaching answer"}{staff && covered !== null ? ` · ${sources.length ? "lessons + general expertise" : "general expertise (not cited)"}` : ""}</span>
        {a.fallback ? <><span aria-hidden>·</span><span>Built-in version (no AI used, no credits)</span></> : a.mode === "rules" ? <><span aria-hidden>·</span><span>Search-only answer</span></> : a.budget_note && !a.replayed ? <><span aria-hidden>·</span><span>AI answer</span></> : null}
        {a.replayed ? <><span aria-hidden>·</span><span>Saved answer</span></> : null}
      </div>
      {sources.length ? (
        <SourceCitationRail sources={sources} layout="rail" title={(a.citations ?? []).some((c) => c.group) ? "Sources" : "Sources from your course"}>
          {a.language && <p lang="und" className="border-l-2 border-rule pl-4 mb-3 py-2 text-[12.5px] leading-[1.5]"><span className="font-medium">{a.language.detected}</span> · {a.language.note} <span className="text-muted-foreground">(searched as “{a.language.searched_as}”)</span></p>}
          <AnswerWithGap text={clean(a.answer)} known={known} />
          {(a.citations ?? []).some((c) => c.group && c.label)
            ? <WhereFrom items={(a.citations ?? []).filter((c) => c.group && c.label) as Source[]} className="mt-5" />
            : <p className="mt-5 text-[12px] text-muted-foreground">Each marker opens the exact passage it rests on.</p>}
        </SourceCitationRail>
      ) : (
        <>
          <AnswerWithGap text={clean(a.answer).replace(/\s*\(Closest related:[\s\S]*$/, "")} known={known} />
          {related.length > 0 && (
            <div className="mt-5">
              <p className="mb-2 text-[12px] font-medium text-muted-foreground">Closest passages</p>
              <SourceCitationRail sources={related.map((s, i) => ({ ...s, index: i + 1 }))} layout="cards" title="Closest passages"><span /></SourceCitationRail>
            </div>
          )}
        </>
      )}
      <StillStrip urls={[...(a.stills ?? []), ...(a.citations ?? []).map((c) => (c as { still?: string | null }).still)]} className="mt-4" />
      {runId && go ? <NextSteps key={runId} runId={runId} actions={(a.actions ?? []).filter((x) => x && typeof x.id === "string" && typeof x.label === "string")} go={go} /> : null}
      {a.mode === "rules" ? <p className="mt-4 text-[12px] text-muted-foreground">The AI is switched off for this workspace, so these are the closest lines from the lessons, picked by search.</p> : null}
      {a.excluded?.length ? <details className="mt-4 text-[12px] text-muted-foreground"><summary className="cursor-pointer select-none">{a.excluded.length} passage{a.excluded.length > 1 ? "s" : ""} set aside</summary><p className="mt-1">{a.excluded[0].note.replace(/^Not used:\s*/i, "")}</p></details> : null}
    </Card>
  );
}

/** The 14 most recent answered questions, with the open one kept in the list even if it is older. */
function listed(all: RunRow[], open: RunDetail<Answer> | null) {
  const seen = new Set<string>(); const rows: RunRow[] = [];
  for (const r of all) { const k = r.title.replace(/^Coach:\s*/, "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim(); if (seen.has(k)) continue; seen.add(k); rows.push(r); }
  const top = rows.slice(0, 14);
  if (!open || top.some((r) => r.id === open.id)) return top;
  return [{ id: open.id, agent: open.agent, title: open.title, status: open.status, started: open.started }, ...top.slice(0, 13)];
}

export default function Coach({ me, go }: { me: Me; go: (k: string) => void }) {
  const ws = !!me.tenant; const m = useMaterial();
  const staff = ["owner", "coach"].includes(me.user.role);
  const recent = useAsync(() => api<RunRow[]>("/api/runs?agent=coach&students=1&limit=40"));
  const aiState = useAsync(() => api<{ on: boolean; message: string | null }>("/api/coach/status"));
  const [sel, setSel] = React.useState<number | null>(null);
  const [run, setRun] = React.useState<RunDetail<Answer> | null>(null);
  const [q, setQ] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [err, setErr] = React.useState<unknown>();
  const answered = (recent.data ?? []).filter((r) => r.status === "done");

  React.useEffect(() => {   // open the most recent answered question that the course covers, so the page is never blank for staff
    if (sel !== null || !answered.length) return;
    const fromHash = Number(new URLSearchParams(location.hash.split("?")[1]).get("run"));
    setSel(fromHash || answered[0].id);
  }, [answered.length]); // eslint-disable-line
  React.useEffect(() => {
    if (sel === null) return;
    setErr(undefined); api<RunDetail<Answer>>(`/api/runs/${sel}`).then(setRun, setErr);
  }, [sel]);

  const ask = async (e?: React.FormEvent) => {
    e?.preventDefault(); const question = q.trim(); if (!question || busy) return;
    setBusy(true); setErr(undefined); setRun(null);
    try { const r = await runAgent<Answer>("/api/coach", { question, history: [] }); setRun(r); setSel(r.id); setQ(""); recent.reload(); }
    catch (x) { setErr(x); } finally { setBusy(false); }
  };
  const question = run ? (run.title || "").replace(/^Coach:\s*/, "") : "";

  return (
    <>
      <PageHeader title={ws ? "Ask the coach" : "Ask the course"} subtitle={ws ? "Answers come from the material in this workspace, linked to the passages behind them where one applies. Where it's thin, you still get a straight answer in the same method." : "Answers come from the programme's lessons and SOPs, linked to the passages behind them where one applies. Where the lessons are thin, you still get a straight answer in the same method."} />
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[280px_minmax(0,1fr)]">
        <Card className="order-2 h-fit p-4 xl:order-none xl:sticky xl:top-6">
          <CardHeader title={staff ? "Recent questions" : "Your questions"} subtitle={staff ? "Asked by your students" : "Only you and your coach see these"} actions={me.user.demo ? <Demo /> : undefined} />
          {recent.error !== undefined ? <ErrorBox error={recent.error} /> : recent.loading && !recent.data ? <Skeleton className="h-40" /> : answered.length ? (
            <ul className="-mx-1 grid max-h-[60vh] gap-0.5 overflow-y-auto">{listed(answered, run).map((r) => (
              <li key={r.id}><button onClick={() => setSel(r.id)} aria-current={r.id === sel ? "true" : undefined}
                className={`w-full rounded-[10px] px-2 py-1.5 text-left text-[13px] outline-none focus-visible:ring-2 focus-visible:ring-ring ${r.id === sel ? "bg-[var(--color-bg-secondary)] ring-1 ring-border" : "hover:bg-[var(--color-bg-secondary)]"}`}>
                <span className="line-clamp-2">{scrub(r.title.replace(/^Coach:\s*/, ""))}</span><span className="text-[11.5px] text-muted-foreground">{staff && r.asked_by ? `${scrub(r.asked_by).replace(/\s*\(DEMO\)$/, "").split(" ")[0]} · ` : ""}{ago(r.started)}</span></button></li>))}</ul>
          ) : <Empty title="No questions yet" hint="Ask your first one on the right." />}
        </Card>
        <div className="order-1 grid min-w-0 content-start gap-4 xl:order-none">
          {aiState.data && !aiState.data.on ? <p role="status" data-testid="coach-ai-off" className="rounded-[12px] px-3 py-2 text-[13px] ring-1 ring-border">{aiState.data.message}</p> : null}
          <Card className="p-4">
            <form onSubmit={ask} className="grid gap-2.5">
              <label htmlFor="q" className="text-[13px] font-medium">Your question</label>
              <textarea id="q" value={q} onChange={(e) => setQ(e.target.value)} rows={2} maxLength={1000}
                onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) ask(); }}
                placeholder="e.g. My booked calls keep flaking. What should I do before the call?"
                className="w-full resize-y rounded-[12px] bg-card px-3 py-2 text-[14px] ring-1 ring-border outline-none placeholder:text-muted-foreground focus:ring-2 focus:ring-ring" />
              <div className="flex flex-wrap items-center gap-2">
                <Button type="submit" variant="primary" disabled={busy || !q.trim()}>{busy ? `Reading ${m.src}…` : "Ask"}</Button>
                <span className="text-[12px] text-muted-foreground">Ctrl + Enter to send</span>
                <span className="ml-auto flex flex-wrap gap-1.5">{EXAMPLES.map((x) => <button key={x} type="button" onClick={() => setQ(x)} className="rounded-full px-2.5 py-1 text-[12px] text-muted-foreground ring-1 ring-border hover:text-foreground">{x}</button>)}</span>
              </div>
            </form>
          </Card>
          {err !== undefined && <ErrorBox error={err} />}
          {busy ? <Card><Skeleton className="mb-3 h-5 w-2/3" /><Skeleton className="mb-2 h-4" /><Skeleton className="mb-2 h-4 w-5/6" /><Skeleton className="h-4 w-4/6" /></Card>
            : run?.output ? <><AnswerView question={question} a={run.output} staff={staff} runId={run.id} go={go} />{!me.user.demo && !me.tenant && me.user.role === "owner" && <CaptionLinks runId={run.id} />}</>
            : run && run.status === "error" ? <ErrorBox error="That answer failed. Try again." />
            : !answered.length && !recent.loading ? <Card><Empty art title="Ask a question to see an answer" hint="Try one of the examples above." /></Card> : null}
        </div>
      </div>
    </>
  );
}

/** Owner only (feature 13): caption citations as YouTube links at the cited second. Students and the pitch never see these. */
function CaptionLinks({ runId }: { runId: number }) {
  const l = useAsync(() => api<{ links: { ref: string; title: string; at: string; link: string }[] }>(`/api/beyond/links/${runId}`), [runId]);
  if (!l.data?.links.length) return null;
  return <Card className="text-[12.5px]"><p className="mb-1.5 font-medium">Open the cited videos at the second (owner only)</p><ul className="grid gap-1">{l.data.links.map((x, i) => <li key={i}><span className="text-muted-foreground">{x.ref} </span><a className="underline underline-offset-2" href={x.link} target="_blank" rel="noreferrer noopener">{x.title} at {x.at}</a></li>)}</ul></Card>;
}
