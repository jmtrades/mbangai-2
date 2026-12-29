/* Owner only (launch, 1 Nov 2026): community members admin. One shareable community code/link (each use = its own private
   workspace), member sign-ups and usage, one-time password reset codes (no email is ever sent), suspend/resume. */
import * as React from "react";
import { api, type Me } from "@/lib/api";
import { dashboard } from "@/lib/dashboard";
import { Badge, Button, Card, CardHeader, Empty, ErrorBox, LoadingBlock, PageHeader, useAsync } from "@/components/ui";
import { TestTag, TestToggle, usePageTestFilter as useShowTest, withoutTests } from "@/components/TestFilter";

type Row = { id: string; name: string; status: string; created: number; via: string; owner: string; users?: number; last_login?: number | null; tokens_24h?: number | null; credits_left?: number | null; plan?: string; plan_id?: string; error?: string; test?: boolean };
type Code = { hint: string; note: string; created: number; expires: number | null; max_uses: number; uses: number; revoked: number };
type O = { members: Row[]; total: number; last_24h: number; real_total?: number; real_last_24h?: number; test_total?: number; codes: Code[]; requests: { id: number; name: string; email: string; business: string; created: number; status: string; test?: boolean }[] };
const when = (t?: number | null) => (t ? new Date(t * 1000).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" }) : "never");
const th = "py-2 pr-3 font-medium";

export default function Members({ me }: { me: Me; go: (k: string) => void }) {
  // master P1-11: a read-only, audited, 30-minute look at a member workspace as its member sees it
  const viewAs = async (tid: string) => { try { await api(`/api/owner/view-as/${tid}`, {}); location.hash = "#/agent"; location.reload(); } catch (e) { alert((e as Error).message); } };
  const [showTest, setShowTest] = useShowTest();
  const o = useAsync(() => dashboard<O & { partial?:boolean; truncated_note?:string }>("/api/buyers/overview?include_test=" + (showTest ? 1 : 0)), [showTest]);
  const [err, setErr] = React.useState<unknown>(); const [shown, setShown] = React.useState<{ code: string; link: string } | null>(null);
  const [reset, setReset] = React.useState(""); const [resetOut, setResetOut] = React.useState("");
  const [mx, setMx] = React.useState("500"); const [note, setNote] = React.useState("Community launch");
  const make = async () => { setErr(undefined); try { const r = await api<{ code: string; link_path: string; link_url?: string }>("/api/buyers/community", { max_uses: Number(mx), days: 30, note }); setShown({ code: r.code, link: r.link_url || (location.origin + r.link_path) }); o.reload(); } catch (e) { setErr(e); } };
  const revoke = async (hint: string) => { setErr(undefined); try { await api("/api/buyers/community/revoke", { hint }); o.reload(); } catch (e) { setErr(e); } };
  const issue = async () => { setErr(undefined); try { const r = await api<{ code: string; how: string }>("/api/buyers/reset-code", { username: reset.trim().toLowerCase() }); setResetOut(`${r.code}  (${r.how})`); } catch (e) { setErr(e); } };
  const [busy, setBusy] = React.useState("");   // sweep t981u: one action at a time, and Suspend asks first
  const suspend = async (tid: string, resume: boolean) => {
    if (busy) return;
    if (!resume && !window.confirm("Suspend this workspace? Its members are signed out and can't use it until you press Resume. Nothing is deleted.")) return;
    setErr(undefined); setNotice(""); setBusy(tid);
    try { await api("/api/buyers/suspend", { tid, resume }); o.reload(); } catch (e) { setErr(e); } finally { setBusy(""); }
  };
  const [query, setQuery] = React.useState("");
  const [filter, setFilter] = React.useState("all");
  const [notice, setNotice] = React.useState("");
  const canGrant = me.user.role === "owner" && !me.user.demo && me.features.includes("usage_admin");
  const grant = async (r: Row) => {
    if (busy || o.loading || !window.confirm(
      `Grant membership to ${r.owner} in ${r.name}?\n\nThis unlocks the workspace and applies the membership credit allowance. No payment or subscription will be created.`
    )) return;
    setBusy(r.id);
    setErr(undefined);
    setNotice("");
    try {
      const result = await api<{ plan: string }>(`/api/owner/credits/${r.id}/plan`, {
        plan: "membership", expected_owner: r.owner,
      });
      if (result.plan !== "membership") throw new Error("Could not verify the plan. Check the refreshed workspace before retrying.");
      setNotice(`Membership is active for ${r.owner}. They can reopen the app or check again on the membership page.`);
    } catch (error) {
      setErr(error);
    } finally {
      o.reload();
      setBusy("");
    }
  };
  if (o.error) return <div><ErrorBox error={o.error} /><Button onClick={o.reload}>Retry</Button></div>;
  if (!o.data) return <LoadingBlock label="Loading your members…" className="h-64" />;
  const d = o.data;
  const rows = withoutTests(d.members, (r) => !!r.test, showTest);
  const term = query.trim().toLowerCase();
  const matches = rows.filter((r) =>
    (filter === "all" || (filter === "free" ? r.status === "active" && r.plan_id === "free" : r.status === filter))
    && [r.name, r.owner, r.id].some((v) => v?.toLowerCase().includes(term))
  );
  const reqs = withoutTests(d.requests, (q) => !!q.test, showTest);   // t984u: 'DELETE ME' QA rows hidden like test workspaces   // D3: test workspaces hidden by default
  const nTest = d.test_total ?? d.members.filter((r) => r.test).length;
  return (
    <div className="grid gap-6">
      {o.data.partial && <p role="status">{o.data.truncated_note}</p>}
      <PageHeader eyebrow="Control" title="Members" subtitle="Find a member, check their plan and manage access to their private workspace."
        actions={<><Badge tone="ok">{showTest ? d.total : (d.real_total ?? d.total)} members</Badge><Badge>{showTest ? d.last_24h : (d.real_last_24h ?? d.last_24h)} in the last 24 h</Badge></>} />
      {err !== undefined && <ErrorBox error={err} />}
      <Card className="min-w-0">
        <CardHeader title="Member workspaces" actions={<>
          <TestToggle count={nTest} show={showTest} onChange={setShowTest} />
          <Button size="sm" disabled={o.loading || !!busy} onClick={o.reload}>{o.loading ? "Refreshing…" : "Refresh"}</Button>
        </>} />
        <div className="flex flex-wrap items-center gap-3 pb-4">
          <input type="search" className="h-10 min-w-0 basis-56 grow rounded-md px-3 text-sm ring-1 ring-border"
            aria-label="Find a member" placeholder="Email or workspace" value={query} onChange={(e) => setQuery(e.target.value)} />
          <select aria-label="Filter members" className="h-10 rounded-md px-3 text-sm ring-1 ring-border" value={filter} onChange={(e) => setFilter(e.target.value)}>
            <option value="all">All workspaces</option>
            <option value="free">Free plan</option>
            <option value="active">Active</option>
            <option value="suspended">Suspended</option>
          </select>
          <span className="text-xs text-muted-foreground" aria-live="polite">{matches.length} of {rows.length}</span>
        </div>
        {notice && <p role="status" className="mb-4 rounded-md bg-card p-3 text-sm ring-1 ring-border [overflow-wrap:anywhere]">{notice}</p>}
        {!rows.length ? <Empty title="No members yet" /> : !matches.length ?
          <div className="grid justify-items-center gap-2 py-5 text-sm">No matching members
            <Button onClick={() => { setQuery(""); setFilter("all"); }}>Clear filters</Button>
          </div> :
          <ul className="divide-y divide-rule" aria-busy={o.loading}>
            {matches.map((r) => <li key={r.id} className="flex flex-wrap items-center justify-between gap-3 py-4 text-[13px]">
              <div className="grid min-w-0 flex-1 basis-56 gap-1 [overflow-wrap:anywhere]">
                <div className="flex flex-wrap items-center gap-2">
                  <strong className="text-sm font-semibold">{r.name}</strong>{r.test && <TestTag />}
                  {r.status === "active"
                    ? <Badge tone={r.plan_id === "membership" ? "ok" : "neutral"}>{r.plan || "Plan unavailable"}</Badge>
                    : <Badge tone="warn">Suspended</Badge>}
                </div>
                <span>{r.owner || r.id}</span>
                <details className="text-xs leading-5 text-muted-foreground">
                  <summary className="w-fit cursor-pointer">{r.credits_left != null ? r.credits_left.toLocaleString() + " credits left · " : ""}Workspace details</summary>
                  <p>{r.id} · Joined {when(r.created)} via {r.via}</p>
                  {r.status === "active" && <p>{r.users ?? "—"} users · Last sign-in {when(r.last_login)} · {r.tokens_24h?.toLocaleString() ?? "—"} AI tokens in 24 h</p>}
                </details>
              </div>
              <div className="flex flex-wrap gap-2">
                {r.status === "active" ? <>
                  {canGrant && r.owner && r.plan_id === "free" &&
                    <Button size="sm" variant="primary" disabled={!!busy || o.loading} onClick={() => grant(r)}>Grant membership</Button>}
                  <Button size="sm" disabled={!!busy} data-testid={`view-as-${r.id}`} onClick={() => viewAs(r.id)}>View as</Button>
                  <Button size="sm" disabled={!!busy} onClick={() => suspend(r.id, false)}>Suspend</Button>
                </> : <Button size="sm" disabled={!!busy} onClick={() => suspend(r.id, true)}>Resume</Button>}
              </div>
            </li>)}
          </ul>}
      </Card>
      <Card className="min-w-0">
        <CardHeader title="Community sign-up link" subtitle="Create one code and share the link in your community yourself. Each use creates one private workspace. Codes are shown once." />
        <div className="flex flex-wrap items-end gap-2">
          <label className="grid gap-1 text-[12.5px]">Note<input aria-label="Code note" className="h-9 rounded-md px-2 ring-1 ring-border" value={note} onChange={(e) => setNote(e.target.value)} /></label>
          <label className="grid gap-1 text-[12.5px]">Max sign-ups<input aria-label="Max sign-ups" className="h-9 w-24 rounded-md px-2 ring-1 ring-border" value={mx} onChange={(e) => setMx(e.target.value.replace(/\D/g, ""))} /></label>
          <Button variant="primary" onClick={make}>Create community code</Button>
        </div>
        {shown && <div className="mt-3 grid gap-1 rounded-md bg-card p-3 ring-1 ring-border text-[13px]"><span>Code: <code className="select-all font-semibold">{shown.code}</code></span><span>Link: <code className="select-all break-all">{shown.link}</code></span></div>}
        {d.codes.length > 0 && <div className="overflow-x-auto"><table className="mt-4 w-full text-left text-[13px]"><thead><tr className="text-muted-foreground"><th className={th}>Code ends</th><th className={th}>Note</th><th className={th}>Used</th><th className={th}>Expires</th><th className={th}></th></tr></thead>
          <tbody>{d.codes.map((c) => <tr key={c.hint + c.created} className="border-t border-rule"><td className="py-2 pr-3">…{c.hint}</td><td className="pr-3">{c.note}</td><td className="pr-3">{c.uses} / {c.max_uses}</td><td className="pr-3">{when(c.expires)}</td>
            <td>{c.revoked ? <Badge tone="warn">revoked</Badge> : <Button size="sm" onClick={() => revoke(c.hint)}>Revoke</Button>}</td></tr>)}</tbody></table></div>}
      </Card>
      <Card>
        <CardHeader title="Password reset for a member" subtitle="No email is used. Issue a one-time code (valid 24 h) and give it to the member yourself; they use 'Forgot password?' on the sign-in page." />
        <div className="flex flex-wrap gap-2"><input aria-label="Member username" className="h-9 rounded-md px-2 ring-1 ring-border" value={reset} onChange={(e) => setReset(e.target.value)} placeholder="username" /><Button onClick={issue}>Issue reset code</Button></div>
        {resetOut && <p className="mt-2 select-all text-[13px]">{resetOut}</p>}
      </Card>
      {reqs.length > 0 && <Card><CardHeader title="Access requests" subtitle="People who asked for access without a code. Reply to them yourself." />
        <ul className="grid gap-1 text-[13px]">{reqs.map((q) => <li key={q.id}>{when(q.created)} · {q.name} · {q.business} · {q.status}</li>)}</ul></Card>}
    </div>
  );
}
