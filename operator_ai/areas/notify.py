"""Notifications to the owner's own Slack channel, Telegram chat or WhatsApp number.
Gated ("send") like every outward message; a standing permission lets alerts flow without a tap.
Slack/Telegram answer HTTP 200 with ok:false on errors, so those are mapped here; WhatsApp Cloud's 24h-window error is explained."""
import re
from .. import connections, exec_hub as hub

F = connections.F
CHANNELS = ("slack", "telegram", "whatsapp")
NOTE = "(sent by your AI assistant)"

def _test_bot(h, ch, token):
    if ch == "slack":
        j = _ok_slack(h.req("POST", "https://slack.com/api/auth.test", headers={"Authorization": f"Bearer {token}"}))
        if j.get("ok") is not True or j.get("error") or not (j.get("user_id") or j.get("user")):
            return False, "Slack did not confirm this bot."
        return True, f"Slack bot '{j.get('user') or j['user_id']}' valid"
    j = _ok_tg(h.req("GET", f"https://api.telegram.org/bot{token}/getMe"))
    bot = j.get("result")
    if j.get("ok") is not True or not isinstance(bot, dict) or not bot.get("id"):
        return False, "Telegram did not confirm this bot."
    return True, f"Telegram bot @{bot['username']} valid" if bot.get("username") else "Telegram bot valid"


def _t(c):
    h = hub.Http("notify", "live"); ch = (c.get("channel") or "").lower()
    if ch in ("slack", "telegram"):
        return _test_bot(h, ch, c["token"])
    if ch == "whatsapp":
        j = h.req("GET", f"https://graph.facebook.com/{connections.GRAPH_VERSION}/{c.get('phone_number_id')}", headers={"Authorization": f"Bearer {c['token']}"})
        if not c.get("phone_number_id") or str((j or {}).get("id") or "") != str(c["phone_number_id"]):
            return False, "WhatsApp did not confirm this phone number."
        return True, "WhatsApp number readable"
    return False, "Channel must be slack, telegram or whatsapp"

connections.CONN.setdefault("notify", dict(
    label="Notifications (Slack, Telegram or WhatsApp)", rows=[], login="Slack admin, any Telegram account, or Meta Business admin",
    how="Slack: create an app with chat:write, install it, invite the bot to your channel, paste the xoxb token + channel id. "
        "Telegram: @BotFather /newbot, message your bot once, paste the token + your chat id. "
        "WhatsApp Cloud: system-user token + phone number id; your own number as the target (message the business number first: free-form texts only work within 24h).",
    fields=[F("channel", "Channel: slack, telegram or whatsapp", False), F("token", "Bot token / access token"), F("target", "Slack channel id, Telegram chat id, or WhatsApp number (E.164)", False),
            F("phone_number_id", "WhatsApp phone number id (WhatsApp only)", False, False)], test=_t))

SLACK_FIX = {"not_in_channel": ("permission", "Invite the bot to the channel (/invite @yourbot)."), "channel_not_found": ("not_found", "Check the channel id on the setup card."),
             "invalid_auth": ("auth", "Reconnect with a fresh xoxb token."), "token_revoked": ("auth", "Reconnect with a fresh xoxb token."),
             "missing_scope": ("permission", "Add chat:write to the app and reinstall."), "ratelimited": ("rate_limit", "Try again in a minute.")}
def _ok_slack(j):
    if j.get("ok"): return j
    err = j.get("error") or "unknown_error"; kind, fix = SLACK_FIX.get(err, ("invalid", "Check the setup card."))
    raise hub.ExError(f"Slack said: {err}.", fix, kind, retry=kind == "rate_limit")
def _ok_tg(j):
    if j.get("ok", True): return j
    d = str(j.get("description") or "error"); code = j.get("error_code")
    kind = "auth" if code == 401 else "not_found" if "chat not found" in d.lower() else "permission" if code == 403 else "invalid"
    raise hub.ExError(f"Telegram said: {d[:160]}.", "Message your bot once from the target chat, and check the chat id." if kind != "auth" else "Reconnect with the BotFather token.", kind)

