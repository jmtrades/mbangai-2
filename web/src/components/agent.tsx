import { slotPrompt } from "@/lib/viewFormat";
import { draftText, withQuotes, type Verbatim } from "@/lib/scrub";
/* Hand-built: shared pieces for the agent screens (latest saved run, run label, AI-off note, simple markdown, evidence list). */
import * as React from "react";
import { api, ApiError, runAgent, type RunDetail } from "@/lib/api";
import { when } from "@/lib/format";
import { displayCopy, neutral, neutralFor } from "@/lib/scrub";
import { cn } from "@/lib/utils";
import { Badge, Button, NeutralContext, useStaffSources } from "@/components/ui";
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
    try {
      const r = await runAgent<O>(url, body);
      // t985u: a run that stopped with nothing to show used to leave the page on its empty state, as if nothing had been asked
      if (r.status === "error" && !r.output) throw new ApiError(0, "That didn't finish, so nothing was charged. Try it again; if it keeps happening, send us what you pasted and we'll look.");
      onDone(r);
    } catch (e) { setError(e); } finally { setBusy(false); }
  };
  return { start, busy, error };
}

/** Seconds since `on` became true (0 while off): for "Reviewing… 12s" lines on work that takes a while. */
export function useElapsed(on: boolean) {
  const [s, setS] = React.useState(0);
  React.useEffect(() => { if (!on) { setS(0); return; } const t0 = Date.now(); const id = window.setInterval(() => setS(Math.round((Date.now() - t0) / 1000)), 1000); return () => window.clearInterval(id); }, [on]);
  return s;
}

export function useAi() {
  const [ai, setAi] = React.useState<{ state?: string; label?: string }>({});
  React.useEffect(() => { fetch("/api/health").then((r) => r.json()).then((h) => setAi(h.ai ?? {})).catch(() => null); }, []);
  return ai;
}

/** How a run's output was made: AI, saved AI output shown again, or rules only. */
export function RunLabel({ run }: { run: RunDetail<unknown> }) {
  const out = (run.output ?? {}) as { replayed?: { label?: string }; fallback?: boolean };
  const used = (run.llm ?? []).length > 0;
  // P9 #36: a built-in fallback says so plainly: no AI used, no credits taken
  const how = out.fallback ? ["Draft without AI · no credits used", "ok"] : out.replayed ? ["Saved AI output shown again", "neutral"] : used ? ["Written with AI at the time", "neutral"] : ["Draft without AI · no credits used", "ok"];
  return (
    <span className="flex flex-wrap items-center gap-1.5 text-[12px] text-muted-foreground">
      <span>{when(run.finished ?? run.started)}</span>
      <Badge tone={how[1] as "ok" | "neutral"}>{how[0]}</Badge>
    </span>
  );
}

export function AiOffNote({ className, what = "Running it again" }: { className?: string; what?: string }) {
  const ai = useAi();
  if (ai.state && ai.state !== "disabled") return null;
  return <p className={cn("text-[12px] text-muted-foreground", className)}>{what} uses saved output where there is one, otherwise a draft based on your profile.</p>;
}

export function RunButton({ label, busyLabel = "Working…", busy, onClick, disabled }: { label: string; busyLabel?: string; busy: boolean; onClick: () => void; disabled?: boolean }) {
  return <Button variant="primary" onClick={onClick} disabled={busy || disabled}>{busy ? busyLabel : label}</Button>;
}

