"""Keap (Infusionsoft) through OAuth (oauth_connect PROV["keap"], scope `full`), REST v1. Access tokens last a day and refresh
before use.
  find_contacts       search contacts by email (read)
  upsert_contact      create or update a contact matched on email (write gate)
  apply_tag           tag contacts, which may start a Keap campaign sequence (send gate)
  create_order        record an order for a contact; no card is charged (write gate)
  create_appointment  put an appointment on a contact's record (write gate)
Practice never calls Keap."""
from .. import plurals as _pl
import re
from .. import connections, exec_hub as hub

F = connections.F
API = "https://api.infusionsoft.com/crm/rest/v1"

def _H(ctx): return {"Authorization": f"Bearer {ctx['conn'].get('token')}"} if ctx["mode"] == "live" else {}

def _t(c):
    j = hub.Http("keap", "live").req("GET", f"{API}/oauth/connect/userinfo", headers={"Authorization": f"Bearer {c['token']}"}) or {}
    return (True, f"Keap user {j.get('email')} connected") if j.get("sub") or j.get("email") else (False, "Keap didn't return your user")

connections.CONN.setdefault("keap", dict(label="Keap", rows=[], login="Your Keap account",
    how="Press Connect and allow MBang AI to use your Keap app.", fields=[F("token", "Access token (filled in by Connect)")], test=_t))

def _num(v, what):
    v = str(v or "").strip()
    if not v.isdigit(): raise hub.ExError(f"Missing or invalid Keap {what} id.", f"Keap {what} ids are numbers.", "invalid")
    return int(v)

