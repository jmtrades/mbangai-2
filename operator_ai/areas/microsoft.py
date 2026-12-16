"""Microsoft 365 through Microsoft Graph: one OAuth app (oauth_connect PROV["microsoft"]), four areas, each with its own grant.
  microsoft_mail      send mail (send gate), save a draft (write gate)
  microsoft_calendar  create an event with attendees and an optional Teams link, cancel an event (send gate: invitations go out)
  microsoft_files     upload a text file to OneDrive (write gate), create a sharing link (write gate)
  microsoft_teams     post a channel message, post a chat message (send gate)
Access tokens are refreshed before use (oauth_connect.fresh). Practice mode answers from the simulator below and never calls Graph.
Work tenants may need an admin to consent first: https://login.microsoftonline.com/{tenant}/adminconsent?client_id=<app id>."""
from .. import plurals as _pl
import urllib.parse
from .. import connections, exec_hub as hub

F = connections.F
G = "https://graph.microsoft.com/v1.0"

def _H(ctx, extra=None):
    h = {"Authorization": f"Bearer {ctx['conn'].get('token')}"} if ctx["mode"] == "live" else {}
    return {**h, **(extra or {})}

def _need(p, *keys):
    miss = [k for k in keys if not str(p.get(k) or "").strip()]
    if miss: raise hub.ExError(f"Missing {', '.join(miss)}.", "Add it and ask again.", "invalid")

def _emails(v):
    v = [v] if isinstance(v, str) else list(v or [])
    out = [str(x).strip() for x in v if "@" in str(x)]
    if not out: raise hub.ExError("No valid recipient email.", "Give at least one email address.", "invalid")
    return out

def _test(c):
    j = hub.Http("microsoft_mail", "live").req("GET", f"{G}/me", headers={"Authorization": f"Bearer {c['token']}"}) or {}
    who = j.get("mail") or j.get("userPrincipalName")
    if not who: return False, "Microsoft didn't return your account"
    return True, f"Microsoft account {who} connected"

for _cid, _label in (("microsoft_mail", "Outlook mail"), ("microsoft_calendar", "Outlook calendar"),
                     ("microsoft_files", "OneDrive / SharePoint files"), ("microsoft_teams", "Microsoft Teams")):
    connections.CONN.setdefault(_cid, dict(label=f"Microsoft 365 ({_label})", rows=[], login="Your Microsoft work or personal account",
                                           how="Press Connect and sign in with Microsoft. Work accounts may need your IT admin to approve the app first.",
                                           fields=[F("token", "Access token (filled in by Connect)")], test=_test))

# ------------------------------------------------------------------ mail
def run_send(h, p, ctx):
    _need(p, "subject", "body")
    to = _emails(p.get("to"))
    msg = {"subject": p["subject"], "body": {"contentType": "Text", "content": p["body"]},
           "toRecipients": [{"emailAddress": {"address": a}} for a in to]}
    h.req("POST", f"{G}/me/sendMail", headers=_H(ctx), json_body={"message": msg, "saveToSentItems": True})
    return {"sent_to": to, "subject": p["subject"]}

def run_draft(h, p, ctx):
    _need(p, "subject", "body")
    msg = {"subject": p["subject"], "body": {"contentType": "Text", "content": p["body"]}}
    if p.get("to"): msg["toRecipients"] = [{"emailAddress": {"address": a}} for a in _emails(p["to"])]
    j = h.req("POST", f"{G}/me/messages", headers=_H(ctx), json_body=msg) or {}
    return {"draft_id": j.get("id"), "link": j.get("webLink"), "subject": p["subject"]}

# ------------------------------------------------------------------ calendar
def run_event(h, p, ctx):
    _need(p, "subject", "start", "end")
    tz = p.get("time_zone") or "UTC"
    ev = {"subject": p["subject"], "start": {"dateTime": p["start"], "timeZone": tz}, "end": {"dateTime": p["end"], "timeZone": tz},
          "attendees": [{"emailAddress": {"address": a}, "type": "required"} for a in (_emails(p["attendees"]) if p.get("attendees") else [])]}
    if p.get("body"): ev["body"] = {"contentType": "Text", "content": p["body"]}
    if p.get("teams"): ev.update(isOnlineMeeting=True, onlineMeetingProvider="teamsForBusiness")
    j = h.req("POST", f"{G}/me/events", headers=_H(ctx), json_body=ev) or {}
    return {"event_id": j.get("id"), "link": j.get("webLink"), "teams_link": (j.get("onlineMeeting") or {}).get("joinUrl"), "attendees": len(ev["attendees"])}

