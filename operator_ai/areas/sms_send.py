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


def verify_send(h, p, res, ctx):
    """Phase H, part 2: read the message back from the text service before chat says it was sent."""
    mid = str(res.get("sid") or "")
    if not mid: return hub.NO_CHECK   # skipped (the person opted out): nothing was sent, so there is nothing to look up
    c = ctx.get("conn") or {}; sid = c.get("account_sid") or ""
    hd = {"Authorization": "Basic " + base64.b64encode(f"{sid}:{c.get('auth_token', '')}".encode()).decode()}
    j = h.req("GET", f"{TW}/{sid}/Messages/{mid}.json", headers=hd) or {}
    if str(j.get("sid") or "") != mid: raise hub.ExError("The text service doesn't show that message.", "Check the message log.", "not_found")
    return {}


def practice(method, url, body):
    return {"sid": hub.fake_id("SM"), "status": "queued"}


hub.area("sms_send", "Text messages", "twilio", {
    "send": {"gate": "send", "run": run_send, "verify": verify_send, "prepare": _prep_send, "describe": lambda p: f"Text {p.get('to')}: \"{str(p.get('body'))[:80]}\""},
}, practice, live_note="Texts go only to people who agreed to receive them; STOP replies are honoured.", mode_fn=_mode, hidden=True)


# ------------------------------------------------------------------ K-10: "text Jane ..." from chat
# A text to one named person becomes a PENDING draft in the approval queue, addressed to the number stored on their lead record. Nothing
# is sent from chat: the owner approves it in the queue and delivery_bridge sends it through Twilio (consent + STOP rules above). No
# number on file: the draft is shown and the number is asked for (never guessed). Texts not connected: the draft still waits, with the
# Connect card. WhatsApp to a contact has no sending route, so it is a draft to copy, said plainly.
_NOT_NAMES = {"me", "my", "myself", "him", "her", "them", "us", "the", "a", "an", "all", "everyone", "everybody", "people", "leads", "lead", "clients",
              "client", "students", "members", "list", "message", "messages", "template", "templates", "copy", "version", "back", "it", "this", "that", "someone"}
R_TEXT = re.compile(r"^\s*(?:please\s+)?(?:(?:can|could|will) you\s+)?(?:(?:send|draft|write)\s+(?:a\s+)?(?:text|sms|whatsapp)(?:\s+message)?\s+to|text|sms|whatsapp|"
                    r"message)\s+(?!(?:" + "|".join(sorted(_NOT_NAMES)) + r")\b)([A-Za-z][a-zA-Z'-]+(?:\s+(?!(?:to|that|saying|and|about|on|via|if|asking|letting|telling)\b)[A-Z][a-zA-Z'-]+)?)\b[\s,:-]*(.*)$", re.I | re.S)


def _e164(v):
    v = re.sub(r"[\s().-]", "", str(v or ""))
    if v.startswith("00"): v = "+" + v[2:]
    if re.fullmatch(r"07\d{9}", v): v = "+44" + v[1:]
    return v if E164.match(v) else ""


def contacts_named(name):
    """This workspace's stored leads whose full name or first name is `name` (case-insensitive, a "DEMO " prefix ignored), newest first,
    with the mobile number and SMS consent on their record."""
    import json
    from .. import db
    n = re.sub(r"\s+", " ", name or "").strip().lower()
    if len(n) < 2: return []
    try: rows = db.q("SELECT * FROM leads WHERE name IS NOT NULL ORDER BY id DESC LIMIT 5000")
    except Exception: return []
    out, seen = [], set()
    for r in rows:
        full = re.sub(r"^(?:demo|mbang-test)\s+", "", re.sub(r"\s+", " ", str(r.get("name") or "")).strip().lower())
        if not full or not (full == n or (" " not in n and full.split()[0] == n)) or full in seen: continue
        seen.add(full)
        try: a = json.loads(r.get("answers") or "{}") if isinstance(r.get("answers"), str) else (r.get("answers") or {})
        except Exception: a = {}
        a = a if isinstance(a, dict) else {}
        out.append({"id": r.get("id"), "name": str(r.get("name") or "").strip(), "phone": _e164(a.get("phone") or a.get("mobile") or r.get("phone")),
                    "consent": bool(a.get("sms_consent") or a.get("consent")), "demo": bool(r.get("demo"))})
    return out


