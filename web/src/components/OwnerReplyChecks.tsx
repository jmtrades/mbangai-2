/* "Reply checks" on #/insights: what the automatic checks changed, blocked or crashed on. Counts only, never chat text. */
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Card, CardHeader, ErrorBox, LoadingOrSlow, useAsync } from "@/components/ui";

interface GuardRow { guard: string; rewritten: number; blocked: number; error: number; error_rate_pct: number }
interface GuardWindow { turns: number; rows: GuardRow[] }
const n = (v?: number | null, d = 0) => (v == null ? "–" : Number(v).toLocaleString("en-GB", { maximumFractionDigits: d }));

export function ReplyChecks({ inc }: { inc: number }) {
  const g = useAsync(() => api<{ day: GuardWindow; week: GuardWindow }>(`/api/owner/insights/guards?include_test=${inc}`), [inc]);
  const day = new Map((g.data?.day.rows || []).map((r) => [r.guard, r]));
  return (
    <Card data-testid="insights-guards">
      <CardHeader title="Reply checks" subtitle={g.data ? `${n(g.data.day.turns)} replies checked in 24 hours, ${n(g.data.week.turns)} in 7 days. Counts only, never chat text.` : "What the checks on each chat reply changed, blocked or failed to run."} />
      {g.error ? <ErrorBox error={g.error} /> : !g.data ? <LoadingOrSlow label="Loading reply checks…" onRetry={g.reload} />
        : !g.data.week.rows.length ? <p className="text-[13px] text-muted-foreground">No check has changed or blocked a reply in the last 7 days.</p> : (
        <div className="max-w-full overflow-x-auto">
          <table className="w-full min-w-[620px] text-left text-[13px]">
            <thead className="text-[12px] text-muted-foreground"><tr>
              {["Check", "Changed 24h", "Blocked 24h", "Crashed 24h", "Changed 7d", "Blocked 7d", "Crashed 7d", "Crash rate 7d"].map((h, i) => <th key={h} className={cn("py-2 pr-3 font-medium", i && "text-right")}>{h}</th>)}
            </tr></thead>
            <tbody>{g.data.week.rows.map((r) => {
              const d = day.get(r.guard);
              return (
                <tr key={r.guard} className="border-t border-rule">
                  <td className="py-2 pr-3">{r.guard.replace(/_/g, " ")}</td>
                  {[d?.rewritten || 0, d?.blocked || 0, d?.error || 0, r.rewritten, r.blocked, r.error].map((v, i) => <td key={i} className={cn("py-2 pr-3 text-right tabular-nums", i % 3 === 2 && v > 0 && "font-medium text-bad")}>{n(v)}</td>)}
                  <td className="py-2 pr-3 text-right tabular-nums">{r.error_rate_pct}%</td>
                </tr>);
            })}</tbody>
          </table>
        </div>)}
    </Card>
  );
}
