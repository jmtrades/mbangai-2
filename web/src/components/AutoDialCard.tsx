/* t991u: Settings > Auto-dial. The standing approval for the autonomous AI appointment setter (operator_ai/auto_dial.py). Default OFF.
   Turning it on needs the consent statement ticked; the card shows who turned it on and when. The owner kill switch stops all dialling.
   Until a phone number and calling registration are connected, the card says plainly that calling isn't connected yet. Nothing here dials. */
import * as React from "react";
import { api } from "@/lib/api";
import { Badge, Button, Card, CardHeader, ErrorBox, Skeleton, useAsync } from "@/components/ui";

interface Standing { on: boolean; by: string | null; at: number | null; statement: string | null; off_at: number | null; consent_text: string }
interface CallRow { id: number; phone: string; name: string | null; kind: string; outcome: string; reasons: string[]; dialled: number; created: number }
interface View {
  standing: Standing; kill_switch: boolean; limits: { daily_cap: number; per_lead_daily_cap: number; retry_limit: number };
  connection: { connected: boolean; missing: string[]; status_text: string };
  calls: CallRow[]; leads: { phone: string; name: string | null; consent_source: string }[]; dnc: { phone: string }[]; today: { attempts: number };
}
const when = (t: number | null) => (t ? new Date(t * 1000).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" }) : "");
const mask = (p: string) => (p.length > 4 ? "…" + p.slice(-4) : p);

export function AutoDialSection({ platformOwner }: { platformOwner: boolean }) {
  return <div id="auto-dial" className="scroll-mt-20"><AutoDialCard platformOwner={platformOwner} /></div>;
}

export function AutoDialCard({ platformOwner }: { platformOwner: boolean }) {
  const s = useAsync(() => api<View>("/api/autodial"), []);
  const [agree, setAgree] = React.useState(false);
  const [err, setErr] = React.useState<unknown>(); const [busy, setBusy] = React.useState(false);
  if (s.error) return <Card><CardHeader title="Auto-dial (AI appointment setter)" /><ErrorBox error={s.error} /></Card>;
  if (!s.data) return <Skeleton className="h-48" />;
  const d = s.data; const st = d.standing;
  const run = async (fn: () => Promise<unknown>) => { setBusy(true); setErr(undefined); try { await fn(); s.reload(); } catch (e) { setErr(e); } finally { setBusy(false); } };
  return (
    <Card>
      <CardHeader title="Auto-dial (AI appointment setter)" subtitle="The setter calls opted-in leads, qualifies them, follows up and books on its own, with no tap before each call."
        actions={<Badge tone={st.on && !d.kill_switch ? "ok" : "neutral"}>{d.kill_switch ? "Stopped by kill switch" : st.on ? "On" : "Off"}</Badge>} />
      <div className="grid gap-4 text-[13.5px]">
        <p role="status" data-testid="autodial-connection" className="rounded-[10px] border border-dashed border-rule px-3 py-2 text-muted-foreground">{d.connection.status_text}</p>
        {err !== undefined && <ErrorBox error={err} />}
        {st.on ? (
          <div className="grid gap-2">
            <p>Auto-dial is <strong>on</strong>. Turned on by {st.by || "the owner"} on {when(st.at)}.</p>
            {st.statement && <p className="text-[12.5px] text-muted-foreground">Agreed statement: “{st.statement}”</p>}
            <div><Button size="sm" disabled={busy} onClick={() => run(() => api("/api/autodial/standing", { on: false }))}>Turn Auto-dial off</Button></div>
          </div>
        ) : (
          <div className="grid gap-2">
            <p>Auto-dial is <strong>off</strong>. No lead is called automatically.</p>
            <label className="flex items-start gap-2 text-[12.5px]">
              <input type="checkbox" className="mt-1" checked={agree} onChange={(e) => setAgree(e.target.checked)} data-testid="autodial-agree" />
              <span>{st.consent_text}</span>
            </label>
            <div><Button size="sm" variant="primary" disabled={busy || !agree} onClick={() => run(() => api("/api/autodial/standing", { on: true, statement: st.consent_text }))}>Turn on Auto-dial</Button></div>
          </div>
        )}
        <section className="grid gap-1 text-[12.5px] text-muted-foreground" aria-label="Guardrails">
          <h3 className="text-[13px] font-medium text-foreground">Always enforced, even while Auto-dial is on</h3>
          <ul className="grid list-disc gap-0.5 pl-5">
            <li>Only leads with a recorded opt-in to calls (a form, a booking or a message they sent). The consent source is kept on the lead.</li>
            <li>Only 08:00-21:00 in the lead's own time zone. No recorded time zone means no call.</li>
            <li>Anyone on the do-not-call list, or who says “stop” or “don't call”, is never called again.</li>
            <li>The AI says it is an AI at the start of every call.</li>
            <li>Limits: {d.limits.daily_cap} calls a day, {d.limits.per_lead_daily_cap} per lead a day, {d.limits.retry_limit} retries per lead.</li>
            <li>The owner kill switch stops all dialling.</li>
          </ul>
        </section>
        {platformOwner && (
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[13px] font-medium">Owner kill switch: {d.kill_switch ? "ON (all dialling stopped)" : "off"}</span>
            <Button size="sm" disabled={busy} onClick={() => run(() => api("/api/autodial/kill", { on: !d.kill_switch }))}>{d.kill_switch ? "Release kill switch" : "Stop all dialling"}</Button>
          </div>
        )}
        <section className="grid gap-1" aria-label="Call log">
          <h3 className="text-[13px] font-medium">Call log ({d.leads.length} opted-in lead{d.leads.length === 1 ? "" : "s"}, {d.dnc.length} on the do-not-call list)</h3>
          {d.calls.length === 0 ? <p className="text-[12.5px] text-muted-foreground">No calls yet.</p> : (
            <ul className="grid gap-1 text-[12.5px]">
              {d.calls.slice(0, 20).map((c) => (
                <li key={c.id} className="border-t border-rule py-1">{when(c.created)} · {c.name || mask(c.phone)} · <strong>{c.outcome.replace("_", " ")}</strong>{c.reasons.length ? ` · ${c.reasons.join("; ")}` : ""}</li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </Card>
  );
}
