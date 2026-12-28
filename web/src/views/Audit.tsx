import * as React from "react";
import { api, type Me } from "@/lib/api";
import { titleCase, when } from "@/lib/format";
import { neutral } from "@/lib/scrub";
import { Card, Demo, Empty, ErrorBox, PageHeader, Skeleton, useAsync } from "@/components/ui";

interface Row { id: number; ts: number; actor: string; action: string; target: string; detail: string }
const L: Record<string, string> = { login: "Signed in", tenant_provisioned: "Workspace created", demo_reset_clean_story: "Demo reset to clean story", ads_practice_reset: "Practice ad account reset", run_started: "Agent run started",
  run_finished: "Agent run finished", crm_action_executed: "CRM change made (practice)", crm_action_proposed: "CRM change proposed", guardrail_blocked: "Held by copy rules",
  queue_decision: "Approval decision", setting_changed: "Setting changed", burst_started: "Lead burst started", ads_action_executed: "Ad change made (practice)",
  ads_action_proposed: "Ad change proposed", action_rolled_back: "Change rolled back" };
const actor = (a: string) => (a === "owner_demo" ? "Owner (demo)" : /^auto \(/.test(a) ? "Auto (no spend)" : a.replace(/^(\w+?)_demo_(\d+)$/, (_m, r: string, d: string) => `${r[0].toUpperCase()}${r.slice(1)} ${d} (demo)`).replace(/_demo$/, " (demo)"));
const detail = (d: string) => {
  if (!d || ['""', "{}", "null"].includes(d.trim())) return "—";
  if (d?.startsWith("{")) { try { return Object.entries(JSON.parse(d)).filter(([, v]) => v != null && v !== "").map(([k, v]) => `${titleCase(k)}: ${typeof v === "object" ? JSON.stringify(v) : v}`).join(" · "); } catch { /* plain */ } }
  return (d ?? "").replace(/flags=\[.*$/, "(copy-rule flags)");
};
const GROUPS: [string, string, (a: string) => boolean][] = [["all", "Everything", () => true], ["runs", "Agent runs", (a) => a.startsWith("run_")],
  ["changes", "Changes and approvals", (a) => /action|queue_decision|rolled_back/.test(a)], ["rules", "Copy rules", (a) => a === "guardrail_blocked"], ["admin", "Sign-ins and settings", (a) => /login|setting|reset|burst/.test(a)]];

export default function Audit(_: { me: Me; go: (k: string) => void }) {
  const d = useAsync(() => api<Row[]>("/api/audit?limit=200"));
  const [g, setG] = React.useState("all");
  const [q, setQ] = React.useState("");
  const [shown, setShown] = React.useState(40);
  if (d.error !== undefined) return <ErrorBox error={d.error} />;
  const f = GROUPS.find((x) => x[0] === g)![2];
  const rows = (d.data ?? []).filter((r) => f(r.action) && (!q || `${r.actor} ${r.action} ${r.target} ${r.detail}`.toLowerCase().includes(q.toLowerCase())));
  return (
    <>
      <PageHeader title="Audit log" subtitle="Every sign-in, run, approval, change and rollback, newest first (last 200). Read-only." actions={<Demo />} />
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div role="tablist" className="flex flex-wrap gap-1">
          {GROUPS.map(([k, l]) => <button key={k} role="tab" aria-selected={g === k} onClick={() => setG(k)} className={`h-8 rounded-[10px] px-2.5 text-[12.5px] ring-1 ring-border ${g === k ? "bg-foreground text-background ring-foreground" : "bg-card hover:bg-muted"}`}>{l}</button>)}
        </div>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filter" aria-label="Filter" className="h-8 w-full rounded-[10px] bg-card px-2.5 text-[13px] ring-1 ring-border outline-none focus-visible:ring-2 focus-visible:ring-ring sm:ml-auto sm:w-56" />
      </div>
      <Card className="p-0">
        {!d.data ? <div className="p-5"><Skeleton className="h-64" /></div> : !rows.length ? <div className="p-5"><Empty title="Nothing matches" /></div> : (
          <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Audit log"><table className="w-full min-w-[720px] text-[13px]">
            <thead><tr className="border-b border-border text-left text-[12px] text-muted-foreground"><th className="px-5 py-2 font-medium">When</th><th className="font-medium">Who</th><th className="font-medium">What</th><th className="font-medium">Target</th><th className="px-5 font-medium">Detail</th></tr></thead>
            <tbody className="divide-y divide-border">{rows.slice(0, shown).map((r) => (
              <tr key={r.id} className="align-top"><td className="whitespace-nowrap px-5 py-2 text-muted-foreground">{when(r.ts)}</td><td className="whitespace-nowrap py-2 pr-3">{actor(r.actor)}</td>
                <td className="py-2 pr-3">{L[r.action] ?? titleCase(r.action)}</td><td className="max-w-[180px] truncate py-2 pr-3 text-muted-foreground" title={r.target}>{neutral(r.target)}</td>
                <td className="px-5 py-2 text-muted-foreground [overflow-wrap:anywhere]">{neutral(detail(r.detail))}</td></tr>
            ))}</tbody>
          </table></div>
        )}
        {rows.length > shown && <div className="border-t border-border px-5 py-3 text-[12.5px]"><span className="text-muted-foreground">Showing {shown} of {rows.length}. </span><button className="underline underline-offset-2" onClick={() => setShown(shown + 40)}>Show 40 more</button></div>}
      </Card>
    </>
  );
}
