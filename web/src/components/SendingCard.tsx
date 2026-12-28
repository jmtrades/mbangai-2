/* d1 (GA-01): Settings > Sending. How approved emails go out when no mailbox is connected: the member's own domain once verified, else
   the platform on their behalf with their verified reply-to address. Off until the platform switches it on; the card says so honestly. */
import * as React from "react";
import { api, send } from "@/lib/api";
import { Badge, Button, Card, CardHeader, ErrorBox, Skeleton, useAsync } from "@/components/ui";
import { Field, Input, TextArea } from "@/components/form";

interface Rec { id: string; type: string; host: string; value: string; valid: boolean; reason?: string | null }
type State = "inbox" | "off" | "not_set_up" | "ready" | "needs_you";
export interface SendingState {
  state: State; line: string; route: string | null; switched_on: boolean; set_up: boolean; from_name: string; from_preview: string; sender: string;
  postal_address: string; reply_to: string; reply_to_verified: boolean; domain: { name: string; valid: boolean; records: Rec[]; checked_at?: number | null } | null;
  daily_cap: number; recipient_cap: number; sent_today: number; order: string[];
}
const BADGE: Record<State, [string, "ok" | "warn" | "neutral"]> = {
  inbox: ["Your own email", "ok"], ready: ["Ready", "ok"], off: ["Not switched on yet", "neutral"], not_set_up: ["Not set up yet", "neutral"], needs_you: ["Needs you", "warn"],
};

export function SendingSection() {
  return <div id="sending" className="scroll-mt-20"><SendingCard /></div>;
}

