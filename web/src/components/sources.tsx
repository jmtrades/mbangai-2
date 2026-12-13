/* Hand-built: a plain list of the lines a draft, fix or answer rests on. Titles and quotes are scrubbed; file paths are never shown. */
import * as React from "react";
import { neutral, shortLabel, sourceOnly } from "@/lib/scrub";
import { cn } from "@/lib/utils";
import { useStaffSources } from "@/components/ui";

export interface Source { ref?: string | null; title?: string | null; line?: number | null; lines?: string | null; at?: string | null; quote?: string | null; file?: string | null;
  /** attribution-v1 member shape: one honest label, its group, a <=15-word preview in the assistant's own words, and what the group means. */
  label?: string | null; group?: string | null; preview?: string | null; note?: string | null; kind?: string | null;
  /** visual 16 Nov: a programme-library still (our own sealed URL only; brand-checked by the server on every fetch). */
  still?: string | null }
const LIB = /^Programme library/;
const isMember = (c: Source) => !!(c && c.group && c.label);
const stillOk = (u?: string | null) => !!u && /^\/api\/coach\/still\/[A-Za-z0-9_-]{60,140}$/.test(u);

/** One clean chip per citation: the ref, the short label, a hover/focus preview. Library material is visibly marked as library. */
export function CiteChip({ c }: { c: Source }) {
  return null; // t963u: members never see a lesson/SOP source chip
  const lib = LIB.test(c.group ?? "");
  const short = shortLabel(c.label ?? c.title);
  return (
    <span tabIndex={0} data-cite={c.ref ?? ""} data-group={c.group ?? ""} title={`${sourceOnly(c.label)}${c.preview ? ` — ${sourceOnly(c.preview)}` : ""}`}
      className={cn("group/cite relative inline-flex max-w-full items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11.5px] leading-5 outline-none focus-visible:ring-2 focus-visible:ring-ring",
        lib ? "border-dashed border-border bg-muted/40 text-muted-foreground" : "border-border bg-card text-foreground")}>
      {c.ref ? <span className="font-mono text-[10px] text-muted-foreground">{c.ref}</span> : null}
      <span className="truncate">{short}</span>
      {c.preview ? <span role="tooltip" className="pointer-events-none invisible absolute bottom-full left-0 z-30 mb-1.5 w-64 rounded-md border border-border bg-popover p-2 text-[11.5px] leading-snug text-popover-foreground opacity-0 shadow-md transition-opacity group-hover/cite:visible group-hover/cite:opacity-100 group-focus/cite:visible group-focus/cite:opacity-100">
        <span className="mb-0.5 block text-[10px] uppercase tracking-wide text-muted-foreground">{sourceOnly(c.group)}</span>{sourceOnly(c.preview)}</span> : null}
    </span>
  );
}

/** "Where this comes from": the same citations grouped by origin, each group with a one-line note on what it is. */
export function WhereFrom({ items, open, className }: { items: Source[]; open?: boolean; className?: string }) {
  return null; // t963u: no "Where this comes from" panel for members
  const groups = React.useMemo(() => { const m = new Map<string, Source[]>(); for (const c of items) { const g = c.group ?? "Sources"; m.set(g, [...(m.get(g) ?? []), c]); } return [...m.entries()]; }, [items]);
  return (
    <details open={open} className={cn("rounded-[10px] border border-border bg-card/60 px-3 py-2 text-[12px]", className)} data-where-from>
      <summary className="cursor-pointer select-none text-muted-foreground">Where this comes from · {items.length} source{items.length === 1 ? "" : "s"}</summary>
      <div className="mt-2 grid grid-cols-[minmax(0,1fr)] gap-2.5">
        {groups.map(([g, list]) => (
          <section key={g}>
            <div className={cn("text-[11px] font-medium uppercase tracking-wide", LIB.test(g) ? "text-muted-foreground" : "text-foreground")}>{sourceOnly(g)}</div>
            {list[0]?.note ? <p className="text-[11px] text-muted-foreground">{sourceOnly(list[0].note)}</p> : null}
            <ul className="mt-1 grid gap-1">
              {list.map((c, k) => <li key={k} className="border-l-2 border-border pl-2.5 text-muted-foreground"><span className="text-foreground">{c.ref ? `${c.ref} · ` : ""}{sourceOnly(c.label)}</span>{c.preview ? <span className="block">{sourceOnly(c.preview)}</span> : null}{stillOk(c.still) ? <img src={c.still as string} alt="Example" loading="lazy" className="mt-1.5 max-h-40 w-auto rounded-md border border-border" onError={(e) => { (e.currentTarget as HTMLImageElement).style.display = "none"; }} /> : null}</li>)}
            </ul>
          </section>
        ))}
      </div>
    </details>
  );
}

