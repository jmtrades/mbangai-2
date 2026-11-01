/* Settings > Connections (real owner only). Each login-gated feature: what it needs, a key field (write-only: saved values are
   never shown again), a read-only connection test that runs once every required field is set, and the exact login named. */
import * as React from "react";
import { api, send, ApiError } from "@/lib/api";
import { Badge, Button, Card, CardHeader, ErrorBox, Skeleton, useAsync } from "@/components/ui";
import { Field, Input } from "@/components/form";

interface CField { id: string; label: string; secret: boolean; required: boolean; set: boolean }
interface Conn { id: string; label: string; rows: number[]; login: string; how: string; needs: string; fields: CField[]; ready: boolean; last_test: { ok: boolean; at: string; message: string } | null }

export function Connections() {
  const c = useAsync(() => api<{ connections: Conn[]; storage: string; tests: string }>("/api/owner/connections"), []);
  if (c.error) return <ErrorBox error={c.error instanceof ApiError && c.error.status === 403 ? "Connections are for the real owner account." : c.error} />;
  if (!c.data) return <Skeleton className="h-64" />;
  const ready = c.data.connections.filter((x) => x.ready).length;
  return (
    <Card>
      <CardHeader title="Connections" subtitle={`${ready} of ${c.data.connections.length} connected. ${c.data.storage} ${c.data.tests}`} />
      <ul className="grid grid-cols-[minmax(0,1fr)] gap-3">{c.data.connections.map((x) => <Row key={x.id} c={x} onDone={c.reload} />)}</ul>
    </Card>
  );
}

function Row({ c, onDone }: { c: Conn; onDone: () => void }) {
  const [open, setOpen] = React.useState(false);
  const [vals, setVals] = React.useState<Record<string, string>>({});
  const [msg, setMsg] = React.useState<{ ok: boolean; text: string } | null>(null); const [err, setErr] = React.useState<unknown>(); const [busy, setBusy] = React.useState("");
  const save = async () => { setErr(undefined); setBusy("save");
    try { await api(`/api/owner/connections/${c.id}`, { values: vals }); setVals({}); setMsg({ ok: true, text: "Saved. The value is stored encrypted and won't be shown again." }); onDone(); } catch (e) { setErr(e); } finally { setBusy(""); } };
  const test = async () => { setErr(undefined); setBusy("test");
    try { const r = await api<{ ok: boolean; ran: boolean; message: string }>(`/api/owner/connections/${c.id}/test`, {}); setMsg({ ok: r.ok, text: r.message }); onDone(); } catch (e) { setErr(e); } finally { setBusy(""); } };
  const clear = async () => { if (!confirm(`Remove the saved ${c.label} key from this app?`)) return; try { await send("DELETE", `/api/owner/connections/${c.id}`); setMsg(null); onDone(); } catch (e) { setErr(e); } };
  const tone = c.last_test?.ok ? "ok" : c.ready ? "neutral" : "warn";
  return (
    <li className="min-w-0 border-t border-rule py-3">
      <div className="flex min-w-0 flex-wrap items-center justify-between gap-2">
        <span className="min-w-0"><span className="text-[13px] font-medium">{c.label}</span><span className="block text-[11.5px] text-muted-foreground">SPEC rows {c.rows.join(", ")}</span></span>
        <span className="flex min-w-0 max-w-full items-center gap-2">
          <span className="min-w-0 overflow-hidden" title={c.last_test?.ok ? "Connected" : c.ready ? "Key saved, not tested" : c.needs}><Badge tone={tone}>{c.last_test?.ok ? "Connected" : c.ready ? "Key saved, not tested" : c.needs}</Badge></span>
          <Button size="sm" aria-expanded={open} onClick={() => setOpen((v) => !v)}>{open ? "Close" : c.ready ? "Manage" : "Add key"}</Button>
        </span>
      </div>
      {open && (
        <div className="mt-3 grid gap-3 border-t border-border pt-3">
          <p className="text-[12.5px] text-muted-foreground"><span className="font-medium text-foreground">Login needed: </span>{c.login}. {c.how}</p>
          <div className="grid gap-2.5 sm:grid-cols-2">{c.fields.map((f) => (
            <Field key={f.id} label={`${f.label}${f.required ? "" : " (optional)"}`} hint={f.set ? "Saved. Type a new value to replace it." : undefined}>
              <Input type={f.secret ? "password" : "text"} autoComplete="off" spellCheck={false} value={vals[f.id] ?? ""} placeholder={f.set ? "••••••••" : ""}
                onChange={(e) => setVals({ ...vals, [f.id]: e.target.value })} />
            </Field>))}</div>
          <div className="flex flex-wrap items-center gap-2">
            <Button size="sm" variant="primary" onClick={save} disabled={!!busy || !Object.values(vals).some((v) => v.trim())}>{busy === "save" ? "Saving…" : "Save"}</Button>
            <Button size="sm" onClick={test} disabled={!!busy || !c.ready} title={c.ready ? "One read-only call" : c.needs}>{busy === "test" ? "Testing…" : "Test connection"}</Button>
            {c.ready && <Button size="sm" variant="danger" onClick={clear}>Remove</Button>}
            {c.last_test && <span className="text-[12px] text-muted-foreground">Last test {c.last_test.at.slice(0, 16).replace("T", " ")}: {c.last_test.message}</span>}
          </div>
          {msg && <p role="status" className={msg.ok ? "text-[12.5px] text-ok" : "text-[12.5px] text-warn"}>{msg.text}</p>}
          {err !== undefined && <ErrorBox error={err} />}
        </div>
      )}
    </li>
  );
}
