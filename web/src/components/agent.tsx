/* Hand-built: shared pieces for the agent screens (latest saved run, run label, AI-off note, simple markdown, evidence list). */
import * as React from "react";
import { api, runAgent, type RunDetail } from "@/lib/api";
import { when } from "@/lib/format";
import { neutral } from "@/lib/scrub";
import { cn } from "@/lib/utils";
import { Badge, Button } from "@/components/ui";
import { SourceList, type Source } from "@/components/sources";

interface RunRow { id: number; agent: string; title: string; status: string; started: number }

/** Latest finished run of an agent that has output (optionally the first one matching `pick`). Read-only: never starts a run. */
export function useLatestRun<O>(agent: string, pick?: (r: RunDetail<O>) => boolean) {
  const [run, setRun] = React.useState<RunDetail<O> | null>(null);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<unknown>();
  const load = React.useCallback(async () => {
    setLoading(true); setError(undefined);
    try {
      const rows = await api<RunRow[]>(`/api/runs?agent=${agent}&limit=25`);
      let found: RunDetail<O> | null = null;
      for (const r of rows.filter((x) => x.status === "done").slice(0, 8)) {
        const d = await api<RunDetail<O>>(`/api/runs/${r.id}`);
        if (d.output && (!pick || pick(d))) { found = d; break; }
      }
      setRun(found);
    } catch (e) { setError(e); } finally { setLoading(false); }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [agent]);
  React.useEffect(() => { load(); }, [load]);
  return { run, setRun, loading, error, reload: load };
}

/** Start a run from a button. AI stays off while the budget is 0 (server-side gate), so this never spends. */
export function useStart<O>(url: string, onDone: (r: RunDetail<O>) => void) {
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<unknown>();
  const start = async (body: unknown) => {
    setBusy(true); setError(undefined);
    try { onDone(await runAgent<O>(url, body)); } catch (e) { setError(e); } finally { setBusy(false); }
  };
  return { start, busy, error };
}

export function useAi() {
  const [ai, setAi] = React.useState<{ state?: string; label?: string }>({});
  React.useEffect(() => { fetch("/api/health").then((r) => r.json()).then((h) => setAi(h.ai ?? {})).catch(() => null); }, []);
  return ai;
}

/** How a run's output was made: AI, saved AI output shown again, or rules only. */
export function RunLabel({ run }: { run: RunDetail<unknown> }) {
  const out = (run.output ?? {}) as { replayed?: { label?: string } };
  const used = (run.llm ?? []).length > 0;
  const how = out.replayed ? ["Saved AI output shown again", "neutral"] : used ? ["Written with AI at the time", "neutral"] : ["Rules only, no AI", "ok"];
  return (
    <span className="flex flex-wrap items-center gap-1.5 text-[12px] text-muted-foreground">
      <span>Run #{run.id} · {when(run.finished ?? run.started)}</span>
      <Badge tone={how[1] as "ok" | "neutral"}>{how[0]}</Badge>
    </span>
  );
}

export function AiOffNote({ className, what = "Running it again" }: { className?: string; what?: string }) {
  const ai = useAi();
  if (ai.state && ai.state !== "disabled") return null;
  return <p className={cn("text-[12px] text-muted-foreground", className)}>AI is off (budget 0). {what} uses saved AI output where there is one, otherwise rules only. No AI call is made.</p>;
}

export function RunButton({ label, busyLabel = "Working…", busy, onClick, disabled }: { label: string; busyLabel?: string; busy: boolean; onClick: () => void; disabled?: boolean }) {
  return <Button variant="primary" onClick={onClick} disabled={busy || disabled}>{busy ? busyLabel : label}</Button>;
}

/** Very small markdown: paragraphs, "- " bullets, **bold**; [E1]/[X2] refs become quiet superscripts. */
export function Md({ text, className }: { text: string; className?: string }) {
  const blocks: { list: boolean; lines: string[] }[] = [];
  for (const raw of neutral(text).split("\n")) {
    const line = raw.trimEnd(); if (!line.trim()) { blocks.push({ list: false, lines: [] }); continue; }
    const li = /^\s*(?:[-*]|\d+\.)\s+/.test(line); const last = blocks[blocks.length - 1];
    const body = li ? line.replace(/^\s*(?:[-*]|\d+\.)\s+/, "") : line;
    if (last && last.list === li && last.lines.length) last.lines.push(body); else blocks.push({ list: li, lines: [body] });
  }
  return (
    <div className={cn("grid gap-2.5 text-[13.5px] leading-[1.6]", className)}>
      {blocks.filter((b) => b.lines.length).map((b, i) => b.list
        ? <ul key={i} className="grid list-disc gap-1 pl-5 marker:text-muted-foreground">{b.lines.map((l, j) => <li key={j}><Inline text={l} /></li>)}</ul>
        : <p key={i}>{b.lines.map((l, j) => <React.Fragment key={j}>{j > 0 && <br />}<Inline text={l} /></React.Fragment>)}</p>)}
    </div>
  );
}
export function Inline({ text }: { text: string }) {
  const parts = text.split(/(\*\*[^*]+\*\*|\[(?:[ESX]\d+(?:\]\[|,\s*)?)+\])/g);
  return <>{parts.map((p, i) => /^\*\*/.test(p) ? <strong key={i} className="font-semibold">{p.slice(2, -2)}</strong>
    : /^\[[ESX]\d/.test(p) ? <sup key={i} className="ml-0.5 text-[10px] text-muted-foreground">{p.replace(/\]\[/g, ",").replace(/[[\]]/g, "")}</sup> : p)}</>;
}

export interface Evidence { ref?: string; title?: string; lines?: string; quote?: string; file?: string; at?: string }
export function EvidenceList({ items, max = 6, className }: { items?: Evidence[] | null; max?: number; className?: string }) {
  const list = (items ?? []).slice(0, max).map((e) => ({ ...e, title: e.ref ? `${e.ref} · ${e.title ?? ""}` : e.title, quote: (e.quote ?? "").slice(0, 220) + ((e.quote ?? "").length > 220 ? "…" : "") })) as Source[];
  return <SourceList items={list} className={className} />;
}

export interface External { ref: string; text: string; url?: string; label?: string }
export function ExternalList({ items }: { items?: External[] | null }) {
  if (!items?.length) return null;
  return (
    <ul className="grid gap-1.5">
      {items.map((x) => <li key={x.ref} className="border-l-2 border-border pl-2.5 text-[12px] text-muted-foreground"><span className="font-medium text-foreground">{x.ref} · outside reference</span><span className="block">{neutral(x.text)}</span></li>)}
    </ul>
  );
}

export function Section({ title, children, className }: { title: string; children: React.ReactNode; className?: string }) {
  return <div className={cn("grid gap-2", className)}><p className="text-[12px] font-medium text-muted-foreground">{title}</p>{children}</div>;
}
export function Pre({ text }: { text: string }) {
  return <div className="rounded-[10px] bg-[var(--color-bg-secondary)] px-3.5 py-3 text-[13px] leading-[1.6] whitespace-pre-wrap ring-1 ring-border">{neutral(text)}</div>;
}
export const plain = (name?: string | null) => (name ?? "").replace(/\s*\(DEMO\)$/, "");
