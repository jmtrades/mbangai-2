/* JI-05 (NJ-AP-10): the Autopilot rules the training doesn't cover. Owner only. Shows the plain wording and the current value from
   GET /api/autopilot/rules; each row can be edited (validated on the server, every change audited) or reset to the default.
   Locked rows are hard limits and can't be changed. These are proposed defaults pending sign-off. */
import * as React from "react";
import { api } from "@/lib/api";
import { Badge, Button, Card, CardHeader, ErrorBox, Skeleton, useAsync } from "@/components/ui";

interface Field { key: string; label: string; kind: "number" | "time" | "bool" | "text" | "list" | "enum"; options?: string[] }
interface Row { id: string; wording: string; value: Record<string, unknown>; shown: string; source: "default" | "owner"; locked: boolean;
  changed_by: string | null; changed_at: number | null; fields: Field[] }

function Editor({ r, done }: { r: Row; done: () => void }) {
  const [v, setV] = React.useState<Record<string, unknown>>({ ...r.value });
  const [err, setErr] = React.useState<unknown>(); const [busy, setBusy] = React.useState(false);
  const save = async (path: string, body: object) => {
    setBusy(true); setErr(undefined);
    try { await api(path, body); done(); } catch (e) { setErr(e); } finally { setBusy(false); }
  };
  const idx = encodeURIComponent(r.id);
  return (
    <div className="mt-2 grid gap-2 rounded-md bg-muted/50 p-2">
      {r.fields.map((f) => (
        <label key={f.key} className="flex flex-wrap items-center gap-2 text-[12.5px]">
          <span className="min-w-0 basis-full text-muted-foreground sm:min-w-[160px] sm:basis-auto">{f.label}</span>
          {f.kind === "bool" ? <input type="checkbox" checked={Boolean(v[f.key])} onChange={(e) => setV({ ...v, [f.key]: e.target.checked })} />
            : f.kind === "enum" ? <select className="rounded border border-border bg-background px-2 py-1" value={String(v[f.key] ?? "")} onChange={(e) => setV({ ...v, [f.key]: e.target.value })}>
                {(f.options || []).map((o) => <option key={o} value={o}>{o}</option>)}</select>
            : <input className="w-40 max-w-full rounded border border-border bg-background px-2 py-1" type={f.kind === "time" ? "time" : f.kind === "number" ? "number" : "text"} step="any"
                value={Array.isArray(v[f.key]) ? (v[f.key] as string[]).join(", ") : String(v[f.key] ?? "")}
                onChange={(e) => setV({ ...v, [f.key]: f.kind === "number" ? Number(e.target.value) : f.kind === "list" ? e.target.value.split(",").map((x) => x.trim()).filter(Boolean) : e.target.value })} />}
        </label>))}
      {err !== undefined && <ErrorBox error={err} />}
      <span className="flex gap-2">
        <Button size="sm" disabled={busy} onClick={() => void save(`/api/autopilot/rules/${idx}`, { value: v })}>Save</Button>
        {r.source === "owner" && <Button size="sm" disabled={busy} onClick={() => void save(`/api/autopilot/rules/${idx}/reset`, {})}>Reset to default</Button>}
      </span>
    </div>
  );
}

export function AutopilotRules() {
  const d = useAsync(() => api<{ rows: Row[]; note: string }>("/api/autopilot/rules"), []);
  const [open, setOpen] = React.useState("");
  if (d.error) return <ErrorBox error={d.error} />;
  if (!d.data) return <Skeleton className="h-24" />;
  return (
    <Card className="mt-6" data-testid="autopilot-rules">
      <CardHeader title="Autopilot rules" subtitle={d.data.note} />
      <ul className="grid gap-2">{d.data.rows.map((r) => (
        <li key={r.id} className="border-t border-border pt-2 text-[13px]">
          <div className="flex flex-wrap items-center gap-2">
            {/* QA audit D10: on a phone the wording takes the full row and the value wraps under it (it was squeezed to one word per line) */}
            <span className="min-w-0 basis-full [overflow-wrap:anywhere] sm:flex-1 sm:basis-0">{r.wording}</span>
            <span className="min-w-0 text-muted-foreground [overflow-wrap:anywhere]">{r.shown}</span>
            {r.locked ? <Badge>Hard limit</Badge> : <Badge tone={r.source === "owner" ? "ok" : undefined}>{r.source === "owner" ? "Changed by you" : "Default"}</Badge>}
            {!r.locked && <Button size="sm" onClick={() => setOpen(open === r.id ? "" : r.id)}>{open === r.id ? "Close" : "Edit"}</Button>}
          </div>
          {open === r.id && <Editor r={r} done={() => { setOpen(""); d.reload(); }} />}
        </li>))}</ul>
    </Card>
  );
}
