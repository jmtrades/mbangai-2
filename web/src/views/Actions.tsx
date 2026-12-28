import * as React from "react";
import { api, type Me } from "@/lib/api";
import { Badge, Button, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, Skeleton, useAsync } from "@/components/ui";
import { ago, n } from "@/lib/format";
import { scrub } from "@/lib/scrub";
import { cn } from "@/lib/utils";

interface Action {
  id: number; run_id: number | null; system: "ads" | "crm"; adapter: string; op: string; target: string | null; params: Record<string, unknown> | null;
  reason: string | null; status: string; queue_id: number | null; created: number; executed: number | null; rolled_back: number | null; error: string | null;
}
interface AdObject { id: string; level: "campaign" | "adset" | "ad"; parent: string | null; name: string; status: string; daily_budget: number | null; insights: { spend?: number; ctr?: number; leads?: number } | null; origin: string }
interface Account { account: { id: string; name: string; currency: string; adapter: string; demo: boolean } | null; objects: AdObject[]; mode: string; needs?: string; note?: string }

const OPS: Record<string, string> = { create_campaign: "Create campaign", create_adset: "Create ad set", create_ad: "Create ad", upload_creative: "Upload creative", set_status: "Change status",
  set_budget: "Change daily budget", set_targeting: "Change targeting", launch_test: "Go live (owner tap)", upsert_contact: "Add or update contact", add_note: "Add note", create_task: "Create task", add_task: "Create task", move_stage: "Move stage" };
const ST: Record<string, [string, "neutral" | "ok" | "warn" | "bad"]> = { executed: ["Done", "ok"], superseded: ["Replaced", "neutral"], awaiting_approval: ["Waiting for you", "warn"], rolled_back: ["Rolled back", "neutral"], blocked: ["Blocked", "bad"], rejected: ["Rejected", "neutral"], failed: ["Failed", "bad"] };
const pri = (a: Action) => (a.status === "awaiting_approval" ? 0 : a.status === "executed" ? 1 : 2);

export default function Actions({ go }: { me: Me; go: (k: string) => void }) {
  const acts = useAsync(() => api<Action[]>("/api/actions?limit=400"));
  const acct = useAsync(() => api<Account>("/api/ads/account"));
  const [tab, setTab] = React.useState<"ads" | "crm">("ads");
  const [msg, setMsg] = React.useState<string | null>(null);
  const [err, setErr] = React.useState<unknown>();
  const [showAll, setShowAll] = React.useState(false);
  const list = (acts.data ?? []).filter((a) => a.system === tab).sort((a, b) => pri(a) - pri(b) || b.id - a.id);
  const shown = showAll ? list : list.slice(0, tab === "ads" ? 14 : 12);
  const rollback = async (a: Action) => {
    if (!confirm(`Roll back "${OPS[a.op] ?? a.op}" on the practice ${a.system === "ads" ? "ad account" : "CRM"}? The stored prior state is put back.`)) return;
    setErr(undefined);
    try { await api(`/api/actions/${a.id}/rollback`, {}); setMsg(`Rolled back #${a.id}.`); acts.reload(); acct.reload(); } catch (e) { setErr(e); }
  };
  const counts = { ads: (acts.data ?? []).filter((a) => a.system === "ads").length, crm: (acts.data ?? []).filter((a) => a.system === "crm").length };

  return (
    <>
      <PageHeader title="Actions" subtitle="Every change the agents made or proposed in your systems. Here those are a practice ad account and a practice CRM: no real money, no real accounts. Each change stores what was there before, so one tap puts it back." actions={<Demo title="Practice systems with fictional data" />} />
      {(acts.error ?? acct.error ?? err) !== undefined && <div className="mb-4"><ErrorBox error={acts.error ?? acct.error ?? err} /></div>}
      {msg && <p role="status" className="border-l-2 border-rule pl-4 mb-4 py-2 text-[13px]">{msg}</p>}
      <div className="mb-6 inline-flex gap-1 border-b border-rule pb-1" role="tablist">
        {(["ads", "crm"] as const).map((k) => (
          <button key={k} role="tab" aria-selected={tab === k} onClick={() => { setTab(k); setShowAll(false); }}
            className={cn("h-7 rounded-[8px] px-3 text-[12.5px]", tab === k ? "bg-foreground text-background" : "text-muted-foreground hover:text-foreground")}>
            {k === "ads" ? "Ad account" : "CRM"} <span className="tabular-nums opacity-70">{acts.data ? counts[k] : ""}</span></button>))}
      </div>
      <div className={cn("grid grid-cols-1 items-start gap-4", tab === "ads" && "xl:grid-cols-[minmax(0,1fr)_400px]")}>
        <Card className="overflow-hidden p-0">
          <div className="px-5 pt-5"><CardHeader title={tab === "ads" ? "Ad changes" : "CRM updates"} subtitle={tab === "ads" ? "Builds start paused at zero budget; going live takes your tap" : "Scoring updates practice contacts immediately. Live CRM changes wait for approval."} /></div>
          {acts.loading && !acts.data ? <div className="p-5"><Skeleton className="h-72" /></div> : list.length === 0 ? <div className="p-5"><Empty title="No changes yet" /></div> : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[640px] text-left text-[13px]">
                <thead><tr className="bg-[var(--color-bg-secondary)] text-[11.5px] text-muted-foreground"><th className="px-5 py-2 font-medium">Change</th><th className="px-2 py-2 font-medium">Why</th><th className="px-2 py-2 font-medium">Status</th><th className="px-2 py-2 text-right font-medium">When</th><th className="px-5 py-2" /></tr></thead>
                <tbody>{shown.map((a) => (
                  <tr key={a.id} className="border-t border-border align-top">
                    <td className="px-5 py-2.5"><span className="font-medium">{OPS[a.op] ?? a.op}</span><span className="block max-w-[220px] truncate text-[12px] text-muted-foreground">{target(a)}</span></td>
                    <td className="px-2 py-2.5 text-[12.5px] text-muted-foreground">{scrub(a.reason) || "–"}</td>
                    <td className="px-2 py-2.5"><Badge tone={(ST[a.status] ?? ["", "neutral"])[1]}>{(ST[a.status] ?? [a.status])[0]}</Badge></td>
                    <td className="px-2 py-2.5 text-right whitespace-nowrap text-muted-foreground">{ago(a.created)}</td>
                    <td className="px-5 py-2.5 text-right whitespace-nowrap">
                      {a.status === "executed" ? <Button size="sm" variant="ghost" onClick={() => rollback(a)}>Roll back</Button>
                        : a.status === "awaiting_approval" && a.queue_id ? <Button size="sm" variant="primary" onClick={() => go(`queue?item=${a.queue_id}`)}>Review</Button> : null}
                    </td>
                  </tr>))}</tbody>
              </table>
            </div>
          )}
          {list.length > shown.length && <div className="border-t border-border px-5 py-2.5"><Button size="sm" onClick={() => setShowAll(true)}>Show all {n(list.length)}</Button></div>}
        </Card>
        {tab === "ads" && <AccountCard a={acct.data} loading={acct.loading} />}
      </div>
    </>
  );
}

