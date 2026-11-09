import * as React from "react";
import { Hand, Mic, PhoneCall, PhoneOff, Square, X } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { Badge, Button, Card, CardHeader, ErrorBox, useAsync } from "@/components/ui";
import { Tabs } from "@/components/form";
import { cn } from "@/lib/utils";

/** Package 40: push-to-talk audio calls (api_audio.py). The microphone is captured with getUserMedia + Web Audio, encoded here as
 *  16 kHz mono 16-bit PCM WAV (no extra packages) and uploaded in segments; the reply is a WAV fetched by URL and played.
 *  Honesty: the capability panel shows the three evidence levels separately (test fixture / local engine / real microphone). */

interface Caps {
  audio_controlled_test: string; audio_local_engine: string; audio_real_device: string; grok_voice_embedding: string; realtime_call: string;
  text: Record<string, string>;
  engine_in_use: { name: string; label: string; controlled: boolean; voices: string[] } | null;
  limits: { format: string; max_segment_bytes: number; max_turn_s: number; min_turn_s: number; retention_hours: number; caller_audio: string };
  consent_statement: string;
}
interface Turn { id: string; n: number; kind: string; state: string; heard?: string; speak?: string; label?: string; error?: string; has_audio: boolean; audio_s: number; reply_s: number }
interface Session { session_id: string; state: string; error?: string; ended_reason?: string; engine: string; engine_label: string; controlled_fixture: boolean;
  voice: string; current_turn?: string; turns: Turn[]; quota: { used_min: number; quota_min: number; left_min: number } }

const RATE = 16000;
const SEGMENT_S = 25;            // under the server's per-segment cap
const BASE = "/api/voice/audio";
const STATE_TEXT: Record<string, string> = {
  listening: "Listening: hold the button and speak", recognising: "Recognising what you said…", thinking: "Thinking…", speaking: "Speaking",
  interrupted: "Interrupted: hold the button to speak again", canceled: "Canceled", ended: "Call ended", failed: "That turn failed: try again or type it",
};
const TONE: Record<string, "ok" | "warn" | "bad" | "neutral"> = { listening: "ok", speaking: "ok", recognising: "neutral", thinking: "neutral", interrupted: "warn", failed: "bad", canceled: "warn", ended: "neutral" };

/** Float32 samples at `from` Hz -> Int16 PCM at 16 kHz (linear interpolation; an averaging pass first when downsampling). */
export function toPcm16(input: Float32Array, from: number): Int16Array {
  const ratio = from / RATE; const n = Math.floor(input.length / ratio); const out = new Int16Array(n);
  for (let i = 0; i < n; i++) {
    const pos = i * ratio; const i0 = Math.floor(pos); const frac = pos - i0;
    let s: number;
    if (ratio >= 2) { const end = Math.min(input.length, Math.floor(pos + ratio)); let acc = 0; let c = 0; for (let k = i0; k < end; k++) { acc += input[k]; c++; } s = c ? acc / c : 0; }
    else { const a = input[i0] ?? 0; const b = input[i0 + 1] ?? a; s = a + (b - a) * frac; }
    out[i] = Math.max(-32768, Math.min(32767, Math.round(s * 32767)));
  }
  return out;
}
export function wavBlob(pcm: Int16Array): Blob {
  const buf = new ArrayBuffer(44 + pcm.length * 2); const v = new DataView(buf);
  const w = (o: number, s: string) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
  w(0, "RIFF"); v.setUint32(4, 36 + pcm.length * 2, true); w(8, "WAVE"); w(12, "fmt "); v.setUint32(16, 16, true); v.setUint16(20, 1, true);
  v.setUint16(22, 1, true); v.setUint32(24, RATE, true); v.setUint32(28, RATE * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
  w(36, "data"); v.setUint32(40, pcm.length * 2, true);
  for (let i = 0; i < pcm.length; i++) v.setInt16(44 + i * 2, pcm[i], true);
  return new Blob([buf], { type: "audio/wav" });
}

class Recorder {
  private ctx?: AudioContext; private stream?: MediaStream; private node?: ScriptProcessorNode; private src?: MediaStreamAudioSourceNode; private chunks: Float32Array[] = [];
  async start() {
    this.stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
    this.ctx = new AudioContext(); this.src = this.ctx.createMediaStreamSource(this.stream);
    this.node = this.ctx.createScriptProcessor(4096, 1, 1); this.chunks = [];
    this.node.onaudioprocess = (e) => { this.chunks.push(new Float32Array(e.inputBuffer.getChannelData(0))); };
    this.src.connect(this.node); this.node.connect(this.ctx.destination);
  }
  async stop(): Promise<Int16Array> {
    const rate = this.ctx?.sampleRate ?? RATE;
    this.node?.disconnect(); this.src?.disconnect(); this.stream?.getTracks().forEach((t) => t.stop()); await this.ctx?.close().catch(() => undefined);
    const len = this.chunks.reduce((a, c) => a + c.length, 0); const all = new Float32Array(len); let o = 0;
    for (const c of this.chunks) { all.set(c, o); o += c.length; }
    this.chunks = [];
    return toPcm16(all, rate);
  }
}

async function upload(sid: string, blob: Blob, seq: number, final: boolean): Promise<{ turn_id?: string; state: string }> {
  const r = await fetch(`${BASE}/sessions/${sid}/segments?final=${final ? 1 : 0}&seq=${seq}`, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "audio/wav" }, body: blob });
  if (!r.ok) { let msg = r.statusText; try { const j = await r.json(); if (typeof j?.detail === "string") msg = j.detail; } catch { /* not json */ } throw new ApiError(r.status, msg); }
  return r.json();
}

