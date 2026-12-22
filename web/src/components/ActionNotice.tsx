import * as React from "react";

// Only fixed messages cross this boundary. Provider responses can include private details.
const channel = "workspace-action-error";
export function tell(message: string) {
  window.dispatchEvent(new CustomEvent(channel, { detail: message }));
}

export function copyTextToClipboard(text: string, done: () => void) {
  const failed = () => tell("Couldn't copy. Select the text and copy it manually.");
  if (!navigator.clipboard?.writeText) return failed();
  navigator.clipboard.writeText(text).then(done, failed);
}

export function shareFailed(e: unknown) {
  if (!(e instanceof Error && e.name === "AbortError")) tell("Couldn't share the link. Try copying it instead.");
}

// Avoid repeating the same notice on every tick while a server is unavailable.
export function refreshFailed(message: string) {
  const last = warnings.get(message) ?? 0;
  if (Date.now() - last < 60000 || document.hidden) return;
  warnings.set(message, Date.now());
  tell(message);
}
const warnings = new Map<string, number>();

export function ActionNotice() {
  const [text, setText] = React.useState("");
  React.useEffect(() => {
    let timer: number;
    const receive = (e: Event) => {
      window.clearTimeout(timer);
      setText((e as CustomEvent<string>).detail);
      timer = window.setTimeout(() => setText(""), 6500);
    };
    window.addEventListener(channel, receive);
    return () => { window.removeEventListener(channel, receive); window.clearTimeout(timer); };
  }, []);
  if (!text) return null;
  return <div role="alert" className="fixed inset-x-3 top-4 z-[200] mx-auto flex w-fit max-w-[90vw] items-center gap-4 rounded-xl border border-border bg-card px-4 py-3 text-sm text-foreground shadow-lg">
    {text}<button type="button" aria-label="Dismiss message" className="p-2" onClick={() => setText("")}>×</button>
  </div>;
}
