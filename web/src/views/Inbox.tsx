import { useRead } from "@/lib/useRead";
import * as React from "react";
import { Check, ExternalLink, Send, X } from "lucide-react";
import { api, when, type Me } from "@/lib/api";
import { Badge, Button, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, useAsync } from "@/components/ui";
import { Field, GoLive, Input, Select, Tabs, TextArea } from "@/components/form";
import { cn } from "@/lib/utils";

interface Conv { channel: string; label: string; chat_id: string; who: string; messages: number; pending: number; updated: number; last: string; last_direction: string; language: string; lang: string; live: boolean }
interface ChState { label: string; live: boolean; reasons: string[] }
interface InboxRes { conversations: Conv[]; counts: Record<string, number>; channel?: string; channels: Record<string, ChState>; voice_calls: { id: number; username: string; started: number; status: string; recap_queue_id: number | null }[] }
interface Msg { id: number; direction: string; text: string; status: string; queue_id: number | null; queue_status: string | null; created: number; username: string | null }

export default function Inbox({ me, go }: { me: Me; go: (k: string) => void }) {
  const [ch, setCh] = React.useState("");
  const box = useRead(signal => api<InboxRes>("/api/inbox" + (ch ? "?channel=" + encodeURIComponent(ch) : ""), undefined, undefined, signal), [ch]);
  const [open, setOpen] = React.useState<Conv>();
  const chans = box.data?.channels ?? {};
  // D6: every tab used to look the same. The list is now filtered on the screen too (only rows of the chosen channel, and never a reply
  // that was asked for another tab), and the empty state, the going-live card and voice calls follow the tab.
  const fresh = !!box.data && (box.data.channel === undefined || box.data.channel === ch);
  const convs = fresh ? (box.data?.conversations ?? []).filter((c) => !ch || c.channel === ch) : [];
  const chLabel = ch ? (chans[ch]?.label ?? ch) : "";
  const live = Object.entries(chans).filter(([k]) => !ch || k === ch);
  const tabs: [string, string][] = [["", "All"], ...Object.entries(chans).map(([k, v]) => [k, `${v.label}${box.data?.counts[k] ? ` · ${box.data.counts[k]}` : ""}`] as [string, string])];
  return (
    <>
      <PageHeader title="Inbox" subtitle={<>Every conversation from Telegram, Slack, email, SMS, WhatsApp and the website chat in one list. Replies are drafted in the member's language and wait for approval before anything is sent. <Demo className="ml-1 align-middle" /></>}
        actions={<Button size="sm" onClick={() => go("queue")}>Open the approval queue</Button>} />
      <Tabs className="mb-4" value={ch} onChange={(v) => { setCh(v); setOpen(undefined); }} items={tabs} />
      <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,1fr)_340px]">
        <div className="grid gap-4">

          {open ? <Thread conv={open} owner={me.user.role === "owner"} onBack={() => { setOpen(undefined); box.reload(); }} /> : (
            <Card>
              <CardHeader title={ch ? `${chLabel} conversations` : "Conversations"} subtitle={ch ? `Only ${chLabel}. Newest first. Pending = replies waiting for approval.` : "Every channel. Newest first. Pending = replies waiting for approval."} />
              {box.error !== undefined ? <ErrorBox error={box.error} onRetry={box.reload} /> : !fresh ? <p className="text-[13px] text-muted-foreground">Loading…</p> : !convs.length ? <Empty title={ch ? `No ${chLabel} conversations yet` : "No conversations yet"} hint={ch ? (chans[ch]?.live ? `New ${chLabel} messages show up here.` : `${chLabel} isn't connected, so no messages arrive here yet.`) : me.tenant ? "Messages from your connected channels and website chat show up here." : "Send a test message to preview replies and approvals."} /> :
                <ul className="grid">{convs.map((c) => (
                  <li key={c.channel + c.chat_id}><button onClick={() => setOpen(c)} className="grid w-full gap-0.5 border-b border-border py-2.5 text-left last:border-0 hover:bg-[var(--color-bg-secondary)]">
                    <span className="flex flex-wrap items-center gap-1.5 text-[13px]"><Badge>{c.label}</Badge><span className="font-medium">{c.who}</span>{c.lang !== "en" && <Badge>{c.language}</Badge>}
                      {c.pending > 0 && <Badge tone="warn">{c.pending} pending</Badge>}<span className="ml-auto text-[11.5px] text-muted-foreground">{when(c.updated)}</span></span>
                    <span className="truncate text-[12.5px] text-muted-foreground">{c.last_direction === "out" ? "Draft: " : ""}{c.last}</span>
                  </button></li>))}</ul>}
            </Card>)}
          {!open && (!ch || ch === "phone") && !!box.data?.voice_calls.length && <Card><CardHeader title="Voice calls" subtitle="Browser and phone calls; recaps wait for approval." />
            <ul className="grid gap-1 text-[13px]">{box.data.voice_calls.slice(0, 8).map((v) => <li key={v.id} className="flex justify-between gap-2 border-b border-border pb-1 last:border-0"><span>Call · {v.username}</span><span className="text-muted-foreground">{v.status}{v.recap_queue_id ? " · recap waiting for approval" : ""} · {when(v.started)}</span></li>)}</ul></Card>}
        </div>
        <div className="grid gap-4">
          {me.features.includes("channels") && !me.tenant && <>   {/* F-149: test messages are only available to the platform team */}
            <WhatsAppSim onSent={box.reload} canMembers={me.features.includes("console")} />
            <ChannelSim onSent={box.reload} />
            {!me.tenant && <WidgetCard onSent={box.reload} />}
          </>}
          <Card>
            <CardHeader title={ch ? `${chLabel}: going live` : "Going live"} subtitle="A channel sends for real only when it is connected, live sending is switched on, and you approve each message." />
            <ul className="grid gap-2 text-[12.5px]">{live.map(([k, v]) => <li key={k} className="grid gap-1 border-b border-border pb-2 last:border-0">
              <span className="flex justify-between"><span>{v.label}</span><Badge tone={v.live ? "ok" : "neutral"}>{v.live ? "live" : "practice"}</Badge></span>
              {!v.live && <GoLive>{v.reasons.map(reason => reason.trim().replace(/\.$/, "")).join(". ")}</GoLive>}</li>)}</ul>
          </Card>
        </div>
      </div>
    </>
  );
}

