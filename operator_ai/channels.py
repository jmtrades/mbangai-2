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
import contextvars, hashlib, hmac, json, re, secrets, time
from . import db, settings, guardrails
from .runtime import scrub

GO_LIVE = {"telegram": "needs a connected Telegram bot", "voice": "needs a voice provider",
           "slack": "needs a connected Slack app and approval", "email": "needs a mailbox (inbound route + sending domain) and approval",
           "sms": "needs an SMS provider and a real number", "phone": "needs a voice provider and a real number",
           "instagram": "needs a connected Instagram account and approval",
           "whatsapp": "needs a connected WhatsApp Business number, live sending and approval"}
LABEL = {"telegram": "Telegram", "slack": "Slack", "email": "Email", "sms": "SMS", "phone": "Phone", "instagram": "Instagram DM"}
CH = contextvars.ContextVar("channel", default="telegram")   # which adapter is handling the current update
# D7: True while the owner's in-app simulator drives a channel. A practice /checkin is then saved as DEMO, so its made-up numbers never
# reach Accountability, the command centre or any metric as if they were real.
SIMULATED = contextvars.ContextVar("channel_simulated", default=False)
def simulate(fn, *a, **kw):
    tok = SIMULATED.set(True)
    try: return fn(*a, **kw)
    finally: SIMULATED.reset(tok)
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
    from . import exec_hub
    exec_hub.add_columns("channel_messages", ("provider_message_id TEXT", "delivery_status TEXT"))

def _budget_off():
    try: from . import llm as _llm; return _llm.budget_zero()   # A1: one gate
    except (TypeError, ValueError): return True

def _memory_history(username, question):
    """The same member memory chat uses, in the form the coach reads. Only for that member's own private conversation."""
    if not username: return None
    from . import member_memory
    try: block = member_memory.block(username, question)
    except Exception: return None
    return [{"role": "student", "text": "MEMBER MEMORY (what this member told us):\n" + block}] if block else None

def ask_coach(question, username=None, private=True):
    """Coach answer for a channel (no UI). Budget 0 -> replay/rules-only, labelled."""
    from . import untrusted
    question = untrusted.strip_directives(question)
    from .agents import coach
    from . import demo_ai, translate
    if db.is_demo_db() and _budget_off() and demo_ai.on():
        # DEMO tenant has no AI budget of its own: same cited, coverage-gated brain as the voice coach, on the owner's existing budget
        # (capped, deadline, OPERATOR_VOICE_DEMO_AI=0 off). Answers in the language the member wrote in; [S#] citations kept.
        try:
            from . import voice_agent
            o = voice_agent.coach_brain(question, translate.detect(question), form="text")
            if o.get("label", "").startswith("Answer") and not o.get("best_practice"):
                return {"answer": o["answer"], "covered": o["covered"], "citations": o["citations"]}, o["label"]
        except Exception:
            pass
    out = coach.run(question, history=_memory_history(username, question) if private else None, no_budget=_budget_off())
    out = {**out, "answer": coach.display(out.get("answer") or "", question=question)}
    label = (out.get("replayed") or {}).get("label") or (out.get("budget_note") or "")
    return out, label

def _plain(md, n=1800):
    t = re.sub(r"\*\*|__|`", "", md or ""); t = re.sub(r"\[(S\d+)\]", r"[\1]", t)
    return (t[:n] + "…") if len(t) > n else t

# ---------------- Telegram ----------------
def link_code(username, by, channel="telegram"):
    code = secrets.token_hex(3).upper()
    db.x("INSERT INTO channel_links(channel,external_id,username,code,created) VALUES(?,NULL,?,?,?)", (channel, username, code, time.time()))
    db.audit(by, f"{channel}_link_code", f"user:{username}", "one-time code issued"); return code

def linked_user(tg_id):
    r = db.q("SELECT username FROM channel_links WHERE channel=? AND external_id=? AND linked IS NOT NULL ORDER BY id DESC LIMIT 1", (CH.get(), str(tg_id)), one=True)
    if not r: return None
    u = db.q("SELECT username, role, display, student_id FROM users WHERE username=?", (r["username"],), one=True)
    return dict(u) if u else None

def _log(direction, chat, frm, username, text, status, **kw):
    return db.x("INSERT INTO channel_messages(channel,direction,chat_id,chat_type,external_user,username,text,status,run_id,queue_id,thread_id,created) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", (CH.get(), direction, str(chat.get("id")), chat.get("type", "private"), str(frm.get("id")), username,
                scrub(text or "")[:4000], status, kw.get("run_id"), kw.get("queue_id"), kw.get("thread_id"), time.time()))

