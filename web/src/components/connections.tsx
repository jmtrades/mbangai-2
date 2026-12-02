/* Connections (owner and client-workspace owner). K-1: its own page (#/connections, #/connectors, #/integrations).
   Each card: one status badge from the server (K-2), grouped (K-7), the live/practice switch for the areas that act through it (K-6),
   write-only fields (saved values are never shown again) and a read-only connection test that always answers (K-4). */
import * as React from "react";
import { api, send, ApiError } from "@/lib/api";
import { Badge, Button, Card, CardHeader, ErrorBox, Skeleton, useAsync } from "@/components/ui";
import { Field, Input } from "@/components/form";
import { ASK_API } from "@/lib/brand";
const EX = `${ASK_API}/exec`;

interface CField { id: string; label: string; display_label?: string; secret: boolean; required: boolean; set: boolean }
interface BadgeT { state: "not_connected" | "untested" | "connected" | "error"; tone: "ok" | "warn" | "neutral"; text: string }
interface AreaT { id: string; label: string; mode: "live" | "practice" | "setup"; live_on: boolean; practice_on: boolean }
interface Conn { id: string; label: string; title?: string; group?: string; login: string; how: string; needs: string; fields: CField[]; ready: boolean;
  last_test: { ok: boolean; at: string; message: string } | null; badge?: BadgeT; areas?: AreaT[] }
type List = { connections: Conn[]; groups?: string[]; storage: string; tests: string };

function badgeOf(c: Conn): BadgeT {
  if (c.badge) return c.badge;
  return c.last_test ? (c.last_test.ok ? { state: "connected", tone: "ok", text: "Connected" } : { state: "error", tone: "warn", text: `Error: ${c.last_test.message}` })
    : c.ready ? { state: "untested", tone: "neutral", text: "Saved, not tested yet" } : { state: "not_connected", tone: "warn", text: `Not connected: ${c.needs}` };
}

export function Connections({ page = false }: { page?: boolean }) {
  const c = useAsync(() => api<List>("/api/owner/connections"), []);
  if (c.error) return <ErrorBox error={c.error instanceof ApiError && c.error.status === 403 ? "Connections are for the workspace owner." : c.error} />;
  if (!c.data) return <Skeleton className="h-64" />;
  const all = c.data.connections; const ready = all.filter((x) => badgeOf(x).state === "connected").length;
  const order = c.data.groups?.length ? c.data.groups : Array.from(new Set(all.map((x) => x.group || "Other")));
  const groups = order.map((g) => [g, all.filter((x) => (x.group || "Other") === g)] as const).filter(([, xs]) => xs.length);
  return (
    <Card data-testid="connections">
      <CardHeader title={page ? "Your connected tools" : "Connections"} subtitle={`${ready} of ${all.length} connected and tested. ${c.data.storage} ${c.data.tests}`} />
      {groups.map(([g, xs]) => (
        <section key={g} className="mt-2" data-testid={`conn-group-${g}`}>
          <h3 className="text-[11.5px] font-semibold tracking-wide text-muted-foreground uppercase">{g}</h3>
          <ul className="grid grid-cols-[minmax(0,1fr)]">{xs.map((x) => <Row key={x.id} c={x} onDone={c.reload} />)}</ul>
        </section>))}
    </Card>
  );
}

