"""Posting to one owner-connected Telegram group or Slack channel, and checking what the bot may do there.

Ops: probe (reads only) and post (waits for the owner's approval card). Every post is bound to one tenant, account and channel; needs the announcement permission
recorded in community_ops; rechecks that permission, the promise check and the guardrails when it runs; needs the box-only live switch for that platform; and states it
was sent by an AI assistant. There is deliberately no op for removing members, muting them, creating groups, messaging members directly or listing members: those stay
proposals in community_ops. WhatsApp groups, Skool and other platforms have no adapter here and are reported as unsupported.

Nothing here has been run against a real group; the tests use a fake at the network boundary.
"""
from .. import community_ops as C, connections, exec_hub as hub, guardrails, settings
from . import notify

F = connections.F
PLATFORMS = ("telegram", "slack")
SWITCH = {"telegram": "live_telegram_enabled", "slack": "live_slack_enabled"}
NOTE = notify.NOTE
TG = "https://api.telegram.org/bot"
SL = "https://slack.com/api"


def _t(c):
    h = hub.Http("community_live", "live"); p = (c.get("platform") or "").lower()
    if p == "telegram":
        j = notify._ok_tg(h.req("GET", f"{TG}{c['token']}/getMe")); return True, f"Telegram bot @{(j.get('result') or {}).get('username', '?')} valid"
    if p == "slack":
        j = notify._ok_slack(h.req("POST", f"{SL}/auth.test", headers={"Authorization": f"Bearer {c['token']}"})); return True, f"Slack bot '{j.get('user', '?')}' valid"
    return False, "Platform must be telegram or slack"


connections.CONN.setdefault("community", dict(
    label="Community group (Telegram or Slack)", rows=[], login="An admin of the group or Slack workspace",
    how="Telegram: @BotFather /newbot, add the bot to your group or channel as an admin who may post, then paste the token and the group's chat id. "
        "Slack: an app with chat:write and channels:read (channels:history lets a post be checked after a timeout), invite the bot to the channel, paste the xoxb token and channel id. "
        "Every post waits for your approval.",
    fields=[F("platform", "Platform: telegram or slack", False), F("token", "Bot token"), F("account", "Name for this community account", False), F("channel", "Telegram chat id or Slack channel id", False)], test=_t))


def _platform(ctx, p):
    if ctx["mode"] != "live": return p.get("platform") or "telegram"
    return (ctx["conn"].get("platform") or "").lower()


def _live_checks(p, ctx):
    """The connection must be this workspace's named group, on a supported platform, with the owner's box switch on."""
    plat = _platform(ctx, p)
    if plat not in PLATFORMS: raise hub.ExError(f"{plat or 'That platform'} has no adapter here, so nothing was sent.", "Only Telegram and Slack can be posted to from here.", "invalid")
    if ctx["mode"] != "live": return plat
    c = ctx["conn"]
    if settings.get(SWITCH[plat], False) is not True: raise hub.ExError(f"The owner's {plat.title()} switch is off, so nothing was sent.", f"Turn on {SWITCH[plat]} on the server first.", "gate")
    if str(c.get("channel") or "") != str(p.get("channel") or "") or str(c.get("account") or "") != str(p.get("account") or ""):
        raise hub.ExError("The connected group isn't the one named here, so nothing was sent.", "Reconnect the right group or name it correctly.", "binding", 409)
    return plat


def _auth(ctx): return {"Authorization": f"Bearer {ctx['conn'].get('token')}"} if ctx["mode"] == "live" else {}
def _tg(ctx, method): return f"{TG}{ctx['conn'].get('token') or 'practice'}/{method}"


def run_probe(h, p, ctx):
    """What the bot may do in this group, read from the platform. It doesn't list members."""
    plat = _live_checks(p, ctx); ch = str(p.get("channel"))
    if plat == "telegram":
        me = notify._ok_tg(h.req("GET", _tg(ctx, "getMe"))).get("result") or {}
        chat = notify._ok_tg(h.req("GET", _tg(ctx, "getChat"), params={"chat_id": ch})).get("result") or {}
        mem = notify._ok_tg(h.req("GET", _tg(ctx, "getChatMember"), params={"chat_id": ch, "user_id": me.get("id")})).get("result") or {}
        st = mem.get("status"); ctype = chat.get("type")
        if ctype == "channel": can_post = st == "creator" or (st == "administrator" and mem.get("can_post_messages") is True)
        else: can_post = st in ("creator", "administrator") or (st == "member" and (chat.get("permissions") or {}).get("can_send_messages") is not False) or (st == "restricted" and mem.get("can_send_messages") is True)
        return {"platform": plat, "account": p.get("account"), "channel": ch, "title": chat.get("title"), "kind": ctype, "bot_status": st, "can_post": bool(can_post)}
    j = notify._ok_slack(h.req("GET", f"{SL}/conversations.info", headers=_auth(ctx), params={"channel": ch})).get("channel") or {}
    return {"platform": plat, "account": p.get("account"), "channel": ch, "title": j.get("name"), "kind": "private" if j.get("is_private") else "channel",
            "bot_status": "member" if j.get("is_member") else "not_in_channel", "can_post": bool(j.get("is_member")) and not j.get("is_archived")}