def _reply(chat, frm, user, text, run_id=None, kind="reply", coaching=False):
    """Every bot reply is a draft behind approval; the mock transport delivers it only after approval.
    coaching=True only for a cited coach answer to a linked member: pricing their own offer is coaching, not outreach."""
    coaching = bool(coaching and user)
    g = guardrails.check(text, coaching=coaching)
    if g.get("blocked"): text = "I can't send that answer as written. A coach will follow up."
    ch = CH.get()
    # master d3: a reply to the linked member themself, in a private chat, goes straight to them when the channel is live (no approval:
    # it is their own question). Groups, unlinked people and anything the guard blocked stay drafts; a closed gate falls back to a draft.
    if user and not g.get("blocked") and chat.get("type", "private") == "private" and not SIMULATED.get():
        try:
            from . import channels_ext
            if channels_ext.live_state(ch)["live"]:
                mid = _log("out", chat, frm, user["username"], text, "sending", run_id=run_id)
                channels_ext.deliver_self(ch, mid, chat.get("id"), text, user["username"])
                return {"message_id": mid, "queue_id": None, "text": text, "status": "delivered_live"}
        except Exception as e:
            try: db.audit(user["username"], f"{ch}_self_reply_held", "channel", f"kept as a draft: {type(e).__name__}")
            except Exception: pass
    mid = _log("out", chat, frm, user and user["username"], text, "pending_approval", run_id=run_id)
    # The stored mock adapter audit records the concrete requirement. Member
    # views use GO_LIVE so old and new rows show the same connection advice.
    requirement = "needs a Telegram bot token" if ch == "telegram" else GO_LIVE[ch]
    qid = db.enqueue(run_id, ch, f"{ch} {kind}", f"{ch} (MOCK transport)", (user or {}).get("display") or f"{ch}:{frm.get('id')}",
                     f"{LABEL[ch]} reply to {(user or {}).get('display') or 'unlinked user'}", text,
                     {"channel_message": mid, "chat_id": chat.get("id"), "transport": "mock", "go_live": requirement, "prospect_facing": False, "coaching": coaching,
                      "conn_stamp": _conn_stamp(ch)}, True)
    db.x("UPDATE channel_messages SET queue_id=? WHERE id=?", (qid, mid))
    return {"message_id": mid, "queue_id": qid, "text": text, "status": "pending_approval"}

CONN_ID = {"sms": "twilio"}   # channel -> connection id when they differ

def _conn_stamp(ch):
    """Connection generation + account fingerprint at queue time, re-checked before a live send (exec_hub.conn_block)."""
    try:
        from . import exec_hub
        return exec_hub.conn_stamp(CONN_ID.get(ch, ch))
    except Exception: return None

HELP = ("Commands: /ask <question> - ask the coach (cited) · /checkin outreach=50 booked=4 shown=3 clients=1 revenue=3000 - log your week · "
        "/profile - your business profile · /help. In a group, start with /ask or mention me.")

def _first_delivery(event_id):
    """Providers retry and signed events can be re-posted: one provider event makes one draft. No id from the provider means no dedupe."""
    if event_id in (None, ""): return True
    db.x("CREATE TABLE IF NOT EXISTS channel_seen (key TEXT PRIMARY KEY, at REAL)")
    return db.xn("INSERT OR IGNORE INTO channel_seen (key, at) VALUES (?,?)", (f"{CH.get()}:{event_id}", time.time())) == 1