def run_events(h, p, ctx):
    """K-9: read the Outlook calendar between p['start'] and p['end'] (ungated, read-only). Times and titles only: attendees and bodies
    stay in Microsoft. Times come back in Europe/London (the app's clock) via the Prefer header."""
    import datetime as dt
    from zoneinfo import ZoneInfo
    z = ZoneInfo(p.get("tz") or "Europe/London")
    start, end = dt.datetime.fromisoformat(p["start"]), dt.datetime.fromisoformat(p["end"])
    j = h.req("GET", f"{G}/me/calendarView", headers=_H(ctx, {"Prefer": f'outlook.timezone="{z.key}"'}),
              params={"startDateTime": start.isoformat(), "endDateTime": end.isoformat(), "$orderby": "start/dateTime", "$top": 50,
                      "$select": "subject,start,end,isAllDay,isCancelled"}) or {}
    multi = (end - start) > dt.timedelta(days=1); rows = []
    for e in j.get("value") or []:
        if e.get("isCancelled"): continue
        s = dt.datetime.fromisoformat(str((e.get("start") or {}).get("dateTime") or "")[:19])
        f = dt.datetime.fromisoformat(str((e.get("end") or {}).get("dateTime") or (e.get("start") or {}).get("dateTime"))[:19])
        when = "All day" if e.get("isAllDay") else (s.strftime("%a %d %b ") if multi else "") + s.strftime("%H:%M") + "-" + f.strftime("%H:%M")
        rows.append({"when": when, "title": (e.get("subject") or "(no title)")[:120], "start": s.isoformat()})
    return {"rows": rows, "tz": z.key, "label": p.get("label") or ""}

def run_cancel(h, p, ctx):
    _need(p, "event_id")
    h.req("POST", f"{G}/me/events/{urllib.parse.quote(p['event_id'], safe='')}/cancel", headers=_H(ctx), json_body={"comment": p.get("comment") or ""})
    return {"cancelled": p["event_id"]}

# ------------------------------------------------------------------ files
def run_upload(h, p, ctx):
    _need(p, "path", "content")
    path = str(p["path"]).strip("/")
    if ".." in path.split("/"): raise hub.ExError("That file path isn't allowed.", "Use a plain folder/file name.", "invalid")
    url = f"{G}/me/drive/root:/{urllib.parse.quote(path)}:/content"
    j = h.req("PUT", url, headers=_H(ctx, {"Content-Type": "text/plain"}), data=str(p["content"]).encode("utf-8")) or {}
    return {"item_id": j.get("id"), "name": j.get("name") or path.split("/")[-1], "link": j.get("webUrl")}

def run_share(h, p, ctx):
    _need(p, "item_id")
    kind = p.get("type") if p.get("type") in ("view", "edit") else "view"
    body = {"type": kind, "scope": p.get("scope") if p.get("scope") in ("anonymous", "organization") else "organization"}
    j = h.req("POST", f"{G}/me/drive/items/{urllib.parse.quote(p['item_id'], safe='')}/createLink", headers=_H(ctx), json_body=body) or {}
    return {"link": (j.get("link") or {}).get("webUrl"), "type": kind, "scope": body["scope"]}

# ------------------------------------------------------------------ teams
def run_channel(h, p, ctx):
    _need(p, "team_id", "channel_id", "text")
    q = lambda x: urllib.parse.quote(str(x), safe="")
    j = h.req("POST", f"{G}/teams/{q(p['team_id'])}/channels/{q(p['channel_id'])}/messages", headers=_H(ctx),
              json_body={"body": {"contentType": "text", "content": p["text"]}}) or {}
    return {"message_id": j.get("id"), "link": j.get("webUrl")}

def run_chat(h, p, ctx):
    _need(p, "chat_id", "text")
    j = h.req("POST", f"{G}/chats/{urllib.parse.quote(str(p['chat_id']), safe='')}/messages", headers=_H(ctx),
              json_body={"body": {"contentType": "text", "content": p["text"]}}) or {}
    return {"message_id": j.get("id")}

# ------------------------------------------------------------------ read-backs (Phase H: one GET each, never a send)
def _q(x): return urllib.parse.quote(str(x), safe="")

def _shown(h, ctx, url, rid, miss, check, link="webLink"):
    j = h.req("GET", url, headers=_H(ctx), params={"$select": f"id,{link}"}) or {}
    if str(j.get("id") or "") != rid: raise hub.ExError(miss, check, "not_found")
    return {"link": j.get(link)}

def verify_draft(h, p, res, ctx):
    rid = str(res.get("draft_id") or "")
    return _shown(h, ctx, f"{G}/me/messages/{_q(rid)}", rid, "Outlook mail doesn't show that draft.", "Check your Drafts folder.")

def verify_event(h, p, res, ctx):
    rid = str(res.get("event_id") or "")
    return _shown(h, ctx, f"{G}/me/events/{_q(rid)}", rid, "Outlook calendar doesn't show that event.", "Check your calendar.")

def verify_upload(h, p, res, ctx):
    rid = str(res.get("item_id") or "")
    return _shown(h, ctx, f"{G}/me/drive/items/{_q(rid)}", rid, "OneDrive doesn't show that file.", "Check the folder in your OneDrive.", "webUrl")

