/** After a provider sends the owner back (/?connected=<area> or /?oauth_error=<kind>, /?meta=connected|failed|cancelled), say what happened
 *  once, then clean the address bar so a reload doesn't repeat it.
 *  t947u: the server decides whether the connection is really usable (`ready=1`) and, when it isn't, says exactly what is left (`msg`); this
 *  toast never claims "connected and ready" on its own. A failed sign-in offers "Try again" (same area, no typing). */
import * as React from "react";
import { AlertTriangle, Check, X } from "lucide-react";

const LABEL: Record<string, string> = { google_ads: "Google Ads", booking: "Google Calendar", sheets: "Google Sheets", email_send: "Gmail", tiktok_ads: "TikTok Ads",
  stripe_pay: "Stripe", publish_site: "Netlify", calendly: "Calendly", ghl_full: "CRM", notify: "Slack", whop: "Whop", meta: "Meta", paypal_pay: "PayPal" };

type Note = { ok: boolean; text: string; retry?: string };

/** Pure so it can be checked without a browser: the toast for one return address. */
export function noteFor(search: string): Note | null {
  const q = new URLSearchParams(search);
  const c = q.get("connected"), e = q.get("oauth_error"), m = q.get("meta");
  if (c) {
    const label = q.get("label") || LABEL[c] || c, ready = q.get("ready"), msg = (q.get("msg") || "").trim();
    if (ready === "1") return { ok: true, text: msg || `${label} is connected and ready. Sends, spend and posts still wait for your tap.` };
    if (ready === "0") return { ok: false, text: msg || `Signed in to ${label}, but it isn't finished yet. Open its card to see what's left.` };
    // an older server (no ready flag): never claim more than we know
    return q.get("test") === "test_failed" || q.get("identity") === "unverified"
      ? { ok: false, text: `Signed in to ${label}, but the first check didn't pass. Open its card to see why.` }
      : { ok: false, text: `Signed in to ${label}. Open its card to check it's ready.` };
  }
  if (e) {
    const provider = q.get("provider") || "", area = q.get("area") || "";
    const retry = provider && e !== "setup" ? (provider === "meta" ? "/api/oauth/meta/start" : `/api/oauth/${encodeURIComponent(provider)}/start${area ? `?area=${encodeURIComponent(area)}` : ""}`) : undefined;
    return { ok: false, retry, text: e === "cancelled" ? "The sign-in was cancelled, so nothing was connected." : `Couldn't connect: ${q.get("msg") ?? "the sign-in didn't complete"}` };
  }
  if (m) return { ok: m === "connected", text: m === "connected" ? "Meta is connected. Pick the ad account, Page and pixel in the Meta card." : m === "cancelled" ? "The Meta sign-in was cancelled." : "The Meta sign-in didn't complete. Start Connect Meta again." };
  return null;
}

export function OAuthReturn() {
  const [note, setNote] = React.useState<Note | null>(null);
  React.useEffect(() => {
    const n = noteFor(location.search);
    if (n) { setNote(n); history.replaceState(null, "", location.pathname + location.hash); }
  }, []);
  if (!note) return null;
  return (
    <div role="status" data-testid="oauth-return" className={`fixed top-3 left-1/2 z-50 flex max-w-[92vw] -translate-x-1/2 items-center gap-2 rounded-full border px-4 py-2 text-[13px] shadow-lg ${note.ok ? "border-ok/40 bg-card text-ok" : "border-warn/50 bg-card text-warn"}`}>
      {note.ok ? <Check size={14} /> : <AlertTriangle size={14} />}<span className="text-foreground">{note.text}</span>
      {note.retry && <a href={note.retry} data-testid="oauth-retry" className="shrink-0 rounded-full border border-border px-2.5 py-0.5 text-[12px] font-medium text-foreground underline">Try again</a>}
      <button type="button" aria-label="Dismiss" onClick={() => setNote(null)}><X size={14} /></button>
    </div>
  );
}