def _check_post(p):
    text = str(p.get("text") or "").strip()
    if not (10 <= len(text) <= 3000): raise hub.ExError("A community post needs 10 to 3,000 characters.", "", "invalid")
    if not all(str(p.get(k) or "").strip() for k in ("tenant", "account", "channel")): raise hub.ExError("A community post must name its workspace, account and channel.", "", "invalid")
    if C.promise_check(text, p.get("confirmed"))["unconfirmed"]: raise hub.ExError("This post makes a promise nobody has confirmed, so nothing was sent.", "Confirm it or reword the post.", "promise")
    if guardrails.check(text)["blocked"]: raise hub.ExError("The guardrails blocked this post, so nothing was sent.", "Edit it and ask again.", "guardrail")


def _receipt(plat, ref, p):
    r = str(ref or "")
    if not r: raise hub.ExError("The platform answered without a message id, so it's unknown whether this was posted.", "Check the group before asking again.", "unknown")
    return {"platform": plat, "channel": p["channel"], "message_id": r, "receipt": "practice" if r.startswith("practice_") else "provider"}


def run_post(h, p, ctx):
    _check_post(p); plat = _live_checks(p, ctx)
    if not C.can(p["tenant"], p["account"], p["channel"], p.get("actor"), "announcement_permission"):
        raise hub.ExError("Announcement permission isn't recorded for this group, so nothing was sent.", "Record it, then ask again.", "permission", 403)
    body = f"{str(p['text']).strip()}\n{NOTE}"
    if plat == "telegram":
        j = notify._ok_tg(h.req("POST", _tg(ctx, "sendMessage"), json_body={"chat_id": p["channel"], "text": body, "disable_web_page_preview": True}))
        return _receipt(plat, (j.get("result") or {}).get("message_id"), p)
    j = notify._ok_slack(h.req("POST", f"{SL}/chat.postMessage", headers=_auth(ctx), json_body={"channel": p["channel"], "text": body, "unfurl_links": False}))
    return _receipt(plat, j.get("ts"), p)


def readback_post(h, p, ctx, row):
    """GET only, after a post that never answered. Slack's history can be searched. Telegram bots can't read past messages, so that stays held for a person to check."""
    if _platform(ctx, p) != "slack": return None
    body = f"{str(p['text']).strip()}\n{NOTE}"
    j = notify._ok_slack(h.req("GET", f"{SL}/conversations.history", headers=_auth(ctx), params={"channel": p["channel"], "oldest": int(float(row.get("created") or 0)) - 60, "limit": 100}))
    for m in j.get("messages") or []:
        if m.get("text") == body: return _receipt("slack", m.get("ts"), p)
    return None


def verify_post(h, p, res, ctx):
    """Phase H, part 2: read the post back before chat says it is up. Slack's history shows one message by its timestamp; a Telegram bot
    cannot read past messages, so a Telegram post is not claimed as checked."""
    if _platform(ctx, p) != "slack": return hub.NO_CHECK
    ts = str(res.get("message_id") or "")
    j = h.req("GET", f"{SL}/conversations.history", headers=_auth(ctx), params={"channel": p["channel"], "latest": ts, "oldest": ts, "inclusive": "true", "limit": 1}) or {}
    if not j.get("ok"):
        if j.get("error") == "channel_not_found": raise hub.ExError("Slack doesn't show that channel.", "Check the group.", "not_found")
        raise hub.ExError("Slack couldn't be asked about that post just now.", "Check the group.", "provider", retry=True)
    if not any(str(m.get("ts") or "") == ts for m in j.get("messages") or []): raise hub.ExError("Slack doesn't show that post.", "Check the group.", "not_found")
    return {}


def practice(method, url, body):
    if url.endswith("/getMe"): return {"ok": True, "result": {"id": 1, "username": "practice_bot"}}
    if url.endswith("/getChat"): return {"ok": True, "result": {"title": "Practice group", "type": "supergroup", "permissions": {"can_send_messages": True}}}
    if url.endswith("/getChatMember"): return {"ok": True, "result": {"status": "administrator"}}
    if url.endswith("/sendMessage"): return {"ok": True, "result": {"message_id": hub.fake_id("msg")}}
    if url.endswith("/conversations.info"): return {"ok": True, "channel": {"name": "practice", "is_member": True}}
    if url.endswith("/chat.postMessage"): return {"ok": True, "ts": hub.fake_id("ts")}
    return {"ok": True}


hub.area("community_live", "Community group", "community", {
    "probe": {"gate": None, "run": run_probe, "describe": lambda p: f"Check what the bot may do in {p.get('channel')} (reads only)"},
    "post": {"gate": "send", "owner_only": True, "validate": _check_post, "run": run_post, "readback": readback_post, "verify": verify_post,
             "describe": lambda p: f"Post to {p.get('channel')} ({p.get('account')}): \"{str(p.get('text') or '')[:200]}\""},
}, practice, live_note="Posts go only to the one connected group, and each waits for your approval.", test=_t)