def _body(first, rest):
    rest = re.sub(r"^(?:to\s+say|saying|and\s+(?:say|tell\s+(?:him|her|them))|to\s+tell\s+(?:him|her|them)|that)\s+", "", (rest or "").strip(), flags=re.I).strip(" .")
    if not rest: return ""
    if re.match(r"(?i)about\s+", rest): return f"Hi {first}, just a quick note about {rest[6:].strip()}."
    if re.match(r"(?i)(?:hi|hey|hello)\b", rest): return rest if rest.endswith((".", "!", "?")) else rest + "."
    s = rest[:1].upper() + rest[1:]
    keep = re.match(r"I\b|I'", s) is not None
    s = s if keep else s[:1].lower() + s[1:]
    return f"Hi {first}, {s}" + ("" if s.endswith((".", "!", "?")) else ".")


def _explicit(text):
    from ..intent_gate import draft_only_request
    text = draft_only_request(text or "")
    m = re.fullmatch(
        r"\s*(?:please\s+)?(?:(?:send|draft|write)\s+(?:a\s+)?(?:follow[- ]?up\s+)?)?"
        r"(?:text|sms)(?: message)?(?: to)?\s+(?:(?:my )?(?:demo )?(?:lead|contact) )?"
        r"(?P<name>[^\W\d_][\w'’-]*(?: [\w'’-]+){0,2}?)?(?:\s+(?:on |at )?)?"
        r"(?P<phone>\+?\d[\d ().-]{6,}\d)?\s+(?:saying|that)\s+(.+)", text or "", re.I | re.S)
    if not m or not (m[1] or m[2]) or (m[2] and not _e164(m[2])): return None
    if m[1] and re.search(r"\b(?:all|everyone|leads|contacts|and|group|list|broadcast)\b", m[1], re.I): return None
    return m[1] or "", _e164(m[2]), m[3].strip()


