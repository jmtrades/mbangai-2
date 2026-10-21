/* Hand-built: a plain list of the lines a draft, fix or answer rests on. Titles and quotes are scrubbed; file paths are never shown. */
import { neutral } from "@/lib/scrub";
import { cn } from "@/lib/utils";

export interface Source { title?: string | null; line?: number | null; lines?: string | null; at?: string | null; quote?: string | null; file?: string | null }

/** "Messaging Mastery (course lesson; lines 421-423: '...')" -> "Messaging Mastery (course lesson)" */
export const shortTitle = (t?: string | null) => (t ?? "Source").replace(/\s*\(([^;)]*);[^)]*\)/, " ($1)");
export const where = (c: Source) => (c.at ? `at ${c.at}` : c.line ? `line ${c.line}` : c.lines ? `lines ${c.lines}` : "");
/** Build notes that point at this workspace's own docs (method.md sections) are not course material. */
export const isInternalNote = (q?: string | null) => /method\.md|§\s?\d/.test(q ?? "");

export function SourceList({ items, className, compact, max }: { items?: Source[] | null; className?: string; compact?: boolean; max?: number }) {
  const list = (items ?? []).filter((c) => c && (c.title || c.quote) && !isInternalNote(c.quote)).slice(0, max ?? 99);
  if (!list.length) return null;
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