def run_send(h, p, ctx):
    text = str(p.get("text") or "").strip()
    if not text: raise hub.ExError("The message is empty.", "", "invalid")
    if len(text) > 3000: raise hub.ExError("That's too long for a notification.", "Keep it under 3,000 characters.", "invalid")
    c = ctx["conn"]; ch = (c.get("channel") or p.get("channel") or "slack").lower() if ctx["mode"] == "live" else (p.get("channel") or "slack")
    if p.get("channel") and ctx["mode"] == "live" and p["channel"] != ch:
        raise hub.ExError(f"Your connected notification channel is {ch.title()}, not {p['channel'].title()}.", "Reconnect notifications with the other channel, or say it without naming one.", "invalid")
    body = f"{text}\n{NOTE}"
    if ch == "slack":
        j = _ok_slack(h.req("POST", "https://slack.com/api/chat.postMessage", headers={"Authorization": f"Bearer {c.get('token')}"} if ctx["mode"] == "live" else {},
                            json_body={"channel": c.get("target") or "practice", "text": body, "unfurl_links": False}))
        return {"channel": "slack", "ts": j.get("ts")}
    if ch == "telegram":
        j = _ok_tg(h.req("POST", f"https://api.telegram.org/bot{c.get('token') or 'practice'}/sendMessage", json_body={"chat_id": c.get("target") or "practice", "text": body, "disable_web_page_preview": True}))
        return {"channel": "telegram", "message_id": (j.get("result") or {}).get("message_id")}
    if ch == "whatsapp":
        try:
            j = h.req("POST", f"https://graph.facebook.com/{connections.GRAPH_VERSION}/{c.get('phone_number_id') or 'practice'}/messages", headers={"Authorization": f"Bearer {c.get('token')}"} if ctx["mode"] == "live" else {},
                      json_body={"messaging_product": "whatsapp", "to": re.sub(r"[^\d]", "", c.get("target") or "0"), "type": "text", "text": {"body": body, "preview_url": False}})
        except hub.ExError as e:
            if "131047" in str(e) or "24 hours" in str(e) or "re-engagement" in str(e).lower():
                raise hub.ExError("WhatsApp only allows free-form messages within 24h of your last message to the business number.", "Send any message to your business number, then try again.", "window")
            raise
        return {"channel": "whatsapp", "message_id": ((j.get("messages") or [{}])[0]).get("id")}
    raise hub.ExError(f"Unknown channel '{ch}'.", "Use slack, telegram or whatsapp.", "invalid")

# t945: Slack channel tools (needs the channel permissions: channels:read / channels:manage / groups:write)
def _slack_only(ctx):
    c = ctx["conn"]
    if ctx["mode"] == "live" and (c.get("channel") or "").lower() != "slack":
        raise hub.ExError("Your notifications are connected to " + ((c.get("channel") or "another channel").title()) + ", not Slack.",
                          "Connect Slack on the Notifications card, then ask again.", "invalid")
    return {"Authorization": f"Bearer {c.get('token')}"} if ctx["mode"] == "live" else {}

def channel_name(x):
    """Slack's rules: lowercase, no spaces or dots, letters/numbers/-/_ only, at most 80 characters."""
    n = re.sub(r"[^a-z0-9_-]+", "-", str(x or "").strip().lower().lstrip("#")).strip("-_")
    return re.sub(r"-{2,}", "-", n)[:80]

def run_list_channels(h, p, ctx):
    hd = _slack_only(ctx)
    j = _ok_slack(h.req("GET", "https://slack.com/api/conversations.list?exclude_archived=true&limit=200&types=public_channel", headers=hd))
    return {"channels": [{"id": c.get("id"), "name": c.get("name"), "members": c.get("num_members"), "bot_in": bool(c.get("is_member"))}
                         for c in (j.get("channels") or [])][:200]}

def run_create_channel(h, p, ctx):
    name = channel_name(p.get("name"))
    if not name: raise hub.ExError("The channel needs a name.", "Say e.g. 'create a Slack channel called client-wins'.", "invalid")
    hd = _slack_only(ctx)
    try: j = _ok_slack(h.req("POST", "https://slack.com/api/conversations.create", headers=hd, json_body={"name": name, "is_private": bool(p.get("private"))}))
    except hub.ExError as e:
        if "name_taken" in str(e): raise hub.ExError(f"Slack already has a channel called #{name}.", "Pick another name, or use the existing channel.", "conflict")
        if "missing_scope" in str(e): raise hub.ExError("Slack hasn't given MBang AI permission to create channels.", "Open Connections, press Reconnect on Notifications and approve the new access.", "reconnect")
        raise
    ch = j.get("channel") or {}
    return {"id": ch.get("id"), "name": ch.get("name") or name, "private": bool(ch.get("is_private", p.get("private")))}

