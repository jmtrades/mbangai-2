"""Twilio phone + SMS adapter (28 Oct parity build). OFF by default: live_phone_enabled / live_sms_enabled are box-only switches.

Inbound phone: Twilio calls POST /api/twilio/voice (and /api/twilio/voice/turn for each spoken turn) with a form body signed by
X-Twilio-Signature (HMAC-SHA1 of the full URL + sorted params, keyed by the account auth token). Every request is signature-checked
first. The reply is TwiML: a neutral stock voice (<Say voice="Polly.Amy-Neural">) and <Gather input="speech"> so Twilio's own
speech recognition feeds the same brain as the browser voice agent (voice_agent.py, setter mode for the inbound line).
The caller hears that they're talking to an AI and that the call is transcribed, and must say yes / press 1 before anything is processed.
Outbound SMS: send_sms() is called ONLY from the approval hook, ONLY when live_sms_enabled is ON and the vault has the account.
While a switch is OFF the webhooks answer politely and hang up / the delivery stays on the mock transport."""
import base64, hashlib, hmac, json, time
from xml.sax.saxutils import escape
from .. import db, settings

VOICE = "Polly.Amy-Neural"   # Twilio/Amazon stock voice (neutral British English); never a cloned or imitated voice
DEMO_TOKEN = "demo-twilio-auth-token-not-a-secret"

def signature(url, params, token):
    s = url + "".join(k + str(params[k]) for k in sorted(params))
    return base64.b64encode(hmac.new(token.encode(), s.encode(), hashlib.sha1).digest()).decode()

def _token():
    from .. import live_ops, connections
    if live_ops.real():
        try: return connections.get("twilio", "auth_token")
        except Exception: return None
    return DEMO_TOKEN   # pitch demo: the in-app simulator signs with this public, fake token

def verify(url, params, sig):
    t = _token()
    return bool(t and sig) and hmac.compare_digest(signature(url, params, t), sig)

def gates(kind="phone"):
    from .. import connections
    key = "live_phone_enabled" if kind == "phone" else "live_sms_enabled"
    r = []
    if settings.get(key, False) is not True: r.append(f"owner switch {key} is OFF")
    try:
        if not connections.has("twilio"): r.append("no SMS and phone provider account SID + auth token in this tenant's vault")
        elif kind == "sms" and not connections.get("twilio", "phone_number"): r.append("no Twilio phone number in the vault (a number is a paid item: Junior's OK)")
    except Exception: r.append("tenant vault unavailable")
    return {"ok": not r, "reasons": r}

def twiml(*parts): return '<?xml version="1.0" encoding="UTF-8"?><Response>' + "".join(parts) + "</Response>"
def say(text): return f'<Say voice="{VOICE}">{escape(text[:1500])}</Say>'
def gather(action, prompt="", lang="en-GB"):
    return f'<Gather input="speech dtmf" numDigits="1" action="{escape(action)}" method="POST" speechTimeout="auto" language="{lang}">{say(prompt) if prompt else ""}</Gather>'

SYS = {"username": "phone-line", "role": "setter", "display": "Phone line (AI setter)"}
CALLS = "CREATE TABLE IF NOT EXISTS twilio_calls(call_sid TEXT PRIMARY KEY, voice_sid INTEGER, caller TEXT, consent INTEGER, created REAL)"

def _demo_or_live():
    from .. import live_ops
    return live_ops.real()

def inbound_call(form, base):
    """First webhook of a call: AI disclosure + consent prompt."""
    db.x(CALLS)
    if _demo_or_live() and not gates("phone")["ok"]:
        return twiml(say("Thanks for calling. This line isn't open yet. Goodbye."), "<Hangup/>")
    sid = str(form.get("CallSid") or "")[:64]
    if not sid: return twiml(say("I couldn't open a call. Please try again."), "<Hangup/>")
    db.x("INSERT OR IGNORE INTO twilio_calls(call_sid,caller,consent,created) VALUES(?,?,0,?)", (sid, str(form.get("From") or "")[-4:], time.time()))
    return twiml(gather(base + "/api/twilio/voice/turn", "Hi, you've reached an AI assistant. This call is transcribed so the team can follow up. "
                        "To continue, say yes or press 1."), say("I didn't hear anything, so I'll hang up. Goodbye."), "<Hangup/>")