export default function VoiceAudio({ modes }: { modes: Record<string, string> }) {
  const caps = useAsync(() => api<Caps>(`${BASE}/capabilities`), []);
  const [mode, setMode] = React.useState("coach"); const [agree, setAgree] = React.useState(false);
  const [s, setS] = React.useState<Session>(); const [err, setErr] = React.useState<unknown>(); const [rec, setRec] = React.useState(false);
  const recorder = React.useRef<Recorder>(); const audio = React.useRef<HTMLAudioElement | null>(null); const playedRef = React.useRef<Set<string>>(new Set());
  const [playing, setPlaying] = React.useState<string>();
  const c = caps.data; const engine = c?.engine_in_use;
  const sid = s?.session_id; const live = !!s && !["canceled", "ended"].includes(s.state);

  const refresh = React.useCallback(async () => { if (!sid) return; try { setS(await api<Session>(`${BASE}/sessions/${sid}`)); } catch (e) { setErr(e); } }, [sid]);
  // poll while the server is working on a turn
  React.useEffect(() => {
    if (!sid || !s || !["recognising", "thinking", "speaking"].includes(s.state)) return;
    const cur = s.turns.find((t) => t.id === s.current_turn);
    if (s.state === "speaking" && cur?.state === "ready") return;
    const t = window.setTimeout(refresh, 350); return () => window.clearTimeout(t);
  }, [sid, s, refresh]);
  const stopPlayback = () => { if (audio.current) { audio.current.pause(); audio.current.src = ""; } setPlaying(undefined); };
  // play a reply as soon as it is ready
  React.useEffect(() => {
    if (!sid || !s) return;
    const t = s.turns.find((x) => x.id === s.current_turn);
    if (!t || t.state !== "ready" || !t.has_audio || playedRef.current.has(t.id)) return;
    playedRef.current.add(t.id);
    const a = audio.current ?? new Audio(); audio.current = a;
    a.src = `${BASE}/sessions/${sid}/turns/${t.id}/audio`; setPlaying(t.id);
    a.onended = async () => { setPlaying(undefined); try { setS(await api<Session>(`${BASE}/sessions/${sid}/turns/${t.id}/played`, {})); } catch (e) { setErr(e); } };
    a.onerror = () => { setPlaying(undefined); setErr(new Error("Couldn't play the reply audio. The text is shown instead.")); };
    a.play().catch(() => { setPlaying(undefined); setErr(new Error("The browser blocked playback. Press play on the reply or read the text.")); });
  }, [sid, s]);
  React.useEffect(() => () => stopPlayback(), []);

  const start = async () => {
    setErr(undefined); playedRef.current = new Set();
    try {
      const k = await api<{ id: number }>(`${BASE}/consent`, { statement: c?.consent_statement ?? "" });
      setS(await api<Session>(`${BASE}/sessions`, { consent_id: k.id, mode }));
    } catch (e) { setErr(e); }
  };
  const talkDown = async () => {
    if (!sid || rec) return;
    setErr(undefined);
    if (playing || (s && ["recognising", "thinking", "speaking"].includes(s.state))) {   // barge-in: stop the reply now; the upload also tells the server
      stopPlayback(); api<Session>(`${BASE}/sessions/${sid}/interrupt`, {}).then(setS).catch(() => undefined);
    }
    try { const r = new Recorder(); await r.start(); recorder.current = r; setRec(true); }
    catch (e) { setErr(new Error(`Microphone: ${e instanceof Error ? e.message : String(e)}. Allow the microphone, or type instead.`)); }
  };
  const talkUp = async () => {
    const r = recorder.current; if (!r || !sid) return;
    recorder.current = undefined; setRec(false);
    try {
      const pcm = await r.stop();
      if (pcm.length < RATE * (c?.limits.min_turn_s ?? 0.25)) { setErr(new Error("That was too short: hold the button while you speak.")); return; }
      const per = RATE * SEGMENT_S; const n = Math.ceil(pcm.length / per);
      for (let i = 0; i < n; i++) await upload(sid, wavBlob(pcm.subarray(i * per, Math.min(pcm.length, (i + 1) * per))), i, i === n - 1);
      await refresh();
    } catch (e) { setErr(e); await refresh(); }
  };
  const act = async (a: "interrupt" | "end" | "cancel") => {
    if (!sid) return; stopPlayback(); setErr(undefined);
    try { setS(await api<Session>(`${BASE}/sessions/${sid}/${a}`, {})); } catch (e) { setErr(e); }
  };

  return (
    <Card className="flex min-h-[540px] flex-col">
      <CardHeader title="Talk with audio (push-to-talk)" subtitle="Hold the button, speak, let go. Your speech is recognised on this server, the coach answers, and the reply is read in a stock system voice." />
      {caps.error !== undefined && <ErrorBox error={caps.error} />}
      {c && <ul className="mb-3 grid gap-1.5 text-[12.5px]" aria-label="What this audio mode can and can't do">
        <li className="flex flex-wrap items-center gap-2"><Badge tone="neutral">Controlled test: {c.audio_controlled_test.replace("_", " ")}</Badge><span className="text-muted-foreground">{c.text.audio_controlled_test}</span></li>
        <li className="flex flex-wrap items-center gap-2"><Badge tone={c.audio_local_engine === "available" ? "ok" : "warn"}>Local engine: {c.audio_local_engine}</Badge><span className="text-muted-foreground">{c.text.audio_local_engine}</span></li>
        <li className="flex flex-wrap items-center gap-2"><Badge tone="warn">Real microphone: not verified</Badge><span className="text-muted-foreground">{c.text.audio_real_device}</span></li>
        <li className="text-muted-foreground">{c.text.grok_voice_embedding} {c.text.realtime_call} Caller audio is {c.limits.caller_audio}; reply audio is deleted when the call ends (at most {c.limits.retention_hours} h).</li>
        {engine?.controlled && <li><Badge tone="warn">This server is running the TEST FIXTURE engine: replies are a tone, not speech.</Badge></li>}
      </ul>}
      {c && !engine && <p className="rounded-[12px] border border-dashed border-rule px-4 py-6 text-[13px] text-muted-foreground">Audio calls aren't available on this server: there is no local speech engine here. Use "Talk to it (browser)" and type instead.</p>}
      {c && engine && !live && <div className="grid gap-3">
        <Tabs value={mode} onChange={setMode} items={Object.keys(modes).map((k) => [k, k === "setter" ? "Appointment setter" : "Student coach"] as [string, string])} />
        <label className="flex items-start gap-2 border-l-2 border-rule py-2 pl-4 text-[13px]"><input type="checkbox" className="mt-0.5" checked={agree} onChange={(e) => setAgree(e.target.checked)} />
          <span>{c.consent_statement}</span></label>
        <div><Button variant="primary" size="sm" onClick={start} disabled={!agree}><PhoneCall size={14} />Start the audio call</Button></div>
        {s && <p className="rounded-[12px] bg-[var(--color-bg-secondary)] p-3 text-[13px]">{STATE_TEXT[s.state]}{s.ended_reason ? ` (${s.ended_reason})` : ""}.</p>}
      </div>}
      {s && live && <>
        <div className="mb-2 flex flex-wrap items-center gap-2 text-[12.5px]" aria-live="polite">
          <Badge tone={TONE[s.state] ?? "neutral"}>{rec ? "Recording…" : STATE_TEXT[s.state] ?? s.state}</Badge>
          <span className="text-muted-foreground">Voice: {s.voice} · {s.quota.left_min} min left this month</span>
          {s.error && s.state === "failed" && <span className="text-bad">{s.error}</span>}
        </div>
        <ol className="grid flex-1 content-start gap-2">
          {s.turns.flatMap((t) => [
            t.heard ? <li key={t.id + "c"} className="max-w-[70ch] justify-self-end rounded-[14px] bg-[var(--color-bg-secondary)] px-3.5 py-2.5 text-[13px]"><p>{t.heard}</p><p className="mt-1 text-[11px] text-muted-foreground">You (as recognised) · {t.audio_s}s</p></li> : null,
            t.speak ? <li key={t.id + "a"} className={cn("max-w-[70ch] rounded-[14px] bg-card px-3.5 py-2.5 text-[13px]", t.state === "interrupted" && "opacity-60")}>
              <p>{t.speak}</p>
              <p className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-muted-foreground">Agent{t.label && <span>· {t.label}</span>}<Badge tone={t.state === "failed" ? "bad" : t.state === "interrupted" ? "warn" : "neutral"}>{playing === t.id ? "playing" : t.state}</Badge></p>
            </li> : t.state === "failed" ? <li key={t.id + "f"} className="text-[12px] text-bad">{t.error}</li> : null,
          ])}
        </ol>
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <Button type="button" variant={rec ? "primary" : "default"} aria-pressed={rec} aria-label="Push to talk: hold while you speak"
            onPointerDown={(e) => { e.preventDefault(); void talkDown(); }} onPointerUp={() => void talkUp()} onPointerLeave={() => { if (rec) void talkUp(); }}
            onKeyDown={(e) => { if ((e.key === " " || e.key === "Enter") && !e.repeat) { e.preventDefault(); void talkDown(); } }}
            onKeyUp={(e) => { if (e.key === " " || e.key === "Enter") { e.preventDefault(); void talkUp(); } }}>
            {rec ? <><Square size={14} />Release to send</> : <><Mic size={14} />Hold to talk</>}
          </Button>
          <Button type="button" size="sm" variant="ghost" onClick={() => act("interrupt")}><Hand size={14} />Stop reply</Button>
          <Button type="button" size="sm" variant="ghost" onClick={() => act("end")}><PhoneOff size={14} />End call</Button>
          <Button type="button" size="sm" variant="danger" onClick={() => act("cancel")}><X size={14} />Cancel and delete audio</Button>
        </div>
        <p className="mt-2 text-[11.5px] text-muted-foreground">Speaking while it talks interrupts the reply. Each turn: up to {c?.limits.max_turn_s ?? 60} s.</p>
      </>}
      {err !== undefined && <div className="mt-3"><ErrorBox error={err} /></div>}
    </Card>
  );
}
