/* CM d2 (GA-02): the owner's Legal details form. Paid checkout stays closed until every trader detail is set and the legal review is
   recorded on the server. Values saved here win over the server environment for these fields only. */
import * as React from "react";
import { api } from "@/lib/api";
import { Badge, Button, Card, CardHeader, ErrorBox, useAsync } from "@/components/ui";
import { Field, Input } from "@/components/form";

interface F { key: string; label: string; value: string }
interface L { fields: F[]; missing: string[]; checkout_ready: boolean; reviewed: boolean; review_note: string }

export function LegalDetails() {
  const r = useAsync(() => api<L>("/api/owner/legal"), []);
  const [vals, setVals] = React.useState<Record<string, string>>({});
  const [busy, setBusy] = React.useState(false);
  const [err, setErr] = React.useState<unknown>();
  const d = r.data;
  React.useEffect(() => { if (d) setVals(Object.fromEntries(d.fields.map((f) => [f.key, f.value]))); }, [d]);
  const save = async () => {
    setBusy(true); setErr(undefined);
    try { await api("/api/owner/legal", vals); r.reload(); } catch (e) { setErr(e); } finally { setBusy(false); }
  };
  return (
    <Card>
      <CardHeader title="Legal details" subtitle="Shown on every legal page and in the email footer. Paid checkout opens only when all are set and the legal review is recorded."
        actions={d ? <Badge tone={d.checkout_ready ? "ok" : "warn"}>{d.checkout_ready ? "Ready for paid checkout" : "Paid checkout closed"}</Badge> : undefined} />
      {r.error !== undefined && <ErrorBox error={r.error} />}
      {err !== undefined && <ErrorBox error={err} />}
      {d && <div className="grid gap-3">
        {d.fields.map((f) => (
          <Field key={f.key} label={f.label}>
            <Input value={vals[f.key] ?? ""} onChange={(e) => setVals({ ...vals, [f.key]: e.target.value })} />
          </Field>
        ))}
        {d.missing.length > 0 && <p className="text-[13px] text-muted-foreground">Still to complete: {d.missing.join("; ")}.</p>}
        {!d.reviewed && <p className="text-[13px] text-muted-foreground">{d.review_note}</p>}
        <div><Button size="sm" disabled={busy} onClick={save}>{busy ? "Saving…" : "Save legal details"}</Button></div>
      </div>}
    </Card>
  );
}
