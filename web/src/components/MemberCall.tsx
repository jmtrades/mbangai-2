import * as React from "react";
import { Bot, Camera, CameraOff, Mic, MicOff, PauseCircle, Phone, PhoneOff, PlayCircle, Video } from "lucide-react";
import { api } from "@/lib/api";
import { Badge, Button, Card, CardHeader, ErrorBox, useAsync } from "@/components/ui";
import { Field } from "@/components/form";
import { cn } from "@/lib/utils";
import { toPcm16, wavBlob } from "@/components/VoiceAudio";

/** Package 40 section 9: hands-free voice and video calls with the agent (api_calls.py). Turn-taking with barge-in, not full duplex: the browser
 *  decides when you started and stopped speaking and uploads each utterance through the same audio session as push-to-talk. The camera stays
 *  on this screen: no frame is uploaded, stored or shown to the AI. */
const CALLS = "/api/voice/calls"; const AUDIO = "/api/voice/audio";
const RATE_MAX_S = 30;              // one upload stays under the server's per-segment cap
const END_SILENCE_MS = 800; const START_MS = 200; const PRE_ROLL_MS = 300; const MIN_S = 0.3;

interface Caps {
  voice_call: boolean; video_call: boolean; engine: { name: string; label: string; controlled: boolean } | null; video_consent_statement: string;
  text: { mode: string; video: string; tools: string; no_phone: string };
}
interface AudioCaps { consent_statement: string }
interface Call {
  id: string; kind: "voice" | "video"; state: string; session_id: string | null; muted: boolean; camera_on: boolean; capture_paused: boolean; pause_reason: string | null;
  reconnects: number; end_reason: string | null; latency: { turn: number; stt_ms?: number; model_ms?: number; tts_ms?: number; total_ms?: number }[];
}
interface Turn { id: string; state: string; heard?: string; speak?: string; has_audio: boolean; kind: string; error?: string }
interface Session { session_id: string; state: string; current_turn?: string; turns: Turn[]; error?: string }

const LABEL: Record<string, string> = {
  ringing: "Connecting", answered: "On the call", reconnecting: "Reconnecting", declined: "Canceled", missed: "Not answered", busy: "You already have a call open",
  failed: "Couldn't connect", ended: "Call ended",
};
const LIVE = ["ringing", "answered", "reconnecting"];

/** Listens to the microphone and hands over one utterance at a time. Frames are dropped while `hold()` says so (muted or paused). */
class HandsFree {
  private ctx?: AudioContext; private node?: ScriptProcessorNode; private src?: MediaStreamAudioSourceNode;
  private pre: Float32Array[] = []; private cur: Float32Array[] = []; private speaking = false; private loudMs = 0; private quietMs = 0; private floor = 0.005;
  constructor(private stream: MediaStream, private hold: () => boolean, private replying: () => boolean, private onStart: () => void, private onUtterance: (pcm: Int16Array) => void) {}
  start() {
    this.ctx = new AudioContext(); this.src = this.ctx.createMediaStreamSource(this.stream);
    this.node = this.ctx.createScriptProcessor(2048, 1, 1);
    const rate = this.ctx.sampleRate; const frameMs = (2048 / rate) * 1000; const preFrames = Math.ceil(PRE_ROLL_MS / frameMs);
    this.node.onaudioprocess = (e) => {
      if (this.hold()) { this.pre = []; this.cur = []; this.speaking = false; this.loudMs = 0; return; }
      const f = new Float32Array(e.inputBuffer.getChannelData(0));
      let sum = 0; for (let i = 0; i < f.length; i++) sum += f[i] * f[i];
      const rms = Math.sqrt(sum / f.length);
      const threshold = Math.max(0.012, this.floor * 3) * (this.replying() ? 2 : 1);   // higher while the reply plays, so its echo is less likely to count as you
      const loud = rms > threshold;
      if (!this.speaking) {
        this.floor = this.floor * 0.98 + rms * 0.02;
        this.pre.push(f); if (this.pre.length > preFrames) this.pre.shift();
        this.loudMs = loud ? this.loudMs + frameMs : 0;
        if (this.loudMs >= START_MS) { this.speaking = true; this.quietMs = 0; this.cur = this.pre; this.pre = []; this.onStart(); }
        return;
      }
      this.cur.push(f);
      this.quietMs = loud ? 0 : this.quietMs + frameMs;
      const len = this.cur.reduce((a, c) => a + c.length, 0);
      if (this.quietMs >= END_SILENCE_MS || len / rate >= RATE_MAX_S) {
        const all = new Float32Array(len); let o = 0; for (const c of this.cur) { all.set(c, o); o += c.length; }
        this.cur = []; this.speaking = false; this.loudMs = 0;
        this.onUtterance(toPcm16(all, rate));
      }
    };
    this.src.connect(this.node); this.node.connect(this.ctx.destination);
  }
  stop() { this.node?.disconnect(); this.src?.disconnect(); this.ctx?.close().catch(() => undefined); }
}

