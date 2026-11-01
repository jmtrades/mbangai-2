/* Office cards in the chat: business pulse, plan my day, finished files, playbooks. Same shell/eyebrow language as NumbersCard. */
import * as React from "react";
import { ArrowRight, BookMarked, Check, Download, FileSpreadsheet, FileText } from "lucide-react";
import { cn } from "@/lib/utils";
import { shell } from "@/components/AgentPlus";

type Any = Record<string, unknown>;
export const eyebrow = "text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase";
export interface Tile { label: string; value: string | number; hint?: string }
export interface PlanItem { title: string; why: string; href?: string; prompt?: string; minutes?: number }

export function Tiles({ tiles }: { tiles: Tile[] }) {
  return (
    <div className={cn("grid gap-2", tiles.length > 4 ? "grid-cols-2 sm:grid-cols-4" : "grid-cols-2 sm:grid-cols-3")}>
      {tiles.map((t, i) => (
        <div key={i} className="rounded-[12px] bg-background px-3 py-2.5">
          <p className="truncate text-[11px] text-muted-foreground" title={t.label}>{t.label}</p>
          <p className="font-display mt-0.5 text-[22px] leading-none tabular-nums">{t.value}</p>
          {t.hint ? <p className="mt-1 truncate text-[11px] text-muted-foreground">{t.hint}</p> : null}
        </div>))}
    </div>
  );
}

export function PulseCard({ c }: { c: Any }) {
  const moved = (c.moved as string[]) ?? [], why = (c.why as string[]) ?? [];
  const src = (c.sources as Record<string, string>) ?? {};
  const gaps = Object.entries(src).filter(([, v]) => ["empty", "setup", "not_connected", "not_loaded"].includes(v)).map(([k]) => k);
  return (
    <div className={shell}>
      <div className="flex flex-wrap items-center gap-2">
        <p className={eyebrow}>Business pulse · {String(c.date ?? "")}</p>
        {c.demo ? <span className="rounded-full bg-amber-500/15 px-2 py-0.5 text-[10.5px] font-semibold uppercase tracking-wide text-amber-700 dark:text-amber-300">Demo data</span> : null}
      </div>
      <div className="mt-2.5"><Tiles tiles={(c.tiles as Tile[]) ?? []} /></div>
      {moved.length ? <div className="mt-3"><p className="text-[12px] font-medium">What moved</p><ul className="mt-1 grid gap-1 text-[13px] text-muted-foreground">{moved.map((m, i) => <li key={i} className="flex gap-2"><span aria-hidden className="mt-[7px] h-1 w-1 shrink-0 rounded-full bg-signal" />{m}</li>)}</ul></div>
        : <p className="mt-3 text-[12.5px] text-muted-foreground">Nothing moved enough to call out since last week.</p>}
      {why.length ? <div className="mt-3"><p className="text-[12px] font-medium">Why it matters</p><ul className="mt-1 grid gap-1 text-[13px] text-muted-foreground">{why.map((m, i) => <li key={i}>{m}</li>)}</ul></div> : null}
      {gaps.length ? <p className="mt-3 text-[11.5px] text-muted-foreground">Not tracked yet: {gaps.join(", ")}. Empty means no data, never a guess.</p> : null}
    </div>
  );
}

