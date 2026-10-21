"""Telegram channel adapter + voice calls (SPEC_MBANG_v2.md §12 rows 14-16). Built against a LOCAL MOCK transport only.

Go-live needs: a Telegram bot token (Telegram) / a voice provider (calls). Neither exists here, so:
  * Inbound Telegram updates are accepted in Telegram's own Update JSON shape (webhook route or the in-app simulator), so the real
    bot only needs a transport swap. Members link their Telegram account to their app login with a one-time code (/start CODE).
  * Every reply the bot writes is an OUTGOING message, so it goes to the approval queue as a draft (agent 'telegram'). Approving it
    "delivers" it on the MOCK transport only: a row in channel_messages marked delivered_mock. Nothing reaches Telegram.
  * Group chats: the bot answers only when addressed (/ask, @mention or a reply), and keeps each member's identity separate.
  * Voice: consent first, a minutes quota, a "thinking" line while the coach works, utterances arrive as text (the provider's STT
    would supply them), the transcript is saved as a chat thread, and a cited recap + any action items are queued for approval.
Zero AI while ai_token_budget is 0: the coach answers from replay or rules-only retrieval (labelled), see coach.run(no_budget=...)."""
import hashlib, hmac, json, re, secrets, time
from . import db, settings, guardrails
from .runtime import scrub