def handle_update(update, bot_username=None):
    """Process one Telegram Update dict. Returns what happened (the simulator shows it)."""
    if not _first_delivery(update.get("update_id")): return {"ignored": "duplicate delivery"}
    bot_username = bot_username or settings.get("telegram_bot_username", "coach_bot")
    msg = update.get("message") or update.get("edited_message") or {}
    text = str(msg.get("text") or msg.get("caption") or "").strip(); chat = msg.get("chat") or {}; frm = msg.get("from") or {}
    if not isinstance(chat, dict) or not isinstance(frm, dict): return {"ignored": "malformed message"}
    if not msg or not frm.get("id"): return {"ignored": "no message"}
    if frm.get("is_bot"): return {"ignored": "message from a bot"}
    group = chat.get("type") in ("group", "supergroup")
    user = linked_user(frm["id"])
    _log("in", chat, frm, user and user["username"], text, "received")
    m = re.match(r"^/start(?:@\w+)?\s+([A-F0-9]{6})$", text, re.I)
    if m:
        row = db.q("SELECT * FROM channel_links WHERE channel=? AND code=? AND linked IS NULL", (CH.get(), m.group(1).upper()), one=True)
        if not row or time.time() - row["created"] > 86400: return {"action": "link_failed", "reply": _reply(chat, frm, None, "That code didn't work or has expired. Ask your coach for a new one.", kind="link")}
        db.x("UPDATE channel_links SET external_id=?, linked=?, code=NULL WHERE id=?", (str(frm["id"]), time.time(), row["id"]))
        db.audit(CH.get(), f"{CH.get()}_linked", f"user:{row['username']}", f"{CH.get()}:{frm['id']}")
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
        db.x("INSERT INTO checkins(student_id,week,outreach,calls_booked,calls_shown,clients,revenue,blockers,mood,demo) VALUES(?,?,?,?,?,?,?,?,?,?)",   # demo only in the demo database
             (user["student_id"], wk, int(vals.get("outreach", 0)), int(vals.get("booked", 0)), int(vals.get("shown", 0)), int(vals.get("clients", 0)), vals.get("revenue", 0), f"via {LABEL[CH.get()]} ({'simulator, DEMO' if SIMULATED.get() else 'mock'})", None, int(db.is_demo_db() or SIMULATED.get())))
        if not SIMULATED.get(): db.x("UPDATE students SET last_checkin=? WHERE id=?", (time.strftime("%Y-%m-%d"), user["student_id"]))
        sr = f" Show rate {round(100 * vals['shown'] / vals['booked'])}%." if vals.get("booked") else ""
        if SIMULATED.get(): return {"action": "checkin", "week": wk, "demo": True, "reply": _reply(chat, frm, user, f"Practice check-in for {wk} saved as DEMO (made-up numbers, not counted anywhere).")}
        return {"action": "checkin", "week": wk, "reply": _reply(chat, frm, user, f"Logged {wk}.{sr} Your coach sees it in Accountability.")}
    q = re.sub(r"^/ask(?:@\w+)?\s*", "", clean, flags=re.I).strip()
    if not q: return {"action": "empty", "reply": _reply(chat, frm, user, HELP)}
    out, label = ask_coach(q, user["username"], private=not group)
    cites = [f"[{c.get('ref')}] {c.get('title')}" + (f" at {c['at']}" if c.get("at") else f", lines {c['lines']}" if c.get("lines") else "") for c in (out.get("citations") or []) if c.get("title")][:4]
    if _lessons_hidden(user): cites = []   # live-fixes-4: a member is never told which lesson advice comes from
    ans_t = _plain(out.get("answer", ""))
    if _lessons_hidden(user):
        from . import attribution as _atc; ans_t = _atc.no_lessons_text(ans_t)
    body = ans_t + (("\n\nSources:\n" + "\n".join(cites)) if cites else "") + (f"\n\n({label})" if label else "")
    return {"action": "answer", "covered": out.get("covered"), "run_id": out.get("_run_id"), "reply": _reply(chat, frm, user, body, run_id=out.get("_run_id"), coaching=True)}

def _lessons_hidden(user=None):
    from . import attribution
    return attribution.hide_lessons(user)

def deliver_mock(queue_row):
    """Called when a channel queue item (telegram/slack/email/sms) is approved: MOCK delivery only (no network)."""
    meta = queue_row.get("meta") or {}
    mid = meta.get("channel_message")
    if mid: db.x("UPDATE channel_messages SET status='delivered_mock', text=? WHERE id=?", (scrub(queue_row.get("body") or "")[:4000], mid))
    ch = queue_row.get("agent") if queue_row.get("agent") in LABEL else "telegram"
    db.audit(queue_row.get("decided_by") or "owner", f"{ch}_mock_delivered", f"queue:{queue_row['id']}", f"MOCK transport: nothing sent to {LABEL[ch]}")
    if _real():   # the real instance never calls a mock "delivered": the channel simply is not connected yet
        return f"Not sent: {LABEL[ch]} is not connected ({GO_LIVE[ch]}). The approved reply is saved in the app; nothing left it."
    return f"Delivered on the MOCK {LABEL[ch]} transport only ({GO_LIVE[ch]}; nothing left the app)."

def _real():
    from . import live_ops
    return live_ops.real()

def _vault(cid, field):
    """Real owner: secrets come from the encrypted connection vault; the pitch demo keeps its local mock secret."""
    from . import live_ops, connections
    return connections.get(cid, field) if live_ops.real() else None

