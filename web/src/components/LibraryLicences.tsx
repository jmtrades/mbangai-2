/* F-020: owner-only Library licences. One row per licensed source (grant basis, date, item count) with an On/Off switch that takes
   it out of member answers within seconds. Members never see this card or the source names. */
import * as React from "react";
import { api } from "@/lib/api";
import { Badge, Button, Card, CardHeader, ErrorBox, Skeleton, useAsync } from "@/components/ui";

type Src = { source: string; label: string; items: number; grant_basis: string | null; granted_on: string | null; enabled: boolean };
type State = { sources: Src[]; note: string };

export function LibraryLicences() {
  const s = useAsync(() => api<State>("/api/owner/library/licences"), []);
  const [local, setLocal] = React.useState<State | null>(null);
  const [busy, setBusy] = React.useState<string>(); const [err, setErr] = React.useState<unknown>();
  const data = local ?? s.data;
  const flip = async (x: Src) => {
    setErr(undefined); setBusy(x.source);
    try { setLocal(await api<State>("/api/owner/library/licences", { source: x.source, enabled: !x.enabled })); } catch (e) { setErr(e); } finally { setBusy(undefined); }
  };
  return (
    <Card className="mt-4">
      <CardHeader title="Library in member answers" subtitle={data?.note ?? "Licensed sources member answers may draw on."} />
      {s.error !== undefined ? <ErrorBox error={s.error} /> : !data ? <Skeleton className="h-24" /> : (
        <ul className="grid gap-3">
          {data.sources.map((x) => (
            <li key={x.source} className="grid grid-cols-[minmax(0,1fr)] items-center gap-2 rounded-xl p-3 ring-1 ring-border sm:grid-cols-[minmax(0,1fr)_auto]">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2 text-[13.5px] font-medium"><span className="break-words">{x.label}</span><Badge tone={x.enabled ? "ok" : "warn"}>{x.enabled ? "On" : "Off"}</Badge></div>
                <div className="mt-1 text-[12.5px] text-muted-foreground">{x.items} items · {x.grant_basis ?? "no licence on file"}{x.granted_on ? ` (${x.granted_on})` : ""}</div>
              </div>
              <Button size="sm" variant={x.enabled ? "danger" : "primary"} disabled={busy === x.source} aria-pressed={x.enabled} aria-label={`${x.enabled ? "Switch off" : "Switch on"}: ${x.label}`} onClick={() => flip(x)}>
                {busy === x.source ? "Saving…" : x.enabled ? "Switch off" : "Switch on"}</Button>
            </li>))}
        </ul>)}
      {err !== undefined && <div className="mt-3"><ErrorBox error={err} /></div>}
    </Card>
  );
}
