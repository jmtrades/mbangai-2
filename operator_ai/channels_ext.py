"""28 Oct parity build: WhatsApp (Cloud API) + website chat widget + one unified inbox across every channel + live delivery.

* WhatsApp: Meta's webhook shapes (GET hub.verify_token handshake, POST entry/changes/value/messages signed with
  X-Hub-Signature-256). Members link with "start CODE" exactly like SMS/Telegram; questions go to the cited coach.
* Web widget: a per-workspace public key + one <script> tag. Visitors are anonymous prospects, so the widget NEVER answers from the
  course knowledge base (that stays inside the owner's workspace): it runs the setter brain (qualify, offer two free slots).
* Every bot reply on every channel is a DRAFT in the approval queue. Approving delivers it:
    - on the MOCK transport (pitch demo, and any channel whose live switch is OFF), or
    - live, only when the tenant's live_<channel>_enabled switch is ON (box-only) AND the vault has that channel's keys.
* Replies come back in the language the person wrote in (translate.localize; citations [S#] untouched)."""
from . import swallowed as _sw   # audit 596beae5 item 31: swallowed exceptions on outbound paths are logged
import hashlib, hmac, json, re, secrets, time
from . import db, settings, channels, translate, guardrails, connections
from .runtime import scrub

channels.LABEL.update({"whatsapp": "WhatsApp", "webchat": "Website chat"})
channels.GO_LIVE.update({"whatsapp": "needs a WhatsApp Cloud API number + token, the live_whatsapp_enabled switch and approval",
                         "webchat": "needs the hosting connection (public URL) so the widget script can load on the website"})
SWITCH = {"telegram": "live_telegram_enabled", "slack": "live_slack_enabled", "sms": "live_sms_enabled", "whatsapp": "live_whatsapp_enabled"}
VAULT = {"telegram": "telegram", "slack": "slack", "sms": "twilio", "whatsapp": "whatsapp"}
WIDGET = "CREATE TABLE IF NOT EXISTS widget_sessions(vid TEXT PRIMARY KEY, state TEXT, lang TEXT, created REAL, updated REAL)"

def init():
    channels.init(); db.x(WIDGET)

# ---------------------------------------------------------------- WhatsApp
def _hosted():
    """A public deployment (production env or secure cookies): demo WhatsApp secrets are refused there, even in a mock workspace."""
    from . import signup_mail
    return signup_mail.is_production()
def wa_verify_token():
    from . import live_ops
    if live_ops.real():
        try: return connections.get("whatsapp", "verify_token")
        except Exception: _sw.note("channels_ext.wa_verify_token"); return None
    if _hosted(): return settings.get("whatsapp_verify_token") or None   # master II-8: the demo secret never answers on a hosted server
    return settings.get("whatsapp_verify_token") or "demo-wa-verify-token"
def wa_app_secret():
    from . import live_ops
    if live_ops.real():
        try: return connections.get("whatsapp", "app_secret")
        except Exception: _sw.note("channels_ext.wa_app_secret"); return None
    if _hosted(): return settings.get("whatsapp_app_secret") or None
    return settings.get("whatsapp_app_secret") or "demo-wa-app-secret-not-a-secret"
def wa_handshake(mode, token, challenge):
    t = wa_verify_token()
    return challenge if (mode == "subscribe" and t and token and hmac.compare_digest(str(token), str(t))) else None
def wa_sig(raw: bytes, secret=None):
    return "sha256=" + hmac.new((secret or wa_app_secret() or "").encode(), raw, hashlib.sha256).hexdigest()
def wa_check(raw: bytes, header):
    s = wa_app_secret()
    return bool(s and header) and hmac.compare_digest(wa_sig(raw, s), str(header))

def _wa_number(n):
    from . import live_ops
    n = "+" + re.sub(r"\D", "", str(n or ""))
    if not live_ops.real() and not channels.FICTIONAL.match(n): raise ValueError("The demo accepts fictional numbers only (+44 7700 900xxx, +1 xxx 555-01xx).")
    return n