def _date(v, what):
    v = str(v or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?(\.\d+)?(Z|[+-]\d{2}:\d{2})", v): raise hub.ExError(f"Give the {what} as an ISO time with zone.", "For example 2026-11-20T15:00:00Z.", "invalid")
    return v

def run_find(h, p, ctx):
    e = str(p.get("email") or "").strip()
    if "@" not in e: raise hub.ExError("Give an email to search for.", "Keap search here is by email.", "invalid")
    j = h.req("GET", f"{API}/contacts", headers=_H(ctx), params={"email": e, "limit": 10}) or {}
    return {"contacts": [{"id": c.get("id"), "name": " ".join(x for x in (c.get("given_name"), c.get("family_name")) if x)} for c in j.get("contacts") or []]}

def run_upsert(h, p, ctx):
    e = str(p.get("email") or "").strip()
    if "@" not in e: raise hub.ExError("Give the contact's email.", "Keap matches the contact on email.", "invalid")
    body = {"email_addresses": [{"email": e, "field": "EMAIL1"}], "duplicate_option": "Email"}
    for k in ("given_name", "family_name", "job_title"):
        if p.get(k): body[k] = str(p[k])
    if p.get("phone"): body["phone_numbers"] = [{"number": str(p["phone"]), "field": "PHONE1"}]
    if p.get("opt_in_reason"): body["opt_in_reason"] = str(p["opt_in_reason"])          # only when the person actually opted in
    j = h.req("PUT", f"{API}/contacts", headers=_H(ctx), json_body=body) or {}
    return {"contact_id": j.get("id")}

def run_tag(h, p, ctx):
    ids = [_num(i, "contact") for i in (p.get("contact_ids") or [])]
    if not ids: raise hub.ExError("Which contacts?", "Give contact_ids.", "invalid")
    h.req("POST", f"{API}/tags/{_num(p.get('tag_id'), 'tag')}/contacts", headers=_H(ctx), json_body={"ids": ids[:1000]})
    return {"tagged": len(ids[:1000])}

def run_order(h, p, ctx):
    items = [{"product_id": _num(i.get("product_id"), "product"), "quantity": max(1, int(i.get("quantity") or 1))} for i in (p.get("items") or []) if isinstance(i, dict)]
    if not items: raise hub.ExError("An order needs at least one product.", "Give items with product_id and quantity.", "invalid")
    body = {"contact_id": _num(p.get("contact_id"), "contact"), "order_date": _date(p.get("order_date"), "order date"),
            "order_title": str(p.get("title") or "MBang AI order"), "order_type": "Offline", "order_items": items}
    j = h.req("POST", f"{API}/orders", headers=_H(ctx), json_body=body) or {}
    return {"order_id": j.get("id")}

def run_appt(h, p, ctx):
    title = str(p.get("title") or "").strip()
    if not title: raise hub.ExError("An appointment needs a title.", "Give a short title.", "invalid")
    body = {"contact_id": _num(p.get("contact_id"), "contact"), "title": title, "start_date": _date(p.get("start"), "start"), "end_date": _date(p.get("end"), "end")}
    if p.get("location"): body["location"] = str(p["location"])
    if p.get("description"): body["description"] = str(p["description"])
    j = h.req("POST", f"{API}/appointments", headers=_H(ctx), json_body=body) or {}
    return {"appointment_id": j.get("id")}

def run_task(h, p, ctx):
    """t941u: a Keap task for a contact (POST /tasks), optional due date. Internal: nobody is contacted."""
    title = str(p.get("title") or p.get("subject") or "").strip()
    if not title: raise hub.ExError("A task needs a title.", "Say what the task is.", "invalid")
    body = {"title": title[:200], "contact": {"id": _num(p.get("contact_id"), "contact")}}
    if p.get("description"): body["description"] = str(p["description"])[:2000]
    if p.get("due_date"): body["due_date"] = _date(p["due_date"], "due date")
    j = h.req("POST", f"{API}/tasks", headers=_H(ctx), json_body=body) or {}
    return {"task_id": j.get("id")}

def run_note(h, p, ctx):
    """t941u: a note on a Keap contact (POST /notes). Internal."""
    text = str(p.get("body") or p.get("note") or p.get("text") or "").strip()
    if not text: raise hub.ExError("A note needs some text.", "Say what the note should say.", "invalid")
    body = {"contact_id": _num(p.get("contact_id"), "contact"), "title": str(p.get("title") or text[:60]), "body": text[:5000], "type": "Other"}
    j = h.req("POST", f"{API}/notes", headers=_H(ctx), json_body=body) or {}
    return {"note_id": j.get("id")}

def _verify(path, key, what):
    """Phase H: one GET by id on the same Keap resource the write used."""
    def v(h, p, res, ctx):
        rid = str(res.get(key) or "")
        j = (h.req("GET", f"{API}/{path}/{rid}", headers=_H(ctx)) or {}) if rid else {}
        if not rid or not isinstance(j, dict) or str(j.get("id") or "") != rid: raise hub.ExError(f"Keap doesn't show that {what}.", "Check the contact's record in Keap.", "not_found")
        return {}
    return v

def verify_tag(h, p, res, ctx):
    """Phase H: read one contact's applied tags back and look for the tag. Keap has no single read for a batch, so for a batch of
    several contacts nothing is looked up and nothing is claimed (never called checked on the strength of one contact)."""
    ids = [str(i).strip() for i in (p.get("contact_ids") or [])]; tid = str(p.get("tag_id") or "").strip()
    if len(ids) != 1: return hub.NO_CHECK
    rows = (h.req("GET", f"{API}/contacts/{ids[0]}/tags", headers=_H(ctx)) or {}).get("tags") or []
    if not any(str(((r or {}).get("tag") or {}).get("id") or "") == tid for r in rows if isinstance(r, dict)):
        raise hub.ExError("Keap doesn't show that tag on the contact.", "Check the contact's tags in Keap.", "not_found")
    return {}

def practice(method, url, body):
    if url.endswith("/userinfo"): return {"sub": "1", "email": "practice@example.invalid"}
    if url.endswith("/contacts") and method == "GET": return {"contacts": []}
    return {"id": 501}

hub.area("keap", "Keap", "keap", {
    "find_contacts": {"gate": None, "run": run_find, "describe": lambda p: f"Find Keap contacts with email {p.get('email')} (read only)"},
    "upsert_contact": {"gate": "write", "run": run_upsert, "verify": _verify("contacts", "contact_id", "contact"), "describe": lambda p: f"Create or update Keap contact {p.get('email')}"},
    "apply_tag": {"gate": "send", "run": run_tag, "verify": verify_tag, "describe": lambda p: f"Tag {_pl.n(len(p.get('contact_ids') or []), 'Keap contact')} with tag {p.get('tag_id')} (may start a campaign)"},
    "create_order": {"gate": "write", "run": run_order, "verify": _verify("orders", "order_id", "order"), "describe": lambda p: f"Record a Keap order for contact {p.get('contact_id')} (no card is charged)"},
    "add_task": {"gate": "write", "run": run_task, "verify": _verify("tasks", "task_id", "task"), "describe": lambda p: f"Add Keap task '{p.get('title')}' for contact {p.get('contact_id')}"},
    "add_note": {"gate": "write", "run": run_note, "verify": _verify("notes", "note_id", "note"), "describe": lambda p: f"Add a note on Keap contact {p.get('contact_id')}"},
    "create_appointment": {"gate": "write", "run": run_appt, "verify": _verify("appointments", "appointment_id", "appointment"), "describe": lambda p: f"Add Keap appointment '{p.get('title')}' for contact {p.get('contact_id')}"},
}, practice, live_note="Tags can start Keap campaigns, so tagging waits for approval like a send.", test=_t)
