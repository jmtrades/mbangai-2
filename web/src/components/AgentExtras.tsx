import { ErrorBox } from "@/components/ui";
import { useRead } from "@/lib/useRead";
import { ASK_API } from "@/lib/brand";
/* Chat extras: voice (push-to-talk + hands-free conversation, spoken replies in a neutral stock voice), attachments, and the
   page / web-research / memory / suggestion cards. Everything degrades quietly: no mic or no voice service -> the button explains, typing still works. */
import * as React from "react";
import { AudioLines, Link2, FileText, Globe, ImageIcon, Loader2, Mic, MonitorSmartphone, Paperclip, Square, Volume2, VolumeX, X, Brain, ExternalLink, Film } from "lucide-react";
import { api, send } from "@/lib/api";
import { OutOfCredits, type OutButton } from "@/components/out-of-credits";
import { cn } from "@/lib/utils";
import { visibleLabel } from "@/lib/scrub";

const A = `${ASK_API}/agent`;
type Ev = { t: string; [k: string]: unknown };

/* ---------------- speaking replies ---------------- */
let playback: AbortController | null = null;
export function stopSpeaking() {
  playback?.abort();
  playback = null;
  try { speechSynthesis.cancel(); } catch { /* unsupported */ }
}
export async function speak(text: string, onEnd?: () => void, remote = true) {
  stopSpeaking();
  const t = text.trim();
  if (!t) { onEnd?.(); return; }
  const session = new AbortController();
  playback = session;
  const done = () => {
    if (playback !== session || session.signal.aborted) return;
    playback = null;
    onEnd?.();
  };
  let startedFallback = false;
  const fallback = () => {
    if (session.signal.aborted || startedFallback || playback !== session) return;
    startedFallback = true;
    try {
      const u = new SpeechSynthesisUtterance(t.replace(/\[[A-Z]{1,2}\d+\]/g, "").replace(/https?:\/\/\S+/g, "link").replace(/[#*_`>|]/g, " ").slice(0, 1500));
      u.lang = navigator.language || document.documentElement.lang || "en-GB";
      const voices = speechSynthesis.getVoices().filter(v => v.lang.split("-")[0] === u.lang.split("-")[0]);
      const score = (v: SpeechSynthesisVoice) => (v.lang === u.lang ? 4 : 0) + (/natural|premium|enhanced/i.test(v.name) ? 2 : 0) + Number(v.default);
      const best = voices.sort((a,b) => score(b) - score(a))[0];
      if (best) u.voice = best;
      u.rate = 1;
      u.onend = u.onerror = done;
      speechSynthesis.speak(u);
    } catch { done(); }
  };
  if (!remote) { fallback(); return; }
  try {
    const r = await fetch(`${A}/tts`, { method: "POST", signal: session.signal, credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: t }) });
    if (!r.ok) throw new Error(String(r.status));
    const blob = await r.blob();
    if (session.signal.aborted) return;
    const url = URL.createObjectURL(blob);
    const audio = new Audio(url);
    const clear = () => {
      audio.onended = audio.onerror = null;
      audio.pause();
      URL.revokeObjectURL(url);
      session.signal.removeEventListener("abort", clear);
    };
    session.signal.addEventListener("abort", clear, { once: true });
    audio.onended = () => { clear(); done(); };
    audio.onerror = () => { clear(); fallback(); };
    try { await audio.play(); } catch { clear(); fallback(); }
  } catch { fallback(); }
}
export function useSpeaker() {
  const [on, setOn] = React.useState(() => localStorage.getItem("agent.speak") === "1");
  const set = (v: boolean) => { setOn(v); localStorage.setItem("agent.speak", v ? "1" : "0"); if (!v) stopSpeaking(); };
  return [on, set] as const;
}
export function SpeakerToggle({ on, set }: { on: boolean; set: (v: boolean) => void }) {
  return (
    <button type="button" onClick={() => set(!on)} aria-pressed={on} title={on ? "Reading replies aloud (tap to mute)" : "Read replies aloud"}
      className={cn("inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[12.5px] transition", on ? "bg-signal/10 text-signal" : "text-muted-foreground hover:bg-muted hover:text-foreground")}>
      {on ? <Volume2 size={14} /> : <VolumeX size={14} />}<span className="hidden sm:inline">{on ? "Voice on" : "Voice off"}</span>
    </button>
  );
}

/* ---------------- listening ---------------- */
type MicState = "idle" | "listening" | "heard" | "transcribing" | "unsupported" | "denied" | "error";
const pickMime = () => {
  const M = (window as unknown as { MediaRecorder?: typeof MediaRecorder }).MediaRecorder;
  if (!M) return null;
  for (const t of ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"]) if (M.isTypeSupported?.(t)) return t;
  return "";
};
/** Record from the mic and transcribe on the server. `auto` = hands-free: stop by itself after ~1.3s of silence once you've spoken. */
export function useMic(onText: (t: string, auto: boolean) => void) {
  const [state, setState] = React.useState<MicState>(() => (typeof navigator !== "undefined" && typeof navigator.mediaDevices?.getUserMedia === "function" && pickMime() !== null ? "idle" : "unsupported"));
  const [level, setLevel] = React.useState(0);
  const pending = React.useRef<AbortController | null>(null);
  const [msg, setMsg] = React.useState<string | null>(null);
  const r = React.useRef<{ rec?: MediaRecorder; stream?: MediaStream; ctx?: AudioContext; raf?: number; auto?: boolean; chunks: Blob[]; spoke?: boolean; quietSince?: number; t0?: number; cancelled?: boolean }>({ chunks: [] });
  const cleanup = () => {
    const x = r.current; if (x.raf) cancelAnimationFrame(x.raf);
    x.stream?.getTracks().forEach((t) => t.stop()); try { x.ctx?.close(); } catch { /* */ }
    r.current = { chunks: [] }; setLevel(0);
  };
  const stop = React.useCallback((cancel = false) => {
    const x = r.current;
    if (cancel) { x.cancelled = true; pending.current?.abort(); pending.current = null; }
    if (x.rec && x.rec.state !== "inactive") x.rec.stop();
    if (cancel) { cleanup(); setState(s => s === "listening" || s === "transcribing" ? "idle" : s); }
  }, []);
  const start = React.useCallback(async (auto = false) => {
    if (pending.current || r.current.rec) return;
    setMsg(null); stopSpeaking();
    if (state === "unsupported") { setMsg("This browser can't record audio here. Type instead, or open the app in Chrome or Safari."); return; }
    const session = new AbortController();
    pending.current = session;
    const finish = () => { if (pending.current === session) pending.current = null; };
    let stream: MediaStream;
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } }); }
    catch { finish(); if (session.signal.aborted) return; setState("denied"); setMsg("Mic access is blocked. Allow the microphone for this site in your browser settings, then tap the mic again."); return; }
    if (session.signal.aborted) { stream.getTracks().forEach(t => t.stop()); return; }
    const mime = pickMime() || undefined;
    let rec: MediaRecorder;
    try { rec = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined); }
    catch { finish(); stream.getTracks().forEach(t => t.stop()); setMsg("Couldn’t start recording. Check your microphone."); return; }
    const x = r.current = { rec, stream, auto, chunks: [] as Blob[], t0: Date.now() } as typeof r.current;
    rec.ondataavailable = (e) => { if (e.data.size) x.chunks.push(e.data); };
    rec.onstop = async () => {
      const blob = new Blob(x.chunks, { type: rec.mimeType || mime || "audio/webm" }); const cancelled = x.cancelled; const wasAuto = !!x.auto;
      if (session.signal.aborted) return;
      cleanup();
      if (cancelled || blob.size < 800) { finish(); setState("idle"); if (!cancelled && !wasAuto) setMsg("Didn't catch that. Tap the mic, speak clearly for a second, then tap again."); return; }
      setState("transcribing");
      try {
        const res = await fetch(`${A}/stt`, { method: "POST", credentials: "same-origin", signal: session.signal, headers: { "Content-Type": blob.type || "audio/webm" }, body: blob });
        const j = await res.json().catch(() => ({}));
        if (session.signal.aborted) return;
        if (!res.ok) throw new Error(typeof j.detail === "string" ? j.detail : "Voice typing hit a snag. Try again, or type it.");
        setState("idle");
        const t = String(j.text ?? "").trim();
        if (t) onText(t, wasAuto); else setMsg("I didn't hear any words there. Try again.");
      } catch (e) { if (!session.signal.aborted) { setState("idle"); setMsg(e instanceof Error ? e.message : "Voice typing hit a snag."); } } finally { finish(); }
    };
    // level meter + silence detection
    try {
      const ctx = new (window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext)(); x.ctx = ctx;
      const an = ctx.createAnalyser(); an.fftSize = 1024; ctx.createMediaStreamSource(stream).connect(an);
      const buf = new Uint8Array(an.fftSize);
      const tick = () => {
        an.getByteTimeDomainData(buf); let s = 0; for (const v of buf) s += (v - 128) * (v - 128);
        const rms = Math.sqrt(s / buf.length) / 128; setLevel(Math.min(1, rms * 6));
        const now = Date.now();
        if (rms > 0.028) { x.spoke = true; x.quietSince = undefined; } else if (x.spoke) x.quietSince = x.quietSince ?? now;
        if (x.auto && x.spoke && x.quietSince && now - x.quietSince > 2000) { rec.stop(); return; }
        if (x.auto && !x.spoke && now - (x.t0 ?? now) > 12000) { x.cancelled = true; rec.stop(); return; }   // nobody spoke: stop listening quietly
        if (now - (x.t0 ?? now) > 120000) { rec.stop(); return; }   // 2-minute cap per voice message
        x.raf = requestAnimationFrame(tick);
      };
      x.raf = requestAnimationFrame(tick);
    } catch { /* meter is optional */ }
    try { rec.start(250); setState("listening"); }
    catch { finish(); cleanup(); setState("idle"); setMsg("Recording failed. Check your microphone and try again."); }
  }, [state, onText]);
  React.useEffect(() => () => { pending.current?.abort(); pending.current = null; r.current.cancelled = true; try { r.current.rec?.stop(); } catch { /* */ } cleanup(); }, []);
  return { state, level, msg, setMsg, start, stop, listening: state === "listening", busy: state === "transcribing" };
}

