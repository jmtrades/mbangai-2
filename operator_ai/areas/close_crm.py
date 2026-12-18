"""Close CRM through OAuth (oauth_connect PROV["close"]). Access tokens last an hour and refresh before use.
  find_leads          search leads by text (read)
  create_lead         create a lead with its first contact (write gate)
  update_lead         change a lead's name, status or description (write gate)
  create_contact      add a contact to a lead (write gate)
  create_opportunity  add an opportunity to a lead (write gate; value in your currency's main unit)
  log_call            log a completed call with notes (write gate; live dialing stays in Close's own dialer)
  add_task / add_note t941u: a task (due date optional) or a note on a lead (internal)
  send_email          send an email from the connected user's Close mailbox (send gate)
  send_sms            send an SMS from a Close phone number (send gate)
Practice never calls Close."""
import re
from .. import connections, exec_hub as hub

F = connections.F
API = "https://api.close.com/api/v1"

def _H(ctx):
    if ctx["mode"] != "live": return {}
    token = str(ctx["conn"].get("token") or "")
    if token.startswith("api_"):
        import base64
        return {"Authorization": "Basic " + base64.b64encode((token + ":").encode()).decode()}
    return {"Authorization": "Bearer " + token}

def _t(c):
    j = hub.Http("close", "live").req("GET", f"{API}/me/", headers=_H({"mode": "live", "conn": c})) or {}
    return (True, f"Close account {j.get('email')} connected") if j.get("id") else (False, "Close didn't return your account")

connections.CONN.setdefault("close", dict(label="Close", rows=[], login="Your Close account",
    how="Press Connect and allow MBang AI to work in your Close organization.", fields=[F("token", "Access token (filled in by Connect)")], test=_t))

def _cid(p, k, prefix, what):
    v = str(p.get(k) or "").strip()
    if not re.fullmatch(prefix + r"_[A-Za-z0-9]{6,64}", v): raise hub.ExError(f"Missing or invalid Close {what} id.", f"Close {what} ids start with '{prefix}_'.", "invalid")
    return v

def _contact(c):
    x = {"name": str(c.get("name") or "").strip()}
    if c.get("title"): x["title"] = str(c["title"])
    if c.get("email"): x["emails"] = [{"email": str(c["email"]), "type": "office"}]
    if c.get("phone"): x["phones"] = [{"phone": str(c["phone"]), "type": "office"}]
    if not x["name"] and not x.get("emails"): raise hub.ExError("A contact needs a name or an email.", "Give name and/or email.", "invalid")
    return x

def run_find(h, p, ctx):
    j = h.req("GET", f"{API}/lead/", headers=_H(ctx), params={"query": str(p.get("query") or ""), "_limit": 25, "_fields": "id,display_name,status_label"}) or {}
    return {"leads": [{"id": l.get("id"), "name": l.get("display_name"), "status": l.get("status_label")} for l in j.get("data") or []]}

def run_lead(h, p, ctx):
    name = str(p.get("name") or "").strip()
    if not name: raise hub.ExError("A lead needs a name (usually the company).", "Give the lead's name.", "invalid")
    body = {"name": name}
    if p.get("url"): body["url"] = str(p["url"])
    if p.get("description"): body["description"] = str(p["description"])
    if isinstance(p.get("contact"), dict): body["contacts"] = [_contact(p["contact"])]
    j = h.req("POST", f"{API}/lead/", headers=_H(ctx), json_body=body) or {}
    return {"lead_id": j.get("id"), "contact_ids": [c.get("id") for c in j.get("contacts") or []]}

def run_update(h, p, ctx):
    body = {k: str(p[k]) for k in ("name", "description", "status_id", "url") if p.get(k)}
    if not body: raise hub.ExError("Nothing to change on the lead.", "Give name, description, status_id or url.", "invalid")
    j = h.req("PUT", f"{API}/lead/{_cid(p, 'lead_id', 'lead', 'lead')}/", headers=_H(ctx), json_body=body) or {}
    return {"lead_id": j.get("id")}

def run_contact(h, p, ctx):
    body = {"lead_id": _cid(p, "lead_id", "lead", "lead"), **_contact(p)}
    j = h.req("POST", f"{API}/contact/", headers=_H(ctx), json_body=body) or {}
    return {"contact_id": j.get("id")}