function Thread({ conv, owner, onBack }: { conv: Conv; owner: boolean; onBack: () => void }) {
  const t = useAsync(() => api<Msg[]>(`/api/inbox/${conv.channel}/${encodeURIComponent(conv.chat_id)}`), [conv.channel, conv.chat_id]);
  const [err, setErr] = React.useState<unknown>();
  const decide = async (qid: number, decision: "approved" | "rejected") => { setErr(undefined); try { await api(`/api/queue/${qid}/decide`, { decision }); t.reload(); } catch (e) { setErr(e); } };
  return (
    <Card className="min-h-[480px]">
      <CardHeader title={`${conv.label} · ${conv.who}`} subtitle={conv.lang !== "en" ? `Member writes in ${conv.language}; drafts answer in ${conv.language}.` : "Approve a draft to deliver it (practice: stays in your workspace)."} actions={<Button size="sm" variant="ghost" onClick={onBack}>Back</Button>} />
      <ol className="grid content-start gap-2">
        {(t.data ?? []).map((x) => (
          <li key={x.id} className={cn("min-w-0 max-w-[70ch] rounded-[14px] px-3.5 py-2.5 text-[13px]", x.direction === "in" ? "justify-self-end bg-[var(--color-bg-secondary)]" : "bg-card")}>
            <p className="whitespace-pre-wrap break-words">{x.text}</p>
            <p className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-muted-foreground">{x.direction === "in" ? (x.username ?? "member") : "Draft reply"} · {when(x.created)}
              {x.direction === "out" && <Badge tone={x.status.startsWith("delivered") ? "ok" : x.queue_status === "rejected" ? "bad" : "warn"}>{(x.status === "delivered_mock" || x.status === "delivered_practice") ? "Approved (practice: not sent)" : x.status === "delivered_live" ? "Sent" : x.queue_status === "rejected" ? "Rejected" : "Waiting for approval"}</Badge>}</p>
            {x.direction === "out" && x.queue_id && x.queue_status === "pending" && <div className="mt-2 flex gap-1.5">
              <Button size="sm" variant="primary" onClick={() => decide(x.queue_id!, "approved")}><Check size={13} />Approve</Button>
              <Button size="sm" variant="ghost" onClick={() => decide(x.queue_id!, "rejected")}><X size={13} />Reject</Button></div>}
          </li>))}
      </ol>
      {!owner && <p className="mt-2 text-[11.5px] text-muted-foreground">Your role can approve channel replies; system changes need the owner.</p>}
      {err !== undefined && <div className="mt-3"><ErrorBox error={err} /></div>}
    </Card>
  );
}