export function MicButton({ mic, handsFree, setHandsFree, disabled }: { mic: ReturnType<typeof useMic>; handsFree: boolean; setHandsFree: (v: boolean) => void; disabled?: boolean }) {
  const down = () => { if (mic.listening) { mic.stop(); return; } if (disabled || mic.busy) return; mic.start(handsFree); };
  return (
    <span className="inline-flex items-center gap-1">
      <button type="button" onClick={down} disabled={disabled && !mic.listening} aria-pressed={mic.listening}
        aria-label={mic.listening ? "Stop and send voice" : mic.busy ? "Transcribing" : "Talk"} title={mic.state === "unsupported" ? "Voice needs Chrome or Safari" : mic.listening ? "Tap to stop" : "Tap to talk"}
        className={cn("relative grid size-9 place-items-center rounded-full transition", mic.listening ? "bg-signal text-[var(--signal-foreground,white)]" : "text-muted-foreground hover:bg-muted hover:text-foreground", mic.state === "unsupported" && "opacity-50")}>
        {mic.listening && <span className="absolute inset-0 rounded-full bg-signal/40" style={{ transform: `scale(${1 + mic.level * 0.6})`, transition: "transform 80ms" }} />}
        <span className="relative">{mic.busy ? <Loader2 size={16} className="animate-spin" /> : mic.listening ? <Square size={13} fill="currentColor" /> : <Mic size={17} />}</span>
      </button>
      <button type="button" onClick={() => { const v = !handsFree; setHandsFree(v); if (v && !mic.listening && !disabled) mic.start(true); if (!v) { mic.stop(true); stopSpeaking(); } }} aria-pressed={handsFree}
        title={handsFree ? "Conversation mode on: I listen, answer out loud, then listen again" : "Conversation mode: talk hands-free"}
        className={cn("inline-flex items-center gap-1 rounded-full px-2 py-1 text-[11.5px] transition", handsFree ? "bg-signal/10 text-signal" : "text-muted-foreground hover:bg-muted")}>
        <AudioLines size={13} /> <span className="hidden sm:inline">{handsFree ? "Talking" : "Talk mode"}</span>
      </button>
    </span>
  );
}