/** Very small markdown: paragraphs, "- " bullets, **bold**; [E1]/[X2] refs become quiet superscripts. */
type MdBlock = { kind: "p" | "list" | "ordered" | "code" | "h" | "hr" | "table" | "em" | "slot" | "quote"; lines: string[]; level?: number };
export function Md({ text, className, spans }: { text: string; className?: string; spans?: Verbatim[] }) {
  const blocks: MdBlock[] = [];
  const owner = !React.useContext(NeutralContext);   // owner instance keeps its own byline; buyer tenants scrub every name
  const sources = useStaffSources();
  let code: MdBlock | undefined;
  for (const raw of withQuotes(text, spans, s => displayCopy(neutralFor(draftText(s, "Draft · no AI credits used"), owner, sources))).split("\n")) {
    if (/^\s*```/.test(raw)) {
      if (code) code = undefined;
      else { code = { kind: "code", lines: [] }; blocks.push(code); }
      continue;
    }
    if (code) { code.lines.push(raw); continue; }
    const line = raw.trimEnd(); const last = blocks[blocks.length - 1];
    if (!line.trim()) { if (last?.kind !== "ordered") blocks.push({ kind: "p", lines: [] }); continue; }
    const quote = /^\s*>\s?(.*)$/.exec(line);
    if (quote) {
      if (last?.kind === "quote") last.lines.push(quote[1]);
      else blocks.push({ kind: "quote", lines: [quote[1]] });
      continue;
    }
    const h = /^\s*(#{1,4})\s+(.*)$/.exec(line);
    if (h) { blocks.push({ kind: "h", level: h[1].length, lines: [h[2]] }); continue; }
    if (/^\s*(?:-{3,}|\*{3,})\s*$/.test(line)) { blocks.push({ kind: "hr", lines: [""] }); continue; }
    if (/^\s*\|.*\|\s*$/.test(line)) {
      if (/^\s*\|[\s:|-]+\|\s*$/.test(line)) continue;   // the |---|---| separator row
      if (last && last.kind === "table") last.lines.push(line); else blocks.push({ kind: "table", lines: [line] }); continue;
    }
    const sl = isSlotLine(line);   // fix-all P0-2: a gap renders only when the slot is the WHOLE line (never inside a sentence)
    if (sl) { blocks.push({ kind: "slot", lines: [sl] }); continue; }
    const em = /^_\(add /.test(line.trim()) ? null : /^_([^_].*)_$/.exec(line.trim());
    if (em) { blocks.push({ kind: "em", lines: [em[1]] }); continue; }
    const li = /^\s*(?:[-*]|\d+[.)])\s+/.test(line);
    const body = li ? line.replace(/^\s*(?:[-*]|\d+[.)])\s+/, "") : line;
    const kind = li ? (/^\s*\d/.test(line) ? "ordered" : "list") : "p";
    if (last && last.kind === kind && last.lines.length) last.lines.push(body); else blocks.push({ kind, lines: [body] });
  }
  const cells = (l: string) => l.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
  return (
    <div className={cn("grid gap-2.5 text-[13.5px] leading-[1.6]", className)}>
      {blocks.filter((b) => b.lines.length).map((b, i) => {
        if (b.kind === "code") return <pre key={i} className="max-w-full overflow-x-auto rounded-lg bg-muted p-3"><code>{b.lines.join("\n")}</code></pre>;
        if (b.kind === "ordered") return <ol key={i} className="grid list-decimal gap-1 pl-5">{b.lines.map((l,j) => <li key={j}><Inline text={l} /></li>)}</ol>;
        if (b.kind === "quote") return <blockquote key={i} className="my-2 border-l-2 border-signal pl-4 text-muted-foreground"><Inline text={b.lines.join(" ")} /></blockquote>;
        if (b.kind === "h") {
          const Heading = b.level === 1 ? "h1" : b.level === 2 ? "h2" : b.level === 3 ? "h3" : "h4";
          return <Heading key={i} className={cn("mt-4 mb-1 font-semibold tracking-tight", b.level === 1 ? "text-[22px]" : b.level === 2 ? "text-[19px]" : b.level === 3 ? "text-[16px]" : "text-[14px]")}><Inline text={b.lines[0]} /></Heading>;
        }
        if (b.kind === "hr") return <hr key={i} className="my-1 border-border" />;
        if (b.kind === "slot") return <SlotLine key={i} text={b.lines[0]} />;
        if (b.kind === "em") return <p key={i} className="text-[12.5px] text-muted-foreground italic"><Inline text={b.lines[0]} /></p>;
        if (b.kind === "table") { const [head, ...rows] = b.lines.map(cells); return (
          <div key={i} className="overflow-x-auto"><table className="w-full text-[12.5px]">
            <thead><tr className="border-b border-border text-left text-muted-foreground">{head.map((c, j) => <th key={j} className="py-1.5 pr-3 font-medium"><Inline text={c} /></th>)}</tr></thead>
            <tbody className="divide-y divide-border">{rows.map((r, j) => <tr key={j}>{r.map((c, k) => <td key={k} className="py-1.5 pr-3 align-top"><Inline text={c} /></td>)}</tr>)}</tbody>
          </table></div>); }
        return b.kind === "list"
          ? <ul key={i} className="grid list-disc gap-1 pl-5 marker:text-muted-foreground">{b.lines.map((l, j) => <li key={j}><Inline text={l} /></li>)}</ul>
          : <p key={i}>{b.lines.map((l, j) => <React.Fragment key={j}>{j > 0 && <br />}<Inline text={l} /></React.Fragment>)}</p>;
      })}
    </div>
  );
}
/** B5 / fix-all P0-2: a gap the member must fill ("_(add date)_", "[your story: …]"). It is never shown inside a sentence: a slot that is
 *  the whole line renders as one quiet "goes here" line, a slot inside running text renders as nothing, and every gap is listed once in
 *  the "Needs your input" banner. No "Add:" text reaches the member. */
export const GAP_RX = /_\(add ([^)\n]{1,120})\)_|\[your story[^\]\n]{0,120}\]/g;
const SLOT_LINE_RX = /^\s*(?:[-*>]\s+|\d+[.)]\s+)?(_\(add [^)\n]{1,120}\)_|\[your story[^\]\n]{0,120}\]|\[your client's real story[^\]\n]{0,160}\])\s*$/;
export function slotText(raw: string): string {
  return (raw.startsWith("_(add ") ? raw.slice(6, -2) : raw.replace(/^\[|\]$/g, "")).replace(/;.*$/, "").trim();
}
export function isSlotLine(line: string): string | null {
  const m = SLOT_LINE_RX.exec(line || ""); return m ? slotText(m[1]) : null;
}
export function SlotLine({ text }: { text: string }) {
  if (/your story|real moment from your own experience|permissioned client result/i.test(text)) return null;

  return <p className="rounded-[8px] border border-dashed border-[var(--warn,#c98a1b)] bg-[color-mix(in_srgb,var(--warn,#c98a1b)_8%,transparent)] px-2.5 py-1.5 text-[12.5px] text-muted-foreground" title="Listed under Needs your input">
    {slotPrompt(text)}</p>;
}
const stageCue = /^(?:\d{1,2}:\d{2}(?::\d{2})?\s*[-–—:]|(?:open with|slow your pace|stand tall|look at the camera|pause|smile|lean in|high energy)\b)/i;
export function gapItems(text: string): string[] {
  const out: string[] = [];
  for (const m of (text || "").matchAll(GAP_RX)) { const t = (m[1] || m[0].replace(/^\[|\]$/g, "")).replace(/;.*$/, "").trim(); if (t && !stageCue.test(t) && !out.includes(t)) out.push(t); }
  return out;
}
/** B5: the "needs your input" banner over a build that still has gaps. */
export function NeedsInput({ text, items, flagged }: { text?: string; items?: string[]; flagged?: number }) {
  const list = (items && items.length ? items : gapItems(text || "")).filter(t => !stageCue.test(t.trim())).slice(0, 8);
  if (!list.length) return null;
  return <div role="status" className="rounded-[10px] border border-[var(--warn,#c98a1b)] bg-[color-mix(in_srgb,var(--warn,#c98a1b)_10%,transparent)] px-3.5 py-2.5 text-[13px]">
    <p className="font-semibold">Needs your input</p>
    <p className="mt-0.5">Before this is ready to use, tell me: {list.join("; ")}. {flagged ? `I took out ${flagged} kind${flagged === 1 ? "" : "s"} of claim I couldn't back up and marked the gaps.` : "Nothing was invented for you."}</p>
  </div>;
}
export function Inline({ text }: { text: string }) {
  const showSources = useStaffSources();
  // security-audit S-05: a markdown link may point in-app (#/, /path) or to https://; never protocol-relative //host or /\host (an
  // off-site page that looks like an in-app link and opens in this tab).
  // system-builder (live 2 Dec): bare https links (web answer sources, older messages) are clickable too, not plain text.
  const parts = text.split(/(`[^`\n]+`|\*(?!\*)[^*\n]+\*|_\(add [^)\n]{1,120}\)_|\[your story[^\]\n]{0,120}\]|\*\*[^*]+\*\*|\[[^\]\n]{1,160}\]\((?:#\/|\/(?![\/\\])|https:\/\/)[^\s)]*\)|\[(?:[ESX]\d+(?:\]\[|,\s*)?)+\]|https:\/\/[^\s<>()[\]"']*[^\s<>()[\]"'.,;:!?])/g);
  return <>{parts.map((p, i) => /^_\(add /.test(p) || /^\[your story/.test(p) ? null   // fix-all P0-2: never a chip mid-sentence; the banner lists it
    : p.startsWith("`") ? <code key={i} className="rounded bg-muted px-1">{p.slice(1,-1)}</code>
    : /^\*[^*]/.test(p) ? <em key={i}>{p.slice(1,-1)}</em>
    : /^\*\*/.test(p) ? <strong key={i} className="font-semibold">{p.slice(2, -2)}</strong>
    : /^\[[^\]]+\]\(/.test(p) ? (() => { const m = /^\[([^\]]+)\]\(([^)]+)\)$/.exec(p);
        if (!m) return p;   // QA 8 Dec: plain text that only starts like a link ("[name](not a link) and more") crashed the whole screen (Goals and swarms)
        const ext = m[2].startsWith("https://");
        return <a key={i} href={m[2]} {...(ext ? { target: "_blank", rel: "noopener noreferrer" } : {})} className="font-medium underline decoration-rule underline-offset-2 hover:text-signal">{m[1].replace(/\*\*/g, "")}</a>; })()
    : /^https:\/\//.test(p) ? <a key={i} href={p} target="_blank" rel="noopener noreferrer" className="break-all underline decoration-rule underline-offset-2 hover:text-signal">{p.replace(/^https:\/\/(?:www\.)?/, "")}</a>
    : /^\[[ESX]\d/.test(p) ? (showSources ? <sup key={i} className="ml-0.5 text-[10px] text-muted-foreground">{p.replace(/\]\[/g, ",").replace(/[[\]]/g, "")}</sup> : null) : p)}</>;
}

export interface Evidence { ref?: string; title?: string; lines?: string; quote?: string; file?: string; at?: string; label?: string; group?: string; preview?: string; note?: string; kind?: string }
export function EvidenceList({ items, max = 6, className }: { items?: Evidence[] | null; max?: number; className?: string }) {
  if ((items ?? []).some((e) => e && e.group && e.label)) return <SourceList items={(items ?? []).slice(0, max) as Source[]} className={className} />;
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
  const owner = !React.useContext(NeutralContext); const sources = useStaffSources();
  return <div className="border-l-2 border-rule pl-4 py-3 text-[13px] leading-[1.6] whitespace-pre-wrap">{displayCopy(neutralFor(text, owner, sources))}</div>;
}
export const plain = (name?: string | null) => (name ?? "").replace(/\s*\(DEMO\)$/, "");