const SIMS: Record<string, { label: string; url: string; body: (t: string) => Record<string, unknown>; sample: string }> = {
  telegram: { label: "Telegram", url: "/api/channels/telegram/simulate", body: (t) => ({ text: t, chat_id: 1001, from_id: 5001, first_name: "Practice contact" }), sample: "/ask How do I handle the price objection?" },
  sms: { label: "SMS", url: "/api/channels/sms/simulate", body: (t) => ({ from: "+447700900123", text: t }), sample: "How do I follow up with a cold lead?" },
  slack: { label: "Slack", url: "/api/channels/slack/simulate", body: (t) => ({ text: t, user: "U0MEMBER1", channel_type: "im" }), sample: "Comment gérer l'objection du prix ?" },
};
function ChannelSim({ onSent }: { onSent: () => void }) {
  const [ch, setCh] = React.useState("telegram"); const [text, setText] = React.useState(SIMS.telegram.sample);
  const [err, setErr] = React.useState<unknown>(); const [ok, setOk] = React.useState<string>();
  const pick = (c: string) => { setCh(c); setText(SIMS[c].sample); setOk(undefined); setErr(undefined); };
  const [linked, setLinked] = React.useState<Record<string, boolean>>({});
  const send = async () => {
    setErr(undefined); setOk(undefined);
    try {
      if (!linked[ch]) { const c = (await api<{ code: string }>(`/api/channels/${ch}/link`, {})).code; await api(SIMS[ch].url, SIMS[ch].body(ch === "sms" ? `START ${c}` : `/start ${c}`)); setLinked({ ...linked, [ch]: true }); }
      await api(SIMS[ch].url, SIMS[ch].body(text)); setOk(`${SIMS[ch].label} message in (linked to your DEMO account). The reply is a draft in the approval queue.`); onSent();
    } catch (e) { setErr(e); }
  };
  return (
    <Card>
      <CardHeader title="Test Telegram, SMS and Slack replies" subtitle="Preview replies and approvals. Test messages stay in this workspace." />
      <div className="grid gap-2">
        <Select aria-label="Channel" value={ch} onChange={(e) => pick(e.target.value)} className="h-8 w-auto">{Object.entries(SIMS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}</Select>
        <Field label="Message"><TextArea rows={2} value={text} onChange={(e) => setText(e.target.value)} /></Field>
        <div><Button size="sm" variant="primary" onClick={send}><Send size={13} />Practice: send a test message (stays in your workspace)</Button></div>
        {ok && <p className="text-[12px] text-muted-foreground">{ok}</p>}{err !== undefined && <ErrorBox error={err} />}
      </div>
    </Card>
  );
}

function WhatsAppSim({ onSent, canMembers }: { onSent: () => void; canMembers: boolean }) {
  const [from, setFrom] = React.useState("+447700900456"); const [text, setText] = React.useState("¿Cómo consigo más clientes con mensajes directos?");
  const [err, setErr] = React.useState<unknown>(); const [ok, setOk] = React.useState<string>();
  const members = useAsync(() => canMembers ? api<{ members: { username: string; display: string }[] }>("/api/owner/members").then((r) => r.members).catch(() => []) : Promise.resolve([] as { username: string; display: string }[]), [canMembers]);
  const [who, setWho] = React.useState("");
  const send = async (t = text) => { setErr(undefined); setOk(undefined); try { await api("/api/channels/whatsapp/simulate", { from, text: t }); setOk("Received. The draft reply is in the inbox and the approval queue."); onSent(); } catch (e) { setErr(e); } };
  const link = async () => { setErr(undefined); try { const c = (await api<{ code: string }>("/api/channels/whatsapp/link", { username: who || undefined })).code; await send(`START ${c}`); setOk(`Linked with START ${c}. Now send a question.`); } catch (e) { setErr(e); } };
  return (
    <Card>
      <CardHeader title="Test WhatsApp replies" subtitle="Preview how replies and approvals work with a test WhatsApp message." />
      <div className="grid gap-2">
        <Field label="From (fictional ranges only)"><Input value={from} onChange={(e) => setFrom(e.target.value)} /></Field>
        <div className="flex flex-wrap items-center gap-2"><Select aria-label="Member to link" value={who} onChange={(e) => setWho(e.target.value)} className="h-8 w-auto max-w-[200px]"><option value="">Me</option>{(members.data ?? []).slice(0, 50).map((m) => <option key={m.username} value={m.username}>{m.display}</option>)}</Select>
          <Button size="sm" onClick={link}>Link this number</Button></div>
        <Field label="Message"><TextArea rows={2} value={text} onChange={(e) => setText(e.target.value)} /></Field>
        <div><Button size="sm" variant="primary" onClick={() => send()}><Send size={13} />Send as the member</Button></div>
        {ok && <p className="text-[12px] text-muted-foreground">{ok}</p>}{err !== undefined && <ErrorBox error={err} />}
      </div>
    </Card>
  );
}

function WidgetCard({ onSent }: { onSent: () => void }) {
  const s = useAsync(() => api<{ key: string; snippet: string; preview: string; rule: string }>("/api/widget/setup"), []);
  const [text, setText] = React.useState("Hi, I run a cleaning business and want more customers"); const [err, setErr] = React.useState<unknown>(); const [ok, setOk] = React.useState<string>();
  const vid = React.useMemo(() => "v_demo" + Math.random().toString(36).slice(2, 8), []);
  const send = async () => { if (!s.data) return; setErr(undefined); setOk(undefined);
    try { const r = await api<{ queue_id: number }>(`/api/widget/${s.data.key}/message`, { vid, text }); setOk(`Visitor message in. Reply drafted (queue #${r.queue_id}); the visitor sees it after approval.`); onSent(); } catch (e) { setErr(e); } };
  return (
    <Card>
      <CardHeader title="Website chat widget" subtitle={s.data?.rule ?? "One line of code on any website."} />
      {s.error !== undefined && <ErrorBox error={s.error} />}
      {s.data && <div className="grid gap-2 text-[12.5px]">
        <Field label="Embed code"><pre tabIndex={0} className="overflow-x-auto rounded-[8px] bg-[var(--color-bg-secondary)] p-2 text-[11px]">{s.data.snippet}</pre></Field>
        <a className="inline-flex items-center gap-1 underline underline-offset-2" href={s.data.preview} target="_blank" rel="noreferrer"><ExternalLink size={12} />Open the DEMO website with the widget</a>
        <Field label="Or send as a website visitor"><Input value={text} onChange={(e) => setText(e.target.value)} /></Field>
        <div><Button size="sm" onClick={send}><Send size={13} />Send</Button></div>
        {ok && <p className="text-muted-foreground">{ok}</p>}{err !== undefined && <ErrorBox error={err} />}
      </div>}
    </Card>
  );
}
