import * as React from "react";
import { ArrowRight, MessageSquare } from "lucide-react";
import { askAI } from "@/lib/ask";
import { cn } from "@/lib/utils";

export interface CanvasStep { title: string; body: string }
export interface CanvasAction { label: string; onClick: () => void; primary?: boolean }

/** A designed first-run state: fills the page with what will appear, how it gets there and what to do now,
 *  instead of a lone "nothing yet" line floating in a wide empty canvas. */
export function EmptyCanvas({ eyebrow, title, hint, steps, actions = [], prompts = [], preview }: {
  eyebrow?: string; title: string; hint: string; steps: CanvasStep[]; actions?: CanvasAction[]; prompts?: string[]; preview?: React.ReactNode;
}) {
  return (
    <div className="grid gap-6" data-testid="empty-canvas">
      <div className="grid items-stretch gap-6 overflow-hidden rounded-[16px] bg-card p-6 ring-1 ring-border lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] lg:p-8">
        <div className="flex flex-col justify-center">
          {eyebrow && <p className="text-[11.5px] font-medium tracking-[0.08em] text-muted-foreground uppercase">{eyebrow}</p>}
          <h2 className="mt-2 font-display text-[30px] leading-[1.1] tracking-[-0.01em] text-balance">{title}</h2>
          <p className="mt-3 max-w-[52ch] text-[14px] leading-relaxed text-muted-foreground">{hint}</p>
          {actions.length > 0 && (
            <div className="mt-5 flex flex-wrap gap-2">
              {actions.map((a) => (
                <button key={a.label} type="button" onClick={a.onClick}
                  className={cn("inline-flex h-9 items-center gap-1.5 rounded-[10px] px-3.5 text-[13px] font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring",
                    a.primary ? "bg-foreground text-background hover:opacity-90" : "ring-1 ring-border hover:bg-muted")}>
                  {a.label}{a.primary && <ArrowRight className="size-3.5" aria-hidden />}
                </button>))}
            </div>)}
        </div>
        {preview && <div aria-hidden className="pointer-events-none relative hidden min-h-[220px] select-none lg:block">{preview}</div>}
      </div>
      <ol className="grid gap-3 md:grid-cols-3">
        {steps.map((s, i) => (
          <li key={s.title} className="rounded-[14px] bg-card p-5 ring-1 ring-border">
            <span className="grid size-7 place-items-center rounded-full bg-muted text-[12px] font-semibold tabular-nums">{i + 1}</span>
            <p className="mt-3 text-[14px] font-semibold tracking-[-0.01em]">{s.title}</p>
            <p className="mt-1 text-[13px] leading-relaxed text-muted-foreground">{s.body}</p>
          </li>))}
      </ol>
      {prompts.length > 0 && (
        <div>
          <p className="mb-2 text-[12px] text-muted-foreground">Or start in the chat</p>
          <div className="flex flex-wrap gap-2">
            {prompts.map((p) => (
              <button key={p} type="button" onClick={() => askAI(p)}
                className="inline-flex items-center gap-1.5 rounded-full bg-card px-3 py-1.5 text-[12.5px] ring-1 ring-border outline-none hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring">
                <MessageSquare className="size-3.5 text-muted-foreground" aria-hidden />{p}
              </button>))}
          </div>
        </div>)}
    </div>
  );
}

/** Faded sample rows that show the shape of what will appear. Labelled as an example, never real data. */
export function GhostRows({ cols, rows, label = "Example of what you'll see" }: { cols: string[]; rows: string[][]; label?: string }) {
  return (
    <div className="absolute inset-0 flex flex-col justify-center">
      <p className="mb-2 text-[11px] text-muted-foreground">{label}</p>
      <div className="overflow-hidden rounded-[12px] ring-1 ring-border [mask-image:linear-gradient(to_bottom,black_55%,transparent)]">
        <div className="grid bg-muted/70 px-3 py-2 text-[11px] text-muted-foreground" style={{ gridTemplateColumns: `repeat(${cols.length}, minmax(0,1fr))` }}>{cols.map((c) => <span key={c}>{c}</span>)}</div>
        {rows.map((r, i) => (
          <div key={i} className="grid border-t border-border px-3 py-2.5 text-[12.5px] opacity-70" style={{ gridTemplateColumns: `repeat(${cols.length}, minmax(0,1fr))` }}>
            {r.map((c, j) => <span key={j} className={cn("truncate", j === 0 && "font-medium")}>{c}</span>)}
          </div>))}
      </div>
    </div>
  );
}
