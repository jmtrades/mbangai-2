"""Mailchimp through OAuth (oauth_connect PROV["mailchimp"]). Tokens don't expire. Every call goes to the account's own data
centre (https://{dc}.api.mailchimp.com/3.0), read from the OAuth metadata at connect time and kept in the vault.
  list_audiences   audiences (lists) in the account (read)
  upsert_member    add or update a contact; new contacts are 'pending' (double opt-in) unless consent is recorded (write gate)
  create_campaign  draft a regular campaign with HTML content (write gate)
  send_campaign    send a drafted campaign now (send gate)
Practice never calls Mailchimp."""
import hashlib, re
from .. import connections, exec_hub as hub

F = connections.F
DC = re.compile(r"^[a-z]{2,5}[0-9]{1,3}$")

def _base(ctx):
    dc = str(ctx["conn"].get("dc") or "").strip() if ctx["mode"] == "live" else "us1"
    if not DC.match(dc): raise hub.ExError("Mailchimp's data centre isn't known for this connection.", "Disconnect and connect Mailchimp again.", "setup")
    return f"https://{dc}.api.mailchimp.com/3.0"

def _H(ctx): return {"Authorization": f"Bearer {ctx['conn'].get('token')}"} if ctx["mode"] == "live" else {}

def _t(c):
    dc = str(c.get("dc") or "")
    if not DC.match(dc): return (False, "Mailchimp's data centre is missing; connect again")
    j = hub.Http("mailchimp", "live").req("GET", f"https://{dc}.api.mailchimp.com/3.0/", headers={"Authorization": f"Bearer {c['token']}"}) or {}
    return (True, f"Mailchimp account {j.get('account_name') or j.get('email')} connected") if j.get("account_id") else (False, "Mailchimp didn't return your account")

connections.CONN.setdefault("mailchimp", dict(label="Mailchimp", rows=[], login="Your Mailchimp account",
    how="Press Connect and allow MBang AI to use your Mailchimp account.",
    fields=[F("token", "Access token (filled in by Connect)"), F("dc", "Data centre (filled in by Connect)", secret=False)], test=_t))

def _list(p):
    v = str(p.get("list_id") or "").strip()
    if not v.isalnum(): raise hub.ExError("Missing or invalid Mailchimp audience id.", "Use list_audiences to find it.", "invalid")
    return v

def _cid(p):
    v = str(p.get("campaign_id") or "").strip()
    if not v.isalnum(): raise hub.ExError("Missing or invalid Mailchimp campaign id.", "Use the id create_campaign returned.", "invalid")
    return v

def run_lists(h, p, ctx):
    j = h.req("GET", f"{_base(ctx)}/lists", headers=_H(ctx), params={"count": 100, "fields": "lists.id,lists.name,lists.stats.member_count"}) or {}
    return {"audiences": [{"id": l.get("id"), "name": l.get("name"), "members": (l.get("stats") or {}).get("member_count")} for l in j.get("lists") or []]}

def run_member(h, p, ctx):
    email = str(p.get("email") or "").strip()
    if "@" not in email: raise hub.ExError("Give the contact's email address.", "Mailchimp keys contacts by email.", "invalid")
    body = {"email_address": email, "status_if_new": "subscribed" if p.get("consent") is True else "pending"}
    if isinstance(p.get("merge_fields"), dict): body["merge_fields"] = p["merge_fields"]
    h_ = hashlib.md5(email.lower().encode()).hexdigest()                       # Mailchimp's subscriber hash
    j = h.req("PUT", f"{_base(ctx)}/lists/{_list(p)}/members/{h_}", headers=_H(ctx), json_body=body) or {}
    if p.get("tags"):
        h.req("POST", f"{_base(ctx)}/lists/{_list(p)}/members/{h_}/tags", headers=_H(ctx), json_body={"tags": [{"name": str(t), "status": "active"} for t in p["tags"]]})
    return {"id": j.get("id"), "status": j.get("status")}

def run_campaign(h, p, ctx):
    for k in ("subject", "from_name", "reply_to", "html"):
        if not str(p.get(k) or "").strip(): raise hub.ExError(f"The campaign needs a {k.replace('_', ' ')}.", "Give subject, from_name, reply_to and html.", "invalid")
    st = {"subject_line": str(p["subject"]), "from_name": str(p["from_name"]), "reply_to": str(p["reply_to"]), "title": str(p.get("title") or p["subject"])}
    if p.get("preview_text"): st["preview_text"] = str(p["preview_text"])
    j = h.req("POST", f"{_base(ctx)}/campaigns", headers=_H(ctx), json_body={"type": "regular", "recipients": {"list_id": _list(p)}, "settings": st}) or {}
    cid = j.get("id")
    if not cid: raise hub.ExError("Mailchimp didn't create the campaign.", "Check the audience id and try again.", "provider")
    h.req("PUT", f"{_base(ctx)}/campaigns/{cid}/content", headers=_H(ctx), json_body={"html": str(p["html"])})
    return {"campaign_id": cid, "web_id": j.get("web_id"), "status": "draft"}

def run_send(h, p, ctx):
    cid = _cid(p)
    h.req("POST", f"{_base(ctx)}/campaigns/{cid}/actions/send", headers=_H(ctx))
    return {"campaign_id": cid, "status": "sending"}

def practice(method, url, body):
    if url.endswith("/lists"): return {"lists": [{"id": "practice01", "name": "Practice audience", "stats": {"member_count": 3}}]}
    if "/members/" in url and not url.endswith("/tags"): return {"id": "practice-member", "status": (body or {}).get("status_if_new")}
    if url.endswith("/campaigns"): return {"id": "practice02", "web_id": 1}
    return {}

hub.area("mailchimp", "Mailchimp", "mailchimp", {
    "list_audiences": {"gate": None, "run": run_lists, "describe": lambda p: "List your Mailchimp audiences (read only)"},
    "upsert_member": {"gate": "write", "run": run_member, "describe": lambda p: f"Add or update {p.get('email')} in Mailchimp audience {p.get('list_id')}"},
    "create_campaign": {"gate": "write", "run": run_campaign, "describe": lambda p: f"Draft Mailchimp campaign '{p.get('subject')}' to audience {p.get('list_id')}"},
    "send_campaign": {"gate": "send", "run": run_send, "describe": lambda p: f"Send Mailchimp campaign {p.get('campaign_id')} to its whole audience now"},
}, practice, live_note="Sending needs a verified sending domain in your Mailchimp account. Consent and compliance stay yours.", test=_t)
