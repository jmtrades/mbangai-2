import * as React from "react";
import { Mic, Square } from "lucide-react";
import { stopSpeaking } from "./AgentExtras";

type Recognition = {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((event: { results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }> }) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
};
type Engine = new () => Recognition;
function engine() {
  const w = window as Window & { SpeechRecognition?: Engine; webkitSpeechRecognition?: Engine };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition;
}

/** Browser fallback. Always review the draft before sending. Never switch providers mid-recording. */
export function BrowserDictation({ disabled, append }: { disabled: boolean; append: (s: string) => void }) {
  const current = React.useRef<Recognition | null>(null);
  const intro = React.useRef<HTMLDialogElement>(null);
  const accepted = React.useRef(false);
  const [listening, setListening] = React.useState(false);
  const [notice, setNotice] = React.useState("");
  const [partial, setPartial] = React.useState("");
  const abort = React.useCallback(() => {
    const session = current.current;
    current.current = null;
    try { session?.abort(); } catch { /* already stopped */ }
  }, []);
  React.useEffect(() => abort, [abort]);
  React.useEffect(() => {
    const cancel = () => { abort(); setPartial(""); setListening(false); };
    const hidden = () => { if (document.hidden) cancel(); };
    if (disabled) cancel();
    document.addEventListener("visibilitychange", hidden);
    window.addEventListener("hashchange", cancel);
    return () => {
      document.removeEventListener("visibilitychange", hidden);
      window.removeEventListener("hashchange", cancel);
    };
  }, [abort, disabled]);
  const Engine = engine();
  if (!Engine || !window.isSecureContext) return null;
  const start = () => {
    if (disabled || current.current) return;
    setNotice("");
    setPartial("");
    stopSpeaking();
    try {
      const session = new Engine();
      current.current = session;
      session.lang = navigator.language || document.documentElement.lang || "en";
      session.continuous = false;
      session.interimResults = true;
      let final = "";
      session.onresult = event => {
        if (current.current !== session) return;
        const rows = Array.from(event.results);
        final = rows.filter(r => r.isFinal).map(r => r[0].transcript).join(" ").trim();
        setPartial(rows.map(r => r[0].transcript).join(" "));
      };
      session.onend = () => {
        if (current.current !== session) return;
        current.current = null;
        setListening(false);
        setPartial("");
        if (final) append(final);
        else setNotice("No words detected. Try again or use keyboard dictation.");
      };
      session.onerror = event => {
        if (current.current !== session) return;
        abort();
        setListening(false);
        setPartial("");
        setNotice(event.error === "not-allowed" || event.error === "audio-capture"
          ? "Check this site’s microphone permission and try again."
          : "Dictation stopped. Try your keyboard’s microphone or type instead.");
      };
      session.start();
      setListening(true);
    } catch {
      abort();
      setListening(false);
      setNotice("Your browser couldn’t start dictation. Try your keyboard’s microphone.");
    }
  };
  const tap = () => {
    if (current.current) {
      try { current.current.stop(); } catch { abort(); setPartial(""); setListening(false); }
    } else if (!accepted.current) intro.current?.showModal();
    else start();
  };
  const label = listening ? "Finish dictation" : "Dictate a draft";
  return (
    <span className="relative inline-flex">
      <button type="button" aria-label={label} title={label} aria-pressed={listening} disabled={disabled} onClick={tap}
        className="grid size-9 place-items-center rounded-full text-muted-foreground hover:bg-muted hover:text-foreground aria-pressed:bg-signal aria-pressed:text-white">
        {listening ? <Square size={14} fill="currentColor" /> : <Mic size={17} />}
      </button>
      {listening && <span role="status" className="absolute bottom-full left-0 z-20 mb-1 w-44 truncate rounded-lg border bg-background p-2 text-xs text-foreground">{partial || "Listening…"}</span>}
      {notice && <button type="button" aria-label="Dismiss dictation notice" onClick={() => setNotice("")}
        className="absolute bottom-full left-0 z-20 mb-1 w-48 rounded-lg border bg-background p-3 text-left text-xs text-foreground shadow-lg"><span role="alert">{notice}</span><span className="mt-1 block underline">Dismiss</span></button>}
      <dialog ref={intro} aria-labelledby="dictation-title" className="m-auto w-[min(90vw,23rem)] rounded-2xl border bg-background p-6 text-left text-foreground shadow-lg backdrop:bg-black/50">
        <strong id="dictation-title" className="block text-base">Dictate a draft</strong>
        <span className="my-3 block text-sm leading-relaxed">Your browser may send audio to its speech provider. Review the words in your message before you send it.</span>
        <span className="flex items-center justify-end gap-2 text-sm">
          <button type="button" className="rounded-full px-4 py-3 hover:bg-muted" onClick={() => intro.current?.close()}>Cancel</button>
          <button type="button" className="rounded-full bg-foreground px-4 py-3 text-background" onClick={() => { intro.current?.close(); accepted.current = true; start(); }}>Start dictation</button>
        </span>
      </dialog>
    </span>
  );
}
