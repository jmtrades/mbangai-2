import * as React from "react";
import { Mic, PhoneCall, PhoneOff, Send, Square, Volume2 } from "lucide-react";
import { api, type Me } from "@/lib/api";
import { Badge, Button, Card, CardHeader, Demo, ErrorBox, PageHeader, Stat, useAsync } from "@/components/ui";
import { Field, GoLive, Input, Tabs, TextArea } from "@/components/form";
import { cn } from "@/lib/utils";
import VoiceAudio from "@/components/VoiceAudio";
import MemberCall from "@/components/MemberCall";
import { ModePicker } from "@/components/ModePicker";

interface Cite { ref: string; title: string; lines?: string; kind?: string }
interface Pct { p50: number | null; p95: number | null; n: number }
interface LiveVoice { state: string; connected: boolean; members_enabled: boolean; message: string; provider?: string | null; missing_env?: string[] }
interface Home {
  modes: Record<string, string>; demo: boolean; live_voice?: LiveVoice;
  stt: { engine: string; installed: boolean; warm: boolean; model: string; cost: string };
  tts: { engine: string; live: boolean; gates: string[]; voice: string };
  quota: { used_min: number; quota_min: number; left_min: number };
  phone: { gates: string[]; voice: string; webhook: string };
  metrics: { turns: number; stt_ms: Pct; brain_ms: Pct; total_ms: Pct };
}
interface Line { who: "caller" | "agent"; text: string; cites?: Cite[]; label?: string; lang?: string; ms?: { stt_ms: number; brain_ms: number; total_ms: number }; stage?: string; queue?: number }
interface TurnRes { answer: string; speak: string; heard: string; source: string; language: string; lang: string; label: string; citations: Cite[]; stage?: string;
  booking?: { queue_id: number }; queue_id?: number; timings: { stt_ms: number; brain_ms: number; total_ms: number } }

const SAMPLES: Record<string, string[]> = {
  coach: ["How do I improve my show rate?", "How do I handle the price objection?", "¿Cómo mejoro mi tasa de asistencia a las llamadas?", "What's the capital of Peru?"],
  setter: ["I saw your ad and want more clients for my agency", "I want to be at ten clients a month", "I'm doing cold outreach on my own at the moment", "Honestly I don't know what to say on calls", "Straight away", "Just me", "The first one works"],
};

function speak(text: string) {
  if (!("speechSynthesis" in window) || !text) return;
  window.speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text);
  const v = window.speechSynthesis.getVoices().find((x) => /en-GB/i.test(x.lang)) ?? window.speechSynthesis.getVoices().find((x) => /^en/i.test(x.lang));
  if (v) u.voice = v;   // a neutral stock system voice; never a cloned or imitated one
  u.rate = 1.03; window.speechSynthesis.speak(u);
}
const b64 = (blob: Blob) => new Promise<string>((ok, bad) => { const r = new FileReader(); r.onload = () => ok(String(r.result)); r.onerror = bad; r.readAsDataURL(blob); });

