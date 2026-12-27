/* "Reported replies" on #/insights: replies members marked as wrong. Private details are taken out before anything is shown, and only
   the ones the owner keeps can be exported. */
import * as React from "react";
import { api } from "@/lib/api";
import { Button, Card, CardHeader, ErrorBox, LoadingOrSlow, useAsync } from "@/components/ui";

interface Row { id: number; ts: number; reason: string; label: string; build_sha: string; state: "new" | "kept" | "dismissed" }
interface Case { id: number; reason: string; earlier: { role: string; text: string }[]; reply: string }

export function ReplyReports() {
  const g = useAsync(() => api<{ counts: { reason: string; label: string; count: number }[]; rows: Row[] }>("/api/owner/insights/reports"), []);
  const [open, setOpen] = React.useState<Case>(); const [err, setErr] = React.useState<unknown>();
  const [busy, setBusy] = React.useState(false);
  const look = async (id: number) => { setErr(undefined); try { setOpen(await api<Case>(`/api/owner/insights/reports/${id}`)); } catch (e) { setErr(e); } };
  const mark = async (id: number, state: "kept" | "dismissed") => {
    setBusy(true); setErr(undefined);
    try { await api(`/api/owner/insights/reports/${id}`, { state }); setOpen(undefined); g.reload(); } catch (e) { setErr(e); } finally { setBusy(false); }
  };
  const kept = g.data?.rows.filter((r) => r.state === "kept").length || 0;
  return (
    <Card data-testid="insights-reports">
      <CardHeader title="Reported replies" subtitle="Replies members marked as wrong in the last 30 days. Names, emails, phones, amounts and keys are taken out."
        actions={kept ? <a href="/api/owner/insights/reports/export.json" download className="inline-flex h-9 items-center rounded-[10px] border border-border px-3 text-[13px] hover:bg-muted">Export {kept} kept</a> : undefined} />
      {err !== undefined && <ErrorBox error={err} />}
      {g.error ? <ErrorBox error={g.error} /> : !g.data ? <LoadingOrSlow label="Loading reported replies…" onRetry={g.reload} />
        : !g.data.rows.length ? <p className="text-[13px] text-muted-foreground">No reply has been reported.</p> : (
        <>
          <p className="text-[13px]">{g.data.counts.map((c) => `${c.label}: ${c.count}`).join(" · ")}</p>
          <ul className="mt-4 grid gap-1 text-[13px]">{g.data.rows.map((r) => (
            <li key={r.id} className="border-t border-rule py-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span>{r.label}<span className="ml-2 text-muted-foreground">{new Date(r.ts * 1000).toLocaleDateString("en-GB")}{r.build_sha ? ` · build ${r.build_sha}` : ""}{r.state !== "new" ? ` · ${r.state}` : ""}</span></span>
                <Button size="sm" variant="ghost" onClick={() => (open?.id === r.id ? setOpen(undefined) : void look(r.id))}>{open?.id === r.id ? "Close" : "Read"}</Button>
              </div>
              {open?.id === r.id && (
                <div className="mt-2 grid gap-3">
                  {[...open.earlier, { role: "reported reply", text: open.reply }].map((m, i) => (
                    <div key={i}><p className="text-[12px] text-muted-foreground">{m.role === "user" ? "member" : m.role}</p><p className="whitespace-pre-wrap break-words">{m.text}</p></div>
                  ))}
                  <p className="text-[12px] text-muted-foreground">Check no private detail is left before you keep it.</p>
                  <div className="flex gap-2"><Button size="sm" disabled={busy} onClick={() => void mark(r.id, "kept")}>Keep for a test</Button>
                    <Button size="sm" variant="ghost" disabled={busy} onClick={() => void mark(r.id, "dismissed")}>Dismiss</Button></div>
                </div>)}
            </li>))}</ul>
        </>)}
    </Card>
  );
}
