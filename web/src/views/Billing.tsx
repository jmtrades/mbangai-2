/* Buyer workspace: plan page. Payments are not connected; says so plainly. */
import { api, type Me } from "@/lib/api";
import { Badge, Card, Demo, CardHeader, ErrorBox, PageHeader, Skeleton, Stat, useAsync } from "@/components/ui";

interface Bill { status: string; plan: string; charged: boolean; note: string; ai: { budget: number; mode: string } }
export default function Billing(_: { me: Me; go: (k: string) => void }) {
  const b = useAsync(() => api<Bill>("/api/tenant/billing"), []);
  if (b.error) return <ErrorBox error={b.error} />;
  if (!b.data) return <Skeleton className="h-64" />;
  return (
    <div className="grid gap-6">
      <PageHeader eyebrow="Workspace" title="Plan and billing" actions={<><Demo title="Sample workspace: example data" /><Badge tone="warn">Payments: {b.data.status}</Badge></>} />
      <div className="grid gap-4 sm:grid-cols-3">
        <Card><Stat label="Plan" value={b.data.plan} /></Card>
        <Card><Stat label="Charged so far" value={b.data.charged ? "Yes" : "£0"} /></Card>
        <Card><Stat label="Answers" value={b.data.ai.mode} /></Card>
      </div>
      <Card><CardHeader title="Payments not connected" /><p className="text-[13.5px] leading-[1.55] text-muted-foreground">{b.data.note}</p></Card>
    </div>
  );
}