def wa_inbound(payload):
    """Meta webhook payload -> one handled message per text message. Statuses / non-text messages are acknowledged and ignored."""
    out = []
    for e in (payload.get("entry") or [])[:10]:
        for ch in (e.get("changes") or [])[:10]:
            v = ch.get("value") or {}
            for st in (v.get("statuses") or [])[:50]: out.append(record_delivery("whatsapp", st.get("id"), st.get("status")))
            for m in (v.get("messages") or [])[:20]:
                if m.get("type") != "text": out.append({"ignored": f"{m.get('type')} message"}); continue
                if not channels._as("whatsapp", channels._first_delivery, m.get("id")): out.append({"ignored": "duplicate delivery"}); continue
                n = _wa_number(m.get("from")); text = str((m.get("text") or {}).get("body") or "").strip()[:4000]
                from . import lead_search; lead_search.on_inbound_reply("whatsapp", n, text)   # NEW-07
                if text and not text.startswith("/") and not re.match(r"^start\s+[A-F0-9]{6}$", text, re.I): text = "/ask " + text
                text = re.sub(r"^start\s+", "/start ", text, flags=re.I)
                out.append(channels._as("whatsapp", channels.handle_update, {"message": {"text": text, "chat": {"id": n, "type": "private"}, "from": {"id": n}}}))
    return {"handled": out}

def wa_payload(frm, text):
    """Builds a Cloud-API-shaped webhook body (used by the in-app simulator)."""
    return {"object": "whatsapp_business_account", "entry": [{"id": "DEMO_WABA", "changes": [{"field": "messages", "value": {
        "messaging_product": "whatsapp", "metadata": {"display_phone_number": "DEMO", "phone_number_id": "DEMO"},
        "contacts": [{"wa_id": re.sub(r"\D", "", frm), "profile": {"name": "DEMO member"}}],
        "messages": [{"from": re.sub(r"\D", "", frm), "id": "wamid.DEMO" + secrets.token_hex(6), "timestamp": str(int(time.time())), "type": "text", "text": {"body": text}}]}}]}]}

# ---------------------------------------------------------------- website chat widget (prospects: setter brain, no KB)
def widget_key():
    k = settings.get("widget_key")
    if not k:
        k = "wk_" + secrets.token_urlsafe(12); settings.put("widget_key", k, by="system")
    return k
def widget_snippet(base=""):
    return f'<script src="{base}/api/widget/{widget_key()}/embed.js" async></script>'

def _int_env(name, default):
    import os
    try: return max(1, int((os.environ.get(name) or "").strip() or default))
    except ValueError: return default

def widget_session_cap(): return _int_env("OPERATOR_WIDGET_SESSIONS_PER_DAY", 500)     # new visitor rows per workspace key per 24 h
def widget_session_ttl_days(): return _int_env("OPERATOR_WIDGET_SESSION_TTL_DAYS", 30)  # an idle visitor row is purged after this

_PURGED = {"at": 0.0}
def purge_widget_sessions(now=None):
    """Delete visitor rows idle longer than the TTL (their chat lines stay in channel_messages for the inbox). Returns rows removed."""
    now = now or time.time()
    return db.xn("DELETE FROM widget_sessions WHERE COALESCE(updated, created, 0) < ?", (now - widget_session_ttl_days() * 86400,))

def _widget_room(now=None):
    """Before a NEW visitor row: purge idle rows (at most every 10 minutes per process), then refuse once this workspace's key has
    started its daily cap of new conversations. Existing visitors carry on."""
    now = now or time.time()
    if now - _PURGED["at"] > 600:
        _PURGED["at"] = now
        try: purge_widget_sessions(now)
        except Exception as e:
            from . import ops_alerts; ops_alerts.report("widget.purge", e)
    n = (db.q("SELECT COUNT(*) n FROM widget_sessions WHERE created > ?", (now - 86400,), one=True) or {}).get("n") or 0
    if n >= widget_session_cap():
        from fastapi import HTTPException
        raise HTTPException(429, "The chat is busy right now. Please try again tomorrow, or use the contact details on this page.")

def widget_message(key, vid, text):
    from . import voice_agent
    init()
    if not key or not hmac.compare_digest(str(key), str(widget_key())): raise PermissionError("unknown widget")
    vid = re.sub(r"[^\w-]", "", str(vid or ""))[:40] or ("v_" + secrets.token_hex(6))
    text = scrub(str(text or "").strip())[:1500]
    if not text: raise ValueError("empty message")
    row = db.q("SELECT * FROM widget_sessions WHERE vid=?", (vid,), one=True)
    st = json.loads(row["state"]) if row else {"stage": 0, "fields": {}, "slots": [], "booked": None, "done": False}
    if not row: _widget_room()   # P1-SEC-2: TTL purge + daily cap on new visitor rows (a public key can't grow the table without bound)
    if not row: db.x("INSERT INTO widget_sessions VALUES(?,?,?,?,?)", (vid, json.dumps(st), "en", time.time(), time.time()))
    lang = translate.detect(text)
    chat, frm = {"id": vid, "type": "widget"}, {"id": vid}
    tok = channels.CH.set("webchat")
    try:
        channels._log("in", chat, frm, None, text, "received")
        out = voice_agent.setter_brain(st, text, lang, {"username": "website-widget", "role": "setter"})
        voice_agent.complete_setter(out, {"username": "website-widget", "role": "setter"})
        db.x("UPDATE widget_sessions SET state=?, lang=?, updated=? WHERE vid=?", (json.dumps(out.pop("_state")), lang, time.time(), vid))
        reply = channels._reply(chat, frm, None, out["answer"], kind="reply")
    finally: channels.CH.reset(tok)
    return {"visitor_id": vid, "status": "pending_approval", "message_id": reply["message_id"], "queue_id": reply["queue_id"], "lang": lang,
            "note": "A team member checks every reply before it shows here."}