export function PlanList({ items, onReply }: { items: PlanItem[]; onReply?: (t: string) => void }) {
  return (
    <ol className="grid gap-1.5">
      {items.map((x, i) => {
        const go = () => { if (x.prompt && onReply) onReply(x.prompt); else if (x.href) location.hash = x.href.replace(/^#/, ""); };
        return (
          <li key={i}>
            <button onClick={go} className="group flex w-full items-start gap-3 rounded-[12px] bg-background px-3 py-2.5 text-left hover:bg-muted">
              <span className="font-display mt-0.5 w-5 shrink-0 text-[17px] leading-none text-muted-foreground tabular-nums">{i + 1}</span>
              <span className="min-w-0 flex-1"><span className="block text-[13.5px] font-medium">{x.title}</span><span className="block text-[12px] text-muted-foreground">{x.why}</span></span>
              <span className="shrink-0 text-[11.5px] text-muted-foreground tabular-nums">{x.minutes ?? 5} min</span>
              <ArrowRight size={14} className="mt-0.5 shrink-0 text-muted-foreground transition group-hover:translate-x-0.5 group-hover:text-foreground" />
            </button>
          </li>);
      })}
    </ol>
  );
}

export function DayPlanCard({ c, onReply }: { c: Any; onReply?: (t: string) => void }) {
  return (
    <div className={shell}>
      <p className={eyebrow}>Plan for {String(c.date ?? "today")} · about {String(c.minutes ?? 0)} min</p>
      {c.caught_up ? <p className="mt-1.5 flex items-center gap-1.5 text-[12.5px] text-ok"><Check size={13} /> All caught up. Nothing is waiting on you.</p> : null}
      <div className="mt-2.5"><PlanList items={(c.items as PlanItem[]) ?? []} onReply={onReply} /></div>
    </div>
  );
}

const ICON: Record<string, React.ReactNode> = { PDF: <FileText size={13} />, XLSX: <FileSpreadsheet size={13} />, CSV: <FileSpreadsheet size={13} /> };
export function FileButtons({ files }: { files: { fmt: string; url: string }[] }) {
  return (
    <div className="flex flex-wrap gap-2">
      {files.map((f) => <a key={f.fmt} href={f.url} download className="inline-flex items-center gap-1.5 rounded-full border border-border bg-card px-3 py-1.5 text-[12.5px] font-medium hover:border-foreground/30">{ICON[f.fmt] ?? <Download size={13} />} {f.fmt === "XLSX" ? "Excel" : f.fmt}</a>)}
    </div>
  );
}

export function FilesCard({ c }: { c: Any }) {
  return (
    <div className={shell}>
      <p className={eyebrow}>Finished file</p>
      <p className="mt-1 text-[14px] font-medium">{String(c.title ?? "Your file")}</p>
      <div className="mt-2.5"><FileButtons files={(c.files as { fmt: string; url: string }[]) ?? []} /></div>
    </div>
  );
}

export function PlaybookCard({ c, onReply }: { c: Any; onReply?: (t: string) => void }) {
  const one = c.playbook as { id: string; name: string; prompt: string; steps?: string[] } | undefined;
  const many = (c.items as { id: string; name: string; uses: number }[]) ?? [];
  return (
    <div className={shell}>
      <p className={cn(eyebrow, "flex items-center gap-1.5")}><BookMarked size={12} /> {one ? "Playbook saved" : "Your playbooks"}</p>
      {one ? <>
        <p className="mt-1 text-[14px] font-medium">{one.name}</p>
        {one.steps?.length ? <ol className="mt-1.5 list-decimal pl-5 text-[12.5px] text-muted-foreground">{one.steps.slice(0, 8).map((s, i) => <li key={i}>{s}</li>)}</ol> : null}
        <div className="mt-2.5 flex gap-3 text-[12.5px]"><button className="font-medium underline underline-offset-2" onClick={() => onReply?.(`Run my ${one.name} playbook`)}>Run it now</button><a className="text-muted-foreground underline underline-offset-2" href="#/playbooks">Manage playbooks</a></div>
      </> : many.length ? <ul className="mt-2 grid gap-1.5">{many.map((p) => <li key={p.id}><button onClick={() => onReply?.(`Run my ${p.name} playbook`)} className="flex w-full items-center justify-between rounded-[10px] bg-background px-3 py-2 text-left text-[13px] hover:bg-muted"><span>{p.name}</span><span className="text-[11.5px] text-muted-foreground">used {p.uses}×</span></button></li>)}</ul>
        : <p className="mt-1.5 text-[13px] text-muted-foreground">None yet. Do a task once, then say "save this as a playbook".</p>}
    </div>
  );
}