def verify_share(h, p, res, ctx):
    """The file's permissions must list the sharing link Microsoft gave back."""
    link = str(res.get("link") or "")
    j = h.req("GET", f"{G}/me/drive/items/{_q(p.get('item_id'))}/permissions", headers=_H(ctx)) or {}
    if not link or not any(str((x.get("link") or {}).get("webUrl") or "") == link for x in j.get("value") or [] if isinstance(x, dict)):
        raise hub.ExError("OneDrive doesn't show that sharing link.", "Open the file's sharing settings in OneDrive.", "not_found")
    return {"link": link}

def verify_chat(h, p, res, ctx):
    rid = str(res.get("message_id") or "")
    j = h.req("GET", f"{G}/chats/{_q(p.get('chat_id'))}/messages/{_q(rid)}", headers=_H(ctx)) or {}
    if str(j.get("id") or "") != rid: raise hub.ExError("Microsoft Teams doesn't show that message.", "Check the chat in Teams.", "not_found")
    return {}

# ------------------------------------------------------------------ practice (never the network)
def practice(method, url, body):
    if url.endswith("/me"): return {"id": "PRACTICE", "mail": "practice@example.invalid", "userPrincipalName": "practice@example.invalid"}
    if url.endswith("/me/sendMail"): return {}
    if url.endswith("/me/messages"): return {"id": "PRACTICE-DRAFT", "webLink": "https://outlook.office.com/practice-only"}
    if url.endswith("/me/events"): return {"id": "PRACTICE-EVENT", "webLink": "https://outlook.office.com/calendar/practice-only",
                                           "onlineMeeting": {"joinUrl": "https://teams.microsoft.com/l/practice-only"} if (body or {}).get("isOnlineMeeting") else None}
    if url.endswith("/cancel"): return {}
    if url.endswith("/me/calendarView"): return {"value": []}   # the simulator never invents meetings
    if ":/content" in url: return {"id": "PRACTICE-FILE", "name": url.split(":/")[-2].split("/")[-1], "webUrl": "https://onedrive.live.com/practice-only"}
    if url.endswith("/createLink"): return {"link": {"webUrl": "https://1drv.ms/practice-only"}}
    if url.endswith("/messages"): return {"id": "PRACTICE-MSG", "webUrl": "https://teams.microsoft.com/l/message/practice-only"}
    return {}

_NOTE = "Acts inside your own Microsoft 365 account with the access you granted. Sends and invitations wait for your approval."
hub.area("microsoft_mail", "Outlook mail", "microsoft_mail", {
    "send": {"gate": "send", "run": run_send, "no_verify": "Microsoft accepts the send without giving back an id, so there is nothing to look the message up by.", "describe": lambda p: f"Send '{p.get('subject')}' from Outlook to {_pl.n(len(p.get('to') or []) if not isinstance(p.get('to'), str) else 1, 'recipient')}"},
    "draft": {"gate": "write", "run": run_draft, "verify": verify_draft, "describe": lambda p: f"Save an Outlook draft '{p.get('subject')}'"},
}, practice, live_note=_NOTE, test=_test)
hub.area("microsoft_calendar", "Outlook calendar", "microsoft_calendar", {
    "create_event": {"gate": "send", "run": run_event, "verify": verify_event, "describe": lambda p: f"Create '{p.get('subject')}' on your Outlook calendar" + (" with a Teams link" if p.get("teams") else "") + (" and invite attendees" if p.get("attendees") else "")},
    "cancel_event": {"gate": "send", "run": run_cancel, "no_verify": "A cancelled event is taken off the calendar, so there is nothing left to read back.", "describe": lambda p: "Cancel an Outlook calendar event and notify its attendees"},
    "events": {"gate": None, "run": run_events, "describe": lambda p: f"Read your Outlook calendar {p.get('label') or ''} (read only)".replace("  ", " ")},
}, practice, live_note=_NOTE, test=_test)
hub.area("microsoft_files", "OneDrive / SharePoint", "microsoft_files", {
    "upload": {"gate": "write", "run": run_upload, "verify": verify_upload, "describe": lambda p: f"Upload {p.get('path')} to your OneDrive"},
    "share_link": {"gate": "write", "run": run_share, "verify": verify_share, "describe": lambda p: f"Create a {p.get('type') or 'view'} sharing link for a OneDrive file"},
}, practice, live_note=_NOTE, test=_test)
hub.area("microsoft_teams", "Microsoft Teams", "microsoft_teams", {
    "post_channel": {"gate": "send", "run": run_channel, "no_verify": "Reading a channel message back needs a Teams permission (ChannelMessage.Read.All) that Connect does not ask for.", "describe": lambda p: "Post a message to a Teams channel"},
    "post_chat": {"gate": "send", "run": run_chat, "verify": verify_chat, "describe": lambda p: "Post a message to a Teams chat"},
}, practice, live_note=_NOTE, test=_test)