function Row({ c, onDone }: { c: Conn; onDone: () => void }) {
  const [open, setOpen] = React.useState(false);
  const [vals, setVals] = React.useState<Record<string, string>>({});
  const [msg, setMsg] = React.useState<{ ok: boolean; text: string } | null>(null); const [err, setErr] = React.useState<unknown>(); const [busy, setBusy] = React.useState("");
  const [b, setB] = React.useState<BadgeT>(badgeOf(c)); React.useEffect(() => setB(badgeOf(c)), [c]);
  const save = async () => { setErr(undefined); setBusy("save");
    try { await api(`/api/owner/connections/${c.id}`, { values: vals }); setVals({}); setMsg({ ok: true, text: "Saved. The value is stored encrypted and won't be shown again. Press Test connection to check it." }); onDone(); } catch (e) { setErr(e); } finally { setBusy(""); } };
  const test = async () => { setErr(undefined); setBusy("test");
    try { const r = await api<{ ok: boolean; ran: boolean; message: string; badge?: BadgeT }>(`/api/owner/connections/${c.id}/test`, {});
      if (r.badge) setB(r.badge); setMsg({ ok: r.ok, text: r.message }); } catch (e) { setErr(e); } finally { setBusy(""); onDone(); } };   // K-4: always re-list
  const clear = async () => { if (!confirm(`Remove the saved ${c.title || c.label} key from this app?`)) return; try { await send("DELETE", `/api/owner/connections/${c.id}`); setMsg(null); onDone(); } catch (e) { setErr(e); } };
  const name = c.title || c.label;
  return (
    <li className="min-w-0 border-t border-rule py-3" data-testid={`conn-${c.id}`}>
      <div className="flex min-w-0 flex-wrap items-center justify-between gap-2">
        <span className="min-w-0"><span className="text-[13px] font-medium">{name}</span></span>
        <span className="flex min-w-0 max-w-full flex-wrap items-center gap-2">
          {(c.areas ?? []).map((a) => <ModeChip key={a.id} a={a} onDone={onDone} />)}
          <span className="min-w-0 overflow-hidden" title={b.text} data-testid={`conn-badge-${c.id}`}><Badge tone={b.tone}>{b.text}</Badge></span>
          <Button size="sm" aria-expanded={open} onClick={() => setOpen((v) => !v)}>{open ? "Close" : c.ready ? "Manage" : "Add key"}</Button>
        </span>
      </div>
      {open && (
        <div className="mt-3 grid gap-3 border-t border-border pt-3">
          <p className="text-[12.5px] text-muted-foreground"><span className="font-medium text-foreground">Login needed: </span>{c.login}. {c.how}</p>
          <div className="grid gap-2.5 sm:grid-cols-2">{c.fields.map((f) => (
            <Field key={f.id} label={f.display_label ?? (f.required || /\(optional\)/i.test(f.label) ? f.label : `${f.label} (optional)`)} hint={f.set ? "Saved. Type a new value to replace it." : undefined}>
              <Input type={f.secret ? "password" : "text"} autoComplete="off" spellCheck={false} value={vals[f.id] ?? ""} placeholder={f.set ? "••••••••" : ""}
                onChange={(e) => setVals({ ...vals, [f.id]: e.target.value })} />
            </Field>))}</div>
          <div className="flex flex-wrap items-center gap-2">
            <Button size="sm" variant="primary" onClick={save} disabled={!!busy || !Object.values(vals).some((v) => v.trim())}>{busy === "save" ? "Saving…" : "Save"}</Button>
            <Button size="sm" onClick={test} disabled={!!busy || !c.ready} title={c.ready ? "One read-only call" : c.needs}>{busy === "test" ? "Testing…" : "Test connection"}</Button>
            {c.ready && <Button size="sm" variant="danger" onClick={clear}>Remove</Button>}
          </div>
          {msg && <p role="status" className={msg.ok ? "text-[12.5px] text-ok" : "text-[12.5px] text-warn"}>{msg.text}</p>}
          {err !== undefined && <ErrorBox error={err} />}
        </div>
      )}
    </li>
  );
}

/* K-6: what chat will do through this connection right now, with the same switch the chat card has (live only after a passing test). */
function ModeChip({ a, onDone }: { a: AreaT; onDone: () => void }) {
  const [err, setErr] = React.useState(""); const [busy, setBusy] = React.useState(false);
  const label = a.mode === "live" ? "Live" : a.mode === "practice" ? "Practice" : "Not set up";
  const flip = async () => { setErr(""); setBusy(true);
    try { if (a.mode === "live") { await api(`${EX}/areas/${a.id}/live`, { on: false }); await api(`${EX}/areas/${a.id}/practice`, { on: true }); }
          else { await api(`${EX}/areas/${a.id}/live`, { on: true }); }
    } catch (e) { setErr(e instanceof ApiError ? e.message : String(e)); } finally { setBusy(false); onDone(); } };
  return (
    <span className="flex items-center gap-1" data-testid={`area-${a.id}`}>
      <Badge tone={a.mode === "live" ? "ok" : "neutral"}>{a.label}: {label}</Badge>
      {a.mode !== "setup" && <Button size="sm" variant="ghost" disabled={busy} onClick={flip} title="Live acts for real (sends and spends still wait for your approval). Practice is simulated.">{a.mode === "live" ? "Switch to Practice" : "Switch to Live"}</Button>}
      {err && <span role="alert" className="max-w-64 text-[12px] text-warn">{err}</span>}
    </span>
  );
}