def verify_create_channel(h, p, res, ctx):
    """Phase H, part 2: read the new channel back from Slack before chat says it was created."""
    cid = str(res.get("id") or "")
    j = h.req("GET", "https://slack.com/api/conversations.info", headers=_slack_only(ctx), params={"channel": cid}) or {}
    if not j.get("ok"):
        if j.get("error") == "channel_not_found": raise hub.ExError("Slack doesn't show that channel.", "Check your Slack workspace.", "not_found")
        raise hub.ExError("Slack couldn't be asked about that channel just now.", "Check your Slack workspace.", "provider", retry=True)
    if str((j.get("channel") or {}).get("id") or "") != cid: raise hub.ExError("Slack doesn't show that channel.", "Check your Slack workspace.", "not_found")
    return {}

def practice(method, url, body):
    if "conversations.list" in url: return {"ok": True, "channels": [{"id": "CPRACTICE1", "name": "general", "num_members": 3, "is_member": True}]}
    if "conversations.create" in url: return {"ok": True, "channel": {"id": hub.fake_id("C"), "name": (body or {}).get("name"), "is_private": bool((body or {}).get("is_private"))}}
    if "slack.com" in url: return {"ok": True, "ts": "practice.0001"}
    if "telegram.org" in url: return {"ok": True, "result": {"message_id": 1}}
    return {"messages": [{"id": hub.fake_id("wamid")}]}

hub.area("notify", "Notifications", "notify", {
    "send": {"gate": "send", "run": run_send, "no_verify": "Slack, Telegram and WhatsApp give a message id on sending but no way to look a sent message up with the access this connection asks for.",
             "describe": lambda p: f"Send to your {(p.get('channel') or 'notification channel').title() if p.get('channel') else 'notification channel'}: \"{str(p.get('text'))[:100]}\""},
    "list_channels": {"gate": None, "run": run_list_channels, "scopes": ["channels:read"], "describe": lambda p: "List your Slack channels (read only)"},
    "create_channel": {"gate": "write", "run": run_create_channel, "verify": verify_create_channel, "scopes": ["channels:manage", "groups:write"],
                       "describe": lambda p: f"Create the {'private ' if p.get('private') else ''}Slack channel #{channel_name(p.get('name'))} in your workspace"},
}, practice, live_note="Messages go only to the one channel/chat/number on the setup card. Slack channels are created in your own workspace.", test=_t)