const target = (a: Action) => {
  const p = a.params ?? {};
  if (a.system === "crm") return String(p.name ?? p.title ?? a.target ?? "").replace(/\s*\(DEMO\)$/, "") + (p.stage ? ` · ${p.stage}` : "");
  if (a.op === "set_budget") return `${a.target} → ${p.daily_budget}/day`;
  if (a.op === "set_status") return `${a.target} → ${String(p.status ?? "").toLowerCase()}`;
  return String(p.name ?? a.target ?? "new");
};

function AccountCard({ a, loading }: { a?: Account; loading: boolean }) {
  if (a && !a.account) return <Card><CardHeader title="Ad account" subtitle={a.note} /><Empty title={a.needs ?? "Not connected"} hint="Add the key in Connections. Reads are insights-only; any change still waits for your approval." /></Card>;
  if (loading && !a) return <Card><Skeleton className="h-72" /></Card>;
  if (!a || !a.account) return null;
  const acc = a.account;
  const kids = (id: string | null) => a.objects.filter((o) => o.parent === id);
  const camps = a.objects.filter((o) => o.level === "campaign");
  const row = (o: AdObject, depth: number): React.ReactNode[] => [
    <li key={o.id} className="grid grid-cols-[minmax(0,1fr)_auto] gap-2 border-t border-border py-2 text-[12.5px]" style={{ paddingLeft: depth * 14 }}>
      <span className="min-w-0"><span className={cn("block truncate", depth === 0 && "font-medium")}>{o.name.replace(/^DEMO (ad|ad set|campaign) \| /i, "")}</span>
        <span className="text-[11.5px] text-muted-foreground">{o.level === "adset" ? "Ad set" : o.level === "ad" ? "Ad" : "Campaign"}{o.daily_budget ? ` · ${o.daily_budget}/day` : ""}{o.insights?.ctr !== undefined ? ` · CTR ${o.insights.ctr}%` : ""}{o.origin.startsWith("created") ? " · built by agent" : ""}</span></span>
      <Badge tone={o.status === "ACTIVE" ? "ok" : "neutral"}>{o.status === "ACTIVE" ? "Active" : o.status === "PAUSED" ? "Paused" : o.status.toLowerCase()}</Badge>
    </li>,
    ...kids(o.id).flatMap((k) => row(k, depth + 1)),
  ];
  return (
    <Card className="xl:sticky xl:top-6">
      <CardHeader title="Practice ad account" subtitle={`${acc.id} · ${acc.currency}`} actions={<Demo />} />
      <p className="mb-2 text-[12px] text-muted-foreground">{acc.name.replace(/^PRACTICE ad account /, "Practice account ")}</p>
      <ul className="max-h-[60vh] overflow-y-auto" tabIndex={0} aria-label="Campaigns">{camps.flatMap((c) => row(c, 0))}</ul>
    </Card>
  );
}