export default function VoiceAgent({ me, go }: { me: Me; go: (k: string) => void }) {
  const home = useAsync(() => api<Home>("/api/voice/agent"), []);
  const [tab, setTab] = React.useState<"talk" | "call" | "audio" | "phone" | "clone">("talk");
  const owner = me.user.role === "owner" && !me.tenant;   // voice cloning is the operator's own consent flow; not offered in client workspaces
  const h = home.data;
  // launch-push: no speech engine on the server = live calls and talking out loud are Coming soon; no phone number = the line is too
  const noSpeech = !!h && !h.stt.installed; const noPhone = !!h && h.phone.gates.length > 0;
  const soon = (label: string, off: boolean) => (off ? `${label} · Coming soon` : label);
  const items: [string, string][] = [["talk", "Talk to it (browser)"], ["call", noSpeech ? "Call (voice or video) · in-screen calls off" : "Call (voice or video)"], ["audio", soon("Push-to-talk", noSpeech)], ["phone", soon("Phone line", noPhone)], ...(owner ? [["clone", "Owner voice (consent)"] as [string, string]] : [])];
  return (
    <>
      <PageHeader title="AI voice agent" subtitle={<>Speak to the coach or the appointment setter. Speech is transcribed on this server, the answer comes from the course material, and it is read back in a neutral stock voice. Bookings and follow-ups wait in the approval queue. <Demo className="ml-1 align-middle" /></>}
        actions={<Button size="sm" onClick={() => go("queue")}>Open the approval queue</Button>} />
      {(noSpeech || noPhone) && <p data-testid="voice-coming-soon" className="mb-4 rounded-[12px] border border-dashed border-rule px-4 py-3 text-[13px] text-muted-foreground">
        <span className="mr-1.5 rounded-full border border-border px-2 py-0.5 text-[10.5px] text-foreground">Coming soon</span>
        {noSpeech ? "Talking out loud in this screen isn't switched on yet. " : ""}{noPhone ? "The phone line isn't switched on yet. " : ""}For a video call or a voice-only call with the AI avatar, open <a className="underline" href="/video-call">Voice and video calls</a>. Or type to the coach or the appointment setter under “Talk to it”.</p>}
      <Tabs className="mb-4" value={tab} onChange={(v) => setTab(v as typeof tab)} items={items} />
      <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,1fr)_320px]">
        {tab === "talk" && <Talk modes={h?.modes ?? { coach: "Student coach" }} onTurn={home.reload} />}
        {tab === "call" && <MemberCall modes={h?.modes ?? { coach: "Student coach" }} />}
        {tab === "audio" && <VoiceAudio modes={h?.modes ?? { coach: "Student coach" }} />}
        {tab === "phone" && <PhoneLine gates={h?.phone.gates ?? []} demo={!!h?.demo} />}
        {tab === "clone" && owner && <Clone />}
        <Card>
          <CardHeader title="Engine" subtitle="What runs each part of the call" />
          {home.error !== undefined && <ErrorBox error={home.error} />}
          {h?.live_voice && <p data-testid="live-voice" className="mb-2 text-[13px]"><span className="font-medium">Live voice: </span>{h.live_voice.connected ? "connected" : "not connected"}. <span className="text-muted-foreground">{h.live_voice.message}{h.live_voice.missing_env?.length ? ` Missing: ${h.live_voice.missing_env.join(", ")}.` : ""}</span></p>}
          {h && <ul className="grid gap-2 text-[13px]">
            <li className="grid gap-0.5"><span className="font-medium">Speech to text</span><span className="text-muted-foreground">{h.stt.engine} · {h.stt.model} · {h.stt.installed ? (h.stt.warm ? "loaded" : "loads on first call") : "not installed: type instead"} · cost {h.stt.cost}</span></li>
            <li className="grid gap-0.5"><span className="font-medium">Voice</span><span className="text-muted-foreground">{h.tts.engine}. {h.tts.voice}.</span>{!h.tts.live && <GoLive>Provider voice: {h.tts.gates.join("; ")}</GoLive>}</li>
            <li className="grid gap-0.5"><span className="font-medium">Minutes this month</span><span className="text-muted-foreground">{h.quota.used_min} of {h.quota.quota_min}</span></li>
            <li className="grid grid-cols-3 gap-2 border-t border-border pt-2">
              <Stat label="Turns" value={h.metrics.turns} />
              <Stat label="Reply p50" value={h.metrics.total_ms.p50 != null ? `${h.metrics.total_ms.p50} ms` : "–"} />
              <Stat label="STT p50" value={h.metrics.stt_ms.p50 != null ? `${h.metrics.stt_ms.p50} ms` : "–"} />
            </li>
          </ul>}
        </Card>
      </div>
    </>
  );
}

