import * as React from "react";
import { Phone, Send } from "lucide-react";
import { api, when, type Me } from "@/lib/api";
import { Badge, Button, Card, CardHeader, Demo, ErrorBox, PageHeader, useAsync } from "@/components/ui";
import { Field, GoLive, Input, Select, Tabs, TextArea } from "@/components/form";
import { cn } from "@/lib/utils";

type Ch = "telegram" | "slack" | "email" | "sms" | "phone" | "whatsapp";
interface Msg { id: number; direction: string; chat_id: string; chat_type: string; username: string | null; text: string; status: string; queue_id: number | null; created: number }
interface ChStatus { transport: string; go_live: string; linked: number }
type Status = Record<"telegram" | "slack" | "email" | "sms" | "phone", ChStatus> & { whatsapp?: ChStatus } & { voice: { provider: string; go_live: string; quota: { used_min: number; quota_min: number } } };
interface Student { username: string; display: string }
interface Turn { thinking: string; answer: string; label: string }
interface CallResult { action: string; say?: string; turns?: Turn[]; recap?: string; thread_id?: number; recap_queue_id?: number; actions?: string[] }

const META: Record<Exclude<Ch, "phone" | "whatsapp">, { label: string; who: string; whoDefault: string; group: boolean; place: string; chips: string[]; link: string }> = {
  telegram: { label: "Telegram", who: "Simulated Telegram user id", whoDefault: "5001", group: true, place: "/ask how do I raise my show rate?", link: "/start CODE",
    chips: ["/help", "/ask how do I raise my show rate?", "/checkin outreach=60 booked=5 shown=3 clients=1 revenue=3000", "/profile"] },
  slack: { label: "Slack", who: "Simulated Slack user id", whoDefault: "U0MEMBER1", group: true, place: "How do I raise my show rate?", link: "/start CODE",
    chips: ["/help", "How do I raise my show rate?", "/checkin outreach=60 booked=5 shown=3", "/profile"] },
  email: { label: "Email", who: "Sender address (fictional)", whoDefault: "member@example.test", group: false, place: "Write the email body. Quoted history is ignored.", link: "/start CODE in the body",
    chips: ["How do I raise my show rate?", "/checkin outreach=40 booked=3 shown=2", "/profile"] },
  sms: { label: "SMS", who: "Sender number (fictional ranges only)", whoDefault: "07700 900123", group: false, place: "how do I raise my show rate", link: "START CODE",
    chips: ["how do I raise my show rate", "/checkin outreach=40 booked=3 shown=2", "/help"] },
};

export default function Channels({ me, go }: { me: Me; go: (k: string) => void }) {
  const st = useAsync(() => api<Status>("/api/channels/status"), []);
  const [ch, setCh] = React.useState<Ch>("telegram");
  return (
    <>
      <PageHeader title="Channel simulator (practice only)" subtitle={<>The same coach on Telegram, Slack, email, SMS and phone. Every channel here runs on a simulated transport: you play the member, and every reply the coach writes waits in the approval queue. Nothing leaves the app, and nothing on this page is real data. <Demo className="ml-1 align-middle" /></>}
        actions={<Button size="sm" onClick={() => go("queue")}>Open the approval queue</Button>} />
      <div role="note" className="mb-4 border-l-2 border-warn py-1 pl-4 text-[13px]">
        <span className="font-medium">This page is a simulator.</span>{" "}
        <span className="text-muted-foreground">To use your real accounts, connect them in Settings. Channels that aren't ready there yet say "Coming soon".</span>{" "}
        {me.features.includes("settings") && <button type="button" className="underline" onClick={() => go("settings")}>Connect real accounts in Settings</button>}
      </div>
      <Tabs className="mb-4" value={ch} onChange={setCh} items={[["telegram", "Telegram"], ["slack", "Slack"], ["email", "Email"], ["sms", "SMS"], ["whatsapp", "WhatsApp"], ["phone", "Phone call"]]} />
      <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,1fr)_340px]">
        {ch === "whatsapp" ? <WhatsAppCard goLive={st.data?.whatsapp?.go_live} /> : ch === "phone" ? <PhoneSim onDone={st.reload} /> : <Simulator key={ch} ch={ch} onSent={st.reload} canMembers={me.features.includes("console")} />}
        <Card>
          <CardHeader title="Status" subtitle="Linked members per channel. Calls use the member's linked SMS number." />
          <ul className="grid gap-2 text-[13px]">
            {(["telegram", "slack", "email", "sms", "whatsapp", "phone"] as const).map((c) => (
              <li key={c} className="grid gap-1 border-b border-border pb-2 last:border-0">
                <div className="flex justify-between gap-2"><span>{c === "phone" ? "Phone calls" : c === "whatsapp" ? "WhatsApp" : META[c].label}</span><span className="text-muted-foreground">{st.data?.[c]?.linked ?? 0} linked · practice only</span></div>
                {st.data?.[c] && <div><GoLive>{cap(st.data[c].go_live)}</GoLive></div>}
              </li>))}
            <li className="flex justify-between gap-2"><span>Web voice calls</span><span className="text-muted-foreground">{st.data?.voice.quota.used_min ?? 0} of {st.data?.voice.quota.quota_min ?? 0} min</span></li>
          </ul>
          <div className="mt-3"><Button size="sm" variant="ghost" onClick={() => go("chat")}>Try a web voice call</Button></div>
        </Card>
      </div>
    </>
  );
}
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