export function SendingCard() {
  const s = useAsync(() => api<SendingState>("/api/sending"), []);
  const [msg, setMsg] = React.useState(""); const [err, setErr] = React.useState<unknown>(); const [busy, setBusy] = React.useState(false);
  const [prof, setProf] = React.useState<{ from_name: string; postal_address: string } | null>(null);
  const [email, setEmail] = React.useState(""); const [code, setCode] = React.useState(""); const [domain, setDomain] = React.useState("");
  React.useEffect(() => { if (s.data) { setProf({ from_name: s.data.from_name, postal_address: s.data.postal_address }); setEmail((e) => e || s.data!.reply_to); } }, [s.data]);
  if (s.error) return <Card><CardHeader title="Sending" /><ErrorBox error={s.error} /></Card>;
  if (!s.data || !prof) return <Skeleton className="h-48" />;
  const d = s.data; const [blabel, btone] = BADGE[d.state] ?? ["", "neutral"];
  const run = async (fn: () => Promise<unknown>, ok?: string) => {
    setBusy(true); setErr(undefined); setMsg("");
    try { const r = await fn(); const m = (r as { message?: string } | null)?.message; setMsg(m ?? ok ?? "Saved."); s.reload(); }
    catch (e) { setErr(e); } finally { setBusy(false); }
  };
  const field = "h-9 w-full rounded-[10px] bg-card px-2.5 text-[14px] ring-1 ring-border outline-none focus:ring-2 focus:ring-[var(--color-focus)]";
  return (
    <Card data-testid="sending-settings">
      <CardHeader title="Sending" subtitle="How your approved emails go out when you haven't connected your own mailbox. Every email still waits for your approval." actions={<Badge tone={btone}>{blabel}</Badge>} />
      <div className="grid gap-5 text-[13.5px]">
        <p role="status">{d.line}</p>
        <ol className="grid list-decimal gap-0.5 pl-5 text-[12.5px] text-muted-foreground" aria-label="Order of choice">{d.order.map((o) => <li key={o}>{o}</li>)}</ol>

        <section className="grid gap-3" aria-label="Your sender details">
          <h3 className="text-[13px] font-medium">Your sender details</h3>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Your name as recipients see it" hint={d.from_preview ? `Shown as: ${d.from_preview}` : undefined}>
              <Input value={prof.from_name} maxLength={60} onChange={(e) => setProf({ ...prof, from_name: e.target.value })} className={field} /></Field>
            <Field label="Postal address" hint="Required in the footer of every marketing email.">
              <TextArea rows={2} value={prof.postal_address} maxLength={300} onChange={(e) => setProf({ ...prof, postal_address: e.target.value })} /></Field>
          </div>
          <div><Button size="sm" disabled={busy} onClick={() => run(() => api("/api/sending/profile", prof), "Saved.")}>Save details</Button></div>
        </section>

        <section className="grid gap-3" aria-label="Reply-to address">
          <h3 className="flex items-center gap-2 text-[13px] font-medium">Where replies go {d.reply_to_verified ? <Badge tone="ok">Verified</Badge> : d.reply_to ? <Badge tone="warn">Not verified</Badge> : null}</h3>
          <p className="text-[12.5px] text-muted-foreground">Replies to emails sent for you come to this address. We email it a 6-digit code to check it's yours.</p>
          <div className="flex flex-col gap-2 sm:flex-row">
            <Input type="email" aria-label="Reply-to email address" value={email} onChange={(e) => setEmail(e.target.value)} className={`${field} sm:max-w-sm`} />
            <Button size="sm" disabled={busy || !email.trim()} onClick={() => run(() => api("/api/sending/verify/start", { email }))}>Send code</Button>
          </div>
          {d.reply_to && !d.reply_to_verified && <div className="flex flex-col gap-2 sm:flex-row">
            <Input inputMode="numeric" autoComplete="one-time-code" maxLength={6} aria-label="6-digit code" placeholder="6-digit code" value={code} onChange={(e) => setCode(e.target.value)} className={`${field} sm:max-w-[10rem]`} />
            <Button size="sm" variant="primary" disabled={busy || code.trim().length !== 6} onClick={() => run(() => api("/api/sending/verify/confirm", { code }), "Verified. Replies will come to this address.")}>Verify</Button>
          </div>}
        </section>

        <section className="grid gap-3" aria-label="Your own domain (optional)">
          <h3 className="flex items-center gap-2 text-[13px] font-medium">Your own domain (optional) {d.domain ? <Badge tone={d.domain.valid ? "ok" : "warn"}>{d.domain.valid ? "Verified" : "Waiting for DNS"}</Badge> : null}</h3>
          <p className="text-[12.5px] text-muted-foreground">Send from your own domain instead. Add the records below at your domain host, then press Verify. DNS changes can take a few hours.</p>
          {!d.domain ? <div className="flex flex-col gap-2 sm:flex-row">
            <Input aria-label="Your domain" placeholder="yourbusiness.com" value={domain} onChange={(e) => setDomain(e.target.value)} className={`${field} sm:max-w-sm`} />
            <Button size="sm" disabled={busy || !domain.trim()} onClick={() => run(() => api("/api/sending/domain", { domain }), "Domain added. Add the DNS records below, then press Verify.")}>Add domain</Button>
          </div> : <>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[520px] text-left text-[12.5px]">
                <thead className="text-[11.5px] uppercase tracking-wide text-muted-foreground"><tr><th className="py-1.5 pr-3 font-medium">Type</th><th className="py-1.5 pr-3 font-medium">Host / name</th><th className="py-1.5 pr-3 font-medium">Value</th><th className="py-1.5 font-medium">Status</th></tr></thead>
                <tbody>{d.domain.records.map((r) => <tr key={r.id} className="border-t border-border align-top">
                  <td className="py-1.5 pr-3">{r.type}</td><td className="break-all py-1.5 pr-3 font-mono">{r.host}</td><td className="break-all py-1.5 pr-3 font-mono">{r.value}</td>
                  <td className="py-1.5"><Badge tone={r.valid ? "ok" : "neutral"}>{r.valid ? "Found" : "Not found yet"}</Badge></td></tr>)}</tbody>
              </table>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="primary" disabled={busy} onClick={() => run(() => api("/api/sending/domain/verify", {}), "Checked.")}>Verify</Button>
              <Button size="sm" variant="ghost" disabled={busy} onClick={() => window.confirm(`Remove ${d.domain?.name}?`) && run(() => send("DELETE", "/api/sending/domain"), "Domain removed.")}>Remove domain</Button>
            </div>
          </>}
        </section>

        <p className="text-[12px] text-muted-foreground">Limits: up to {d.daily_cap} emails a day sent for you ({d.sent_today} today), and at most {d.recipient_cap} to the same person in 24 hours. People who unsubscribed, bounced or complained are always skipped, and marketing email only goes to people with a recorded opt-in.</p>
        {msg && <p role="status" className="text-[13px] text-ok">{msg}</p>}
        {err !== undefined && <ErrorBox error={err} />}
      </div>
    </Card>
  );
}
