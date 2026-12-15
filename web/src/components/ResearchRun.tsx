/* Research run (upgrade round E): the plan, each step as it finishes, then the answer with its numbered sources, what could not be
   read, and the next step. The run lives on the server, so this card can be left and come back to: it reads the saved run and keeps
   following it until it is finished. Only public pages are read; nothing is submitted, posted, bought or signed into. */
import * as React from "react";
import { Check, CircleDashed, Loader2, TriangleAlert } from "lucide-react";
import { api } from "@/lib/api";
import { ASK_API } from "@/lib/brand";

interface Step { id: string; label: string; status: "pending" | "running" | "done" | "blocked"; note?: string; read?: number; failed?: number }
interface Source { n: number; url: string; title: string; host: string }
interface Run { id: string; question: string; status: "running" | "done" | "failed"; steps: Step[]; sources: Source[]; answer: string; removed: number; error?: string;
  couldnt: { url: string; why: string }[]; next: { label: string; ask: string }[]; progress: { done: number; of: number } }

const host = (u: string) => { try { return new URL(u).hostname.replace(/^www\./, ""); } catch { return u; } };

/* The answer is plain lines: "**Heading**" lines and sentences ending in [n]. Rendered as text, never as HTML. */
function Answer({ text, sources }: { text: string; sources: Source[] }) {
  const byN = new Map(sources.map((s) => [String(s.n), s]));
  return (
    <div data-testid="research-answer" className="grid gap-2 text-[14px] leading-[1.65]">
      {text.split("\n").filter((l) => l.trim()).map((line, i) => {
        const h = line.match(/^\*\*(.+?)\*\*:?$/);
        if (h) return <p key={i} className="mt-1 text-[13px] font-medium">{h[1]}</p>;
        const parts = line.split(/(\[\d{1,2}\])/);
        return <p key={i} className="min-w-0 break-words">{parts.map((p, j) => {
          const m = p.match(/^\[(\d{1,2})\]$/); const s = m && byN.get(m[1]);
          return s ? <a key={j} href={s.url} target="_blank" rel="noopener noreferrer nofollow" title={s.title} className="mx-0.5 rounded bg-secondary px-1 text-[11.5px] text-signal no-underline hover:underline">{m![1]}</a> : <React.Fragment key={j}>{p}</React.Fragment>;
        })}</p>;
      })}
    </div>
  );
}

export function ResearchRun({ id }: { id: string }) {
  const [run, setRun] = React.useState<Run | null>(null);
  const [err, setErr] = React.useState("");
  React.useEffect(() => {
    let stop = false; let timer = 0; let misses = 0;
    const load = async () => {
      try {
        const r = await api<Run>(`${ASK_API}/research-runs/${id}`);
        if (stop) return;
        setRun(r); setErr(""); misses = 0;
        if (r.status === "running") timer = window.setTimeout(load, 1500);
      } catch (e) {
        if (stop) return;
        if (++misses < 4) timer = window.setTimeout(load, 3000);     // a dropped connection: keep following the run
        else setErr(String((e as Error).message || e));
      }
    };
    void load();
    return () => { stop = true; window.clearTimeout(timer); };
  }, [id]);
  if (err && !run) return <p data-testid="research-run-error" className="mt-2 text-[12.5px] text-muted-foreground">This research run isn't available any more.</p>;
  if (!run) return <p className="mt-2 text-[12.5px] text-muted-foreground"><Loader2 size={12} className="mr-1 inline animate-spin" />Loading the research…</p>;
  const running = run.status === "running";
  return (
    <section data-testid="research-run" data-status={run.status} aria-label="Research run" className="mt-3 min-w-0 rounded-[12px] border border-border bg-card p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="min-w-0 break-words text-[14px] font-medium">{run.question}</p>
        <span data-testid="research-progress" className="text-[12px] text-muted-foreground">{running ? `Step ${Math.min(run.progress.done + 1, run.progress.of)} of ${run.progress.of}` : run.status === "done" ? "Finished" : "Stopped early"}</span>
      </div>
      <ol data-testid="research-steps" className="mt-3 grid gap-1.5">
        {run.steps.map((s) => (
          <li key={s.id} data-status={s.status} className="flex min-w-0 items-start gap-2 text-[13px]">
            <span className="mt-[3px] shrink-0" aria-hidden>
              {s.status === "done" ? <Check size={13} className="text-ok" /> : s.status === "running" ? <Loader2 size={13} className="animate-spin text-signal" /> : s.status === "blocked" ? <TriangleAlert size={13} className="text-warn" /> : <CircleDashed size={13} className="text-muted-foreground" />}
            </span>
            <span className="min-w-0 break-words">
              <span className={s.status === "pending" ? "text-muted-foreground" : ""}>{s.label}</span>
              <span className="sr-only"> ({s.status === "done" ? "done" : s.status === "running" ? "in progress" : s.status === "blocked" ? "could not be done" : "not started"})</span>
              {s.note ? <span className="block text-[12px] text-muted-foreground">{s.note}</span> : null}
            </span>
          </li>
        ))}
      </ol>
      {running && <p role="status" className="mt-3 text-[12px] text-muted-foreground">Still working. You can leave this page; it carries on and the answer will be here when you come back.</p>}
      {!running && run.answer && <div className="mt-4 border-t border-border pt-3"><Answer text={run.answer} sources={run.sources} /></div>}
      {!running && !run.answer && <p data-testid="research-none" className="mt-4 border-t border-border pt-3 text-[13px] leading-[1.55]">{run.error || "There is no answer for this one."}</p>}
      {run.sources.length > 0 && (
        <div className="mt-4">
          <p className="text-[12px] font-medium text-muted-foreground">Sources</p>
          <ol data-testid="research-sources" className="mt-1 grid gap-1 text-[12.5px]">
            {run.sources.map((s) => <li key={s.n} className="min-w-0 break-words">{s.n}. <a href={s.url} target="_blank" rel="noopener noreferrer nofollow" className="underline decoration-border underline-offset-2 hover:text-signal">{s.title || s.host}</a> <span className="text-muted-foreground">({s.host})</span></li>)}
          </ol>
        </div>
      )}
      {!running && run.couldnt.length > 0 && (
        <p data-testid="research-couldnt" className="mt-3 text-[12px] leading-[1.5] text-muted-foreground">Could not read: {Array.from(new Set(run.couldnt.map((c) => host(c.url)))).slice(0, 5).join(", ")}. Other sites were used instead where possible.</p>
      )}
      {!running && run.next.length > 0 && (
        <div data-testid="research-next" className="mt-4 flex flex-wrap gap-2">
          {run.next.map((n) => <button key={n.ask} type="button" onClick={() => dispatchEvent(new CustomEvent("agent:draft", { detail: n.ask }))}
            className="rounded-full border border-border bg-background px-3 py-1.5 text-[12.5px] font-medium hover:border-signal hover:text-signal">{n.label}</button>)}
        </div>
      )}
      <p className="mt-3 text-[11.5px] text-muted-foreground">Public pages only. Nothing was submitted, posted, bought or signed into.</p>
    </section>
  );
}