GO_LIVE = {"telegram": "needs a Telegram bot token", "voice": "needs a voice provider"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS channel_links(id INTEGER PRIMARY KEY, channel TEXT, external_id TEXT, username TEXT, code TEXT, created REAL, linked REAL);
CREATE TABLE IF NOT EXISTS channel_messages(id INTEGER PRIMARY KEY, channel TEXT, direction TEXT, chat_id TEXT, chat_type TEXT, external_user TEXT,
  username TEXT, text TEXT, status TEXT, run_id INTEGER, queue_id INTEGER, thread_id INTEGER, created REAL);
CREATE TABLE IF NOT EXISTS voice_sessions(id INTEGER PRIMARY KEY, username TEXT, consent INTEGER, started REAL, ended REAL, seconds REAL DEFAULT 0,
  transcript TEXT, thread_id INTEGER, recap_queue_id INTEGER, status TEXT);
"""
def init():
    for s in SCHEMA.strip().split(";"):
        if s.strip(): db.x(s)

def _budget_off():
    try: return int(settings.get("ai_token_budget", 0) or 0) <= 0
    except (TypeError, ValueError): return True

def ask_coach(question, username=None):
    """Coach answer for a channel (no UI). Budget 0 -> replay/rules-only, labelled."""
    from .agents import coach
    out = coach.run(question, no_budget=_budget_off())
    label = (out.get("replayed") or {}).get("label") or (out.get("budget_note") or "")
    return out, label

def _plain(md, n=1800):
    t = re.sub(r"\*\*|__|`", "", md or ""); t = re.sub(r"\[(S\d+)\]", r"[\1]", t)
    return (t[:n] + "…") if len(t) > n else t

# ---------------- Telegram ----------------
def link_code(username, by):
    code = secrets.token_hex(3).upper()
    db.x("INSERT INTO channel_links(channel,external_id,username,code,created) VALUES('telegram',NULL,?,?,?)", (username, code, time.time()))
    db.audit(by, "telegram_link_code", f"user:{username}", "one-time code issued"); return code

def linked_user(tg_id):
    r = db.q("SELECT username FROM channel_links WHERE channel='telegram' AND external_id=? AND linked IS NOT NULL ORDER BY id DESC LIMIT 1", (str(tg_id),), one=True)
    if not r: return None
    u = db.q("SELECT username, role, display, student_id FROM users WHERE username=?", (r["username"],), one=True)
    return dict(u) if u else None

def _log(direction, chat, frm, username, text, status, **kw):
    return db.x("INSERT INTO channel_messages(channel,direction,chat_id,chat_type,external_user,username,text,status,run_id,queue_id,thread_id,created) "
                "VALUES('telegram',?,?,?,?,?,?,?,?,?,?,?)", (direction, str(chat.get("id")), chat.get("type", "private"), str(frm.get("id")), username,
                scrub(text or "")[:4000], status, kw.get("run_id"), kw.get("queue_id"), kw.get("thread_id"), time.time()))

def _reply(chat, frm, user, text, run_id=None, kind="reply"):
    """Every bot reply is a draft behind approval; the mock transport delivers it only after approval."""
    g = guardrails.check(text)
    if g.get("blocked"): text = "I can't send that answer as written. A coach will follow up."
    mid = _log("out", chat, frm, user and user["username"], text, "pending_approval", run_id=run_id)
    qid = db.enqueue(run_id, "telegram", f"telegram {kind}", "telegram (MOCK transport)", (user or {}).get("display") or f"tg:{frm.get('id')}",
                     f"Telegram reply to {(user or {}).get('display') or 'unlinked user'}", text,
                     {"channel_message": mid, "chat_id": chat.get("id"), "transport": "mock", "go_live": GO_LIVE["telegram"], "prospect_facing": False}, True)
    db.x("UPDATE channel_messages SET queue_id=? WHERE id=?", (qid, mid))
    return {"message_id": mid, "queue_id": qid, "text": text, "status": "pending_approval"}

HELP = ("Commands: /ask <question> - ask the coach (cited) · /checkin outreach=50 booked=4 shown=3 clients=1 revenue=3000 - log your week · "
        "/profile - your business profile · /help. In a group, start with /ask or mention me.")

def handle_update(update, bot_username=None):
    """Process one Telegram Update dict. Returns what happened (the simulator shows it)."""
    bot_username = bot_username or settings.get("telegram_bot_username", "coach_bot")
    msg = update.get("message") or update.get("edited_message") or {}
    text = (msg.get("text") or msg.get("caption") or "").strip(); chat = msg.get("chat") or {}; frm = msg.get("from") or {}
    if not msg or not frm.get("id"): return {"ignored": "no message"}
    if frm.get("is_bot"): return {"ignored": "message from a bot"}
    group = chat.get("type") in ("group", "supergroup")
    user = linked_user(frm["id"])
    _log("in", chat, frm, user and user["username"], text, "received")
    m = re.match(r"^/start(?:@\w+)?\s+([A-F0-9]{6})$", text, re.I)
    if m:
        row = db.q("SELECT * FROM channel_links WHERE channel='telegram' AND code=? AND linked IS NULL", (m.group(1).upper(),), one=True)
        if not row or time.time() - row["created"] > 86400: return {"action": "link_failed", "reply": _reply(chat, frm, None, "That code didn't work or has expired. Ask your coach for a new one.", kind="link")}
        db.x("UPDATE channel_links SET external_id=?, linked=?, code=NULL WHERE id=?", (str(frm["id"]), time.time(), row["id"]))
        db.audit("telegram", "telegram_linked", f"user:{row['username']}", f"tg:{frm['id']}")
        u = linked_user(frm["id"])
        return {"action": "linked", "user": u["username"], "reply": _reply(chat, frm, u, f"Linked. Hi {u['display']}. " + HELP, kind="link")}
    addressed = (not group) or text.startswith("/") or f"@{bot_username}".lower() in text.lower() or bool((msg.get("reply_to_message") or {}).get("from", {}).get("is_bot"))
    if not addressed: return {"ignored": "group message not addressed to the bot"}
    if not user:
        return {"action": "unlinked", "reply": _reply(chat, frm, None, "I don't know you yet. Ask your coach for a link code, then send /start CODE.", kind="link")}
    clean = re.sub(rf"@{re.escape(bot_username)}", "", text, flags=re.I).strip()
    if re.match(r"^/help", clean): return {"action": "help", "reply": _reply(chat, frm, user, HELP)}
    if re.match(r"^/profile", clean):
        from . import workers
        p = workers.get_profile(user["username"]); d = p["data"]
        body = "Your business profile: " + ("; ".join(f"{k.replace('_', ' ')}: {v}" for k, v in list(d.items())[:8]) if d else "empty. Fill it in the app (Profile).")
        return {"action": "profile", "reply": _reply(chat, frm, user, body)}
    m = re.match(r"^/checkin\b(.*)$", clean, re.I | re.S)
    if m:
        if not user.get("student_id"): return {"action": "checkin_refused", "reply": _reply(chat, frm, user, "Check-ins are for students' own accounts.")}
        vals = {k: float(v) for k, v in re.findall(r"(outreach|booked|shown|clients|revenue)\s*[=:]\s*(\d+(?:\.\d+)?)", m.group(1), re.I)}
        if not vals: return {"action": "checkin_help", "reply": _reply(chat, frm, user, "Send it like: /checkin outreach=50 booked=4 shown=3 clients=1 revenue=3000")}
        wk = time.strftime("%G-W%V")
        db.x("INSERT INTO checkins(student_id,week,outreach,calls_booked,calls_shown,clients,revenue,blockers,mood,demo) VALUES(?,?,?,?,?,?,?,?,?,1)",
             (user["student_id"], wk, int(vals.get("outreach", 0)), int(vals.get("booked", 0)), int(vals.get("shown", 0)), int(vals.get("clients", 0)), vals.get("revenue", 0), "via Telegram (mock)", None))
        db.x("UPDATE students SET last_checkin=? WHERE id=?", (time.strftime("%Y-%m-%d"), user["student_id"]))
        sr = f" Show rate {round(100 * vals['shown'] / vals['booked'])}%." if vals.get("booked") else ""
        return {"action": "checkin", "week": wk, "reply": _reply(chat, frm, user, f"Logged {wk}.{sr} Your coach sees it in Accountability.")}
    q = re.sub(r"^/ask(?:@\w+)?\s*", "", clean, flags=re.I).strip()
    if not q: return {"action": "empty", "reply": _reply(chat, frm, user, HELP)}
    out, label = ask_coach(q, user["username"])
    cites = [f"[{c.get('ref')}] {c.get('title')}" + (f" at {c['at']}" if c.get("at") else f", lines {c['lines']}" if c.get("lines") else "") for c in (out.get("citations") or []) if c.get("title")][:4]
    body = _plain(out.get("answer", "")) + (("\n\nSources:\n" + "\n".join(cites)) if cites else "") + (f"\n\n({label})" if label else "")
    return {"action": "answer", "covered": out.get("covered"), "run_id": out.get("_run_id"), "reply": _reply(chat, frm, user, body, run_id=out.get("_run_id"))}

def deliver_mock(queue_row):
    """Called when a telegram queue item is approved: MOCK delivery only (no network)."""
    meta = queue_row.get("meta") or {}
    mid = meta.get("channel_message")
    if mid: db.x("UPDATE channel_messages SET status='delivered_mock', text=? WHERE id=?", (scrub(queue_row.get("body") or "")[:4000], mid))
    db.audit(queue_row.get("decided_by") or "owner", "telegram_mock_delivered", f"queue:{queue_row['id']}", "MOCK transport: nothing sent to Telegram")
    return "Delivered on the MOCK Telegram transport only (no bot token; nothing reached Telegram)."

def verify_secret(given):
    s = settings.get("telegram_webhook_secret")
    return bool(s) and hmac.compare_digest(str(given), str(s))

def conversation(chat_id=None, limit=100):
    if chat_id: return db.q("SELECT * FROM channel_messages WHERE chat_id=? ORDER BY id DESC LIMIT ?", (str(chat_id), limit))
    return db.q("SELECT * FROM channel_messages ORDER BY id DESC LIMIT ?", (limit,))

# ---------------- Voice (mock provider) ----------------
WORDS_PER_SEC = 2.5   # speech-time estimate for the quota (mock provider: no audio)
def voice_quota(username):
    q = float(settings.get("voice_minutes_quota", 60) or 0)
    month = time.strftime("%Y-%m"); start = time.mktime(time.strptime(month + "-01", "%Y-%m-%d"))
    used = (db.q("SELECT COALESCE(SUM(seconds),0) s FROM voice_sessions WHERE username=? AND started>=?", (username, start), one=True) or {}).get("s", 0) / 60
    return {"quota_min": q, "used_min": round(used, 1), "left_min": round(max(0, q - used), 1)}

def voice_start(user, consent):
    if not consent: raise ValueError("Voice calls need the caller's consent to record and transcribe first.")
    if voice_quota(user["username"])["left_min"] <= 0: raise ValueError("Monthly voice minutes used up.")
    sid = db.x("INSERT INTO voice_sessions(username,consent,started,transcript,status) VALUES(?,?,?,?,?)", (user["username"], 1, time.time(), "[]", "live"))
    db.audit(user["username"], "voice_started", f"voice:{sid}", "MOCK provider, consent given"); return sid

def _sess(sid, user):
    s = db.q("SELECT * FROM voice_sessions WHERE id=?", (sid,), one=True)
    if not s or (s["username"] != user["username"] and user["role"] != "owner"): raise PermissionError("not your call")
    return s

ACTION_RX = re.compile(r"\b(remind me|book|schedule|send|follow up|email|text|message|call back)\b", re.I)
def voice_say(sid, user, text):
    s = _sess(sid, user)
    if s["status"] != "live": raise ValueError("call has ended")
    if voice_quota(user["username"])["left_min"] <= 0: raise ValueError("Monthly voice minutes used up.")
    tr = json.loads(s["transcript"] or "[]"); text = scrub(text)[:2000]
    tr.append({"who": "caller", "text": text, "t": time.time()})
    thinking = "One moment, checking the course material…"
    out, label = ask_coach(text, user["username"])
    ans = _plain(out.get("answer", ""), 900)
    tr.append({"who": "coach", "text": ans, "t": time.time(), "run_id": out.get("_run_id"), "citations": out.get("citations", [])[:4], "label": label})
    secs = (len(text.split()) + len(ans.split())) / WORDS_PER_SEC
    db.x("UPDATE voice_sessions SET transcript=?, seconds=seconds+? WHERE id=?", (json.dumps(tr, default=str), secs, sid))
    return {"thinking": thinking, "answer": ans, "label": label, "tts": "mock (no audio: needs a voice provider)", "citations": out.get("citations", [])[:4],
            "action_item": bool(ACTION_RX.search(text)), "quota": voice_quota(user["username"])}

def voice_end(sid, user):
    from . import threads
    s = _sess(sid, user)
    if s["status"] != "live": return {"already": True, "thread_id": s["thread_id"], "recap_queue_id": s["recap_queue_id"]}
    tr = json.loads(s["transcript"] or "[]")
    tid = threads.create(user, "Voice call " + time.strftime("%d %b %H:%M"), source="voice")
    for t in tr: threads.add_message(tid, "user" if t["who"] == "caller" else "assistant", t["text"], run_id=t.get("run_id"), meta={"citations": t.get("citations"), "voice": True})
    cites = sorted({(c.get("ref") or c.get("title") or "") for t in tr for c in (t.get("citations") or [])} - {""})
    actions = [t["text"] for t in tr if t["who"] == "caller" and ACTION_RX.search(t["text"])]
    recap = (f"Recap of your call ({len([t for t in tr if t['who'] == 'caller'])} questions).\n\n"
             + "\n".join(f"- You asked: {t['text'][:160]}" for t in tr if t["who"] == "caller")
             + ("\n\nSources used: " + "; ".join(cites[:8]) if cites else "")
             + ("\n\nAction items (not done: each needs your approval):\n" + "\n".join(f"- {a[:160]}" for a in actions) if actions else ""))
    qid = db.enqueue(None, "voice", "call recap", "in-app (MOCK voice provider)", user.get("display") or user["username"], "Voice call recap", recap,
                     {"voice_session": sid, "thread_id": tid, "actions": actions, "go_live": GO_LIVE["voice"], "prospect_facing": False}, True)
    db.x("UPDATE voice_sessions SET status='ended', ended=?, thread_id=?, recap_queue_id=? WHERE id=?", (time.time(), tid, qid, sid))
    db.audit(user["username"], "voice_ended", f"voice:{sid}", f"thread:{tid} recap queue:{qid}")
    return {"thread_id": tid, "recap_queue_id": qid, "recap": recap, "actions": actions, "quota": voice_quota(user["username"])}
