"""Discord through OAuth (oauth_connect PROV["discord"], scopes identify guilds bot applications.commands). Connect installs the
platform bot into the member's own server (guild); the member's vault keeps only that guild's id and name plus their user token.
Posting happens AS THE PLATFORM BOT with OPERATOR_DISCORD_BOT_TOKEN, read from the host env at call time and never copied into a
member vault. The bot is shared by every member, so every channel action first checks the channel belongs to THIS member's guild.
  list_channels        text channels in the connected server (read)
  post_message         post a message (optional embed) to a channel (send gate)
  create_text_channel  create a text channel in the connected server (write gate)
API v10. Practice never calls out."""
import re
from .. import connections, exec_hub as hub, oauth_connect

F = connections.F
API = "https://discord.com/api/v10"
BOT_ENV = "OPERATOR_DISCORD_BOT_TOKEN"


def bot_token():
    return oauth_connect.env(BOT_ENV)


def _snow(v, what):
    v = str(v or "").strip()
    if not re.fullmatch(r"\d{15,21}", v): raise hub.ExError(f"Give the Discord {what} id.", "It's the long number from Discord (Developer Mode > Copy ID).", "invalid")
    return v


def _guild(ctx):
    g = str(ctx["conn"].get("guild_id") or "").strip() if ctx["mode"] == "live" else "100000000000000001"
    if not re.fullmatch(r"\d{15,21}", g):
        raise hub.ExError("No Discord server is connected yet.", "Press Connect again and pick the server to add the bot to.", "setup")
    return g


def _H(ctx):
    if ctx["mode"] != "live": return {}
    t = bot_token()
    if not t: raise hub.ExError("The Discord bot isn't set up on this platform yet.", f"The owner adds {BOT_ENV} in the host settings.", "setup")
    return {"Authorization": f"Bot {t}"}


def _own_channel(h, ctx, cid):
    """The channel must belong to this member's connected guild (the platform bot can see every member's server)."""
    j = h.req("GET", f"{API}/channels/{cid}", headers=_H(ctx)) or {}
    if str(j.get("guild_id") or "") != _guild(ctx):
        raise hub.ExError("That channel isn't in your connected Discord server.", "Pick a channel from your own server.", "invalid")
    return j


def _t(c):
    g = str(c.get("guild_id") or "")
    if not re.fullmatch(r"\d{15,21}", g): return (False, "No server picked: press Connect again and choose a server for the bot")
    t = bot_token()
    if not t: return (False, f"Connected to {c.get('guild_name') or 'your server'}; the platform bot token ({BOT_ENV}) isn't set yet")
    j = hub.Http("discord", "live").req("GET", f"{API}/guilds/{g}", headers={"Authorization": f"Bot {t}"}) or {}
    return (True, f"Discord server {j.get('name') or c.get('guild_name') or g} connected") if str(j.get("id") or "") == g else (False, "The bot can't see that server (was it removed?)")


connections.CONN.setdefault("discord", dict(label="Discord", rows=[], login="Your Discord account (server owner or Manage Server)",
    how="Press Connect, pick your server and approve the bot.",
    fields=[F("access_token", "Access token (filled in by Connect)"), F("guild_id", "Server id (filled in by Connect)", secret=False),
            F("guild_name", "Server name", secret=False, required=False)], test=_t))


def run_channels(h, p, ctx):
    j = h.req("GET", f"{API}/guilds/{_guild(ctx)}/channels", headers=_H(ctx)) or []
    rows = j if isinstance(j, list) else []
    return {"channels": [{"id": c.get("id"), "name": c.get("name")} for c in rows if c.get("type") in (0, 5)][:100]}


def run_post(h, p, ctx):
    cid = _snow(p.get("channel_id"), "channel")
    text = str(p.get("content") or "").strip()
    emb = p.get("embed") if isinstance(p.get("embed"), dict) else None
    if not text and not emb: raise hub.ExError("Write the message.", "Discord needs some text or an embed.", "invalid")
    if len(text) > 2000: raise hub.ExError("The message is over 2,000 characters.", "Shorten it or split it into two posts.", "invalid")
    _own_channel(h, ctx, cid)
    body = {"content": text, "allowed_mentions": {"parse": []}}   # never pings @everyone / roles / users unless asked for explicitly
    if emb: body["embeds"] = [{k: str(emb[k])[:4000] for k in ("title", "description", "url") if emb.get(k)}]
    j = h.req("POST", f"{API}/channels/{cid}/messages", headers=_H(ctx), json_body=body) or {}
    return {"message_id": j.get("id"), "channel_id": cid}


def run_create(h, p, ctx):
    name = re.sub(r"[^a-z0-9-]+", "-", str(p.get("name") or "").strip().lower()).strip("-")[:100]
    if not name: raise hub.ExError("Give the channel a name.", "Lowercase letters, numbers and dashes.", "invalid")
    body = {"name": name, "type": 0}
    if p.get("topic"): body["topic"] = str(p["topic"])[:1024]
    j = h.req("POST", f"{API}/guilds/{_guild(ctx)}/channels", headers=_H(ctx), json_body=body) or {}
    return {"channel_id": j.get("id"), "name": j.get("name") or name}


def verify_post(h, p, res, ctx):
    """Phase H: read the message back from Discord before chat says it was posted; the link opens it in the member's server."""
    cid, mid = str(res.get("channel_id") or ""), str(res.get("message_id") or "")
    j = h.req("GET", f"{API}/channels/{cid}/messages/{mid}", headers=_H(ctx)) or {}
    if str(j.get("id") or "") != mid: raise hub.ExError("Discord doesn't show that message.", "Check the channel.", "not_found")
    return {"link": f"https://discord.com/channels/{_guild(ctx)}/{cid}/{mid}"}


def verify_create(h, p, res, ctx):
    cid = str(res.get("channel_id") or "")
    j = h.req("GET", f"{API}/channels/{cid}", headers=_H(ctx)) or {}
    if str(j.get("id") or "") != cid or str(j.get("guild_id") or "") != _guild(ctx): raise hub.ExError("Discord doesn't show that channel.", "Check the server.", "not_found")
    return {"link": f"https://discord.com/channels/{_guild(ctx)}/{cid}"}


def practice(method, url, body):
    if url.endswith("/channels") and method == "GET": return [{"id": "100000000000000002", "name": "general", "type": 0}]
    if "/channels/" in url and method == "GET": return {"id": url.rsplit("/", 1)[-1], "guild_id": "100000000000000001"}
    if url.endswith("/messages"): return {"id": "100000000000000003"}
    return {"id": "100000000000000004", "name": (body or {}).get("name")}


hub.area("community_discord", "Discord", "discord", {
    "list_channels": {"gate": None, "run": run_channels, "describe": lambda p: "List the text channels in your Discord server (read only)"},
    "post_message": {"gate": "send", "run": run_post, "verify": verify_post, "describe": lambda p: f"Post to Discord channel {p.get('channel_id')}: {str(p.get('content') or '')[:80]}"},
    "create_text_channel": {"gate": "write", "run": run_create, "verify": verify_create, "describe": lambda p: f"Create Discord text channel #{p.get('name')}"},
}, practice, live_note="Posts go out as the MBang AI bot in your server, only after you approve each one.", test=_t)