def verify_secret(given):
    s = _vault("telegram", "webhook_secret") or (None if _real() else settings.get("telegram_webhook_secret"))
    return bool(s) and hmac.compare_digest(str(given), str(s))

def conversation(chat_id=None, limit=100, channel=None):
    w, a = ["1=1"], []
    if chat_id: w.append("chat_id=?"); a.append(str(chat_id))
    if channel: w.append("channel=?"); a.append(channel)
    return db.q(f"SELECT * FROM channel_messages WHERE {' AND '.join(w)} ORDER BY id DESC LIMIT ?", (*a, limit))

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
    thinking = "One moment…"
    out, label = ask_coach(text, user["username"])
    ans = _plain(out.get("answer", ""), 900)
    _cites = [] if _lessons_hidden(user) else out.get("citations", [])[:4]   # live-fixes-4
    if _lessons_hidden(user):
        from . import attribution as _atc; ans = _atc.no_lessons_text(ans)
    tr.append({"who": "coach", "text": ans, "t": time.time(), "run_id": out.get("_run_id"), "citations": _cites, "label": label})
    secs = (len(text.split()) + len(ans.split())) / WORDS_PER_SEC
    db.x("UPDATE voice_sessions SET transcript=?, seconds=seconds+? WHERE id=?", (json.dumps(tr, default=str), secs, sid))
    return {"thinking": thinking, "answer": ans, "label": label, "tts": "mock (no audio: needs a voice provider)", "citations": _cites,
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

# ---------------- Slack, email, SMS and phone: the same coach behind each MOCK adapter ----------------
# Each adapter maps the provider's own inbound shape onto the shared update handler above, so linking (/start CODE), commands,
# group rules, guardrails and "every reply is an approval-queue draft" are identical on every channel. Nothing is sent anywhere.
def _as(channel, fn, *a, **k):
    tok = CH.set(channel)
    try: return fn(*a, **k)
    finally: CH.reset(tok)

def slack_verify(ts, body: bytes, sig):
    """Slack's v0 request signature, checked against the LOCAL mock signing secret (no real Slack app exists)."""
    secret = _vault("slack", "signing_secret") or (None if _real() else settings.get("slack_signing_secret"))
    if not secret or not ts or not sig: return False
    if abs(time.time() - float(ts)) > 300: return False
    mine = "v0=" + hmac.new(str(secret).encode(), f"v0:{ts}:".encode() + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(mine, str(sig))

def slack_event(payload):
    """Slack Events API payload (url_verification, event_callback with message / app_mention)."""
    if payload.get("type") == "url_verification": return {"challenge": payload.get("challenge")}
    if not _as("slack", _first_delivery, payload.get("event_id")): return {"ignored": "duplicate delivery"}
    ev = payload.get("event") or {}
    if not isinstance(ev, dict): return {"ignored": "malformed event"}
    if ev.get("bot_id") or ev.get("subtype"): return {"ignored": "bot message or edit"}
    if ev.get("type") not in ("message", "app_mention"): return {"ignored": f"event {ev.get('type')}"}
    bot = settings.get("slack_bot_user_id", "U0COACH")
    text = str(ev.get("text") or "").replace(f"<@{bot}>", "@coach").strip()
    if ev.get("type") == "app_mention" and "@coach" not in text: text = "@coach " + text
    dm = ev.get("channel_type") == "im"
    upd = {"message": {"text": text, "chat": {"id": ev.get("channel"), "type": "private" if dm else "group"}, "from": {"id": ev.get("user")},
                       "reply_to_message": None}}
    return _as("slack", handle_update, upd, bot_username="coach")

def email_verify(ts, body: bytes, sig):
    """Inbound email webhook signature: HMAC-SHA256 over "<timestamp>.<raw body>" with this workspace's own secret, five-minute window. No secret, no entry."""
    secret = _vault("email", "inbound_signing_secret") or (None if _real() else settings.get("email_inbound_signing_secret"))
    if not secret or not ts or not sig: return False
    try:
        if abs(time.time() - float(ts)) > 300: return False
    except (TypeError, ValueError): return False
    mine = hmac.new(str(secret).encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(mine, str(sig))

def email_webhook(msg):
    """A provider's signed inbound email. One draft for one message id, however often it is retried."""
    if not msg.get("message_id"): return {"ignored": "no message id"}
    if not _as("email", _first_delivery, msg.get("message_id")): return {"ignored": "duplicate delivery"}
    return email_inbound(msg)

QUOTED = re.compile(r"^(>|On .{5,80} wrote:$|-----Original Message-----)")
def email_inbound(msg):
    """Inbound email (provider-neutral: from, subject, text). Quoted history and signatures are dropped; a plain email is a question."""
    frm = str(msg.get("from") or "").strip().lower(); m = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", frm); frm = m.group(0) if m else ""
    if not frm: return {"ignored": "no sender"}
    body = []
    for line in str(msg.get("text") or "").splitlines():
        if QUOTED.match(line.strip()) or line.strip() == "--": break
        body.append(line)
    body = "\n".join(body).strip(); subj = re.sub(r"^(re|fwd?):\s*", "", str(msg.get("subject") or "").strip(), flags=re.I)
    from . import lead_search; lead_search.on_inbound_reply("email", frm, body)   # NEW-07: a prospect's "unsubscribe" is honoured first
    cmd = re.search(r"(?m)^\s*(/(?:start|checkin|profile|help)\b.*)$", body)
    text = cmd.group(1).strip() if cmd else "/ask " + " ".join(x for x in (subj, body) if x)[:2000]
    upd = {"message": {"text": text, "chat": {"id": frm, "type": "private"}, "from": {"id": frm}}}
    return _as("email", handle_update, upd)

# The mock only accepts numbers from ranges reserved for fiction (no real number is ever stored or "texted"):
# North America 555-0100..0199 and Ofcom's UK drama ranges (07700 900000-900999, 020 7946 0000-0999).
FICTIONAL = re.compile(r"^\+1\d{3}55501\d\d$|^\+447700900\d{3}$|^\+442079460\d{3}$")
def _number(n):
    n = re.sub(r"[\s()-]", "", str(n or ""))
    if n.startswith("07"): n = "+44" + n[1:]
    if not FICTIONAL.match(n): raise ValueError("The mock accepts fictional numbers only (555-01xx, 07700 900xxx, 020 7946 0xxx). " + GO_LIVE["sms"] + ".")
    return n

def sms_inbound(form):
    """Twilio-shaped inbound SMS (From, Body). Links, commands and questions work as on Telegram; replies are queued drafts."""
    if form.get("MessageStatus") and not form.get("Body"):
        from . import channels_ext
        return channels_ext.record_delivery("sms", form.get("MessageSid"), form.get("MessageStatus"))
    n = _number(form.get("From")); text = (form.get("Body") or "").strip()
    if not _as("sms", _first_delivery, form.get("MessageSid")): return {"ignored": "duplicate delivery"}
    from . import lead_search; lead_search.on_inbound_reply("sms", n, text)   # NEW-07
    try:   # Auto-dial: "stop" / "don't call" -> do-not-call at once; "call me" -> an opt-in with this message as its source
        from . import auto_dial; auto_dial.on_inbound_message(n, text, "sms")
    except Exception: pass
    if text and not text.startswith("/") and not re.match(r"^start\s+[A-F0-9]{6}$", text, re.I): text = "/ask " + text
    text = re.sub(r"^start\s+", "/start ", text, flags=re.I)
    upd = {"message": {"text": text[:1600], "chat": {"id": n, "type": "private"}, "from": {"id": n}}}
    return _as("sms", handle_update, upd)

def phone_call(payload):
    """MOCK inbound phone call: the caller's number must be linked (via SMS 'start CODE'), consent is asked first (keypad 1 or 'yes'),
    then each utterance runs through the same voice session as the web call (quota, thinking line, saved thread, cited recap)."""
    n = _number(payload.get("from"))
    user = _as("sms", linked_user, n)
    if not user: return {"action": "unlinked", "say": "This number isn't linked yet. Text START and your code first."}
    full = db.q("SELECT username, role, display, student_id FROM users WHERE username=?", (user["username"],), one=True)
    consent = str(payload.get("consent", "")).strip().lower() in ("1", "yes", "true")
    if not consent: return {"action": "no_consent", "say": "No problem. This call isn't recorded and nothing was processed. Goodbye."}
    u = dict(full); sid = voice_start(u, True)
    db.x("UPDATE voice_sessions SET status='live' WHERE id=?", (sid,))
    turns = [voice_say(sid, u, t) for t in (payload.get("utterances") or [])[:20] if str(t).strip()]
    end = voice_end(sid, u)
    db.audit(u["username"], "phone_mock_call", f"voice:{sid}", f"number {n[:6]}… MOCK, {GO_LIVE['phone']}")
    return {"action": "call", "session_id": sid, "turns": turns, **end, "go_live": GO_LIVE["phone"]}
