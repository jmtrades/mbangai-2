/** After a provider sends the owner back (/?connected=<area> or /?oauth_error=<kind>, /?meta=connected|failed|cancelled), say what happened
 *  once, then clean the address bar so a reload doesn't repeat it. */
import * as React from "react";
import { AlertTriangle, Check, X } from "lucide-react";

const LABEL: Record<string, string> = { google_ads: "Google Ads", booking: "Google Calendar", sheets: "Google Sheets", email_send: "Gmail", tiktok_ads: "TikTok Ads",
  stripe_pay: "Stripe", publish_site: "Netlify", calendly: "Calendly", ghl_full: "HighLevel", notify: "Slack" };

export function OAuthReturn() {
  const [note, setNote] = React.useState<{ ok: boolean; text: string } | null>(null);
  React.useEffect(() => {
    const q = new URLSearchParams(location.search);
    const c = q.get("connected"), e = q.get("oauth_error"), m = q.get("meta");
    if (c) setNote({ ok: q.get("test") !== "test_failed", text: q.get("test") === "test_failed" ? `${LABEL[c] ?? c} is connected, but the first check failed. Open its card to see why.` : `${LABEL[c] ?? c} is connected. It stays in practice until you switch "Run for real" on, and sends or spend still ask you first.` });
    else if (e) setNote({ ok: false, text: e === "cancelled" ? "The sign-in was cancelled, so nothing was connected." : `Couldn't connect: ${q.get("msg") ?? "the sign-in didn't complete"}. Start it again from the card.` });
    else if (m) setNote({ ok: m === "connected", text: m === "connected" ? "Meta is connected. Pick the ad account, Page and pixel in the Meta card." : m === "cancelled" ? "The Meta sign-in was cancelled." : "The Meta sign-in didn't complete. Start Connect Meta again." });
    if (c || e || m) history.replaceState(null, "", location.pathname + location.hash);
  }, []);
  if (!note) return null;
  return (
    <div role="status" data-testid="oauth-return" className={`fixed top-3 left-1/2 z-50 flex max-w-[92vw] -translate-x-1/2 items-center gap-2 rounded-full border px-4 py-2 text-[13px] shadow-lg ${note.ok ? "border-ok/40 bg-card text-ok" : "border-bad/40 bg-card text-bad"}`}>
      {note.ok ? <Check size={14} /> : <AlertTriangle size={14} />}<span className="text-foreground">{note.text}</span>
      <button type="button" aria-label="Dismiss" onClick={() => setNote(null)}><X size={14} /></button>
    </div>
  );
}
