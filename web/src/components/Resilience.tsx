/* F-099: a screen that throws shows a friendly card with "Try again" and a short error reference instead of a white page, and a
   lost connection shows a banner until it's back. Nothing is sent anywhere from here. */
import * as React from "react";
import { Button } from "@/components/ui";
import { probeUpdating, updatingSignal } from "@/lib/api";

/** While the "updating" banner shows, api.ts checks the app's health every 5 s so it clears on an idle page too. */
function useUpdateProbe(on: boolean) {
  React.useEffect(() => {
    if (!on) return;
    const t = window.setInterval(probeUpdating, 5000);
    return () => window.clearInterval(t);
  }, [on]);
}

type BState = { err: Error | null; ref: string };

function CrashCard({ title, detail, onRetry, refId }: { title: string; detail: string; onRetry?: () => void; refId: string }) {
  return (
    <div role="alert" className="grid min-h-dvh place-items-center overflow-x-hidden bg-[#070705] px-4 text-[#f4efe4] sm:px-6">
      <div className="w-full max-w-[52ch] rounded-[16px] border border-[#c9a24a]/45 bg-[#12110c] px-5 py-5 shadow-[0_24px_60px_-24px_rgba(0,0,0,.8)]">
        <h1 className="text-[18px] font-semibold text-[#f4efe4]">{title}</h1>
        <p className="mt-2 text-[13.5px] leading-relaxed text-[#d4c29a]">{detail}</p>
        <div className="mt-4 flex flex-wrap items-center gap-3">
          {onRetry && <Button variant="primary" onClick={onRetry}>Try again</Button>}
          <Button className="bg-[#c9a24a] text-[#1a1408] ring-0 hover:bg-[#d4b56a]" onClick={() => window.location.reload()}>Reload MBang AI</Button>
          <span className="text-[12px] text-[#d4c29a]">Error ref {refId}</span>
        </div>
      </div>
    </div>
  );
}

/** Catches a render error anywhere under the app root, including before a screen mounts. */
export class AppErrorBoundary extends React.Component<{ children: React.ReactNode }, BState> {
  state: BState = { err: null, ref: "" };
  static getDerivedStateFromError(err: Error): BState { return { err, ref: Math.random().toString(16).slice(2, 6).toUpperCase() }; }
  componentDidCatch(err: Error) { console.error(`[app] ref ${this.state.ref || "?"}:`, err); }
  render() {
    if (!this.state.err) return this.props.children;
    return (
      <CrashCard
        title="Something went wrong"
        detail="Nothing you saved was lost and nothing was sent. Reload MBang AI, and if it keeps happening, tell support the reference below."
        refId={this.state.ref}
      />
    );
  }
}

export class ScreenBoundary extends React.Component<{ children: React.ReactNode; name?: string; full?: boolean }, BState> {
  state: BState = { err: null, ref: "" };
  static getDerivedStateFromError(err: Error): BState { return { err, ref: Math.random().toString(16).slice(2, 6).toUpperCase() }; }
  componentDidCatch(err: Error) { console.error(`[screen ${this.props.name ?? "?"}] ref ${this.state.ref || "?"}:`, err); }
  render() {
    if (!this.state.err) return this.props.children;
    const title = `Something went wrong loading ${this.props.name ? `“${this.props.name}”` : "this screen"}`;
    const detail = "Nothing you saved was lost and nothing was sent. Try again, and if it keeps happening, tell support the reference below.";
    if (this.props.full) return <CrashCard title={title} detail={detail} onRetry={() => this.setState({ err: null, ref: "" })} refId={this.state.ref} />;
    return (
      <div role="alert" className="py-6">
        <div className="max-w-[52ch] rounded-[16px] border border-[#c9a24a]/40 bg-[#12110c] px-5 py-5 text-[#f4efe4]">
          <h1 className="text-[18px] font-semibold">{title}</h1>
          <p className="mt-2 text-[13.5px] text-[#d4c29a]">{detail}</p>
          <div className="mt-4 flex flex-wrap items-center gap-3">
            <Button variant="primary" onClick={() => this.setState({ err: null, ref: "" })}>Try again</Button>
            <Button className="bg-[#c9a24a] text-[#1a1408] ring-0 hover:bg-[#d4b56a]" onClick={() => window.location.reload()}>Reload MBang AI</Button>
            <span className="text-[12px] text-[#d4c29a]">Error ref {this.state.ref}</span>
          </div>
        </div>
      </div>
    );
  }
}

export function useOnline() {
  const [on, setOn] = React.useState(() => (typeof navigator === "undefined" ? true : navigator.onLine !== false));
  React.useEffect(() => {
    const up = () => setOn(true), down = () => setOn(false);
    window.addEventListener("online", up); window.addEventListener("offline", down);
    return () => { window.removeEventListener("online", up); window.removeEventListener("offline", down); };
  }, []);
  return on;
}

export function OfflineBanner() {
  const on = useOnline();
  const [upd, setUpd] = React.useState(updatingSignal.get());
  React.useEffect(() => updatingSignal.sub(setUpd), []);
  useUpdateProbe(upd);
  if (on && upd) return (   // retest 29b01706: a deploy/restart is in progress (docs/DEPLOY_DOWNTIME.md)
    <div role="status" aria-live="polite" className="fixed inset-x-0 top-0 z-[60] border-b border-warn/40 bg-[color-mix(in_oklab,var(--warn)_16%,var(--background))] px-4 py-2 text-center text-[13px] text-foreground">
      The app is updating. This usually takes about a minute; we'll carry on automatically.
    </div>
  );
  if (on) return null;
  return (
    <div role="status" aria-live="polite" className="fixed inset-x-0 top-0 z-[60] border-b border-warn/40 bg-[color-mix(in_oklab,var(--warn)_16%,var(--background))] px-4 py-2 text-center text-[13px] text-foreground">
      You're offline. It will reconnect automatically; anything you send waits until you're back online.
    </div>
  );
}