/* ---------------- attachments ---------------- */
export interface Upload { id: string; name: string; ext: string; kind: string; bytes: number; words: number; label?: string; video?: boolean; secs?: number; note?: string; preview?: string | null; excerpt?: string }
type Out = { message?: string; button?: OutButton };
const TOP_UP: OutButton = { label: "Top up credits", page: "/credits" };
type Pending = Upload & { busy?: boolean; err?: string; out?: Out; key: string; pct?: number; source?: string };
type Task = { input: File | string; original: boolean; active?: AbortController; failed?: boolean; done?: boolean };
export const ACCEPT = ".pdf,.docx,.txt,.md,.csv,.json,.vtt,.srt,.html,.htm,.png,.jpg,.jpeg,.webp,.gif,.heic,.heif,.avif,.mp3,.m4a,.aac,.wav,.ogg,.webm,.mp4,.mov,.m4v,.mkv,image/*,video/*,audio/*,application/pdf,text/plain,text/csv,application/vnd.openxmlformats-officedocument.wordprocessingml.document";

export function upload(input: File | string, original: boolean, signal: AbortSignal, progress: (n: number) => void): Promise<Upload> {
  return new Promise((resolve, reject) => {
    const x = new XMLHttpRequest();
    const link = typeof input === "string";
    if (!link) {
      const video = /\.(mp4|mov|m4v|mkv|webm)$/i.test(input.name) || (!input.name.includes(".") && input.type.startsWith("video/"));
      if (input.size > (video ? 1024 : 40) * 1024 * 1024) throw new Error(video ? "Choose a video under 1 GB." : "Choose a file under 40 MB.");
      if (!input.size) throw new Error("This file is empty.");
    }
    x.open("POST", link ? `${A}/uploads/link` : `${A}/uploads?name=${encodeURIComponent(input.name)}${original ? "&original=true" : "&review=true"}`);
    x.withCredentials = true;
    x.setRequestHeader("Content-Type", link ? "application/json" : input.type || "application/octet-stream");
    let last = -1;
    if (!link) x.upload.onprogress = e => {
      if (!e.lengthComputable || !e.total) return;
      const pct = Math.floor(100 * e.loaded / e.total);
      if (pct !== last) { last = pct; progress(pct); }
    };
    x.timeout = !link && /\.(png|jpe?g|webp|gif|heic|heif|avif|txt|md|csv|json)$/i.test(input.name) ? 3 * 60_000 : 15 * 60_000;
    const lost = () => reject(new Error("Upload interrupted. Check your connection and retry."));
    x.onerror = x.ontimeout = x.onabort = lost;
    signal.addEventListener("abort", () => x.abort(), { once: true });
    x.onload = () => {
      let data;
      try { data = JSON.parse(x.responseText); } catch { /* expired session or proxy page */ }
      if (x.status >= 500) return reject(new Error("The upload service is temporarily unavailable. Retry in a moment."));
      if (x.status === 401) return reject(new Error("Sign in again, then retry."));
      if (x.status === 403) return reject(new Error("Check workspace access or refresh the page and reattach the file."));
      if (x.status === 402) return reject(Object.assign(new Error("Not uploaded. Top up your credits, then retry."), { out: { message: typeof data?.message === "string" ? data.message : undefined, button: data?.button?.label ? data.button : TOP_UP } }));   // v6 P2-7: the same card and button as a chat message with no credits
      if (x.status === 429) return reject(new Error("Uploads are busy. Wait a moment and retry."));
      if (x.status === 413) return reject(new Error("That file is too large. Choose a smaller version."));
      if (x.status === 400) {
        const reason = typeof data?.detail === "string" ? data.detail : data?.detail?.message;
        if (typeof reason === "string") return reject(new Error(reason));
      }
      if (x.status < 200 || x.status >= 300 || typeof data?.id !== "string" || !data.id || typeof data.name !== "string" || typeof data.kind !== "string") {
        return reject(new Error("Couldn't attach this. Retry or choose another file."));
      }
      resolve({ ...data, words: Number(data.words) || 0 });
    };
    x.send(link ? JSON.stringify({ url: input, original }) : input);
  });
}