def call_turn(form, base):
    from .. import voice_agent
    db.x(CALLS)
    if _demo_or_live() and not gates("phone")["ok"]: return twiml(say("This line isn't open yet. Goodbye."), "<Hangup/>")
    sid = str(form.get("CallSid") or "")[:64]
    row = db.q("SELECT * FROM twilio_calls WHERE call_sid=?", (sid,), one=True)
    goodbye = twiml(say("This call has ended. Goodbye."), "<Hangup/>")
    if not sid or not row or row["consent"] not in (0, 1): return goodbye
    heard = (form.get("SpeechResult") or "").strip(); digits = (form.get("Digits") or "").strip()
    # Atomically claim the turn so retries can't open parallel sessions or create two drafts.
    if not db.xn("UPDATE twilio_calls SET consent=-1 WHERE call_sid=? AND consent=?", (sid, row["consent"])):
        return goodbye
    voice_id = row["voice_sid"]
    resume = False
    try:
        if not row["consent"]:
            if not (digits == "1" or (not digits and heard.lower().strip(" .!") in ("yes", "yeah", "yep", "sure", "ok", "okay", "yes please"))):
                return twiml(say("No problem. I'll end the call here. Goodbye."), "<Hangup/>")
            st = voice_agent.start(SYS, True, mode="setter")
            voice_id = st["session_id"]
            resume = True
            return twiml(gather(base + "/api/twilio/voice/turn", st["speak"]), say("Are you still there? I'll let you go. Goodbye."), "<Hangup/>")
        if not heard and digits in ("1", "2"):
            state = db.q("SELECT state FROM voice_agent WHERE sid=?", (voice_id,), one=True)
            offered = json.loads((state or {}).get("state") or "{}").get("slots") or []
            if int(digits) <= len(offered): heard = "option " + digits
        if not heard:
            resume = True
            return twiml(gather(base + "/api/twilio/voice/turn", "Sorry, I didn't catch that. Could you say it again?"), "<Hangup/>")
        out = voice_agent.turn(voice_id, SYS, text=heard)
        st = json.loads((db.q("SELECT state FROM voice_agent WHERE sid=?", (voice_id,), one=True) or {}).get("state") or "{}")
        if st.get("done"):
            return twiml(say(out["speak"]), "<Hangup/>")
        resume = True
    except Exception as exc:
        # Provider callbacks need valid speech XML even on quota or engine failures. Never include the caller's words.
        db.audit("phone-line", "phone_turn_failed", "setter", type(exc).__name__)
        return twiml(say("I couldn't continue this call. Please check with the team directly."), "<Hangup/>")
    finally:
        db.x("UPDATE twilio_calls SET consent=?,voice_sid=? WHERE call_sid=? AND consent=-1", (1 if resume else -2,voice_id,sid))
        if voice_id and not resume:
            try: voice_agent.end(voice_id, SYS)
            except Exception as exc: db.audit("phone-line", "phone_end_failed", "setter", type(exc).__name__)
    return twiml(gather(base + "/api/twilio/voice/turn", out["speak"]), say("I'll let you go. Goodbye."), "<Hangup/>")

def send_sms(to, body):
    """Approval hook only. Raises unless the gates are open."""
    from . import net
    from .. import connections, tenancy
    g = gates("sms")
    if not g["ok"]: raise PermissionError("; ".join(g["reasons"]))
    c = connections.get("twilio"); t = tenancy.current() or {"id": "owner"}
    auth = "Basic " + base64.b64encode(f"{c['account_sid']}:{c['auth_token']}".encode()).decode()
    r = net.request("POST", f"https://api.twilio.com/2010-04-01/Accounts/{c['account_sid']}/Messages.json", tenant=t["id"],
                    headers={"Authorization": auth}, data={"To": to, "From": c["phone_number"], "Body": body[:1600]})
    return r.json().get("sid")
