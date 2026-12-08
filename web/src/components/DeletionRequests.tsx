/* F-100: the 7-day cancel window for an account deletion request (member side) and the platform owner's deletion queue.
   Cancelling reopens the request's workspace. After the cancel window the platform owner erases it here (typed reference to confirm);
   that returns an erase receipt (g21 / U-07). */
import * as React from "react";
import { api } from "@/lib/api";
import { Badge, Button, Card, CardHeader, ErrorBox, Skeleton, useAsync } from "@/components/ui";

/** QA audit D35: ONE wording for "download my data" and "request deletion", used by Settings > Privacy & data and by the Workspace data
 *  screen (the public /data-deletion page names the same two buttons). */
export const DATA_COPY = {
  exportTitle: "Download my data",
  exportBody: "A ZIP of your profile, leads, chats, builds, pages, approval-queue history, credit history, uploads and consents. Passwords and connected-app keys are never included.",
  deleteBody: "Request deletion of this whole workspace. You get a reference and can cancel for 7 days; after that it's completed within 30 days.",
  deleteButton: "Request deletion",
  deleteAria: "Type the phrase to confirm deletion",
  deleteDone: (code: string) => `Deletion requested (reference ${code}).`,
};

export type Pending = { code: string; requested: string; cancel_until: string; can_cancel: boolean; erase_by: string };

export function PendingDelete({ p, onDone }: { p: Pending; onDone: (msg: string) => void }) {
  const [busy, setBusy] = React.useState(false); const [err, setErr] = React.useState<unknown>();
  const cancel = async () => {
    setBusy(true); setErr(undefined);
    try { const r = await api<{ message: string }>("/api/office/workspace-data/delete-account/cancel", { code: p.code }); onDone(r.message); }
    catch (e) { setErr(e); } finally { setBusy(false); }
  };
  return (
    <div role="status" className="grid gap-2 rounded-[12px] border border-warn/40 bg-card px-4 py-3 text-[13.5px]">
      <p><span className="font-medium text-warn">Deletion requested</span> on {p.requested} (reference {p.code}).{" "}
        {p.can_cancel ? <>Nothing is erased yet. You can cancel until {p.cancel_until} (UK time); after that it's completed by {p.erase_by}.</> : <>The cancel window has ended; it's completed by {p.erase_by}.</>}</p>
      {p.can_cancel && <div><Button onClick={cancel} disabled={busy}>{busy ? "Cancelling…" : "Cancel deletion"}</Button></div>}
      {err !== undefined && <ErrorBox error={err} />}
    </div>
  );
}

type Row = { code: string; source: string; workspace: string; status: string; requested: string; cancel_until: string; due: string; in_cancel_window: boolean; overdue: boolean };
type Queue = { requests: Row[]; pending: number; overdue: number; cancel_days: number; erase_days: number };

export function DeletionQueue() {
  const q = useAsync(() => api<Queue>("/api/office/deletion-requests"), []);
  const [busy, setBusy] = React.useState<string>(); const [err, setErr] = React.useState<unknown>(); const [msg, setMsg] = React.useState("");
  const cancel = async (code: string) => {
    setBusy(code); setErr(undefined);
    try { const r = await api<{ message: string }>("/api/office/deletion-requests/cancel", { code }); setMsg(r.message); q.reload(); }
    catch (e) { setErr(e); } finally { setBusy(undefined); }
  };
  const erase = async (code: string) => {
    const typed = window.prompt(`This permanently erases the workspace and can't be undone. Type ${code} to confirm.`);
    if (typed === null) return;
    setBusy(code); setErr(undefined);
    try { const r = await api<{ message: string }>("/api/office/deletion-requests/complete", { code, confirm: typed }); setMsg(r.message); q.reload(); }
    catch (e) { setErr(e); } finally { setBusy(undefined); }
  };
  const d = q.data;
  return (
    <Card>
      <CardHeader title="Deletion requests" subtitle={d ? `${d.pending} open${d.overdue ? `, ${d.overdue} past the ${d.erase_days}-day limit` : ""}. Members can cancel for ${d.cancel_days} days; erase a workspace only after that.` : "Account and Meta data-deletion requests."} />
      {q.error !== undefined ? <ErrorBox error={q.error} /> : !d ? <Skeleton className="h-24" /> : d.requests.length === 0 ? <p className="text-[13.5px] text-muted-foreground">No deletion requests.</p> : (
        <ul className="grid gap-2">
          {d.requests.map((r) => (
            <li key={r.code} className="flex flex-col gap-2 rounded-[10px] border border-border px-3 py-2 text-[13px] sm:flex-row sm:items-center sm:justify-between">
              <div className="min-w-0">
                <p className="truncate font-medium">{r.workspace} <span className="font-normal text-muted-foreground">· {r.code}</span></p>
                <p className="text-muted-foreground">Requested {r.requested}{r.status === "pending" ? ` · due by ${r.due}` : ""}{r.in_cancel_window ? ` · member can cancel until ${r.cancel_until}` : ""}</p>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                <Badge tone={r.overdue ? "bad" : r.status === "pending" ? "warn" : "neutral"}>{r.overdue ? "Overdue" : r.status}</Badge>
                {r.status === "pending" && r.in_cancel_window && r.source === "workspace_owner" &&
                  <Button onClick={() => cancel(r.code)} disabled={busy === r.code} aria-label={`Cancel deletion ${r.code}`}>Cancel</Button>}
                {r.status === "pending" && !r.in_cancel_window && r.source === "workspace_owner" &&
                  <Button onClick={() => erase(r.code)} disabled={busy === r.code} aria-label={`Erase workspace for ${r.code}`}>Erase now</Button>}
              </div>
            </li>))}
        </ul>)}
      {msg && <p role="status" className="mt-3 text-[13px] text-ok">{msg}</p>}
      {err !== undefined && <div className="mt-3"><ErrorBox error={err} /></div>}
    </Card>
  );
}