# ------------------------------------------------------------------ chat
def chat(X):
    CH = r"(slack|telegram|whatsapp)"
    R = re.compile(r"\b(?:notify|ping|alert|message|tell|post|send)\b[^?!\n]{0,40}\b(?:on|in|via|to|over)\s+(?:my |our |the )?" + CH + r"\b|\b(?:send|post)\s+(?:a |an )?" + CH + r"\s+(?:message|msg|note|alert|ping)\b|\b" + CH + r"\s+me\b", re.I)

    def _text(t):
        m = re.search(r"[:\-–]\s*(.+)$", t) or re.search(r"\b(?:saying|that says|that|to say|with)\s+['\"]?(.+?)['\"]?\s*$", t, re.I)
        return (m.group(1).strip().strip("'\"") if m else "")

    def t_send(turn, sid, c, user):
        if not X._owner_or_coach(turn, sid, user, "Sending notifications"): return {"tool": "notify_send", "final": True}
        txt = _text(turn.user_text); m = re.search(CH, turn.user_text, re.I)
        if not txt: turn.say("What should it say? e.g. 'notify me on Slack: 3 new leads booked today'."); return {"tool": "notify_send", "final": True}
        a = X.propose_and_report(turn, sid, user, "notify", "send", {"text": txt, **({"channel": m.group(1).lower()} if m else {})}, "Notification",
                                 lambda a: f"Sent under your standing permission. {X.mode_line('notify')}")
        return {"tool": "notify_send", "status": a["status"], "final": True}

    HOW_CH = {"slack": "you'll need admin rights in your Slack workspace to add a small app, then paste its bot token and the channel id",
              "telegram": "make a bot with @BotFather (two minutes, any Telegram account), message it once, then paste its token and your chat id",
              "whatsapp": "this needs a Meta Business account with WhatsApp Cloud; paste the access token and phone number id"}
    EVENT = re.compile(r"\b(?:whenever|every time|each time|any time|anytime|when(?:ever)?\s+(?:a|an|someone|somebody|anyone))\b[^?!\n]{0,60}\b(?:books?|booked|signs? up|registers?|buys?|pays?|opts? in|fills? in|submits?|new lead|applies)\b", re.I)

    def t_event(turn, sid, c, user):
        st = hub.area_status("notify"); m = re.search(CH, turn.user_text, re.I); ch = (m.group(1).title() if m else "Slack")
        turn.step(sid, label=f"{ch} alerts on new bookings", status="done", detail="in-app bell now; outside alerts need the channel connected")
        X.connect_card(turn, "notify", user)
        turn.say(f"Every new lead or booking request from your pages already pings the bell here in the app (top right), so you won't miss one. "
                 + (f"{ch} alerts need {ch} connected first: {HOW_CH.get(ch.lower(), HOW_CH['slack'])} on the card above. "
                    "Once it's connected, each alert waits for a one-tap OK in the approval queue (sends are always locked to your approval). "
                    if not st.get("connected") else f"{ch} is connected: send yourself one with 'notify me on {ch}: …'; each one waits for your tap. ")
                 + "Nothing has been sent.")
        return {"tool": "notify_event", "final": True}

    MKCH = re.compile(r"\b(?:create|make|add|set up|open|start)\s+(?:a\s+|an\s+|me\s+a\s+)?(?:new\s+)?(private\s+)?slack\s+channel\b(?:\s+(?:called|named|for))?\s*[:\-]?\s*[\"'“#]?([\w][\w\- ]{0,78}?)[\"'”]?\s*[.!]?$", re.I)
    LSCH = re.compile(r"\b(?:list|show|what are|which)\b[^?]{0,20}\b(?:my |our |the )?slack channels\b", re.I)

    def t_channel(turn, sid, c, user):
        if not X._owner_or_coach(turn, sid, user, "Slack channels"): return {"tool": "slack_channel", "final": True}
        m = MKCH.search(turn.user_text or "")
        if not m: turn.say("What should the channel be called? e.g. 'create a Slack channel called client-wins'."); return {"tool": "slack_channel", "final": True}
        a = X.propose_and_report(turn, sid, user, "notify", "create_channel", {"name": m.group(2).strip(), **({"private": True} if m.group(1) else {})}, "Slack channel",
                                 lambda a: f"Done. {X.mode_line('notify')}")
        return {"tool": "slack_channel", "status": a["status"], "final": True}

    def t_channels(turn, sid, c, user):
        if not X._owner_or_coach(turn, sid, user, "Slack channels"): return {"tool": "slack_channels", "final": True}
        a = X.propose_and_report(turn, sid, user, "notify", "list_channels", {}, "Slack channels",
                                 lambda a: (lambda cs: (f"Your Slack channels: {', '.join('#' + str(x.get('name')) for x in cs[:30])}{' …' if len(cs) > 30 else ''}. " if cs else "No channels came back. ")
                                            + X.mode_line("notify"))(((a.get("result") or {}).get("channels")) or []))
        return {"tool": "slack_channels", "status": a["status"], "final": True}

    def fast(t, tid, user):
        if MKCH.search(t or ""): return {"action": "tools", "say": "", "calls": [{"tool": "slack_channel"}]}, "fast"
        if LSCH.search(t or ""): return {"action": "tools", "say": "", "calls": [{"tool": "slack_channels"}]}, "fast"
        if re.search(CH, t, re.I) and EVENT.search(t): return {"action": "tools", "say": "", "calls": [{"tool": "notify_event"}]}, "fast"
        if R.search(t) and _text(t): return {"action": "tools", "say": "", "calls": [{"tool": "notify_send"}]}, "fast"
    X.add_area_chat({"notify_send": t_send, "notify_event": t_event, "slack_channel": t_channel, "slack_channels": t_channels}, "Notifications", fast,
                    "- notify_send: send a short note to the owner's own Slack/Telegram/WhatsApp (one-tap unless standing permission). args: none\n"
                    "- slack_channel: create a channel in the owner's own Slack workspace ('create a Slack channel called client-wins'). args: none\n"
                    "- slack_channels: list the owner's Slack channels. args: none")