def widget_poll(key, vid):
    if not key or not hmac.compare_digest(str(key), str(widget_key())): raise PermissionError("unknown widget")
    rows = db.q("SELECT direction, text, status, created FROM channel_messages WHERE channel='webchat' AND chat_id=? ORDER BY id", (str(vid)[:40],))
    return [{"from": "you" if r["direction"] == "in" else "team", "text": r["text"], "created": r["created"]}
            for r in rows if r["direction"] == "in" or r["status"] in ("delivered_mock", "delivered_live")]

EMBED = r"""(function(){var K=%KEY%,B=%BASE%,V=localStorage.getItem('oa_vid')||('v_'+Math.random().toString(36).slice(2,12));localStorage.setItem('oa_vid',V);
var b=document.createElement('button');b.textContent='Chat with us';b.style.cssText='position:fixed;right:20px;bottom:20px;z-index:99999;padding:10px 16px;border-radius:999px;border:0;background:#111;color:#fff;font:14px system-ui;cursor:pointer';
var p=document.createElement('div');p.style.cssText='display:none;position:fixed;right:20px;bottom:70px;width:320px;height:420px;z-index:99999;background:#fff;border:1px solid #ddd;border-radius:12px;font:14px system-ui;flex-direction:column;overflow:hidden';
p.innerHTML='<div style="padding:10px 12px;border-bottom:1px solid #eee;font-weight:600">Chat (AI assistant, replies checked by the team)</div><div id="oa_log" style="flex:1;overflow:auto;padding:10px"></div><form id="oa_f" style="display:flex;border-top:1px solid #eee"><input id="oa_i" style="flex:1;border:0;padding:10px" placeholder="Type a message"><button style="border:0;padding:0 12px">Send</button></form>';
document.body.appendChild(b);document.body.appendChild(p);b.onclick=function(){p.style.display=p.style.display==='none'?'flex':'none';load()};
function load(){fetch(B+'/api/widget/'+K+'/messages?vid='+V).then(function(r){return r.json()}).then(function(m){var l=document.getElementById('oa_log');l.innerHTML='';m.forEach(function(x){var d=document.createElement('div');d.style.margin='6px 0';d.style.textAlign=x.from==='you'?'right':'left';d.textContent=x.text;l.appendChild(d)})})}
document.addEventListener('submit',function(e){if(e.target.id!=='oa_f')return;e.preventDefault();var i=document.getElementById('oa_i'),t=i.value.trim();if(!t)return;i.value='';
fetch(B+'/api/widget/'+K+'/message',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({vid:V,text:t})}).then(load)});setInterval(function(){if(p.style.display!=='none')load()},5000)})();"""
def widget_js(key, base):
    try: expect = str(widget_key())
    except Exception: raise PermissionError("unknown widget")
    key = str(key or "")
    if not key or len(key) != len(expect) or not hmac.compare_digest(key, expect): raise PermissionError("unknown widget")
    return EMBED.replace("%KEY%", json.dumps(key)).replace("%BASE%", json.dumps(base))

