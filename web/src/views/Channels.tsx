import * as React from "react";
import { Send } from "lucide-react";
import { api, when, type Me } from "@/lib/api";
import { Badge, Button, Card, CardHeader, Demo, ErrorBox, PageHeader, useAsync } from "@/components/ui";
import { Field, GoLive, Input, Select } from "@/components/form";
import { cn } from "@/lib/utils";

interface Msg { id: number; direction: string; chat_id: string; chat_type: string; username: string | null; text: string; status: string; queue_id: number | null; created: number }
interface Status { telegram: { transport: string; go_live: string; linked: number }; voice: { provider: string; go_live: string; quota: { used_min: number; quota_min: number } } }
interface Student { username: string; display: string }

export default function Channels({ go }: { me: Me; go: (k: string) => void }) {
  const st = useAsync(() => api<Status>("/api/channels/status"), []);
  const [chat, setChat] = React.useState<"private" | "group">("private");
  const [fromId, setFromId] = React.useState(5001); const [text, setText] = React.useState("");
  const msgs = useAsync(() => api<Msg[]>(`/api/channels/telegram/messages?chat_id=${chat === "group" ? -100 : fromId}`), [chat, fromId]);
  const students = useAsync(() => api<{ members: Student[] }>("/api/owner/members").then((r) => r.members).catch(() => [] as Student[]), []);
  const [code, setCode] = React.useState(""); const [who, setWho] = React.useState(""); const [err, setErr] = React.useState<unknown>(); const [busy, setBusy] = React.useState(false);
  const sendMsg = async (t: string) => { if (!t.trim()) return; setBusy(true); setErr(undefined);
    try { await api("/api/channels/telegram/simulate", { text: t, from_id: fromId, chat_id: chat === "group" ? -100 : fromId, chat_type: chat, chat_title: chat === "group" ? "Cohort group (DEMO)" : undefined }); setText(""); msgs.reload(); st.reload(); } catch (e) { setErr(e); } finally { setBusy(false); } };
  const link = async () => { setErr(undefined); try { setCode((await api<{ code: string }>("/api/channels/telegram/link", { username: who || undefined })).code); } catch (e) { setErr(e); } };
  const list = [...(msgs.data ?? [])].reverse();
  return (
    <>
      <PageHeader title="Channels" subtitle={<>The coach on Telegram and on voice calls. This build runs on a simulated transport: you play the member here, and every reply the bot writes waits in the approval queue. Nothing reaches Telegram. <Demo className="ml-1 align-middle" /></>} />
      <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,1fr)_340px]">
        <Card className="flex min-h-[480px] flex-col">
          <CardHeader title="Telegram simulator" subtitle={chat === "group" ? "Cohort group: the bot only answers when addressed (/ask or @mention)" : `Private chat as Telegram user ${fromId}`}
            actions={<div className="flex items-center gap-2"><GoLive>Needs a Telegram bot token</GoLive><Select aria-label="Chat type" value={chat} onChange={(e) => setChat(e.target.value as "private" | "group")} className="h-8 w-auto"><option value="private">Private chat</option><option value="group">Group chat</option></Select></div>} />
          <ol className="grid flex-1 content-start gap-2">
            {list.map((m) => (
              <li key={m.id} className={cn("max-w-[70ch] rounded-[12px] px-3 py-2 text-[13px] ring-1 ring-border", m.direction === "in" ? "justify-self-end bg-[var(--color-bg-secondary)]" : "bg-card")}>
                <p className="whitespace-pre-wrap">{m.text}</p>
                <p className="mt-1 flex items-center gap-1.5 text-[11px] text-muted-foreground">{m.direction === "in" ? (m.username ?? "unlinked user") : "Bot"} · {when(m.created)}
                  {m.direction === "out" && <Badge tone={m.status === "delivered_mock" ? "ok" : "warn"}>{m.status === "delivered_mock" ? "Approved (simulated delivery)" : "Waiting for approval"}</Badge>}</p>
              </li>))}
            {!list.length && <li className="text-[13px] text-muted-foreground">No messages yet. Link a member, then send /start CODE.</li>}
          </ol>
          {err !== undefined && <div className="mt-3"><ErrorBox error={err} /></div>}
          <form className="mt-4 flex gap-2" onSubmit={(e) => { e.preventDefault(); sendMsg(text); }}>
            <Input value={text} onChange={(e) => setText(e.target.value)} placeholder={chat === "group" ? "@coach_bot how do I…  or /ask …" : "/ask how do I raise my show rate?"} aria-label="Message" />
            <Button type="submit" size="sm" variant="primary" disabled={busy}><Send size={14} />Send</Button>
          </form>
          <div className="mt-2 flex flex-wrap gap-1.5">{["/help", "/ask how do I raise my show rate?", "/checkin outreach=60 booked=5 shown=3 clients=1 revenue=3000", "/profile"].map((c) => <button key={c} onClick={() => sendMsg(c)} className="rounded-[6px] px-2 py-0.5 text-[11.5px] text-muted-foreground ring-1 ring-border hover:text-foreground">{c}</button>)}</div>
        </Card>
        <div className="grid gap-4">
          <Card>
            <CardHeader title="Link a member" subtitle="The member sends /start CODE to the bot. Codes work once, for 24 hours." />
            <div className="grid gap-2">
              <Field label="Member"><Select value={who} onChange={(e) => setWho(e.target.value)}><option value="">Me</option>{(students.data ?? []).slice(0, 50).map((s) => <option key={s.username} value={s.username}>{s.display}</option>)}</Select></Field>
              <Field label="Simulated Telegram user id"><Input type="number" value={fromId} onChange={(e) => setFromId(Number(e.target.value) || 5001)} /></Field>
              <div className="flex items-center gap-2"><Button size="sm" onClick={link}>Make a code</Button>{code && <button className="font-mono text-[13px] underline underline-offset-2" onClick={() => sendMsg(`/start ${code}`)} title="Send it as this user">/start {code}</button>}</div>
            </div>
          </Card>
          <Card>
            <CardHeader title="Status" />
            <ul className="grid gap-2 text-[13px]">
              <li className="flex justify-between gap-2"><span>Telegram</span><span className="text-muted-foreground">{st.data?.telegram.linked ?? 0} linked · simulated</span></li>
              <li className="flex justify-between gap-2"><span>Voice calls</span><span className="text-muted-foreground">simulated · {st.data?.voice.quota.used_min ?? 0} of {st.data?.voice.quota.quota_min ?? 0} min</span></li>
            </ul>
            <div className="mt-3 flex flex-wrap gap-1.5"><GoLive>Telegram: needs a bot token</GoLive><GoLive>Voice: needs a voice provider</GoLive></div>
            <div className="mt-3 flex gap-2"><Button size="sm" onClick={() => go("queue")}>Open the approval queue</Button><Button size="sm" variant="ghost" onClick={() => go("chat")}>Try a voice call</Button></div>
          </Card>
        </div>
      </div>
    </>
  );
}
