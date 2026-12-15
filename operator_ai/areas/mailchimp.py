"""Mailchimp through OAuth (oauth_connect PROV["mailchimp"]). Tokens don't expire. Every call goes to the account's own data
centre (https://{dc}.api.mailchimp.com/3.0), read from the OAuth metadata at connect time and kept in the vault.
  list_audiences   audiences (lists) in the account (read)
  upsert_member    add or update a contact; new contacts are 'pending' (double opt-in) unless consent is recorded (write gate)
  create_campaign  draft a regular campaign with HTML content (write gate)
  send_campaign    send a drafted campaign now (send gate)
  list_tags / tag_member     t945: tags in an audience (read); add or remove tags on a contact (internal setup, no tap)
  list_automations           t945: classic automations and their status (read)
  pause_automation           t945: pause every email in an automation (internal: stops sends, no tap)
  start_automation           t945: start every email in an automation (send gate: it emails people)
  add_to_automation          t945: queue a contact into an automation email (send gate)
  trigger_journey            t945: trigger a Customer Journey step for a contact (send gate)
Mailchimp's API can't build new automations or journeys; they're made in Mailchimp and run from here.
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

def _hash(email): return hashlib.md5(email.lower().encode()).hexdigest()

def _email(p):
    e = str(p.get("email") or "").strip()
    if "@" not in e: raise hub.ExError("Give the contact's email address.", "Mailchimp keys contacts by email.", "invalid")
    return e

def _wid(p, k="workflow_id", what="automation"):
    v = str(p.get(k) or "").strip()
    if not v.isalnum(): raise hub.ExError(f"Missing or invalid Mailchimp {what} id.", "Use list_automations to find it.", "invalid")
    return v

def run_list_tags(h, p, ctx):
    j = h.req("GET", f"{_base(ctx)}/lists/{_list(p)}/tag-search", headers=_H(ctx), params={"count": 100}) or {}
    return {"tags": [{"id": t.get("id"), "name": t.get("name")} for t in j.get("tags") or []]}

def run_tag_member(h, p, ctx):
    add = [str(t) for t in (p.get("tags") or ([p["tag"]] if p.get("tag") else [])) if str(t).strip()]
    rem = [str(t) for t in (p.get("remove_tags") or []) if str(t).strip()]
    if not add and not rem: raise hub.ExError("Which tag?", "Give tags (to add) or remove_tags.", "invalid")
    tags = [{"name": t, "status": "active"} for t in add] + [{"name": t, "status": "inactive"} for t in rem]
    h.req("POST", f"{_base(ctx)}/lists/{_list(p)}/members/{_hash(_email(p))}/tags", headers=_H(ctx), json_body={"tags": tags})
    return {"email": _email(p), "added": add, "removed": rem}

def run_automations(h, p, ctx):
    j = h.req("GET", f"{_base(ctx)}/automations", headers=_H(ctx), params={"count": 100, "fields": "automations.id,automations.status,automations.settings.title,automations.emails_sent,automations.recipients.list_id"}) or {}
    return {"automations": [{"id": a.get("id"), "title": (a.get("settings") or {}).get("title"), "status": a.get("status"), "emails_sent": a.get("emails_sent"),
                             "list_id": (a.get("recipients") or {}).get("list_id")} for a in j.get("automations") or []]}

def run_pause_automation(h, p, ctx):
    wid = _wid(p, "workflow_id", "automation"); h.req("POST", f"{_base(ctx)}/automations/{wid}/actions/pause-all-emails", headers=_H(ctx)); return {"workflow_id": wid, "status": "paused"}

def run_start_automation(h, p, ctx):
    wid = _wid(p, "workflow_id", "automation"); h.req("POST", f"{_base(ctx)}/automations/{wid}/actions/start-all-emails", headers=_H(ctx)); return {"workflow_id": wid, "status": "sending"}

def run_add_to_automation(h, p, ctx):
    wid = _wid(p, "workflow_id", "automation"); eid = _wid(p, "email_id", "automation email")
    h.req("POST", f"{_base(ctx)}/automations/{wid}/emails/{eid}/queue", headers=_H(ctx), json_body={"email_address": _email(p)})
    return {"workflow_id": wid, "email_id": eid, "queued": _email(p)}

def run_trigger_journey(h, p, ctx):
    jid = _wid(p, "journey_id", "journey"); sid = _wid(p, "step_id", "journey step")
    h.req("POST", f"{_base(ctx)}/customer-journeys/journeys/{jid}/steps/{sid}/actions/trigger", headers=_H(ctx), json_body={"email_address": _email(p)})
    return {"journey_id": jid, "step_id": sid, "triggered": _email(p)}

# Phase H, part 2: read a write back from Mailchimp (one GET) before chat says it was done.
def _gone(what, fix): return hub.ExError(f"Mailchimp doesn't show that {what}.", fix, "not_found")

def verify_member(h, p, res, ctx):
    mid = str(res.get("id") or "")
    j = h.req("GET", f"{_base(ctx)}/lists/{_list(p)}/members/{mid}", headers=_H(ctx), params={"fields": "id,status"}) or {}
    if not mid or str(j.get("id") or "") != mid: raise _gone("contact", "Check the audience in Mailchimp.")
    return {}

def _campaign(h, ctx, cid):
    j = h.req("GET", f"{_base(ctx)}/campaigns/{cid}", headers=_H(ctx), params={"fields": "id,status"}) or {}
    if not cid or str(j.get("id") or "") != cid: raise _gone("campaign", "Check your campaigns in Mailchimp.")
    return j

def verify_campaign(h, p, res, ctx):
    _campaign(h, ctx, str(res.get("campaign_id") or "")); return {}

def verify_send(h, p, res, ctx):
    j = _campaign(h, ctx, str(res.get("campaign_id") or ""))
    if str(j.get("status") or "").lower() not in ("sending", "sent"):   # the right campaign, status not flipped yet: Mailchimp may lag, so this is "accepted, not double-checked", never "not found"
        raise hub.ExError("Mailchimp shows the campaign but not yet as sending.", "Check the campaign in Mailchimp.", "provider", retry=True)
    return {}

def verify_tags(h, p, res, ctx):
    j = h.req("GET", f"{_base(ctx)}/lists/{_list(p)}/members/{_hash(_email(p))}/tags", headers=_H(ctx), params={"count": 1000, "fields": "tags.name"}) or {}
    have = {str(t.get("name") or "").strip().lower() for t in j.get("tags") or [] if isinstance(t, dict)}
    if any(str(t).strip().lower() not in have for t in res.get("added") or []) or any(str(t).strip().lower() in have for t in res.get("removed") or []):
        raise hub.ExError("Mailchimp doesn't show that tag change on the contact.", "Check the contact's tags in Mailchimp.", "not_found")
    return {}

def verify_automation(h, p, res, ctx):
    wid = str(res.get("workflow_id") or "")
    j = h.req("GET", f"{_base(ctx)}/automations/{wid}", headers=_H(ctx), params={"fields": "id,status"}) or {}
    if not wid or str(j.get("id") or "") != wid: raise _gone("automation", "Check your automations in Mailchimp.")
    if str(j.get("status") or "").lower() != str(res.get("status") or "").lower():
        raise hub.ExError(f"Mailchimp shows the automation but not yet as {res.get('status')}.", "Check the automation in Mailchimp.", "provider", retry=True)
    return {}

def practice(method, url, body):
    if url.endswith("/tag-search"): return {"tags": [{"id": 1, "name": "practice-tag"}]}
    if url.endswith("/automations"): return {"automations": [{"id": "practiceaut1", "status": "paused", "settings": {"title": "Practice welcome series"}, "emails_sent": 0, "recipients": {"list_id": "practice01"}}]}
    if url.endswith("/lists"): return {"lists": [{"id": "practice01", "name": "Practice audience", "stats": {"member_count": 3}}]}
    if "/members/" in url and not url.endswith("/tags"): return {"id": "practice-member", "status": (body or {}).get("status_if_new")}
    if url.endswith("/campaigns"): return {"id": "practice02", "web_id": 1}
    return {}

hub.area("mailchimp", "Mailchimp", "mailchimp", {
    "list_audiences": {"gate": None, "run": run_lists, "describe": lambda p: "List your Mailchimp audiences (read only)"},
    "upsert_member": {"gate": "write", "run": run_member, "verify": verify_member, "describe": lambda p: f"Add or update {p.get('email')} in Mailchimp audience {p.get('list_id')}"},
    "create_campaign": {"gate": "write", "run": run_campaign, "verify": verify_campaign, "describe": lambda p: f"Draft Mailchimp campaign '{p.get('subject')}' to audience {p.get('list_id')}"},
    "send_campaign": {"gate": "send", "run": run_send, "verify": verify_send, "describe": lambda p: f"Send Mailchimp campaign {p.get('campaign_id')} to its whole audience now"},
    "list_tags": {"gate": None, "run": run_list_tags, "describe": lambda p: f"List the tags in Mailchimp audience {p.get('list_id')} (read only)"},
    "tag_member": {"gate": "write", "run": run_tag_member, "verify": verify_tags, "describe": lambda p: f"Tag {p.get('email')} in Mailchimp: add {', '.join(map(str, p.get('tags') or ([p['tag']] if p.get('tag') else []))) or '-'}"
                   + (f"; remove {', '.join(map(str, p['remove_tags']))}" if p.get("remove_tags") else "")},
    "list_automations": {"gate": None, "run": run_automations, "describe": lambda p: "List your Mailchimp automations (read only)"},
    "pause_automation": {"gate": "write", "run": run_pause_automation, "verify": verify_automation, "describe": lambda p: f"Pause every email in Mailchimp automation {p.get('workflow_id')}"},
    "start_automation": {"gate": "send", "run": run_start_automation, "verify": verify_automation, "describe": lambda p: f"Start Mailchimp automation {p.get('workflow_id')}: it begins emailing its audience"},
    "add_to_automation": {"gate": "send", "run": run_add_to_automation, "no_verify": "A contact leaves Mailchimp's queue as soon as the email goes out, so a read can't tell a sent email from one never queued.",
                          "describe": lambda p: f"Add {p.get('email')} to Mailchimp automation {p.get('workflow_id')} (email {p.get('email_id')}): they'll get its emails"},
    "trigger_journey": {"gate": "send", "run": run_trigger_journey, "no_verify": "Mailchimp gives nothing back for a journey trigger and has no read for it.", "describe": lambda p: f"Trigger Mailchimp journey {p.get('journey_id')} step {p.get('step_id')} for {p.get('email')}: they'll get its emails"},
}, practice, live_note="Sending needs a verified sending domain in your Mailchimp account. Consent and compliance stay yours.", test=_t)
