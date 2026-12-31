/* Master d3 / addendum c87a9f85: a member's own Channels page at #/channels (it used to fall through to Settings). Link Telegram,
   Slack, SMS or WhatsApp to your login with a one-time code: no keys to paste. When a channel is live, the coach answers your own
   questions there straight away; anything to anyone else still waits for your approval. */
import * as React from "react";
import { api, type Me } from "@/lib/api";
import { Badge, Button, Card, CardHeader, ErrorBox, PageHeader, Skeleton, useAsync } from "@/components/ui";

type Row = { transport?: string; linked?: number; reasons?: string[] };
const CH: { key: string; label: string }[] = [
  { key: "telegram", label: "Telegram" }, { key: "whatsapp", label: "WhatsApp" }, { key: "sms", label: "SMS" }, { key: "slack", label: "Slack" },
];

export default function MyChannels({ me }: { me: Me; go?: (k: string) => void }) {
  const st = useAsync(() => api<Record<string, Row>>("/api/channels/status"), []);
  const [codes, setCodes] = React.useState<Record<string, { code: string; how: string }>>({});
  const [err, setErr] = React.useState<unknown>();
  const link = async (k: string) => { setErr(undefined); try { const r = await api<{ code: string; how: string }>(`/api/channels/${k}/link`, {}); setCodes((c) => ({ ...c, [k]: r })); } catch (e) { setErr(e); } };
  if (st.error) return <ErrorBox error={st.error} />;
  if (!st.data) return <Skeleton className="h-48" />;
  return (
    <>
      <PageHeader title="Channels" subtitle={<>Ask your coach from your phone. Link an app to {me.tenant ? "your workspace login" : "your login"} with a one-time code; nothing to paste. Manage tools in <a className="underline" href="#/connections">Connections</a>.</>} />
      {err !== undefined && <div className="mb-3"><ErrorBox error={err} /></div>}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2" data-testid="my-channels">
        {CH.map(({ key, label }) => {
          const r = st.data?.[key] ?? {}; const live = r.transport === "live";
          return (
            <Card key={key}>
              <CardHeader title={label} />
              <div className="grid gap-2 text-[13.5px]">
                <div className="flex items-center gap-2"><Badge tone={live ? "ok" : "warn"}>{live ? "Live" : "Not live yet"}</Badge>{(r.linked ?? 0) > 0 && <Badge tone="ok">Linked</Badge>}</div>
                <p className="text-muted-foreground">{live ? "Your own questions get the coach's answer here straight away. Replies to anyone else wait in your approval queue." : (r.reasons?.[0] ?? "Not connected yet.") + " You can link now; answers wait in your approval queue until it's live."}</p>
                {codes[key] ? <p data-testid={`code-${key}`}>Your code: <b className="font-mono">{codes[key].code}</b>. {codes[key].how}</p>
                  : <div><Button size="sm" onClick={() => link(key)}>Get a link code</Button></div>}
              </div>
            </Card>
          );
        })}
      </div>
    </>
  );
}