export function useAttachments(original = false) {
  const [items, setItems] = React.useState<Pending[]>([]);
  const [notice, warn] = React.useState("");
  const tasks = React.useRef(new Map<string, Task>());
  const pump = React.useCallback(function start() {
    const queue = tasks.current;
    let active = [...queue.values()].filter(t => t.active).length;
    for (const [key, task] of queue) {
      if (active >= 2) break;
      if (task.active || task.failed || task.done) continue;
      active++;
      const controller = task.active = new AbortController();
      const patch = (partial: Partial<Pending>) => {
        if (queue.get(key) === task) setItems(xs => xs.map(x => x.key === key ? { ...x, ...partial } : x));
      };
      patch({busy: true, pct: 0, err: undefined, out: undefined});
      upload(task.input, task.original, controller.signal, pct => patch({pct})).then(data => {
        task.done = true;
        patch({ ...data, key, busy: false });
      }).catch(e => {
        task.failed = true;
        patch({busy: false, err: e.message || "Couldn't attach this file.", out: e.out});
      }).finally(() => { task.active = undefined; start(); });
    }
  }, []);
  const enqueue = React.useCallback((inputs: (File | string)[]) => {
    if (tasks.current.size + inputs.length > 6) { warn("Attach up to six files per message. The last selection wasn't added."); return false; }
    const chips = inputs.map(input => {
      const key = Math.random().toString(36).slice(2);
      tasks.current.set(key, {input, original});
      const link = typeof input === "string";
      const kind = link ? "link" : input.type.startsWith("image/") ? "image" : /^(audio|video)\//.test(input.type) ? "recording" : "doc";
      return {key, id:"", name:link ? "Linked file" : input.name, ext:"", kind, bytes:link ? 0 : input.size, words:0, busy:true, source: link ? "link" : ""};
    });
    warn(""); setItems(xs => [...xs, ...chips]); pump(); return true;
  }, [original, pump]);
  const retry = (key: string) => { const t = tasks.current.get(key); if (t?.failed) { t.failed = false; pump(); } };
  const remove = (key: string) => {
    const task = tasks.current.get(key);
    tasks.current.delete(key); task?.active?.abort();
    setItems(xs => xs.filter(x => x.key !== key)); warn(""); pump();
  };
  const cancel = React.useCallback(() => {
    const queue = tasks.current;
    const old = [...queue.values()]; queue.clear(); old.forEach(t => t.active?.abort());
  }, []);
  React.useEffect(() => cancel, [cancel]);
  const clear = React.useCallback(() => { cancel(); setItems([]); warn(""); }, [cancel]);
  return { items, notice, dismiss: () => warn(""), add: (files: FileList | File[]) => enqueue(Array.from(files)),
    addLink: (url: string) => enqueue([url.trim()]), addLinks: (urls: string[]) => enqueue(urls),
    retry, remove, clear, ready: items.filter(x => x.id && !x.err), busy: items.some(x => x.busy),
    blocked: !!notice || items.some(x => !x.id || x.err) };
}
export function LinkAttachment({att, disabled}: {att: ReturnType<typeof useAttachments>; disabled?: boolean}) {
  const [value, setValue] = React.useState("");
  const [open, show] = React.useState(false);
  const valid = /^https:\/\/[^\s]+$/i.test(value.trim());
  const add = () => { if (!disabled && valid && att.addLink(value)) { show(false); setValue(""); } };
  return <div className="relative">
    <button type="button" disabled={disabled} onClick={() => show(!open)} aria-label="Attach a link" aria-expanded={open} title="Attach a link" className="grid size-9 shrink-0 place-items-center rounded-full text-muted-foreground hover:bg-muted hover:text-foreground"><Link2 size={17} /></button>
    {open && <div className="absolute -left-10 bottom-10 z-20 w-[min(320px,75vw)] rounded-xl border border-border bg-card p-3 shadow-lg">
      <label className="block text-sm font-medium">Attach a public file
        <input autoFocus type="url" placeholder="https://…" value={value} onChange={e => setValue(e.target.value)} onKeyDown={e => {
          if (e.key === "Enter") { e.preventDefault(); add(); }
          if (e.key === "Escape") { e.preventDefault(); show(false); }
        }} className="my-2 w-full rounded-lg border border-border bg-background p-2 text-base" />
      </label>
      <p className="text-xs text-muted-foreground">Link to an image, video or brief. Anyone with the link must be able to download it.</p>
      <div className="mt-3 flex justify-end gap-4 text-sm"><button type="button" onClick={() => { show(false); setValue(""); }}>Cancel</button>
        <button type="button" className="rounded-full bg-foreground px-3 py-1 text-background disabled:opacity-50" disabled={!valid || disabled} onClick={add}>Attach</button></div>
    </div>}
  </div>;
}
const kindIcon = (k: string) => (k === "image" ? ImageIcon : k === "recording" ? Film : FileText);
// A dropped preview GET should not require another upload or a second image read.
function PhotoPreview({src, name, compact = false}: {src: string; name: string; compact?: boolean}) {
  const [attempt, setAttempt] = React.useState(0);
  const [failed, setFailed] = React.useState(false);
  React.useEffect(() => {
    if (!failed || attempt >= 2) return;
    const timer = window.setTimeout(() => { setAttempt(n => n + 1); setFailed(false); }, attempt ? 2400 : 600);
    return () => window.clearTimeout(timer);
  }, [attempt, failed]);
  if (failed) return <span className="text-xs text-muted-foreground">{attempt < 2 ? "Retrying preview…" : "Preview unavailable"}</span>;
  return <img src={attempt ? `${src}?preview=${attempt}` : src} alt={compact ? "" : name}
    onError={() => setFailed(true)}
    className={compact ? "size-10 shrink-0 rounded object-cover" : "max-h-40 max-w-[220px] rounded-[12px] border border-border object-cover"} />;
}
// Native controls, no autoplay or full downloads on a history reload.
// The private file endpoint also serves the original when a browser lacks a codec.
function ClipPreview({ item, compact = false }: { item: Pick<Upload, "name" | "id" | "secs">; compact?: boolean }) {
  const [failed, setFailed] = React.useState(false);
  const src = `${A}/uploads/${item.id}`;
  const seconds = Math.round(item.secs || 0);
  const length = seconds > 0 ? `${Math.floor(seconds/60)}:${String(seconds%60).padStart(2,"0")}` : "";
  return <span className="flex min-w-0 flex-col gap-1">
    {!failed && !compact && <video controls playsInline preload="none" aria-label={`Play ${item.name}`} src={src}
      onError={() => setFailed(true)} className="max-h-64 w-full rounded-lg bg-black" />}
    {failed && <span className="text-xs">This browser can't preview the clip. Download it to play.</span>}
    <a href={src} download={item.name} className="flex min-w-0 items-center gap-1 text-xs underline underline-offset-2"
       aria-label={`Download original video ${item.name}`}><Film size={14} className="shrink-0" aria-hidden />
       <span className="truncate">{compact ? "Video attached" : item.name}</span>{length && <span className="shrink-0">· {length}</span>}</a>
  </span>;
}
export function AttachChips({ att }: { att: ReturnType<typeof useAttachments> }) {
  const group = React.useRef<HTMLDivElement>(null);
  const firstError = att.items.find(item => item.err)?.key;
  // On phones the draft can be scrolled behind the header when the picker closes.
  // Bring the first failed file into reach without focusing the keyboard.
  React.useLayoutEffect(() => {
    if (!group.current) return;
    const target = group.current.querySelector("[role=alert], [data-upload-error]") ?? group.current;
    target.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [firstError, att.items.length, att.notice]);
  if (!att.items.length && !att.notice) return null;
  const out = att.items.find(x => x.out)?.out;
  return (
    <div ref={group} className="flex max-h-[26dvh] flex-wrap gap-2 overflow-y-auto px-4 pt-3" aria-label="Attachments" role="group">
      {att.notice && <div role="alert" className="text-xs text-warn">{att.notice} <button type="button" onClick={att.dismiss} className="underline">Dismiss</button></div>}
      {att.items.map((x) => { const I = kindIcon(x.kind); return (
        <span key={x.key} data-upload-error={x.err ? true : undefined} className={cn("inline-flex max-w-full sm:max-w-[320px] items-center gap-2 rounded-[10px] border px-2.5 py-1.5 text-[12px]", x.err ? "border-warn/40 bg-warn/5" : "border-border bg-background")}>
          {x.busy && x.pct != null && x.pct < 100 ? <span className="relative size-6 shrink-0 overflow-hidden rounded bg-muted" role="progressbar" aria-valuenow={x.pct} aria-valuemin={0} aria-valuemax={100} aria-label={`Uploading ${x.name}`}><span className="absolute inset-x-0 bottom-0 bg-signal/60" style={{ height: `${x.pct}%` }} /></span> : x.preview ? <PhotoPreview src={x.preview} name={x.name} compact /> : x.busy ? <Loader2 size={14} className="animate-spin text-muted-foreground" /> : <I size={14} className="text-muted-foreground" />}
          <span className="min-w-0"><span className="block truncate font-medium">{x.name}</span>
            {x.video && x.id && <ClipPreview item={x} compact />}
            <span aria-live="polite" className={cn("block text-[11px] leading-snug", x.err ? "text-warn" : "text-muted-foreground")}>
              {x.err ?? (x.busy ? x.pct == null ? "Queued…" : x.source === "link" ? "Importing…" : x.pct < 100 ? `Uploading ${x.pct}%` : "Uploaded · reading file…" :
                ([x.label, x.label && x.note ? x.note.replace(/^Photo attached for editing\. /, "") : x.note].filter(Boolean).join(" · ")) || (x.words ? `${x.words.toLocaleString()} words read` : "Ready"))}
            </span></span>
          {x.err && <button type="button" onClick={() => att.retry(x.key)} className="min-h-10 shrink-0 px-2 text-xs font-medium underline">Retry</button>}
          <button type="button" onClick={() => att.remove(x.key)} aria-label={`Remove ${x.name}`} className="grid size-8 shrink-0 place-items-center rounded text-muted-foreground hover:text-foreground"><X size={15} /></button>
        </span>
      ); })}
      {out && <OutOfCredits className="w-full" message={out.message} button={out.button} />}
    </div>
  );
}
export function AttachButton({ att, disabled }: { att: ReturnType<typeof useAttachments>; disabled?: boolean }) {
  // Keep a native input under the whole hit area. Mobile pickers and embedded
  // browsers need a direct gesture. A hidden input clicked from JS is unreliable.
  const picker = (photos: boolean) => {
    const label = photos ? "Add photos" : "Attach a file";
    return (
      <label className={cn("relative grid size-10 shrink-0 place-items-center rounded-full text-muted-foreground transition focus-within:ring-2 focus-within:ring-foreground",
        disabled ? "opacity-50" : "hover:bg-muted hover:text-foreground")}
        title={photos ? "Choose photos or videos from your library" : "Choose files, including photos, documents, audio or video"}>
        {photos ? <ImageIcon aria-hidden size={18} /> : <Paperclip aria-hidden size={18} />}
        <input type="file" multiple accept={photos ? "image/*,video/*" : ACCEPT} disabled={disabled}
          aria-label={label} className="absolute inset-0 h-full w-full cursor-pointer opacity-0 disabled:cursor-wait"
          onChange={(e) => {
            const files = Array.from(e.currentTarget.files ?? []);
            e.currentTarget.value = "";
            if (files.length) att.add(files);
          }} />
      </label>
    );
  };
  return <>{picker(false)}{picker(true)}</>;
}
export function MsgAttachments({ items }: { items?: { id: string; name: string; kind: string; words?: number; label?: string; ext?: string; video?: boolean; secs?: number }[] }) {
  if (!items?.length) return null;
  return (
    <div className="mb-1.5 flex flex-wrap justify-end gap-2">
      {items.map((x) => { const I = kindIcon(x.kind); return x.video
        ? <span key={x.id} className="w-60 max-w-full rounded-xl border border-border bg-card p-2"><ClipPreview item={x} /></span>
        : x.kind === "image" || /\.(?:png|jpe?g|webp|gif)$/i.test(x.name)
        ? <a key={x.id} aria-label={`Open photo ${x.name}`} href={`${A}/uploads/${x.id}`} target="_blank" rel="noreferrer"><PhotoPreview src={`${A}/uploads/${x.id}`} name={x.name} />{x.label && <span className="block text-xs text-muted-foreground">{x.label}</span>}</a>
        : <span key={x.id} className="inline-flex items-center gap-2 rounded-[10px] border border-border bg-card px-2.5 py-1.5 text-[12px]"><I size={14} className="text-muted-foreground" /><span className="max-w-[200px] truncate">{x.name}</span>{x.label || (x.words ? <span className="text-muted-foreground">{x.words.toLocaleString()} words</span> : null)}</span>; })}
    </div>
  );
}

/* ---------------- cards ---------------- */
export function PageCard({ c }: { c: Ev }) {
  const shots = (c.shots as { desk?: string; phone?: string } | undefined) ?? {};
  const host = (() => { try { return new URL(String(c.url)).hostname.replace(/^www\./, ""); } catch { return String(c.url ?? ""); } })();
  return (
    <div className="overflow-hidden rounded-[16px] border border-border bg-card">
      <div className="flex items-center gap-2 border-b border-border/70 px-4 py-2.5 text-[12px]">
        <Globe size={14} className="text-signal" /><span className="min-w-0 flex-1 truncate"><span className="font-medium">{String(c.title || host)}</span> <span className="text-muted-foreground">· {host}</span></span>
        <a href={String(c.url)} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1 text-muted-foreground hover:text-foreground">Open <ExternalLink size={12} /></a>
      </div>
      {(shots.desk || shots.phone) && (
        <div className="grid grid-cols-[minmax(0,1fr)_auto] gap-3 bg-background/60 p-3">
          {shots.desk && <a href={shots.desk} target="_blank" rel="noreferrer" className="block overflow-hidden rounded-[10px] border border-border"><img src={shots.desk} alt={`Desktop view of ${host}`} className="block max-h-[300px] w-full object-cover object-top" /></a>}
          {shots.phone && <a href={shots.phone} target="_blank" rel="noreferrer" className="block w-[96px] overflow-hidden rounded-[12px] border border-border sm:w-[130px]"><img src={shots.phone} alt={`Phone view of ${host}`} className="block max-h-[300px] w-full object-cover object-top" /></a>}
        </div>
      )}
      {c.design ? <details className="border-t border-border/70 px-4 py-2 text-[12.5px]"><summary className="cursor-pointer text-muted-foreground">What I see in the design</summary><p className="mt-1.5 whitespace-pre-wrap leading-[1.55]">{String(c.design)}</p></details> : null}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-border/70 px-4 py-2.5 text-[11.5px] text-muted-foreground">
        <span className="inline-flex items-center gap-1"><MonitorSmartphone size={12} /> Desktop + phone</span>
        {c.words != null && <span>{Number(c.words).toLocaleString()} words</span>}
        {Number((c.videos as unknown[] | undefined)?.length ?? 0) > 0 && <span>{(c.videos as unknown[]).length} video{(c.videos as unknown[]).length === 1 ? "" : "s"}</span>}
        {Number(c.forms ?? 0) > 0 && <span>{String(c.forms)} form{Number(c.forms) === 1 ? "" : "s"}</span>}
        <span className="ml-auto">{String(c.label ?? "Read-only")}</span>
      </div>
    </div>
  );
}
export function WebCard({ c }: { c: Ev }) {
  const items = (c.items as { title: string; url: string; snippet: string }[]) ?? [];
  return (
    <details className="rounded-[12px] border border-border bg-card px-4 py-2.5 text-[13px]" open={items.length <= 3}>
      <summary className="cursor-pointer text-muted-foreground"><Globe size={13} className="mr-1.5 inline text-signal" />{items.length} web source{items.length === 1 ? "" : "s"} for “{visibleLabel(String(c.query ?? "")).slice(0, 80)}”</summary>
      <ol className="mt-2 grid gap-2">
        {items.map((x, i) => { let h = x.url; try { h = new URL(x.url).hostname.replace(/^www\./, ""); } catch { /* */ } return (
          <li key={i} className="min-w-0"><a href={x.url} target="_blank" rel="noreferrer noopener" className="font-medium underline decoration-rule underline-offset-2 hover:text-signal">{visibleLabel(x.title || h)}</a>
            <span className="ml-1.5 text-[11.5px] text-muted-foreground">{visibleLabel(h)}</span>{x.snippet && <p className="line-clamp-2 text-[12.5px] text-muted-foreground">{visibleLabel(x.snippet)}</p>}</li>
        ); })}
      </ol>
    </details>
  );
}
export const MemoryClient = React.createContext<string | null>("");
export function MemoryCard({ c }: { c: Ev }) {
  const client = React.useContext(MemoryClient);
  if (client === null) return null;
  if (client) return <MemoryManager key={client} startOpen client={client} />;
  const items = (c.items as string[]) ?? [];
  return (
    <div className="rounded-[12px] border border-border bg-card px-4 py-3 text-[13px]">
      <p className="flex items-center gap-1.5 text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase"><Brain size={13} /> {(c.title as string) || "What I remember about your business"}</p>
      {items.length ? <ul className="mt-2 grid gap-1">{items.map((x, i) => <li key={i} className={cn("flex gap-2", x === c.added && "font-medium")}><span className="text-muted-foreground">·</span>{x}</li>)}</ul>
        : <p className="mt-1.5 text-muted-foreground">Nothing saved yet.</p>}
      <p className="mt-2 text-[11.5px] text-muted-foreground">Private to you. Used in everything I build, in every chat. Say “forget …” to remove one.</p>
      <MemoryManager />
    </div>
  );
}
interface MemItem { id: number; kind: string; text: string; created: number; link?: string }
/** A remembered line as words, not markup: **bold** and [label](link) are drawn, and only links inside the app or https open. */
export function MemoryText({ text }: { text: string }) {
  return <>{text.split(/(\*\*[^*\n]+\*\*|\[[^\]\n]+\]\([^)\s]+\))/).map((p, i) => {
    const l = /^\[([^\]]+)\]\(([^)\s]+)\)$/.exec(p); const b = /^\*\*([^*]+)\*\*$/.exec(p);
    if (l) return /^(?:#\/|https:\/\/)/.test(l[2]) ? <a key={i} href={l[2]} className="text-signal hover:underline">{l[1]}</a> : <React.Fragment key={i}>{l[1]}</React.Fragment>;
    return b ? <strong key={i}>{b[1]}</strong> : <React.Fragment key={i}>{p}</React.Fragment>;
  })}</>;
}
const KIND_LABEL: Record<string, string> = { fact: "About you", preference: "Preferences", goal: "Goals", progress: "Progress", coaching: "Coaching", deliverable: "Things I built", conversation: "Past chats", recommendation: "My recommendations" };
/** Everything saved about this member, grouped by kind: edit or delete any line, or clear a group. Never expires; private to this member. */
export function MemoryManager({ startOpen = false, onChange, client = "" }: { client?: string; startOpen?: boolean; onChange?: () => void } = {}) {
  const [open, setOpen] = React.useState(startOpen);

  const [edit, setEdit] = React.useState<{ id: number; text: string } | null>(null);
  const [err, setErr] = React.useState("");
  const {data: items, loading, error, reload: load, update: setItems} = useRead(async signal =>
    (await api<{items: MemItem[]}>(A + "/memory/all" + (client ? "?client_id=" + encodeURIComponent(client) : "?durable=true"), undefined, undefined, signal)).items, [client], open);
  if (client) return <div>
    <a className="text-signal underline" href={"#/memory?client=" + encodeURIComponent(client)}>Manage client memory</a>
    {error !== undefined ? <ErrorBox error={error} onRetry={load} /> : loading ? <p>Loading client details…</p> :
      items?.length ? <ul>{items.map(item => <li key={item.id}><MemoryText text={item.text} /></li>)}</ul> : <p>No client details saved yet.</p>}
  </div>;
  const act = async (fn: () => Promise<unknown>) => { try { await fn(); await load(); await onChange?.(); } catch (e) { setErr(String((e as Error).message || e)); } };
  const groups = Object.keys(KIND_LABEL).map((k) => [k, (items ?? []).filter((x) => x.kind === k)] as const).filter(([, v]) => v.length);
  return (
    <details className="mt-2" data-testid="memory-manager" open={startOpen || undefined} onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
      <summary className="cursor-pointer text-[12px] font-medium text-signal">Manage everything I remember</summary>
      {err && <p className="mt-1 text-[12px] text-destructive">{err}</p>}
      {error !== undefined ? <ErrorBox error={error} onRetry={load} /> : loading && !items ? <p className="mt-1.5 text-muted-foreground"><Loader2 size={12} className="inline animate-spin" /> Loading…</p> : !groups.length ? <p className="mt-1.5 text-muted-foreground">Nothing saved yet.</p> :
        groups.map(([k, v]) => (
          <div key={k} className="mt-2">
            <p className="flex items-center justify-between text-[11px] font-medium uppercase tracking-[0.1em] text-muted-foreground">{KIND_LABEL[k]} ({v.length})
              <button className="normal-case tracking-normal hover:text-destructive" onClick={() => { if (confirm(`Delete all ${KIND_LABEL[k].toLowerCase()}?`)) void act(async () => { await send("DELETE", `${A}/memory/all/${k}`); setItems(prev => prev?.filter(i => i.kind !== k) ?? null); }); }}>Clear</button></p>
            <ul className="mt-1 grid gap-1">{v.map((x) => (
              <li key={x.id} className="flex min-w-0 flex-wrap items-start gap-2 overflow-x-hidden">
                {edit?.id === x.id ? <>
                  <input aria-label="Edit memory" className="min-w-0 flex-1 rounded border border-border bg-background px-2 py-0.5" value={edit.text} onChange={(e) => setEdit({ id: x.id, text: e.target.value })} />
                  <button className="text-signal" onClick={() => void act(async () => { const { item } = await send<{ item: MemItem }>("PATCH", `${A}/memory/${x.id}`, { text: edit.text }); setItems(prev => prev?.map(i => i.id === x.id ? item : i) ?? null); setEdit(null); })}>Save</button>
                  <button className="text-muted-foreground" onClick={() => setEdit(null)}>Cancel</button></>
                : <>
                  <span className="min-w-0 flex-1 break-words"><MemoryText text={x.text} />{x.link && <> <a href={x.link} className="text-signal hover:underline">Open</a></>}</span>
                  <button className="text-[11.5px] text-muted-foreground hover:text-signal" onClick={() => setEdit({ id: x.id, text: x.text })}>Edit</button>
                  <button aria-label="Delete memory" className="shrink-0 text-muted-foreground hover:text-destructive" onClick={() => void act(async () => { await send("DELETE", `${A}/memory/${x.id}`); setItems(prev => prev?.filter(i => i.id !== x.id) ?? null); })}><X size={12} /></button></>}
              </li>))}</ul>
          </div>))}
      {!!items?.length && <button className="mt-2 text-[11.5px] text-muted-foreground hover:text-destructive" onClick={() => { if (confirm("Delete everything I remember about you? This can't be undone.")) void act(async () => { await send("DELETE", `${A}/memory/all/everything`); setItems([]); }); }}>Delete everything</button>}
    </details>
  );
}
export function Suggest({ items, onPick, disabled }: { items: string[]; onPick: (t: string) => void; disabled: boolean }) {
  return (
    <div className="mt-3 flex flex-wrap gap-2" role="group" aria-label="Suggested next steps">
      {items.map((s) => <button key={s} disabled={disabled} onClick={() => onPick(s)} className="rounded-full border border-border bg-card px-3 py-1.5 text-[12.5px] transition hover:border-signal/50 hover:text-signal disabled:opacity-50">{s}</button>)}
    </div>
  );
}
export async function fetchLibrary() { return api<{ items: LibItem[] }>(`${A}/library`); }
export interface LibItem { poster?: string; live?: boolean; type: "doc" | "creative" | "site"; pages?: { key: string; label: string; url: string }[]; zip?: string; submissions?: number; id: number | string; title: string; thread_id: number; thread_title: string; created: number; skill_title?: string; kind?: string; status?: string; url?: string; deck?: boolean; source?: string }