/** P8 #2: programme stills on the answer card (our own sealed URLs only; the server re-checks the brand on every fetch). */
export function StillStrip({ urls, className }: { urls?: (string | null | undefined)[] | null; className?: string }) {
  const list = [...new Set((urls ?? []).filter(stillOk))].slice(0, 2) as string[];
  if (!list.length) return null;
  return (
    <div className={cn("grid grid-cols-1 gap-2 sm:grid-cols-2", className)} data-programme-stills>
      {list.map((u) => (
        <figure key={u} className="overflow-hidden rounded-[10px] border border-border bg-muted/30">
          <img src={u} alt="Example" loading="lazy" className="block h-auto w-full object-contain" />
          <figcaption className="px-2.5 py-1.5 text-[11px] text-muted-foreground">Example</figcaption>
        </figure>
      ))}
    </div>
  );
}

/** Chips + the expandable "Where this comes from". Used for every member citation list. */
export function CiteBlock({ items, className, max }: { items: Source[]; className?: string; max?: number }) {
  const list = items.filter(isMember).slice(0, max ?? 99);
  if (!list.length) return null;
  return <div className={cn("grid grid-cols-[minmax(0,1fr)] gap-2", className)}><StillStrip urls={list.map((c) => c.still)} /><div className="flex flex-wrap gap-1.5">{list.map((c, k) => <CiteChip key={k} c={c} />)}</div><WhereFrom items={list} /></div>;
}

/** "Messaging Mastery (course lesson; lines 421-423: '...')" -> "Messaging Mastery (course lesson)" */
export const shortTitle = (t?: string | null) => (t ?? "Source").replace(/\s*\(([^;)]*);[^)]*\)/, " ($1)");
export const where = (c: Source) => (c.at ? `at ${c.at}` : c.line ? `line ${c.line}` : c.lines ? `lines ${c.lines}` : "");
/** Build notes that point at this workspace's own docs (method.md sections) are not course material. */
export const isInternalNote = (q?: string | null) => /method\.md|§\s?\d/.test(q ?? "");

export function SourceList({ items, className, compact, max }: { items?: Source[] | null; className?: string; compact?: boolean; max?: number }) {
  const show = useStaffSources();
  if (!show) return null;
  const list = (items ?? []).filter((c) => c && (c.title || c.quote) && !isInternalNote(c.quote)).slice(0, max ?? 99);
  if (!list.length) return null;
  if (list.some(isMember)) return compact ? <div className={cn("flex flex-wrap gap-1.5", className)}>{list.filter(isMember).map((c, k) => <CiteChip key={k} c={c} />)}</div> : <CiteBlock items={list} className={className} />;
  return (
    <ul className={cn("grid gap-1.5", className)}>
      {list.map((c, k) => (
        <li key={k} className={cn("text-muted-foreground", compact ? "text-[11.5px]" : "border-l-2 border-border pl-2.5 text-[12px]")}>
          <span className={compact ? "" : "font-medium text-foreground"}>{neutral(shortTitle(c.title))}</span>{where(c) ? ` · ${where(c)}` : ""}
          {!compact && c.quote ? <span className="block">“{neutral(c.quote.replace(/\*\*/g, ""))}”</span> : null}
        </li>
      ))}
    </ul>
  );
}
