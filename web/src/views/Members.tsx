/* Owner only (launch, 1 Nov 2026): community members admin. One shareable community code/link (each use = its own private
   workspace), member sign-ups and usage, one-time password reset codes (no email is ever sent), suspend/resume. */
import * as React from "react";
import { api, type Me } from "@/lib/api";
import { Badge, Button, Card, CardHeader, Empty, ErrorBox, LoadingBlock, PageHeader, useAsync } from "@/components/ui";
import { TestTag, TestToggle, useShowTest, withoutTests } from "@/components/TestFilter";

type Row = { id: string; name: string; status: string; created: number; via: string; owner: string; users?: number; last_login?: number | null; tokens_24h?: number | null; credits_left?: number | null; plan?: string; error?: string; test?: boolean };
type Code = { hint: string; note: string; created: number; expires: number | null; max_uses: number; uses: number; revoked: number };
type O = { members: Row[]; total: number; last_24h: number; real_total?: number; real_last_24h?: number; test_total?: number; codes: Code[]; requests: { id: number; name: string; email: string; business: string; created: number; status: string; test?: boolean }[] };
const when = (t?: number | null) => (t ? new Date(t * 1000).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" }) : "never");
const th = "py-2 pr-3 font-medium";

export default function Members(_: { me: Me; go: (k: string) => void }) {
  // master P1-11: a read-only, audited, 30-minute look at a member workspace as its member sees it
  const viewAs = async (tid: string) => { try { await api(`/api/owner/view-as/${tid}`, {}); location.hash = "#/agent"; location.reload(); } catch (e) { alert((e as Error).message); } };
  const o = useAsync(() => api<O>("/api/buyers/overview"), []);
  const [err, setErr] = React.useState<unknown>(); const [shown, setShown] = React.useState<{ code: string; link: string } | null>(null);
  const [reset, setReset] = React.useState(""); const [resetOut, setResetOut] = React.useState("");
  const [showTest, setShowTest] = useShowTest();
  const [mx, setMx] = React.useState("500"); const [note, setNote] = React.useState("Community launch");
  const make = async () => { setErr(undefined); try { const r = await api<{ code: string; link_path: string; link_url?: string }>("/api/buyers/community", { max_uses: Number(mx), days: 30, note }); setShown({ code: r.code, link: r.link_url || (location.origin + r.link_path) }); o.reload(); } catch (e) { setErr(e); } };
  const revoke = async (hint: string) => { setErr(undefined); try { await api("/api/buyers/community/revoke", { hint }); o.reload(); } catch (e) { setErr(e); } };
  const issue = async () => { setErr(undefined); try { const r = await api<{ code: string; how: string }>("/api/buyers/reset-code", { username: reset.trim().toLowerCase() }); setResetOut(`${r.code}  (${r.how})`); } catch (e) { setErr(e); } };
  const [busy, setBusy] = React.useState("");   // sweep t981u: one action at a time, and Suspend asks first
  const suspend = async (tid: string, resume: boolean) => {
    if (busy) return;
    if (!resume && !window.confirm("Suspend this workspace? Its members are signed out and can't use it until you press Resume. Nothing is deleted.")) return;
    setErr(undefined); setBusy(tid);
    try { await api("/api/buyers/suspend", { tid, resume }); o.reload(); } catch (e) { setErr(e); } finally { setBusy(""); }
  };
  if (o.error) return <ErrorBox error={o.error} />;
  if (!o.data) return <LoadingBlock label="Loading your members…" className="h-64" />;
  const d = o.data;
  const rows = withoutTests(d.members, (r) => !!r.test, showTest);
  const reqs = withoutTests(d.requests, (q) => !!q.test, showTest);   // t984u: 'DELETE ME' QA rows hidden like test workspaces   // D3: test workspaces hidden by default
  const nTest = d.test_total ?? d.members.filter((r) => r.test).length;
  return (
    <div className="grid gap-6">
      <PageHeader eyebrow="Control" title="Members" subtitle="Everyone who signed up with a community or invite code. Each member has their own private workspace; your workspace and course knowledge stay yours. Nothing here sends anything."
        actions={<><Badge tone="ok">{showTest ? d.total : (d.real_total ?? d.total)} members</Badge><Badge>{showTest ? d.last_24h : (d.real_last_24h ?? d.last_24h)} in the last 24 h</Badge></>} />
      {err !== undefined && <ErrorBox error={err} />}
      <Card>
        <CardHeader title="Community sign-up link" subtitle="Create one code and share the link in your community yourself. Each use creates one private workspace. Codes are shown once." />
        <div className="flex flex-wrap items-end gap-2">
          <label className="grid gap-1 text-[12.5px]">Note<input aria-label="Code note" className="h-9 rounded-md px-2 ring-1 ring-border" value={note} onChange={(e) => setNote(e.target.value)} /></label>
          <label className="grid gap-1 text-[12.5px]">Max sign-ups<input aria-label="Max sign-ups" className="h-9 w-24 rounded-md px-2 ring-1 ring-border" value={mx} onChange={(e) => setMx(e.target.value.replace(/\D/g, ""))} /></label>
          <Button variant="primary" onClick={make}>Create community code</Button>
        </div>
        {shown && <div className="mt-3 grid gap-1 rounded-md bg-card p-3 ring-1 ring-border text-[13px]"><span>Code: <code className="select-all font-semibold">{shown.code}</code></span><span>Link: <code className="select-all break-all">{shown.link}</code></span></div>}
        {d.codes.length > 0 && <table className="mt-4 w-full text-left text-[13px]"><thead><tr className="text-muted-foreground"><th className={th}>Code ends</th><th className={th}>Note</th><th className={th}>Used</th><th className={th}>Expires</th><th className={th}></th></tr></thead>
          <tbody>{d.codes.map((c) => <tr key={c.hint + c.created} className="border-t border-rule"><td className="py-2 pr-3">…{c.hint}</td><td className="pr-3">{c.note}</td><td className="pr-3">{c.uses} / {c.max_uses}</td><td className="pr-3">{when(c.expires)}</td>
            <td>{c.revoked ? <Badge tone="warn">revoked</Badge> : <Button size="sm" onClick={() => revoke(c.hint)}>Revoke</Button>}</td></tr>)}</tbody></table>}
      </Card>
      <Card>
        <CardHeader title="Password reset for a member" subtitle="No email is used. Issue a one-time code (valid 24 h) and give it to the member yourself; they use 'Forgot password?' on the sign-in page." />
        <div className="flex flex-wrap gap-2"><input aria-label="Member username" className="h-9 rounded-md px-2 ring-1 ring-border" value={reset} onChange={(e) => setReset(e.target.value)} placeholder="username" /><Button onClick={issue}>Issue reset code</Button></div>
        {resetOut && <p className="mt-2 select-all text-[13px]">{resetOut}</p>}
      </Card>
      <Card>
        <CardHeader title="Member workspaces" subtitle="Newest first. AI tokens are the last 24 hours; credits are this cycle's balance. Test workspaces are hidden unless you choose to show them, and never count in totals." actions={<TestToggle count={nTest} show={showTest} onChange={setShowTest} />} />
        {!rows.length ? <Empty title="No members yet" /> :
          <div className="overflow-x-auto"><table className="w-full text-left text-[13px]"><thead><tr className="text-muted-foreground"><th className={th}>Workspace</th><th className={th}>Signed up</th><th className={th}>Via</th><th className={th}>Users</th><th className={th}>Last sign-in</th><th className={th}>AI tokens 24 h</th><th className={th}>Credits left</th><th className={th}>Status</th></tr></thead>
            <tbody>{rows.map((r) => <tr key={r.id} className="border-t border-rule"><td className="py-2 pr-3"><span className="font-medium">{r.name}</span>{r.test && <> <TestTag /></>}<br /><span className="text-muted-foreground">{r.owner || r.id}</span></td>
              <td className="pr-3">{when(r.created)}</td><td className="pr-3">{r.via}</td><td className="pr-3">{r.users ?? "-"}</td><td className="pr-3">{when(r.last_login)}</td><td className="pr-3">{r.tokens_24h ?? "-"}</td><td className="pr-3">{r.credits_left ?? "-"}</td>
              <td className="whitespace-nowrap">{r.status === "active" && <Button size="sm" className="mr-1.5" data-testid={`view-as-${r.id}`} onClick={() => viewAs(r.id)}>View as</Button>}{r.status === "active" ? <Button size="sm" disabled={!!busy} onClick={() => suspend(r.id, false)}>{busy === r.id ? "Suspending…" : "Suspend"}</Button> : <Button size="sm" disabled={!!busy} onClick={() => suspend(r.id, true)}>{busy === r.id ? "Resuming…" : "Resume"}</Button>}</td></tr>)}</tbody></table></div>}
      </Card>
      {reqs.length > 0 && <Card><CardHeader title="Access requests" subtitle="People who asked for access without a code. Reply to them yourself." />
        <ul className="grid gap-1 text-[13px]">{reqs.map((q) => <li key={q.id}>{when(q.created)} · {q.name} · {q.business} · {q.status}</li>)}</ul></Card>}
    </div>
  );
}