function Talk({ modes, onTurn }: { modes: Record<string, string>; onTurn: () => void }) {
  const [mode, setMode] = React.useState("coach"); const [consent, setConsent] = React.useState(false); const [voiceOn, setVoiceOn] = React.useState(true);
  const [sid, setSid] = React.useState<number>(); const [lines, setLines] = React.useState<Line[]>([]); const [text, setText] = React.useState("");
  const [busy, setBusy] = React.useState(false); const [rec, setRec] = React.useState<MediaRecorder>(); const [err, setErr] = React.useState<unknown>(); const [ended, setEnded] = React.useState<string>();
  const chunks = React.useRef<Blob[]>([]);
  const say = (t: string) => { if (voiceOn) speak(t); };
  const start = async () => {
    setErr(undefined); setEnded(undefined);
    try { const r = await api<{ session_id: number; greeting: string; speak: string }>("/api/voice/agent/start", { consent, mode }); setSid(r.session_id); setLines([{ who: "agent", text: r.greeting, label: "greeting" }]); say(r.speak); }
    catch (e) { setErr(e); }
  };
  const send = async (body: { text?: string; audio_b64?: string; mime?: string }) => {
    if (!sid) return; setBusy(true); setErr(undefined);
    try {
      const r = await api<TurnRes>(`/api/voice/agent/${sid}/turn`, body);
      setLines((l) => [...l, { who: "caller", text: r.heard, lang: r.lang !== "en" ? r.language : undefined }, { who: "agent", text: r.answer, cites: r.citations, label: r.label, ms: r.timings, stage: r.stage, queue: r.booking?.queue_id ?? r.queue_id }]);
      say(r.speak); setText(""); onTurn();
    } catch (e) { setErr(e); } finally { setBusy(false); }
  };
  const mic = async () => {
    if (rec) { rec.stop(); return; }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const m = new MediaRecorder(stream); chunks.current = [];
      m.ondataavailable = (e) => { if (e.data.size) chunks.current.push(e.data); };
      m.onstop = async () => { stream.getTracks().forEach((t) => t.stop()); setRec(undefined); const blob = new Blob(chunks.current, { type: m.mimeType || "audio/webm" }); await send({ audio_b64: await b64(blob), mime: blob.type }); };
      m.start(); setRec(m);
    } catch (e) { setErr(e instanceof Error ? new Error(`Microphone: ${e.message}. You can type instead.`) : e); }
  };
  const end = async () => { if (!sid) return; try { const r = await api<{ recap_queue_id?: number }>(`/api/voice/agent/${sid}/end`, {}); setEnded(r.recap_queue_id ? `Call ended. The recap is waiting for approval (queue #${r.recap_queue_id}).` : "Call ended."); } catch (e) { setErr(e); } setSid(undefined); window.speechSynthesis?.cancel(); onTurn(); };
  return (
    <Card className="flex min-h-[540px] flex-col">
      <CardHeader title={sid ? `On a call · ${mode === "setter" ? "appointment setter" : "student coach"}` : "Start a call"} subtitle={modes[mode]}
        actions={<label className="flex items-center gap-1.5 text-[12px] text-muted-foreground"><input type="checkbox" checked={voiceOn} onChange={(e) => setVoiceOn(e.target.checked)} /><Volume2 size={13} />Read replies aloud</label>} />
      {!sid && <div className="grid gap-3">
        <ModePicker modes={modes} value={mode} onChange={setMode} />
        <label className="border-l-2 border-rule pl-4 flex items-start gap-2 py-3 text-[13px]"><input type="checkbox" className="mt-0.5" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
          <span>I understand I'm talking to an AI and the call is saved as a transcript.</span></label>
        <div><Button variant="primary" size="sm" onClick={start}><PhoneCall size={14} />Start the call</Button></div>
        {ended && <p className="rounded-[12px] bg-[var(--color-bg-secondary)] p-3 text-[13px]">{ended}</p>}
      </div>}
      <ol className="mt-3 grid flex-1 content-start gap-2">
        {lines.map((x, i) => (
          <li key={i} className={cn("min-w-0 max-w-[70ch] rounded-[14px] px-3.5 py-2.5 text-[13px]", x.who === "caller" ? "justify-self-end bg-[var(--color-bg-secondary)]" : "bg-card")}>
            <p className="whitespace-pre-wrap break-words">{x.text}</p>
            <p className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-muted-foreground">
              {x.who === "caller" ? "You" : "Agent"}{x.lang && <Badge>{x.lang}</Badge>}{x.label && <span>· {x.label}</span>}
              {x.ms && <span>· reply {x.ms.total_ms} ms{x.ms.stt_ms ? ` (speech ${x.ms.stt_ms} ms)` : ""}</span>}
              {x.stage && x.stage !== x.label && <Badge tone="neutral">{x.stage}</Badge>}{x.queue && <Badge tone="warn">Booking waits for approval</Badge>}
            </p>
            {!!x.cites?.length && <ul className="mt-1.5 grid gap-0.5 text-[11.5px] text-muted-foreground">{x.cites.map((c) => <li key={c.ref}>[{c.ref}] {c.title}{c.lines ? ` · lines ${c.lines}` : ""}</li>)}</ul>}
          </li>))}
      </ol>
      {err !== undefined && <div className="mt-3"><ErrorBox error={err} /></div>}
      {sid && <>
        <form className="mt-4 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (text.trim()) send({ text }); }}>
          <Button type="button" size="sm" variant={rec ? "primary" : "default"} onClick={mic} disabled={busy} aria-label={rec ? "Stop and send" : "Hold to talk"}>{rec ? <><Square size={14} />Stop and send</> : <><Mic size={14} />Speak</>}</Button>
          <Input value={text} onChange={(e) => setText(e.target.value)} placeholder="…or type what you'd say" aria-label="What you say" />
          <Button type="submit" size="sm" variant="primary" disabled={busy}><Send size={14} />{busy ? "Thinking…" : "Say it"}</Button>
          <Button type="button" size="sm" variant="ghost" onClick={end}><PhoneOff size={14} />End</Button>
        </form>
        <div className="mt-2 flex flex-wrap gap-1.5">{(SAMPLES[mode] ?? []).map((c) => <button key={c} onClick={() => send({ text: c })} disabled={busy} className="rounded-[6px] px-2 py-0.5 text-[11.5px] text-muted-foreground ring-1 ring-border hover:text-foreground">{c}</button>)}</div>
      </>}
    </Card>
  );
}