# ---------------------------------------------------------------- unified inbox
def inbox(channel=None, limit=200):
    init()
    w, a = ["1=1"], []
    if channel: w.append("channel=?"); a.append(channel)
    rows = db.q(f"SELECT channel, chat_id, MAX(id) last_id, COUNT(*) n, SUM(CASE WHEN status='pending_approval' THEN 1 ELSE 0 END) pending, "
                f"MAX(created) updated FROM channel_messages WHERE {' AND '.join(w)} GROUP BY channel, chat_id ORDER BY updated DESC LIMIT ?", (*a, limit))
    out = []
    for r in rows:
        last = db.q("SELECT * FROM channel_messages WHERE id=?", (r["last_id"],), one=True) or {}
        first_in = db.q("SELECT text, username FROM channel_messages WHERE channel=? AND chat_id=? AND direction='in' ORDER BY id DESC LIMIT 1", (r["channel"], r["chat_id"]), one=True) or {}
        who = first_in.get("username") or (("Website visitor " + str(r["chat_id"])[-4:]) if r["channel"] == "webchat" else f"{channels.LABEL.get(r['channel'], r['channel'])} {str(r['chat_id'])[-4:]}")
        lang = translate.detect(first_in.get("text") or "")
        out.append({"channel": r["channel"], "label": channels.LABEL.get(r["channel"], r["channel"]), "chat_id": r["chat_id"], "who": who, "messages": r["n"],
                    "pending": r["pending"] or 0, "updated": r["updated"], "last": (last.get("text") or "")[:160], "last_direction": last.get("direction"),
                    "lang": lang, "language": translate.NAMES.get(lang, lang), "live": live_state(r["channel"])["live"]})
    voice = db.q("SELECT id, username, started, ended, status, recap_queue_id FROM voice_sessions ORDER BY id DESC LIMIT 20")
    # D6: the tab counts are always across every channel (a filtered list used to blank every other tab's count), and the reply says
    # which channel it was filtered to so the screen can show that channel's own empty state and status
    counts = {r["channel"]: r["n"] for r in db.q("SELECT channel, COUNT(DISTINCT chat_id) n FROM channel_messages GROUP BY channel")}
    return {"conversations": out, "voice_calls": voice, "counts": counts, "channel": channel or "", "channels": {k: {"label": v, **live_state(k)} for k, v in channels.LABEL.items() if k not in ("instagram",)}}

def thread(channel, chat_id):
    rows = db.q("SELECT m.*, q.status AS queue_status FROM channel_messages m LEFT JOIN queue q ON q.id=m.queue_id WHERE m.channel=? AND m.chat_id=? ORDER BY m.id", (channel, str(chat_id)))
    return [{"id": r["id"], "direction": r["direction"], "text": r["text"], "status": r["status"], "queue_id": r["queue_id"], "queue_status": r.get("queue_status"),
             "created": r["created"], "username": r["username"]} for r in rows]

# ---------------------------------------------------------------- delivery (approval hook)
def live_state(ch):
    from . import live_ops
    if ch not in SWITCH: return {"live": False, "reasons": [channels.GO_LIVE.get(ch, "mock transport")]}
    r = []
    if not live_ops.real(): r.append("pitch demo: mock transport only")
    if settings.get(SWITCH[ch], False) is not True: r.append(f"owner switch {SWITCH[ch]} is OFF")
    try:
        if not connections.has(VAULT[ch]): r.append(f"no {ch} keys in this tenant's vault")   # the channel, never the provider's name (v5 G1.12)
    except Exception: r.append("tenant vault unavailable")
    return {"live": not r, "reasons": r}

def capability(ch):
    """Package 15: honest transport state for a messaging channel. 'live' only when live_state() says every gate is open; otherwise
    'stored_only': a draft can be written and approved but nothing can deliver it until a provider is wired and the owner's switch is on.
    The pitch demo's mock transport is a demo, not a delivery path, so it does not count as available."""
    if ch not in SWITCH and ch not in channels.LABEL: return {"channel": ch, "available": False, "transport": "unavailable", "reasons": [f"unknown channel {ch!r}"]}
    st = live_state(ch)
    if st["live"]: return {"channel": ch, "available": True, "transport": "live", "reasons": []}
    return {"channel": ch, "available": False, "transport": "stored_only", "reasons": st["reasons"] + ["stored-only path: drafts are kept, nothing can be delivered until a provider is wired"]}

def deliver(queue_row):
    """Approved channel reply. Live only when every gate is open; otherwise the mock transport (no network)."""
    ch = queue_row.get("agent")
    meta = queue_row.get("meta") or {}
    if ch not in SWITCH or not live_state(ch)["live"]:
        return channels.deliver_mock({**queue_row, "agent": ch if ch in channels.LABEL else "telegram"})
    from . import tenancy
    body = scrub(queue_row.get("body") or "")[:4000]
    if guardrails.check(body, coaching=bool(meta.get("coaching")) and not meta.get("prospect_facing")).get("blocked"): raise ValueError("guardrails blocked the edited reply: not sent")
    to = str(meta.get("chat_id") or "")
    tenant = (tenancy.current() or {"id": "owner"})["id"]
    from . import exec_hub   # the approved reply may only go out through the same connection/account it was queued against
    why = exec_hub.conn_block(channels.CONN_ID.get(ch, ch), meta.get("conn_stamp"), "live")
    if why: raise ValueError(f"not sent: {why}")
    native = _send(ch, to, body, tenant)
    if meta.get("channel_message"):
        channels.init()
        db.x("UPDATE channel_messages SET status='delivered_live', text=?, provider_message_id=?, delivery_status='accepted' WHERE id=?", (body, native, meta["channel_message"]))
    db.audit(queue_row.get("decided_by") or "owner", f"{ch}_live_delivered", f"queue:{queue_row['id']}", f"LIVE {channels.LABEL[ch]} send after approval; provider message id {native or 'not returned'}")
    # accepted by the provider, which is not the same as delivered: delivery is only what record_delivery hears back
    return f"Sent LIVE on {channels.LABEL[ch]} after approval (provider message id {native or 'not returned'}; accepted, delivery not yet confirmed)."

