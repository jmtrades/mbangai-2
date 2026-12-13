/** After a provider sends the owner back (/?connected=<area> or /?oauth_error=<kind>, /?meta=connected|failed|cancelled), say what happened
 *  once, then clean the address bar so a reload doesn't repeat it.
 *  t947u: the server decides whether the connection is really usable (`ready=1`) and, when it isn't, says exactly what is left (`msg`); this
 *  toast never claims "connected and ready" on its own. A failed sign-in offers "Try again" (same area, no typing). */
import * as React from "react";
import { AlertTriangle, Check, X } from "lucide-react";

const LABEL: Record<string, string> = { google_ads: "Google Ads", booking: "Google Calendar", sheets: "Google Sheets", email_send: "Gmail", tiktok_ads: "TikTok Ads",
  stripe_pay: "Stripe", publish_site: "Netlify", calendly: "Calendly", ghl_full: "CRM", notify: "Slack", whop: "Whop", meta: "Meta", paypal_pay: "PayPal" };

type Note = { ok: boolean; text: string; retry?: string };

/** t1039u (11 Dec): after a provider sends the owner back, land on the exact screen Connect was pressed on (the Connections page or the
 *  chat thread), not the first screen. Connect saves the screen just before the same-tab redirect; the return reads it once. */
const RETURN_KEY = "oauth_return_screen";
export function rememberOAuthReturn() {
  try {
    if (location.hash && location.hash !== "#" && location.hash !== "#/") sessionStorage.setItem(RETURN_KEY, location.hash);
    else sessionStorage.removeItem(RETURN_KEY);
  } catch { /* storage off: the return lands on the home screen */ }
}
/** Pure: the hash to open after a return ("" = stay). Only an in-app hash is ever used. */
export function returnHash(saved: string | null, current: string): string {
  const s = (saved || "").trim();
  if (!/^#\/[\w\-\/?=&%.]{0,200}$/.test(s) || s === current) return "";
  return s;
}
/** Launch 11 Dec (Junior, t1051u): only sign-ins proven to go straight to the provider and straight back here keep a Connect button.
 *  Every other one-click connection (Meta, HighLevel and the rest) shows "Coming soon" until it is proven. */
export const LIVE_OAUTH = new Set(["google", "whop", "calendly", "kit", "keap", "pipedrive", "salesforce", "clickup", "discord"]);
/** Kept for older imports; HighLevel one-click connect is Coming soon for launch. */
export const GHL_POPUP_HINT = "";
export function oauthLive(provider?: string | null): boolean { return !!provider && LIVE_OAUTH.has(provider.toLowerCase()); }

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
    if (n) {
      setNote(n); history.replaceState(null, "", location.pathname + location.hash);
      let saved: string | null = null;
      try { saved = sessionStorage.getItem(RETURN_KEY); sessionStorage.removeItem(RETURN_KEY); } catch { saved = null; }
      // Launch 11 Dec: always land back on a real screen: the one Connect was pressed on, else Connections.
      const back = returnHash(saved, location.hash) || (location.hash && location.hash !== "#" && location.hash !== "#/" ? "" : "#/connections");
      if (back) location.hash = back;   // fires hashchange: the app opens that screen (Connections or the same chat thread)
    }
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

