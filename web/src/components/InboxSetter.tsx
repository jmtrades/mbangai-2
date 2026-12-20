import * as React from "react";
import { api } from "@/lib/api";
import { Badge, Button, Card, CardHeader, ErrorBox, useAsync } from "@/components/ui";

type Thread = { ref: string; name: string; network: string; state: string };
type Inbox = Record<"instagram" | "messenger", "readable" | "unlinked" | "unverified" | "reconnect">;
const label = { readable: "Inbox readable", unlinked: "Link a professional account in Meta", unverified: "Check inbox permissions", reconnect: "Reconnect the Page" };
type State = { hold: string; handoffs: number; inbox?: Inbox; enabled: boolean; mode: string; last?: number; notice?: string; threads: Thread[]; ai: boolean; cost: number | null; daily: number;
  policy: { current: boolean; url: string; checked?: number; unavailable: boolean; pending?: string } };
const url = "/api/operator/setter";

export function InboxSetter({ go }: { go: (key: string) => void }) {
  const state = useAsync(() => api<State>(url), []);
  const [ai, setAI] = React.useState(false);
  const [inbox, setInbox] = React.useState<Inbox>();
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<unknown>();
  const data = state.data;
  React.useEffect(() => {
    if (!data?.enabled || busy) return;
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") state.reload();
    }, 60000);
    return () => window.clearInterval(timer);
  }, [data?.enabled, busy]); // eslint-disable-line
  const update = async (payload: Record<string, unknown>) => {
    setBusy(true); setError(undefined);
    try {
      const result = await api<State>(url, payload);
      setInbox(result.inbox);
      state.reload();
    } catch (e) { setError(e); state.reload(); } finally { setBusy(false); }
  };
  if (state.error && !data) return <ErrorBox error={state.error} />;
  if (!data) return <p role="status" className="mb-4 text-sm text-muted-foreground">Checking inbox setup…</p>;
  const live = data.mode === "live";
  const policy = data.policy;
  const reviewed = policy.current;
  const handoffs = data.handoffs;
  const monitoring = !!data.enabled && !data.hold && live;
  const blocked = inbox && (inbox.messenger !== "readable" || !["readable", "unlinked"].includes(inbox.instagram));
  return (
    <Card className="mb-4" data-testid="inbox-setter">
      <CardHeader title="Instagram & Messenger setter"
        subtitle="Watch new inbound messages, draft qualifying questions and offer your booking link. You approve each reply."
        actions={<Badge tone={monitoring ? "ok" : undefined}>{monitoring ? "Monitoring" : data.enabled ? "On hold" : "Off"}</Badge>} />
      <div className="flex flex-wrap items-center gap-2">
        {!live && <Button onClick={() => go("connections")}>Connect a live Page</Button>}
        {live && <div className="w-full space-y-2 text-[13px]">
          <div className="flex flex-wrap gap-2">
            <Button size="sm" disabled={busy} onClick={() => update({ check_inbox: true })}>Check inbox access</Button>
            <Button size="sm" variant="ghost" onClick={() => go("approvals")}>Review replies</Button>
          </div>
          <p className="text-muted-foreground">Checks access without reading message text or sending a DM.</p>
          {inbox && <ul role="status" className="space-y-1 rounded-lg border border-border p-3">
            {(["messenger", "instagram"] as const).map(key => <li key={key}><strong>{key === "instagram" ? "Instagram" : "Messenger"}</strong> · {label[inbox[key]]}</li>)}
          </ul>}
          <p><a className="underline" target="_blank" rel="noopener noreferrer" href={policy.url}>Meta messaging policy</a>
            {policy.checked ? " · Last check " + new Date(policy.checked*1000).toLocaleString() : " · Review before starting"}</p>
          {policy.unavailable && <p role="status">The policy could not be verified. Try again in 15 minutes.</p>}
          {policy.pending && !policy.unavailable && <p>Review the current policy and confirm your Page, permissions and reply practices meet it.</p>}
          {!data.enabled && (!policy.current || policy.unavailable) &&
            <Button disabled={busy} onClick={() => update({ check_policy: true })}>Check current policy</Button>}
          {!data.enabled && policy.pending && !policy.unavailable &&
            <Button disabled={busy} onClick={() => update({ review: policy.pending })}>I’ve reviewed this policy</Button>}
          {!data.enabled && !!reviewed && data.cost != null && <label className="flex items-start gap-2">
            <input type="checkbox" className="mt-1" checked={ai} onChange={e => setAI(e.target.checked)} />
            <span>Use AI for up to {data.daily} attempts per UTC day · {data.cost} credits per queued draft.
              The AI provider receives up to five recent messages and your offer, audience and tone. Further requests go to you.</span>
          </label>}
          {data.enabled && <p>{data.ai ? "AI drafting is on." : "Using booking and qualification rules."} Policy changes pause the setter for review.</p>}
        </div>}
        {data.enabled ? <Button disabled={busy} onClick={() => update({ enabled: false })}>Pause setter</Button> :
          live && !!reviewed && <Button disabled={busy || !!blocked} onClick={() => update({ enabled: true, ai: ai && data.cost != null, cost: data.cost })}>Start monitoring</Button>}
        <span className="text-[13px] text-muted-foreground">Opt-outs stop replies. Requests for a person go to you.</span>
      </div>
      {error !== undefined && <ErrorBox error={error} />}
      {data.hold && <p role="status" className="mt-3 text-[13px]">{data.hold}</p>}
      {!data.hold && data.notice && <p role="status" className="mt-3 text-[13px]">{data.notice}</p>}
      {data.threads.length > 0 && <div className="mt-4">
        <p className="mb-2 text-[13px] font-medium">{handoffs ? `${handoffs} waiting for a person. Reply in the connected inbox.` : "Recent conversations"}</p>
        {data.threads.map((t) => (
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border py-2" key={t.ref}>
            <div className="min-w-0 break-words text-[13px]"><b>{t.name}</b> · {t.network === "instagram" ? "Instagram" : "Messenger"}
              <div className="text-muted-foreground">{t.state === "human" ? "Handed to you" : t.state === "book" ? "Booking enquiry" : t.state === "monitor" ? "Waiting for the next DM" : "Qualifying"}</div>
            </div>
            <Button disabled={busy} onClick={() => update({ ref: t.ref, human: t.state !== "human" })}>
              {t.state === "human" ? "Resume on next DM" : "Take over"}
            </Button>
          </div>
        ))}
      </div>}
    </Card>
  );
}