def run_opp(h, p, ctx):
    body = {"lead_id": _cid(p, "lead_id", "lead", "lead")}
    if p.get("value") is not None: body["value"] = int(round(float(p["value"]) * 100)); body["value_period"] = str(p.get("value_period") or "one_time")
    for k in ("note", "status_id"):
        if p.get(k): body[k] = str(p[k])
    if p.get("confidence") is not None: body["confidence"] = max(0, min(100, int(p["confidence"])))
    j = h.req("POST", f"{API}/opportunity/", headers=_H(ctx), json_body=body) or {}
    return {"opportunity_id": j.get("id")}

def run_call(h, p, ctx):
    body = {"lead_id": _cid(p, "lead_id", "lead", "lead"), "status": "completed", "direction": str(p.get("direction") or "outbound"),
            "note": str(p.get("note") or ""), "duration": int(p.get("duration_seconds") or 0)}
    if p.get("contact_id"): body["contact_id"] = _cid(p, "contact_id", "cont", "contact")
    j = h.req("POST", f"{API}/activity/call/", headers=_H(ctx), json_body=body) or {}
    return {"activity_id": j.get("id")}

def run_task(h, p, ctx):
    """t941u: a task on a lead (POST /task/), optional due date YYYY-MM-DD. Internal: nobody is contacted."""
    text = str(p.get("text") or p.get("subject") or p.get("title") or "").strip()
    if not text: raise hub.ExError("A task needs a short description.", "Say what the task is.", "invalid")
    body = {"lead_id": _cid(p, "lead_id", "lead", "lead"), "text": text[:500]}
    d = str(p.get("due_date") or p.get("date") or "").strip()
    if d:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d): raise hub.ExError("The due date must look like 2026-12-31.", "Give the date as YYYY-MM-DD.", "invalid")
        body["date"] = d
    j = h.req("POST", f"{API}/task/", headers=_H(ctx), json_body=body) or {}
    return {"task_id": j.get("id"), "lead_id": body["lead_id"], "url": f"https://app.close.com/lead/{body['lead_id']}/"}

def run_note(h, p, ctx):
    """t941u: a note on a lead (POST /activity/note/). Internal."""
    note = str(p.get("note") or p.get("content") or p.get("text") or "").strip()
    if not note: raise hub.ExError("A note needs some text.", "Say what the note should say.", "invalid")
    lid = _cid(p, "lead_id", "lead", "lead")
    j = h.req("POST", f"{API}/activity/note/", headers=_H(ctx), json_body={"lead_id": lid, "note": note[:5000]}) or {}
    return {"note_id": j.get("id"), "lead_id": lid, "url": f"https://app.close.com/lead/{lid}/"}

def run_email(h, p, ctx):
    to = [str(x) for x in (p.get("to") or []) if "@" in str(x)]
    if not to or not str(p.get("subject") or "").strip() or not str(p.get("body") or "").strip():
        raise hub.ExError("An email needs to, subject and body.", "Give who it goes to, the subject and the text.", "invalid")
    body = {"lead_id": _cid(p, "lead_id", "lead", "lead"), "to": to, "subject": str(p["subject"]), "body_text": str(p["body"]), "status": "outbox"}
    if p.get("contact_id"): body["contact_id"] = _cid(p, "contact_id", "cont", "contact")
    j = h.req("POST", f"{API}/activity/email/", headers=_H(ctx), json_body=body) or {}
    return {"activity_id": j.get("id"), "status": j.get("status") or "outbox"}

def run_sms(h, p, ctx):
    remote, local, text = str(p.get("to") or "").strip(), str(p.get("from_number") or "").strip(), str(p.get("text") or "").strip()
    if not re.fullmatch(r"\+[0-9]{7,15}", remote) or not re.fullmatch(r"\+[0-9]{7,15}", local) or not text:
        raise hub.ExError("An SMS needs to, from_number (your Close number) in +E.164 form, and text.", "For example +15551234567.", "invalid")
    body = {"lead_id": _cid(p, "lead_id", "lead", "lead"), "remote_phone": remote, "local_phone": local, "text": text, "status": "outbox"}
    j = h.req("POST", f"{API}/activity/sms/", headers=_H(ctx), json_body=body) or {}
    return {"activity_id": j.get("id"), "status": j.get("status") or "outbox"}