function LinkBox({ ch, onCode, canMembers }: { ch: Exclude<Ch, "phone" | "whatsapp">; onCode: (c: string) => void; canMembers: boolean }) {
  const students = useAsync(() => (canMembers ? api<{ members: Student[] }>("/api/owner/members").then((r) => r.members).catch(() => [] as Student[]) : Promise.resolve([] as Student[])), []);
  const [who, setWho] = React.useState(""); const [code, setCode] = React.useState(""); const [err, setErr] = React.useState<unknown>();
  const make = async () => { setErr(undefined); try { const c = (await api<{ code: string }>(`/api/channels/${ch}/link`, { username: who || undefined })).code; setCode(c); } catch (e) { setErr(e); } };
  return (
    <div className="border-t border-rule grid gap-2 py-3">
      <p className="text-[12px] font-medium text-muted-foreground">Link a member: they send {META[ch].link}. Codes work once, for 24 hours.</p>
      <div className="flex flex-wrap items-center gap-2">
        <Select aria-label="Member" value={who} onChange={(e) => setWho(e.target.value)} className="h-8 w-auto max-w-[220px]"><option value="">Me</option>{(students.data ?? []).slice(0, 50).map((s) => <option key={s.username} value={s.username}>{s.display}</option>)}</Select>
        <Button size="sm" onClick={make}>Make a code</Button>
        {code && <button className="font-mono text-[13px] underline underline-offset-2" onClick={() => onCode(ch === "sms" ? `START ${code}` : `/start ${code}`)} title="Send it as this member">{ch === "sms" ? "START" : "/start"} {code}</button>}
      </div>
      {err !== undefined && <ErrorBox error={err} />}
    </div>
  );
}

