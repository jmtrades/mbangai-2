/* t991u: Settings > Auto-dial. The approval settings for the AI appointment setter (operator_ai/auto_dial.py). Default OFF.
   Turning it on needs the consent statement ticked; the card shows who turned it on and when. The owner kill switch stops all dialling.
   Until a phone number and calling registration are connected, the card says plainly that calling isn't connected yet. Nothing here dials. */
import * as React from "react";
import { api } from "@/lib/api";
import { Badge, Button, Card, CardHeader, ErrorBox, Skeleton, useAsync } from "@/components/ui";

interface Standing { on: boolean; by: string | null; at: number | null; statement: string | null; off_at: number | null; consent_text: string }
interface Check { key: string; label: string; ok: boolean; detail: string }
interface CallRow { id: number; phone: string; name: string | null; kind: string; outcome: string; reasons: string[]; dialled: number; created: number }
interface View {
  standing: Standing; kill_switch: boolean; limits: { daily_cap: number; per_lead_daily_cap: number; retry_limit: number };
  connection: { connected: boolean; missing: string[]; status_text: string; checklist: Check[]; blockers: string[]; provider: string | null };
  crm: { workflow_id: string; agent_id: string; consent_capture: boolean; uses_sms: boolean };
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
  const [wf, setWf] = React.useState<string | null>(null); const [ag, setAg] = React.useState<string | null>(null);
  if (s.error) return <Card><CardHeader title="Auto-dial (AI appointment setter)" /><ErrorBox error={s.error} /></Card>;
  if (!s.data) return <Skeleton className="h-48" />;
  const d = s.data; const st = d.standing;
  const run = async (fn: () => Promise<unknown>) => { setBusy(true); setErr(undefined); try { await fn(); s.reload(); } catch (e) { setErr(e); } finally { setBusy(false); } };
  return (
    <Card>
      <CardHeader title="Auto-dial (AI appointment setter)" subtitle="The setter prepares calls for opted-in leads. You approve each call before your CRM can place it."
        actions={<Badge tone={st.on && d.connection.connected && !d.kill_switch ? "ok" : "neutral"}>{d.kill_switch ? "Stopped by kill switch" : st.on ? d.connection.connected ? "Ready for review" : "Setup needed" : "Off"}</Badge>} />
      <div className="grid gap-4 text-[13.5px]">
        <section aria-label="What's needed to make calls" className="grid gap-1 rounded-[10px] border border-dashed border-rule px-3 py-2">
          <h3 className="text-[13px] font-medium">What's needed to make calls</h3>
          <ul className="divide-y divide-border text-[13px]" data-testid="autodial-checklist">
            {(d.connection.checklist || []).map((i) => (
              <li key={i.key} className="py-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <strong>{i.key === "number" ? "Calling number" : i.key === "autodial" ? "Call requests" : i.key === "consent" ? "Consent capture" : i.key === "crm" ? "CRM and voice workflow" : i.label}</strong>
                  <Badge tone={i.ok ? "ok" : "neutral"}>{i.ok ? "Done" : "Not yet"}</Badge>
                </div>
                <div className="mt-1 text-muted-foreground">{i.detail}</div>
              </li>
            ))}
          </ul>
          <div role="status" data-testid="autodial-connection" className="text-[13px]">
            {d.connection.connected ? <p>Ready to prepare calls for your approval.</p> :
              d.connection.blockers.map(text => <p key={text} className="mb-2 first-letter:uppercase">{text}.</p>)}
            {!d.connection.provider && <a className="underline" href="#/connections">Open Connections</a>}
          </div>
        </section>
        <section aria-label="Your CRM calling setup" className="grid gap-2 text-[12.5px]">
          <h3 className="text-[13px] font-medium">Your CRM calling setup</h3>
          <p className="text-muted-foreground">Calls go out from your own number on your CRM sub-account, through a workflow with the Voice AI Outbound Call action. Its first line must say it's an AI.</p>
          <label className="grid gap-0.5">Workflow id<input className="rounded border border-rule px-2 py-1" value={wf ?? d.crm.workflow_id} onChange={(e) => setWf(e.target.value)} /></label>
          <label className="grid gap-0.5">Voice AI agent id<input className="rounded border border-rule px-2 py-1" value={ag ?? d.crm.agent_id} onChange={(e) => setAg(e.target.value)} /></label>
          <div><Button size="sm" disabled={busy} onClick={() => run(() => api("/api/autodial/crm", { workflow_id: wf ?? d.crm.workflow_id, agent_id: ag ?? d.crm.agent_id }))}>Save and check my CRM</Button></div>
          <label className="flex items-start gap-2"><input type="checkbox" className="mt-1" checked={d.crm.consent_capture} disabled={busy} data-testid="autodial-capture"
            onChange={(e) => run(() => api("/api/autodial/crm", { consent_capture: e.target.checked }))} /><span>Consent capture: add an optional “you can call me” tick box to my forms and booking pages</span></label>
          <label className="flex items-start gap-2"><input type="checkbox" className="mt-1" checked={d.crm.uses_sms} disabled={busy}
            onChange={(e) => run(() => api("/api/autodial/crm", { uses_sms: e.target.checked }))} /><span>The setter also sends texts (then A2P registration is needed; voice-only calls don't need it)</span></label>
        </section>
        {err !== undefined && <ErrorBox error={err} />}
        {st.on ? (
          <div className="grid gap-2">
            <p>Auto-dial is <strong>on</strong>. Turned on by {st.by || "the owner"} on {when(st.at)}.</p>
            <p className="text-[12.5px] text-muted-foreground">Review each proposed call in <a className="underline" href="#/approvals">Approvals</a>. We check consent and calling hours again when you approve.</p>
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
            <li>UK numbers must be screened against the TPS in the last 28 days, and numbers on it are not called.</li>
            <li>Do-not-disturb set on the contact in your CRM is respected too.</li>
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
                <li key={c.id} className="border-t border-rule py-1">{when(c.created)} · {c.name || mask(c.phone)} · <strong>{c.outcome.replace(/_/g, " ")}</strong>{c.reasons.length ? ` · ${c.reasons.join("; ")}` : ""}</li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </Card>
  );
}
