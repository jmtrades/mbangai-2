"""Phase 1: text messages to a member's own leads / registrants (approved queue drafts, via delivery_bridge).
One gated op, "send": one recipient (E.164), recorded consent required, "Reply STOP to opt out." added, the workspace's own Twilio
number. Live only when Twilio is connected AND the workspace's live_sms_enabled switch is on (an SMS number is a paid item);
otherwise labelled practice (the simulator answers; nothing leaves the box) or setup (nothing runs, the card says what to connect).
Anyone who replied STOP (settings sms_opt_out) is never texted."""
import base64, re
from .. import exec_hub as hub, settings

TW = "https://api.twilio.com/2010-04-01/Accounts"
E164 = re.compile(r"^\+[1-9]\d{7,14}$")


def opted_out(to):
    return to in {str(x).strip() for x in (settings.get("sms_opt_out", []) or [])}


def _mode():
    """live only with the workspace switch on; connected-but-off is practice when the owner chose practice, else setup."""
    if hub.connected("sms_send") and settings.get("live_sms_enabled", False) is True and hub.live_on("sms_send"): return "live"
    if hub._real() and not hub.practice_on("sms_send"): return "setup"
    return "practice"


def _prep_send(p):
    """S2: the opt-out line is part of the text the owner approves (it used to be added after the tap, so the card and the text differed)."""
    body = str(p.get("body") or "").strip()
    if body and not re.search(r"\bstop\b", body, re.I): p["body"] = body + " Reply STOP to opt out."
    return p

def run_send(h, p, ctx):
    to = str(p.get("to") or "").strip()
    if not E164.match(to): raise hub.ExError("The text needs a mobile number in international format (like +447700900123).", "Fix the number and ask again.", "invalid")
    if not p.get("consent"): raise hub.ExError("This person hasn't agreed to receive texts, so nothing was sent.", "Only text people who ticked the SMS consent box.", "invalid")
    if opted_out(to): return {"sent": 0, "skipped_opt_out": 1}
    body = str(p.get("body") or "").strip()
    if not body: raise hub.ExError("The text is empty.", "", "invalid")
    if not re.search(r"\bstop\b", body, re.I): body += " Reply STOP to opt out."
    c = ctx.get("conn") or {}
    sid = c.get("account_sid") or "ACpractice"
    hd = {"Authorization": "Basic " + base64.b64encode(f"{sid}:{c.get('auth_token', '')}".encode()).decode()} if h.mode == "live" else {}
    j = h.req("POST", f"{TW}/{sid}/Messages.json", headers=hd, data={"To": to, "From": c.get("phone_number") or "+15005550006", "Body": body[:1600]}) or {}
    if not j.get("sid"): raise hub.ExError("The text service answered without a message id, so it's unknown whether it went out.", "Check the message log before trying again.", "unknown")
    return {"sent": 1, "sid": j["sid"]}


def practice(method, url, body):
    return {"sid": hub.fake_id("SM"), "status": "queued"}


hub.area("sms_send", "Text messages", "twilio", {
    "send": {"gate": "send", "run": run_send, "prepare": _prep_send, "describe": lambda p: f"Text {p.get('to')}: \"{str(p.get('body'))[:80]}\""},
}, practice, live_note="Texts go only to people who agreed to receive them; STOP replies are honoured.", mode_fn=_mode, hidden=True)
