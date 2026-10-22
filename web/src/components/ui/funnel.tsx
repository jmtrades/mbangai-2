/* Funnel chart. Same props shape as the 21st.dev "Funnel Chart" (catalogue 28422, gpt-vis: config.data = [{category, value}], title),
 * retrieved 22 Oct 2026; rebuilt by hand without its @antv/gpt-vis dependency (keeps the bundle small, follows our tokens).
 * Bars taper by value; the step-to-step conversion sits between rows; `highlight` marks the bottleneck step (the row it lands on). */
import { cn } from "@/lib/utils";

export interface FunnelDatum { category: string; value: number }
export interface FunnelProps { config: { data: FunnelDatum[]; title?: string }; highlight?: number; className?: string }

export function Funnel({ config, highlight, className }: FunnelProps) {
  const d = config.data; const max = Math.max(...d.map((x) => x.value), 1);
  return (
    <figure className={cn("grid gap-1", className)} aria-label={config.title ?? "Funnel"}>
      {config.title && <figcaption className="mb-1 text-[12px] font-medium text-muted-foreground">{config.title}</figcaption>}
      {d.map((x, i) => {
        const w = Math.max(6, (x.value / max) * 100); const prev = i ? d[i - 1].value : null;
        const conv = prev ? Math.round((100 * x.value) / prev) : null; const hot = highlight === i;
        return (
          <div key={x.category}>
            {conv !== null && <p className={cn("py-0.5 pl-1 text-[11px] tabular-nums", hot ? "font-semibold text-bad" : "text-muted-foreground")}>↓ {conv}%{hot ? " · bottleneck" : ""}</p>}
            <div className="grid grid-cols-[minmax(0,1fr)_7.5rem] items-center gap-3">
              <div className="h-7 rounded-[6px] bg-[var(--color-bg-secondary)]">
                <div className="flex h-7 items-center rounded-[6px] px-2.5 transition-[width] duration-500"
                  style={{ width: `${w}%`, background: hot ? "var(--bad)" : `color-mix(in oklab, var(--primary) ${Math.max(58, 100 - i * 7)}%, var(--card))` }}>
                  <span className="text-[12px] font-semibold text-primary-foreground tabular-nums">{x.value.toLocaleString("en-GB")}</span>
                </div>
              </div>
              <span className="truncate text-[12.5px]">{x.category}</span>
            </div>
          </div>
        );
      })}
    </figure>
  );
}
export default Funnel;