function Simulator({ ch, onSent, canMembers }: { ch: Exclude<Ch, "phone" | "whatsapp">; onSent: () => void; canMembers: boolean }) {
  const m = META[ch];
  const [group, setGroup] = React.useState(false); const [who, setWho] = React.useState(m.whoDefault); const [subject, setSubject] = React.useState("Question");
  const [text, setText] = React.useState(""); const [err, setErr] = React.useState<unknown>(); const [busy, setBusy] = React.useState(false);
  const chatId = ch === "telegram" ? (group ? "-100" : who) : ch === "slack" ? (group ? "C0GROUP1" : "D0DM1") : ch === "sms" ? normSms(who) : who.trim().toLowerCase();
  const msgs = useAsync(() => api<Msg[]>(`/api/channels/${ch}/messages?chat_id=${encodeURIComponent(chatId)}`), [ch, chatId]);
  const send = async (t: string) => {
    if (!t.trim()) return; setBusy(true); setErr(undefined);
    try {
      if (ch === "telegram") await api("/api/channels/telegram/simulate", { text: t, from_id: Number(who) || 5001, chat_id: group ? -100 : Number(who) || 5001, chat_type: group ? "group" : "private", chat_title: group ? "Cohort group (DEMO)" : undefined });
      if (ch === "slack") await api("/api/channels/slack/simulate", { text: t, user: who, channel_type: group ? "channel" : "im", mention: group && /@coach|<@/.test(t) });
      if (ch === "email") await api("/api/channels/email/simulate", { from: who, subject, text: t });
      if (ch === "sms") await api("/api/channels/sms/simulate", { from: who, text: t });
      setText(""); msgs.reload(); onSent();
    } catch (e) { setErr(e); } finally { setBusy(false); }
  };
  const list = [...(msgs.data ?? [])].reverse();
  return (
    <Card className="flex min-h-[520px] flex-col">
      <CardHeader title={`${m.label} simulator`} subtitle={group ? "Group: the coach only answers when addressed (a command or an @coach mention)" : `Private conversation as ${who}`}
        actions={m.group ? <Select aria-label="Chat type" value={group ? "group" : "private"} onChange={(e) => setGroup(e.target.value === "group")} className="h-8 w-auto"><option value="private">{ch === "slack" ? "Direct message" : "Private chat"}</option><option value="group">{ch === "slack" ? "Channel" : "Group chat"}</option></Select> : undefined} />
      <div className="mb-3 grid gap-3 md:grid-cols-2">
        <Field label={m.who}><Input value={who} onChange={(e) => setWho(e.target.value)} /></Field>
        {ch === "email" && <Field label="Subject"><Input value={subject} onChange={(e) => setSubject(e.target.value)} /></Field>}
      </div>
      <LinkBox ch={ch} onCode={send} canMembers={canMembers} />
      <ol className="mt-3 grid flex-1 content-start gap-2">
        {list.map((x) => (
          <li key={x.id} className={cn("min-w-0 max-w-[70ch] rounded-[14px] px-3.5 py-2.5 text-[13px]", x.direction === "in" ? "justify-self-end bg-[var(--color-bg-secondary)]" : "bg-card")}>
            <p className="whitespace-pre-wrap break-words">{x.text}</p>
            <p className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-muted-foreground">{x.direction === "in" ? (x.username ?? "unlinked member") : "Coach"} · {when(x.created)}
              {x.direction === "out" && <Badge tone={(x.status === "delivered_mock" || x.status === "delivered_practice") ? "ok" : "warn"}>{(x.status === "delivered_mock" || x.status === "delivered_practice") ? "Approved (simulated delivery)" : "Waiting for approval"}</Badge>}</p>
          </li>))}
        {!list.length && <li className="text-[13px] text-muted-foreground">No messages yet. Make a link code, then send it as the member.</li>}
      </ol>
      {err !== undefined && <div className="mt-3"><ErrorBox error={err} /></div>}
      <form className="mt-4 flex gap-2" onSubmit={(e) => { e.preventDefault(); send(text); }}>
        {ch === "email" ? <TextArea rows={3} value={text} onChange={(e) => setText(e.target.value)} placeholder={m.place} aria-label="Message" /> : <Input value={text} onChange={(e) => setText(e.target.value)} placeholder={group ? "@coach how do I…" : m.place} aria-label="Message" />}
        <Button type="submit" size="sm" variant="primary" disabled={busy} className="self-end"><Send size={14} />Send</Button>
      </form>
      {/* D7: example messages, never data. A check-in example fills the box (with made-up numbers) instead of being sent as if it were real. */}
      <p className="mt-3 text-[11.5px] text-muted-foreground" data-testid="sim-examples-note">Example messages to try as the pretend member. Any numbers in them are made up for practice, not your data, and a practice check-in is saved as DEMO.</p>
      <div className="mt-1.5 flex flex-wrap gap-1.5">{m.chips.map((c) => <button key={c} onClick={() => (/^\/checkin/.test(c) ? setText(c) : send(c))} title={/^\/checkin/.test(c) ? "Example only: made-up numbers. Puts it in the box so you can change it." : undefined} className="rounded-[6px] px-2 py-0.5 text-[11.5px] text-muted-foreground ring-1 ring-border hover:text-foreground">{/^\/checkin/.test(c) ? `Example check-in (made-up numbers)` : c}</button>)}</div>
    </Card>
  );
}
const normSms = (n: string) => { const s = n.replace(/[\s()-]/g, ""); return s.startsWith("07") ? "+44" + s.slice(1) : s; };

