/* Buyer workspace: members and one-time join codes. */
import * as React from "react";
import { api, type Me } from "@/lib/api";
import { Badge, Button, Demo, Card, CardHeader, Empty, ErrorBox, PageHeader, Skeleton, useAsync } from "@/components/ui";
import { InviteForm } from "@/components/buyer";
import { when } from "@/lib/format";

interface TeamData { members: { username: string; role: string; display: string }[]; invites: { hint: string; role: string; display: string; email: string; created: number; expires: number }[]; sample: boolean }
export default function Team({ me }: { me: Me; go: (k: string) => void }) {
  const t = useAsync(() => api<TeamData>("/api/tenant/team"), []);
  const [err, setErr] = React.useState<unknown>();
  const act = async (url: string, body: unknown, q?: string) => { if (q && !confirm(q)) return; setErr(undefined); try { await api(url, body); t.reload(); } catch (e) { setErr(e); } };
  const ro = !!t.data?.sample;
  return (
    <div className="grid gap-6">
      <PageHeader eyebrow="Workspace" title="Team" subtitle="Invite coaches, setters, closers and students. Each person sets their own password and sees only their role's screens." actions={<Demo title="Sample workspace: example data" />} />
      <Card><CardHeader title="Invite someone" /><InviteForm readOnly={ro} onDone={t.reload} /></Card>
      {err !== undefined && <ErrorBox error={err} />}
      <Card><CardHeader title="Members" />{t.error ? <ErrorBox error={t.error} /> : !t.data ? <Skeleton className="h-32" /> :
        <ul className="grid gap-2">{t.data.members.map((m) => <li key={m.username} className="border-t border-rule flex flex-wrap items-center justify-between gap-2 py-3">
          <span className="text-[13px]"><span className="font-medium">{m.display}</span> <span className="text-muted-foreground">{String(m.username).includes("@") ? m.username : `@${m.username}`}</span></span>
          <span className="flex items-center gap-2"><Badge>{m.role}</Badge>{m.role !== "owner" && m.username !== me.user.username && !ro && <Button size="sm" variant="ghost" onClick={() => act("/api/tenant/team/remove", { username: m.username }, `Remove ${m.display}? They'll be signed out.`)}>Remove</Button>}</span></li>)}</ul>}</Card>
      <Card><CardHeader title="Open join codes" subtitle="Codes work once and expire after 14 days. Only the last four characters are kept for reference." />
        {t.data && (t.data.invites.length ? <ul className="grid gap-2">{t.data.invites.map((i) => <li key={i.hint + i.created} className="border-t border-rule flex flex-wrap items-center justify-between gap-2 py-3 text-[13px]">
          <span>…{i.hint} · {i.display || "unnamed"} <Badge>{i.role}</Badge></span><span className="flex items-center gap-2 text-[12px] text-muted-foreground">expires {when(i.expires)}{!ro && <Button size="sm" variant="ghost" onClick={() => act("/api/tenant/team/revoke", { hint: i.hint })}>Revoke</Button>}</span></li>)}</ul>
          : <Empty title="No open codes" hint="Create a join code above and share it yourself. Nothing is emailed." />)}</Card>
    </div>
  );
}