interface Step { caller: string; twiml: string }
function PhoneLine({ gates, demo }: { gates: string[]; demo: boolean }) {
  const [said, setSaid] = React.useState("1\nI run a small agency and want more booked calls\nTwenty clients by summer\nMostly referrals right now\nI don't have a system for following up\nIn the next month\nJust me\nThe first one");
  const [res, setRes] = React.useState<{ steps: Step[]; label: string }>(); const [err, setErr] = React.useState<unknown>(); const [busy, setBusy] = React.useState(false);
  const run = async () => { setBusy(true); setErr(undefined); setRes(undefined); try { setRes(await api("/api/voice/phone/simulate", { say: said.split("\n").filter((x) => x.trim()) })); } catch (e) { setErr(e); } finally { setBusy(false); } };
  const spoken = (x: string) => Array.from(x.matchAll(/<Say[^>]*>([\s\S]*?)<\/Say>/g)).map((m) => m[1].replace(/&amp;/g, "&").replace(/&#x27;|&apos;/g, "'").replace(/&quot;/g, '"')).join(" ");
  return (
    <Card className="min-h-[540px]">
      <CardHeader title="Inbound phone line" subtitle="A caller rings the business number. The line says it's an AI, asks for consent, qualifies them and offers two real calendar slots. Here the call is simulated with signed Twilio webhooks through the same handlers a real call uses."
        actions={<GoLive>Live: {gates.length ? gates.join("; ") : "ready"}</GoLive>} />
      {!demo ? <p className="rounded-[12px] border border-dashed border-rule px-4 py-6 text-[13px] text-muted-foreground">The call simulator runs in the demo workspace only. This workspace uses the real line{gates.length ? <>. Still to do before it answers calls: {gates.join("; ")}.</> : ", and it's ready."}</p> :
      <div className="grid gap-3">
        <Field label="What the caller says, one line per turn (1 = presses 1 to consent)"><TextArea rows={6} value={said} onChange={(e) => setSaid(e.target.value)} /></Field>
        <div><Button variant="primary" size="sm" onClick={run} disabled={busy}><PhoneCall size={14} />{busy ? "Calling…" : "Ring the line"}</Button></div>
        {err !== undefined && <ErrorBox error={err} />}
        {res && <ol className="grid gap-2">
          <li className="text-[11.5px] text-muted-foreground">{res.label}</li>
          {res.steps.map((s, i) => <li key={i} className="border-t border-rule grid gap-1 py-3 text-[13px]">
            <p className="text-[11.5px] text-muted-foreground">Caller: {s.caller}</p><p>{spoken(s.twiml) || (/<Hangup/.test(s.twiml) ? "(hangs up)" : "(listening)")}</p>
            <details className="text-[11px] text-muted-foreground"><summary>TwiML</summary><pre className="whitespace-pre-wrap break-all">{s.twiml}</pre></details>
          </li>)}
        </ol>}
      </div>}
    </Card>
  );
}

interface CloneStatus { statement: string; gates: string[]; live: boolean; consents: { id: number; status: string; seconds: number; created: number }[] }
function Clone() {
  const st = useAsync(() => api<CloneStatus>("/api/voice/clone"), []);
  const [own, setOwn] = React.useState(false); const [stmt, setStmt] = React.useState(""); const [file, setFile] = React.useState<File>();
  const [msg, setMsg] = React.useState<string>(); const [err, setErr] = React.useState<unknown>();
  const submit = async () => { setErr(undefined); setMsg(undefined);
    try { if (!file) throw new Error("Choose a recording of your own voice (30 seconds to 5 minutes)");
      const r = await api<{ id: number; status: string; seconds: number }>("/api/voice/clone/consent", { audio_b64: await b64(file), filename: file.name, own_voice: own, statement: stmt });
      setMsg(`Consent #${r.id} recorded (${r.seconds}s): ${r.status}`); st.reload(); } catch (e) { setErr(e); } };
  const act = async (id: number, a: "create" | "revoke") => { setErr(undefined); try { const r = await api<{ status: string }>(`/api/voice/clone/${id}/${a}`, {}); setMsg(r.status); st.reload(); } catch (e) { setErr(e); } };
  return (
    <Card className="min-h-[540px]">
      <CardHeader title="Use your own voice (owner only)" subtitle="Optional. The agent uses a neutral stock voice unless you, the owner, record your own voice and type the consent statement. Other people's voices are never accepted." actions={<GoLive>{st.data?.live ? "Provider ready" : `Off: ${(st.data?.gates ?? []).join("; ")}`}</GoLive>} />
      <div className="grid gap-3 text-[13px]">
        <Field label="1. A recording of your own voice (30 s to 5 min)"><input type="file" accept="audio/*" onChange={(e) => setFile(e.target.files?.[0])} /></Field>
        <label className="flex items-start gap-2"><input type="checkbox" className="mt-0.5" checked={own} onChange={(e) => setOwn(e.target.checked)} /><span>2. This is my own voice, recorded by me.</span></label>
        <Field label="3. Type this statement exactly"><p className="mb-1 rounded-[8px] bg-[var(--color-bg-secondary)] p-2 italic">{st.data?.statement}</p><Input value={stmt} onChange={(e) => setStmt(e.target.value)} /></Field>
        <div><Button size="sm" variant="primary" onClick={submit}>Record consent</Button></div>
        {msg && <p className="rounded-[12px] bg-[var(--color-bg-secondary)] p-3">{msg}</p>}
        {err !== undefined && <ErrorBox error={err} />}
        <ul className="grid gap-1.5">{(st.data?.consents ?? []).map((c) => <li key={c.id} className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-1.5">
          <span>Voice sample · {c.seconds}s · {c.status}</span><span className="flex gap-1.5">{st.data?.live && c.status !== "revoked" && <Button size="sm" onClick={() => act(c.id, "create")}>Create voice</Button>}{c.status !== "revoked" && <Button size="sm" variant="ghost" onClick={() => act(c.id, "revoke")}>Revoke and delete</Button>}</span></li>)}</ul>
      </div>
    </Card>
  );
}