function PhoneSim({ onDone }: { onDone: () => void }) {
  const [from, setFrom] = React.useState("07700 900123"); const [consent, setConsent] = React.useState(false);
  const [lines, setLines] = React.useState("How do I get more people to show up to my calls?\nRemind me to follow up with my no-shows tomorrow");
  const [res, setRes] = React.useState<CallResult>(); const [err, setErr] = React.useState<unknown>(); const [busy, setBusy] = React.useState(false);
  const call = async () => { setBusy(true); setErr(undefined); setRes(undefined);
    try { setRes(await api<CallResult>("/api/channels/phone/simulate", { from, consent: consent ? "1" : "", utterances: lines.split("\n").filter((l) => l.trim()) })); onDone(); } catch (e) { setErr(e); } finally { setBusy(false); } };
  return (
    <Card className="min-h-[520px]">
      <CardHeader title="Phone call simulator" subtitle="An inbound call from a linked number (link it on the SMS tab first). The caller is asked for consent before anything is recorded or processed." actions={<GoLive>Needs a voice provider and a real number</GoLive>} />
      <div className="grid gap-3">
        <Field label="Caller number (fictional ranges only)"><Input value={from} onChange={(e) => setFrom(e.target.value)} /></Field>
        <div className="border-l-2 border-rule pl-4 py-3 text-[13px]">
          <p className="font-medium">1. Consent prompt</p>
          <p className="mt-1 text-muted-foreground">"This call is recorded and transcribed so the coach can answer and send you a recap. Press 1 or say yes to continue."</p>
          <label className="mt-2 flex items-center gap-2"><input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />Caller pressed 1 (consents)</label>
        </div>
        <Field label="2. What the caller says (one line per turn)"><TextArea rows={4} value={lines} onChange={(e) => setLines(e.target.value)} /></Field>
        <div><Button variant="primary" size="sm" onClick={call} disabled={busy}><Phone size={14} />Place the simulated call</Button></div>
        {err !== undefined && <ErrorBox error={err} />}
        {res && (res.action !== "call" ? <p className="rounded-[12px] bg-[var(--color-bg-secondary)] p-3 text-[13px]">{res.say}</p> : (
          <div className="grid gap-2">
            {res.turns?.map((t, i) => <div key={i} className="border-t border-rule py-3 text-[13px]"><p className="text-[11.5px] text-muted-foreground">{t.thinking}</p><p className="mt-1 whitespace-pre-wrap break-words">{t.answer}</p>{t.label && <p className="mt-1 text-[11px] text-muted-foreground">{t.label}</p>}</div>)}
            <div className="rounded-[12px] bg-[var(--color-bg-secondary)] p-3 text-[13px]"><p className="font-medium">3. Recap (waiting for approval)</p><p className="mt-1 whitespace-pre-wrap break-words text-muted-foreground">{res.recap}</p></div>
          </div>))}
      </div>
    </Card>
  );
}

/* master v2 II-8: WhatsApp is listed like the others. Until a WhatsApp Business number is connected, the owner's live switch is on and a
   message is approved, nothing is delivered: this tab says so instead of pretending. */
function WhatsAppCard({ goLive }: { goLive?: string }) {
  return (
    <Card>
      <CardHeader title="WhatsApp" subtitle="Not connected. Replies to WhatsApp messages would be drafted for your approval, the same as the other channels." actions={<GoLive>{cap(goLive || "needs a WhatsApp Business number")}</GoLive>} />
      <p className="text-[13px] text-muted-foreground">Nothing is sent on WhatsApp from this workspace yet. Connect a WhatsApp Business number in Settings when it's available; until then nothing here can deliver a message.</p>
    </Card>
  );
}
