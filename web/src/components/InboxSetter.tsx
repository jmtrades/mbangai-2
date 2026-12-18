import * as React from "react";
import { api } from "@/lib/api";
import { Badge, Button, Card, CardHeader, ErrorBox, useAsync } from "@/components/ui";

type Thread = { ref: string; name: string; network: string; state: string };
type State = { enabled: boolean; mode: string; last?: number; notice?: string; threads: Thread[] };
const url = "/api/operator/setter";

export function InboxSetter({ go }: { go: (key: string) => void }) {
  const state = useAsync(() => api<State>(url), []);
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
      await api<State>(url, payload);
      state.reload();
    } catch (e) { setError(e); } finally { setBusy(false); }
  };
  if (state.error && !data) return <ErrorBox error={state.error} />;
  if (!data) return null;
  const live = data.mode === "live";
  const handoffs = data.threads.filter((t) => t.state === "human").length;
  return (
    <Card className="mb-4" data-testid="inbox-setter">
      <CardHeader title="Instagram & Messenger setter"
        subtitle="Watch new inbound messages, draft qualifying questions and offer your booking link. You approve each reply."
        actions={<Badge tone={data.enabled ? "ok" : undefined}>{data.enabled ? "Monitoring" : "Off"}</Badge>} />
      <div className="flex flex-wrap items-center gap-2">
        {!live && <Button onClick={() => go("connections")}>Connect a live Page</Button>}
        {(live || data.enabled) && <Button disabled={busy} onClick={() => update({ enabled: !data.enabled })}>
          {data.enabled ? "Pause setter" : "Start monitoring"}
        </Button>}
        <span className="text-[13px] text-muted-foreground">Opt-outs stop replies. Requests for a person go to you.</span>
      </div>
      {error !== undefined && <ErrorBox error={error} />}
      {data.notice && <p role="status" className="mt-3 text-[13px]">{data.notice}</p>}
      {data.threads.length > 0 && <div className="mt-4">
        <p className="mb-2 text-[13px] font-medium">{handoffs ? `${handoffs} waiting for a person. Reply in the connected inbox.` : "Recent conversations"}</p>
        {data.threads.map((t) => (
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border py-2" key={t.ref}>
            <div className="min-w-0 break-words text-[13px]"><b>{t.name}</b> · {t.network === "instagram" ? "Instagram" : "Messenger"}
              <div className="text-muted-foreground">{t.state === "human" ? "Handed to you" : t.state === "book" ? "Booking enquiry" : "Qualifying"}</div>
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
