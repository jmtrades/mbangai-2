/* JI-06 (NJ-10): cookieless visits to the public pages (last 30 days). Off until the server sets OPERATOR_ANALYTICS=self. */
import { api } from "@/lib/api";
import { Badge, Card, CardHeader, Skeleton, useAsync } from "@/components/ui";

interface V { enabled: boolean; how: string; visits: number; uniques: number; top_pages: [string, number][]; top_referrers: [string, number][] }

export function SiteVisits() {
  const d = useAsync(() => api<V>("/api/owner/analytics"), []);
  if (!d.data) return d.error ? null : <Skeleton className="h-20" />;
  const v = d.data;
  return (
    <Card data-testid="site-visits">
      <CardHeader title="Public page visits (30 days)" subtitle="Counted without cookies or tracking identifiers." actions={<Badge tone={v.enabled ? "ok" : undefined}>{v.enabled ? "On" : "Off"}</Badge>} />
      {!v.enabled ? <p className="text-[13px] text-muted-foreground">{v.how}</p> : (
        <div className="grid gap-3 text-[13px] sm:grid-cols-3">
          <p><span className="block text-[22px] tabular-nums">{v.visits}</span>visits · {v.uniques} unique</p>
          <div><p className="mb-1 text-muted-foreground">Top pages</p><ul>{v.top_pages.map(([p, n]) => <li key={p}>{p} · {n}</li>)}</ul></div>
          <div><p className="mb-1 text-muted-foreground">Top referrers</p><ul>{v.top_referrers.map(([p, n]) => <li key={p}>{p || "direct"} · {n}</li>)}</ul></div>
        </div>)}
    </Card>
  );
}