def chat(X):
    def t_text(turn, sid, c, user):
        from .. import db
        m = R_TEXT.match(turn.user_text or "")
        name, rest = (m.group(1), m.group(2)) if m else ("", "")
        explicit = _explicit(getattr(turn, "raw_text", None) or turn.user_text)
        number = ""
        if explicit: name, number, rest = explicit
        wa = not explicit and bool(re.search(r"\bwhats\s?app\b", turn.user_text or "", re.I))
        if not X._owner_or_coach(turn, sid, user, "Texting a contact"): return {"tool": "sms_draft", "final": True}
        hits = contacts_named(name) if name else []
        if number: hits = [h for h in hits if _e164(h.get("phone")) == number]
        first = re.sub(r"^(?i:demo|mbang-test)\s+", "", hits[0]["name"] if len(hits) == 1 else name).split()[0].title() if (hits or name) else "there"
        if explicit:
            # The delimiter was already parsed. Keep the member's casing and wording.
            body = rest
            if name and not number:
                if not re.match(r"(?i)(?:hi|hey|hello)\b", body):
                    body = f"Hi {first}, {body}"
                if not body.endswith((".", "?", "!")):
                    body += "."
        else:
            body = _body(first, rest)
        if not body:
            turn.step(sid, label="What should the text say?", status="done")
            turn.say(f"What would you like the text to {first} to say? For example: \"text {first} that I'm running 10 minutes late\". Nothing was sent."); return {"tool": "sms_draft", "status": "ask", "final": True}
        if len(hits) > 1:
            turn.step(sid, label=f"{len(hits)} people called {name.title()}", status="done")
            turn.say(f"You have {len(hits)} people called {name.title()} on file: " + ", ".join(f"**{h['name']}**" for h in hits[:5]) + ". Which one? Say their full name and I'll draft it. Nothing was sent.")
            return {"tool": "sms_draft", "status": "ask", "final": True}
        who = hits[0] if hits else None
        if number and not who:
            who = dict(id=None, name=name or "Contact", phone=number, consent=False, demo=db.is_demo_db())
        if who and who.get("phone") and opted_out(who["phone"]):
            turn.step(sid, label="Contact opted out", status="blocked")
            turn.say("This number has opted out. I haven't queued a text.")
            return {"tool": "sms_draft", "status": "blocked", "final": True}
        if wa:
            turn.step(sid, label=f"WhatsApp draft for {first}", status="done")
            turn.say(f"Here's the WhatsApp message for {first} (a draft, not sent):\n\n> {body}\n\nI can't send WhatsApp messages to your contacts, so copy it into WhatsApp yourself"
                     + (f" ({who['phone']})." if who and who.get("phone") else ".") + " Nothing was sent.")
            return {"tool": "sms_draft", "status": "drafted", "final": True}
        if not who or not who.get("phone"):
            turn.step(sid, label=f"No mobile number on file for {first}", status="done")
            turn.say(f"Here's the text for {first} (a draft, not sent):\n\n> {body}\n\nI don't have a mobile number for {first} on file, so it isn't in your approvals yet. "
                     f"Reply with it (like +447700900123) or add it to their lead record, and I'll put it in your approval queue. Nothing was sent.")
            return {"tool": "sms_draft", "status": "no_number", "final": True}
        p = _prep_send({"body": body})
        qid = db.enqueue(None, "followup", "text message", "sms", who["phone"], f"Text to {who['name']}"[:160], p["body"],
                         meta={"prospect_facing": True, "opener": False, "prior_contact": "existing contact on file" if who["id"] else "", "lead_id": who["id"], "name": who["name"],
                               "sms_consent": who["consent"], "source": "chat"}, demo=who["demo"])
        if not qid:
            turn.step(sid, label="Not queued", status="blocked", detail=db.NOT_QUEUED); turn.say(db.NOT_QUEUED + " Nothing was sent."); return {"tool": "sms_draft", "final": True}
        row = db.q("SELECT status FROM queue WHERE id=?", (qid,), one=True) or {}
        held = row.get("status") == "blocked_guardrail"
        turn.step(sid, label=f"Text to {who['name']} waiting for your approval", status="done")
        turn.emit({"t": "card", "kind": "queue", "queued": [{"id": qid, "kind": "text message", "subject": f"Text to {who['name']}"}],
                   "label": "In your approval queue. Nothing is sent until you approve it." + (" A safety check is holding it until you edit it." if held else "")})
        notes = []
        if _mode() != "live":
            X.connect_card(turn, "sms_send", user, note="Connect texts so approved texts can go out.")
            notes.append("Texts aren't connected yet, so even after you approve it nothing goes out until you connect them (tap **Connect** on the card).")
        if not who["consent"]: notes.append(f"{first} hasn't agreed to receive texts on their record, so it can't be sent until they have.")
        turn.say(f"Here's the text to **{who['name']}** ({who['phone']}):\n\n> {p['body']}\n\nIt's waiting in your approval queue"
                 + (" (held by a safety check: edit it there first)" if held else "") + ". Nothing has been sent. " + " ".join(notes))
        return {"tool": "sms_draft", "status": "queued", "queue_id": qid, "final": True}

    def fast(t, tid, user):
        if _explicit(t):
            return ({"action": "tools", "say": "", "calls": [{"tool": "sms_draft"}]}, "fast")
        m = R_TEXT.match(t or "")
        if m and not re.search(r"\b(?:template|templates|sequence|campaign|all my|my leads|everyone|broadcast|ideas?|examples?|script|overlays?|copy)\b", t, re.I) \
                and (m.group(1)[:1].isupper() or contacts_named(m.group(1))):   # "text overlays for my reel" is not a person
            return ({"action": "tools", "say": "", "calls": [{"tool": "sms_draft"}]}, "fast")
    X.add_area_chat({"sms_draft": t_text}, "Text messages", fast,
                    "- sms_draft: 'text Jane that ...': a text to one named contact, put in the approval queue addressed to the number on their record (never sent from chat). args: none")