export default function MemberCall({ modes, inRoom = false }: { modes: Record<string, string>; inRoom?: boolean }) {
  const caps = useAsync(() => api<Caps>(`${CALLS}/capabilities`), []);
  const audioCaps = useAsync(() => api<AudioCaps>(`${AUDIO}/capabilities`), []);
  const [mode] = React.useState(Object.keys(modes)[0] ?? "coach");
  const [agree, setAgree] = React.useState(false); const [agreeCam, setAgreeCam] = React.useState(false);
  const [call, setCall] = React.useState<Call>(); const [s, setS] = React.useState<Session>(); const [err, setErr] = React.useState<unknown>();
  const [playing, setPlaying] = React.useState(false); const [hearing, setHearing] = React.useState(false); const [uploading, setUploading] = React.useState(false);
  const stream = React.useRef<MediaStream>(); const ears = React.useRef<HandsFree>(); const player = React.useRef<HTMLAudioElement | null>(null);
  const video = React.useRef<HTMLVideoElement | null>(null); const played = React.useRef<Set<string>>(new Set()); const latest = React.useRef<Call>();
  const playingRef = React.useRef(false);
  const epoch = React.useRef(0);
  const opening = React.useRef(false);
  const [starting, setStarting] = React.useState(false);
  const [changing, setChanging] = React.useState(false);
  const transition = React.useRef(0);
  latest.current = call;
  const c = caps.data; const live = !!call && LIVE.includes(call.state); const sid = call?.session_id;

  const stopPlayback = () => { const a = player.current; if (a) { a.pause(); a.src = ""; } playingRef.current = false; setPlaying(false); };
  const release = React.useCallback(() => {
    ears.current?.stop(); ears.current = undefined;
    stream.current?.getTracks().forEach((t) => t.stop()); stream.current = undefined;
    if (video.current) video.current.srcObject = null;
    stopPlayback(); setHearing(false);
  }, []);
  React.useEffect(() => {
    const close = () => {
      epoch.current++;
      const open = latest.current;
      if (open && LIVE.includes(open.state)) {
        fetch(`${CALLS}/${open.id}/leave`, { method: "POST", credentials: "same-origin", keepalive: true }).catch(() => undefined);
      }
      release();
    };
    const restored = (e: PageTransitionEvent) => { if (e.persisted) window.location.reload(); };
    window.addEventListener("pagehide", close);
    window.addEventListener("pageshow", restored);
    return () => {
      window.removeEventListener("pagehide", close);
      window.removeEventListener("pageshow", restored);
      close();
    };
  }, [release]);

  // device tracks follow the call: paused or camera off stops the camera for real, it doesn't just hide the picture
  React.useEffect(() => {
    if (!call) return;
    if (!LIVE.includes(call.state)) { release(); return; }
    const active = call.state === "answered" && !call.capture_paused;
    stream.current?.getVideoTracks().forEach((t) => { t.enabled = active && call.camera_on; });
    stream.current?.getAudioTracks().forEach((t) => { t.enabled = active && !call.muted; });
    if (!active) stopPlayback();
    if (!active || call.muted) setHearing(false);
  }, [call, release]);

  // heartbeat, and reconnect when the server marked the call as gone
  React.useEffect(() => {
    if (!call || !["answered", "reconnecting"].includes(call.state)) return;
    const session = epoch.current;
    let stopped = false;
    let running = false;
    const beat = async () => {
      if (running || changing || epoch.current !== session) return;
      const revision = transition.current;
      running = true;
      const same = () => !stopped && session === epoch.current && revision === transition.current;
      try {
        const r = await api<Call>(`${CALLS}/${call.id}/${call.state === "reconnecting" ? "reconnect" : "heartbeat"}`, {});
        if (same()) setCall(r);
      } catch {
        if (same()) setCall((x) => (x && LIVE.includes(x.state) ? { ...x, state: "reconnecting" } : x));
      } finally { running = false; }
    };
    const t = window.setInterval(beat, call.state === "reconnecting" ? 2000 : 5000);
    return () => { stopped = true; window.clearInterval(t); };
  }, [call?.id, call?.state, changing]);

  // turn status
  React.useEffect(() => {
    if (!sid || !live) return;
    let stop = false;
    const tick = async () => {
      try { const st = await api<Session>(`${AUDIO}/sessions/${sid}`); if (!stop) setS(st); } catch { /* the heartbeat reports a lost connection */ }
      if (!stop) window.setTimeout(tick, 500);
    };
    tick(); return () => { stop = true; };
  }, [sid, live]);

  // play a reply when it is ready
  React.useEffect(() => {
    if (!sid || !s || call?.state !== "answered" || call.capture_paused) return;
    const t = s.turns.find((x) => x.id === s.current_turn);
    if (!t || t.state !== "ready" || !t.has_audio || played.current.has(t.id)) return;
    played.current.add(t.id);
    const a = player.current ?? new Audio(); player.current = a;
    a.src = `${AUDIO}/sessions/${sid}/turns/${t.id}/audio`; playingRef.current = true; setPlaying(true);
    a.onended = () => { playingRef.current = false; setPlaying(false); api<Session>(`${AUDIO}/sessions/${sid}/turns/${t.id}/played`, {}).then(setS).catch(() => undefined); };
    a.onerror = () => { playingRef.current = false; setPlaying(false); setErr(new Error("Couldn't play the reply. The text is shown instead.")); };
    a.play().catch(() => { playingRef.current = false; setPlaying(false); setErr(new Error("The browser blocked playback. The text is shown instead.")); });
  }, [sid, s, call?.state, call?.capture_paused]);

  const send = async (pcm: Int16Array) => {
    const open = latest.current;
    if (!open?.session_id || open.state !== "answered" || open.muted || open.capture_paused) return;
    setHearing(false);
    if (pcm.length < 16000 * MIN_S) return;             // a cough or a door: not a turn, and any reply already stopped stays stopped
    setUploading(true);
    try {
      const r = await fetch(`${AUDIO}/sessions/${open.session_id}/segments?final=1&seq=0`, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "audio/wav" }, body: wavBlob(pcm) });
      if (!r.ok) { const j = await r.json().catch(() => ({})); setErr(new Error(j.detail || "That turn couldn't be sent.")); }
    } catch { setErr(new Error("That turn couldn't be sent: check your connection.")); }
    setUploading(false);
  };

  const begin = async (kind: "voice" | "video") => {
    setErr(undefined); setS(undefined); played.current = new Set();
    if (!navigator.mediaDevices?.getUserMedia || !window.AudioContext) { setErr(new Error("This browser can't run a call. Type instead.")); return; }
    if (opening.current) return;
    opening.current = true;
    setStarting(true);
    const session = ++epoch.current;
    const stale = () => session !== epoch.current;
    let open: Call | undefined;
    try {
      const k = await api<{ id: number }>(`${AUDIO}/consent`, { statement: audioCaps.data?.consent_statement ?? "" });
      if (stale()) return;
      open = await api<Call>(CALLS, { kind, mode, consent_id: k.id, ...(kind === "video" ? { video_statement: c?.video_consent_statement } : {}) });
      if (stale()) {
        if (open.state === "ringing") await api(`${CALLS}/${open.id}/leave`, {}).catch(() => undefined);
        return;
      }
      setCall(open);
      if (open.state !== "ringing") return;
      let media: MediaStream;
      try {
        media = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true }, video: kind === "video" });
      } catch (e) {
        if (stale()) return;
        const name = e instanceof DOMException ? e.name : "";
        const reason = name === "NotAllowedError" ? (kind === "video" ? "camera_denied" : "microphone_denied") : name === "NotFoundError" ? "no_device" : "device_error";
        const failed = await api<Call>(`${CALLS}/${open.id}/fail`, { reason });
        if (!stale()) setCall(failed);
        return;
      }
      if (stale()) {
        media.getTracks().forEach(track => track.stop());
        return;
      }
      if (!media.getAudioTracks().some(t => t.readyState === "live") ||
          (kind === "video" && !media.getVideoTracks().some(t => t.readyState === "live"))) {
        media.getTracks().forEach(track => track.stop());
        const failed = await api<Call>(`${CALLS}/${open.id}/fail`, { reason: "no_device" });
        if (!stale()) setCall(failed);
        return;
      }
      media.getTracks().forEach(track => { track.enabled = false; });
      stream.current = media;
      media.getTracks().forEach((t) => { t.onended = () => { const x = latest.current; if (!stale() && x && LIVE.includes(x.state)) {
        // Invalidate a pending answer/heartbeat even if the connection to the server was also lost.
        const lost = ++epoch.current;
        opening.current = false;
        release(); setStarting(false); setChanging(false); setCall(undefined);
        setErr(new Error("A call device disconnected. Check your microphone and camera before calling again."));
        api<Call>(`${CALLS}/${x.id}/fail`, { reason: "device_error" }).then(v => { if (lost === epoch.current) setCall(v); }).catch(() => undefined);
      } }; });
      if (kind === "video" && video.current) { video.current.srcObject = media; video.current.play().catch(() => undefined); }
      const answered = await api<Call>(`${CALLS}/${open.id}/answer`, {});
      if (stale()) return;
      setCall(answered);
      if (answered.state !== "answered" || !answered.session_id) { release(); return; }
      const h = new HandsFree(media, () => { const x = latest.current; return !x || x.muted || x.capture_paused || x.state !== "answered"; }, () => playingRef.current,
        () => { stopPlayback(); setHearing(true); }, send);
      ears.current = h; h.start();
    } catch (e) {
      if (stale()) return;
      setErr(e); release();
      if (open) {
        const failed = await api<Call>(`${CALLS}/${open.id}/fail`, { reason: "device_error" }).catch(() => undefined);
        if (!stale()) setCall(failed);
      }
    } finally {
      if (!stale()) { opening.current = false; setStarting(false); }
    }
  };
  const act = async (path: string, body: { on?: boolean; reason?: string } = {}) => {
    if (!call || changing) return;
    const session = epoch.current;
    transition.current++;
    setChanging(true);
    // A slow or failed request must not leave a track transmitting.
    if (path === "pause" || (path === "mute" && body.on))
      stream.current?.getAudioTracks().forEach(t => { t.enabled = false; });
    if (path === "pause" || (path === "camera" && !body.on))
      stream.current?.getVideoTracks().forEach(t => { t.enabled = false; });
    if (path === "pause") stopPlayback();
    try {
      const next = await api<Call>(`${CALLS}/${call.id}/${path}`, body);
      if (session === epoch.current) { setCall(next); setErr(undefined); }
    } catch (e) {
      if (session === epoch.current) {
        release();
        epoch.current++;
        setChanging(false);
        setErr(e);
        setCall(undefined);
        api(`${CALLS}/${call.id}/leave`, {}).catch(() => undefined);
      }
    } finally { if (session === epoch.current) setChanging(false); }
  };
  const hangUp = async () => {
    if (!call) return;
    const session = ++epoch.current;
    opening.current = false;
    setChanging(false); setStarting(false); release();
    setCall({ ...call, state: "ended", session_id: null, camera_on: false });
    try {
      const closed = await api<Call>(`${CALLS}/${call.id}/leave`, {});
      if (session === epoch.current) setCall(closed);
    } catch { if (session === epoch.current) setErr(new Error("Your devices are off. We couldn't confirm the call ended on the server.")); }
  };

  const last = call?.latency?.[call.latency.length - 1];
  const turns = (s?.turns ?? []).slice(-6);
  return (
    <Card>
      <CardHeader title="Call the agent" subtitle="A hands-free conversation. You're talking to an AI, not a person." />
      <div className="space-y-3 p-4 pt-0">
        {c && <p className="text-[12.5px] text-muted-foreground">{c.text.mode} {c.text.tools} {c.text.no_phone}</p>}
        {c?.engine?.controlled && <Badge tone="warn">Test engine: the voice is a tone, not speech</Badge>}
        {c && !c.voice_call && <p data-testid="call-coming-soon" className="rounded-[10px] border border-dashed border-rule px-3 py-2 text-[13px] text-muted-foreground">Live calls inside this screen aren't switched on yet. For a video call or a voice-only call with the AI avatar, open <a className="underline" href="/video-call">Voice and video calls</a>. Or type to the agent under “Talk to it”.</p>}
        {!!(caps.error || audioCaps.error) && <>
          <ErrorBox error={caps.error || audioCaps.error} />
          <Button size="sm" onClick={() => { caps.reload(); audioCaps.reload(); }}>Check call availability again</Button>
        </>}
        {!!err && <ErrorBox error={err} />}

        {!live && (
          <div className="space-y-2.5">
            {call && <p role="status" className="text-[13px]">{LABEL[call.state] ?? call.state}{call.end_reason ? `: ${call.end_reason}` : ""}</p>}
            {audioCaps.data?.consent_statement && (!inRoom || c?.video_consent_statement) ? <Field label="Before you call">
              <label className="flex items-start gap-2 text-[13px]"><input type="checkbox" className="mt-1" checked={agree} onChange={(e) => setAgree(e.target.checked)} /><span>{audioCaps.data?.consent_statement}</span></label>
              {inRoom && <label className="mt-2 flex items-start gap-2 text-[13px]"><input type="checkbox" className="mt-1" checked={agreeCam} onChange={(e) => setAgreeCam(e.target.checked)} /><span>{c?.video_consent_statement} <span className="text-muted-foreground">(video calls only)</span></span></label>}
            </Field> : !caps.error && !audioCaps.error && <p role="status">Checking call availability…</p>}
            <div className="flex flex-wrap gap-2">
              <Button type="button" disabled={starting || !audioCaps.data?.consent_statement || !agree || !c?.voice_call} onClick={() => begin("voice")}><Phone size={15} />Voice call</Button>
              {inRoom ? <Button type="button" variant="ghost" disabled={starting || !audioCaps.data?.consent_statement || !agree || !agreeCam || !c?.video_consent_statement || !c.video_call} onClick={() => begin("video")}><Video size={15} />Video call</Button>
                : c?.video_call && !starting && <a className="inline-flex min-h-11 items-center gap-2 px-3 text-sm font-medium underline" href="/video-call?mode=local"><Video size={15} />Open video call</a>}
            </div>
          </div>
        )}

        <div className={cn("grid gap-3 sm:grid-cols-2", !(live && call?.kind === "video") && "hidden")}>
          <div className="flex aspect-video flex-col items-center justify-center rounded-[14px] bg-muted text-center">
            <Bot size={34} aria-hidden /><p className="mt-1 text-[13px] font-medium">AI agent</p><p className="text-[11.5px] text-muted-foreground">{playing ? "Speaking" : "This is an AI, not a video of anyone"}</p>
          </div>
          <div className="relative aspect-video overflow-hidden rounded-[14px] bg-black">
            <video ref={video} muted playsInline aria-label="Your camera, shown only on this screen" className={cn("h-full w-full object-cover", !(call?.camera_on && !call?.capture_paused) && "invisible")} />
            {!(call?.camera_on && !call?.capture_paused) && <p className="absolute inset-0 flex items-center justify-center text-[12.5px] text-white">Camera off</p>}
            <p className="absolute bottom-1.5 left-2 text-[11px] text-white">You. Only on this screen</p>
          </div>
        </div>

        {live && call && (
          <div className="space-y-2.5">
            <div role="status" className="flex flex-wrap items-center gap-2 text-[13px]">
              <Badge tone={call.state === "reconnecting" ? "warn" : "ok"}>{LABEL[call.state] ?? call.state}</Badge>
              {call.state === "answered" && !call.muted && !call.capture_paused && <Badge tone="ok">Microphone on</Badge>}
              {call.state === "answered" && call.kind === "video" && call.camera_on && !call.capture_paused && <Badge tone="ok">Camera on</Badge>}
              {call.muted && <Badge tone="neutral">Muted</Badge>}
              {call.capture_paused && <Badge tone="warn">Listening paused{call.pause_reason ? `: ${call.pause_reason}` : ""}</Badge>}
              <span className="text-muted-foreground">{hearing ? "Hearing you…" : uploading ? "Sending…" : playing ? "Speak to interrupt" : s?.state === "thinking" || s?.state === "recognising" ? "Thinking…" : "Your turn"}</span>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button type="button" size="sm" variant="ghost" disabled={changing || call.state !== "answered"} onClick={() => act("mute", { on: !call.muted })}>{call.muted ? <MicOff size={14} /> : <Mic size={14} />}{call.muted ? "Unmute" : "Mute"}</Button>
              {call.kind === "video" && <Button type="button" size="sm" variant="ghost" disabled={changing || call.state !== "answered" || call.capture_paused} onClick={() => act("camera", { on: !call.camera_on })}>{call.camera_on ? <Camera size={14} /> : <CameraOff size={14} />}{call.camera_on ? "Turn camera off" : "Turn camera on"}</Button>}
              <Button type="button" size="sm" variant="ghost" disabled={changing || call.state !== "answered"} onClick={() => act(call.capture_paused ? "resume" : "pause", { reason: "paused by you" })}>{call.capture_paused ? <PlayCircle size={14} /> : <PauseCircle size={14} />}{call.capture_paused ? "Resume listening" : "Pause listening"}</Button>
              <Button type="button" size="sm" onClick={hangUp}><PhoneOff size={14} />Hang up</Button>
              <AskAgent callId={call.id} disabled={call.state !== "answered" || call.capture_paused} note={c?.text?.tools} />
            </div>
            <p className="text-[11.5px] text-muted-foreground">Your words are transcribed and the transcript is saved. Audio isn't kept after it's transcribed, and video never leaves this screen. Pause listening before you say or show a password, code or card number.</p>
            {last && <p className="text-[11.5px] text-muted-foreground">Last turn: {last.total_ms} ms (speech to text {last.stt_ms} ms, answer {last.model_ms} ms, text to speech {last.tts_ms} ms)</p>}
            {turns.length > 0 && (
              <ul aria-live="polite" className="space-y-1.5 text-[13px]">
                {turns.map((t) => (
                  <li key={t.id} className={cn(t.state === "interrupted" && "opacity-60")}>
                    {t.heard && <p><b>You:</b> {t.heard}</p>}
                    {t.speak && <p><b>Agent:</b> {t.speak}</p>}
                    {t.state === "failed" && t.error && <p className="text-muted-foreground">{t.error}</p>}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </div>
    </Card>
  );
}

function AskAgent({ callId, disabled, note }: { callId: string; disabled?: boolean; note?: string }) {
  const [text, setText] = React.useState("");
  const [said, setSaid] = React.useState("");
  const send = async () => {
    if (!text.trim()) return;
    const r = await api<{ note: string }>(`/api/voice/calls/${callId}/act`, { text }).catch(() => null);
    setSaid(r ? r.note : "That didn't go through. Try again, or ask in your chat.");
    if (r) setText("");
  };
  return (
    <div className="flex w-full flex-col gap-1">
      <div className="flex gap-2">
        <input aria-label="Ask the agent to do something" value={text} disabled={disabled} onChange={(e) => setText(e.target.value)} placeholder="Ask the agent to do something"
          className="min-w-0 flex-1 rounded border bg-transparent px-2 py-1 text-[13px]" />
        <Button type="button" size="sm" variant="ghost" disabled={disabled || !text.trim()} onClick={send}>Do this</Button>
      </div>
      <p className="text-[11.5px] text-muted-foreground" role="status">{said || note}</p>
    </div>
  );
}