def deliver_self(ch, mid, chat_id, text, username):
    """Master d3: the coach's answer to the LINKED MEMBER'S OWN question in a private chat is not an outgoing send to a third party, so
    when the channel is live it is delivered straight away (logged and audited, no queue row). Groups, prospects and unlinked people
    never reach this. Raises when a gate is closed; the caller then keeps the reply as a draft."""
    if ch not in SWITCH or not live_state(ch)["live"]: raise ValueError("channel not live")
    from . import tenancy
    body = scrub(text or "")[:4000]
    if guardrails.check(body, coaching=True).get("blocked"): raise ValueError("guardrails blocked the reply")
    tenant = (tenancy.current() or {"id": "owner"})["id"]
    native = _send(ch, str(chat_id), body, tenant)
    native = str(native) if native not in (None, "") else None
    db.x("UPDATE channel_messages SET status='delivered_live', text=?, provider_message_id=?, delivery_status='accepted' WHERE id=?", (body, native, mid))
    db.audit(username or ch, f"{ch}_self_reply_delivered", f"channel_message:{mid}", f"coach reply to the member's own question; provider message id {native or 'not returned'}")
    return native

def _send(ch, to, body, tenant):
    """One provider call per channel (no retries here); returns the provider's message id when it gives one."""
    from .live import net
    native = None
    if ch == "telegram":
        r = net.request("POST", f"https://api.telegram.org/bot{connections.get('telegram', 'bot_token')}/sendMessage", tenant=tenant, json={"chat_id": to, "text": body})
        native = _reply_json(r).get("result", {}).get("message_id")
    elif ch == "slack":
        j = _reply_json(net.request("POST", "https://slack.com/api/chat.postMessage", tenant=tenant, headers={"Authorization": f"Bearer {connections.get('slack', 'bot_token')}"}, json={"channel": to, "text": body}))
        if j.get("ok") is False: raise ValueError(f"not sent: Slack said {str(j.get('error'))[:80]}")
        native = j.get("ts")
    elif ch == "sms":
        from .live import twilio; native = twilio.send_sms(to, body)
    elif ch == "whatsapp":
        c = connections.get("whatsapp")
        r = net.request("POST", f"https://graph.facebook.com/{connections.GRAPH_VERSION}/{c['phone_number_id']}/messages", tenant=tenant, headers={"Authorization": f"Bearer {c['access_token']}"},
                        json={"messaging_product": "whatsapp", "to": re.sub(r"\D", "", to), "type": "text", "text": {"body": body}})
        native = ((_reply_json(r).get("messages") or [{}])[0]).get("id")
    return str(native) if native not in (None, "") else None

def _reply_json(r):
    try: return r.json() or {}
    except Exception: return {}

DELIVERY_ORDER = {"accepted": 0, "queued": 1, "sent": 2, "delivered": 3, "read": 4, "failed": 5, "undelivered": 5}
def record_delivery(ch, native_id, status):
    """A provider's own delivery report, matched on its message id. A status never moves backwards and an unknown id changes nothing."""
    status = str(status or "").lower(); channels.init()
    if not native_id or status not in DELIVERY_ORDER: return {"ignored": "unknown delivery report"}
    row = db.q("SELECT id, delivery_status FROM channel_messages WHERE channel=? AND provider_message_id=?", (ch, str(native_id)), one=True)
    if not row: return {"ignored": "no such message"}
    if DELIVERY_ORDER[status] < DELIVERY_ORDER.get(row["delivery_status"] or "accepted", 0): return {"ignored": "older report"}
    db.x("UPDATE channel_messages SET delivery_status=? WHERE id=?", (status, row["id"]))
    return {"ok": True, "delivery_status": status}