def _seen(h, ctx, path, rid, what):
    """Phase H: one GET by id on the same Close resource the write used. Returns the record, or says Close doesn't show it."""
    rid = str(rid or "")
    j = (h.req("GET", f"{API}/{path}/{rid}/", headers=_H(ctx)) or {}) if rid else {}
    if not rid or not isinstance(j, dict) or str(j.get("id") or "") != rid: raise hub.ExError(f"Close doesn't show that {what}.", "Check the lead in Close.", "not_found")
    return j

def _link(lid): return {"link": f"https://app.close.com/lead/{lid}/"} if lid else {}

def _verify(path, key, what):
    def v(h, p, res, ctx):
        j = _seen(h, ctx, path, res.get(key), what)
        return _link(j.get("id") if path == "lead" else (j.get("lead_id") or p.get("lead_id")))
    return v

def verify_update(h, p, res, ctx):
    """Phase H: read the lead back; a new name or status that was sent must now show (free text and urls are not compared: Close may tidy them)."""
    j = _seen(h, ctx, "lead", res.get("lead_id"), "lead")
    if any(str(j.get(k) or "").strip() != str(p[k]).strip() for k in ("name", "status_id") if p.get(k)):
        raise hub.ExError("Close doesn't show that change on the lead.", "Check the lead in Close.", "not_found")
    return _link(j.get("id"))

def practice(method, url, body):
    if url.endswith("/me/"): return {"id": "user_practice", "email": "practice@example.invalid"}
    if url.endswith("/lead/") and method == "GET": return {"data": [{"id": "lead_practice01", "display_name": "Practice Co", "status_label": "Potential"}]}
    if url.endswith("/lead/"): return {"id": "lead_practice01", "contacts": [{"id": "cont_practice01"}]}
    if url.endswith("/contact/"): return {"id": "cont_practice02"}
    if url.endswith("/opportunity/"): return {"id": "oppo_practice01"}
    if url.endswith("/task/"): return {"id": "task_practice01"}
    if url.endswith("/activity/note/"): return {"id": "acti_practicenote"}
    return {"id": "acti_practice01", "status": "outbox"}

hub.area("close", "Close", "close", {
    "find_leads": {"gate": None, "run": run_find, "describe": lambda p: f"Search Close leads for '{p.get('query') or ''}' (read only)"},
    "create_lead": {"gate": "write", "run": run_lead, "verify": _verify("lead", "lead_id", "lead"), "describe": lambda p: f"Create Close lead '{p.get('name')}'"},
    "update_lead": {"gate": "write", "run": run_update, "verify": verify_update, "describe": lambda p: f"Update Close lead {p.get('lead_id')}"},
    "create_contact": {"gate": "write", "run": run_contact, "verify": _verify("contact", "contact_id", "contact"), "describe": lambda p: f"Add contact {p.get('name') or p.get('email')} to Close lead {p.get('lead_id')}"},
    "create_opportunity": {"gate": "write", "run": run_opp, "verify": _verify("opportunity", "opportunity_id", "opportunity"), "describe": lambda p: f"Add a {p.get('value') or ''} opportunity to Close lead {p.get('lead_id')}"},
    "log_call": {"gate": "write", "run": run_call, "verify": _verify("activity/call", "activity_id", "call"), "describe": lambda p: f"Log a call on Close lead {p.get('lead_id')}"},
    "add_task": {"gate": "write", "run": run_task, "verify": _verify("task", "task_id", "task"), "describe": lambda p: f"Add a Close task '{p.get('text') or p.get('subject')}' on lead {p.get('lead_id')}"},
    "add_note": {"gate": "write", "run": run_note, "verify": _verify("activity/note", "note_id", "note"), "describe": lambda p: f"Add a note on Close lead {p.get('lead_id')}"},
    "send_email": {"gate": "send", "run": run_email, "verify": _verify("activity/email", "activity_id", "email"), "describe": lambda p: f"Email {', '.join(p.get('to') or [])} from Close: '{p.get('subject')}'"},
    "send_sms": {"gate": "send", "run": run_sms, "verify": _verify("activity/sms", "activity_id", "text message"), "describe": lambda p: f"Text {p.get('to')} from Close"},
}, practice, live_note="Email and SMS go out from your own Close mailbox and numbers after you approve. Live dialing stays in Close.", test=_t)
