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
export class ScreenBoundary extends React.Component<{ children: React.ReactNode; name?: string; full?: boolean }, BState> {
  state: BState = { err: null, ref: "" };
  static getDerivedStateFromError(err: Error): BState { return { err, ref: Math.random().toString(16).slice(2, 6).toUpperCase() }; }
  componentDidCatch(err: Error) { console.error(`[screen ${this.props.name ?? "?"}] ref ${this.state.ref || "?"}:`, err); }
  render() {
    if (!this.state.err) return this.props.children;
    return (
      <div role="alert" className={this.props.full ? "grid h-dvh place-items-center bg-background px-6" : "py-6"}>
        <div className="max-w-[52ch] rounded-[16px] border border-border bg-card px-5 py-5">
          <h1 className="text-[18px] font-semibold">Something went wrong loading {this.props.name ? `“${this.props.name}”` : "this screen"}</h1>
          <p className="mt-2 text-[13.5px] text-muted-foreground">Nothing you saved was lost and nothing was sent. Try again, and if it keeps happening, tell support the reference below.</p>
          <div className="mt-4 flex flex-wrap items-center gap-3">
            <Button variant="primary" onClick={() => this.setState({ err: null, ref: "" })}>Try again</Button>
            <Button onClick={() => window.location.reload()}>Reload the page</Button>
            <span className="text-[12px] text-muted-foreground">Error ref {this.state.ref}</span>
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
