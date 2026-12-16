"""ActiveCampaign with the member's own API URL + API key (Settings > Developer). Not platform OAuth: each workspace pastes its own;
the owner's collected URL/key are never a default for anyone else. Calls go only to the vault api_url (https://<account>.api-us1.com
or https://<account>.activehosted.com), header Api-Token.
  find_contact       look a contact up by email (read)
  upsert_contact     create or update a contact by email (write gate)
  add_to_list        subscribe a contact to a list (write gate; only for people who opted in)
  enrol_automation   add a contact to an existing automation (send gate: automations send email)
Building new automations or campaigns stays in ActiveCampaign's editor; the v3 API can't design them. Practice never calls out."""
import re, urllib.parse
from .. import connections, exec_hub as hub

F = connections.F

def url_ok(u):
    try: x = urllib.parse.urlparse(str(u or ""))
    except ValueError: return False
    h = (x.hostname or "").lower()
    return x.scheme == "https" and not x.path.strip("/") and bool(re.fullmatch(r"[a-z0-9-]+\.(api-us[0-9]+\.com|activehosted\.com)", h))

def _root(c):
    u = str(c.get("api_url") or "").strip().rstrip("/")
    if not url_ok(u): raise hub.ExError("The ActiveCampaign API URL isn't valid.", "Paste the URL from Settings > Developer, e.g. https://yourname.api-us1.com.", "setup")
    return u + "/api/3"

def _base(ctx): return _root(ctx["conn"]) if ctx["mode"] == "live" else "https://practice.api-us1.com/api/3"
def _H(ctx): return {"Api-Token": str(ctx["conn"].get("api_key") or "")} if ctx["mode"] == "live" else {}

def _t(c):
    try: root = _root(c)
    except hub.ExError as e: return (False, str(e))
    j = hub.Http("activecampaign", "live").req("GET", f"{root}/users/me", headers={"Api-Token": c.get("api_key", "")}) or {}
    u = j.get("user") or {}
    return (True, f"ActiveCampaign user {u.get('email') or u.get('username')} connected") if u.get("id") else (False, "ActiveCampaign didn't accept that URL and key")

connections.CONN.setdefault("activecampaign", dict(label="ActiveCampaign", rows=[], login="Your ActiveCampaign account",
    how="In ActiveCampaign open Settings > Developer, copy the API URL and API key, and paste both here.",
    fields=[F("api_url", "API URL (https://<account>.api-us1.com)", secret=False), F("api_key", "API key")], test=_t))

def _email(p):
    e = str(p.get("email") or "").strip()
    if "@" not in e: raise hub.ExError("Give the contact's email.", "ActiveCampaign matches contacts by email.", "invalid")
    return e

def _num(v, what):
    v = str(v or "").strip()
    if not v.isdigit(): raise hub.ExError(f"Missing or invalid ActiveCampaign {what} id.", f"{what.capitalize()} ids are numbers.", "invalid")
    return v

def run_find(h, p, ctx):
    j = h.req("GET", f"{_base(ctx)}/contacts", headers=_H(ctx), params={"email": _email(p)}) or {}
    return {"contacts": [{"id": c.get("id"), "email": c.get("email"), "name": " ".join(x for x in (c.get("firstName"), c.get("lastName")) if x)} for c in j.get("contacts") or []]}

def run_upsert(h, p, ctx):
    c = {"email": _email(p)}
    for k, a in (("first_name", "firstName"), ("last_name", "lastName"), ("phone", "phone")):
        if p.get(k): c[a] = str(p[k])
    j = h.req("POST", f"{_base(ctx)}/contact/sync", headers=_H(ctx), json_body={"contact": c}) or {}
    return {"contact_id": (j.get("contact") or {}).get("id")}

def run_list(h, p, ctx):
    body = {"contactList": {"list": _num(p.get("list_id"), "list"), "contact": _num(p.get("contact_id"), "contact"), "status": 1}}
    h.req("POST", f"{_base(ctx)}/contactLists", headers=_H(ctx), json_body=body)
    return {"list_id": body["contactList"]["list"], "contact_id": body["contactList"]["contact"], "status": "subscribed"}

def run_enrol(h, p, ctx):
    body = {"contactAutomation": {"contact": _num(p.get("contact_id"), "contact"), "automation": _num(p.get("automation_id"), "automation")}}
    j = h.req("POST", f"{_base(ctx)}/contactAutomations", headers=_H(ctx), json_body=body) or {}
    return {"enrolment_id": (j.get("contactAutomation") or {}).get("id")}

def verify_contact(h, p, res, ctx):
    """Phase H: read the contact back from ActiveCampaign before chat says it was saved."""
    cid = str(res.get("contact_id") or "")
    c = (h.req("GET", f"{_base(ctx)}/contacts/{cid}", headers=_H(ctx)) or {}).get("contact") or {}
    if str(c.get("id") or "") != cid: raise hub.ExError("ActiveCampaign doesn't show that contact.", "Check Contacts in ActiveCampaign.", "not_found")
    return {}

def verify_list(h, p, res, ctx):
    """Phase H: read the contact's list memberships back; the list must be there and subscribed (status 1)."""
    cid, lid = str(res.get("contact_id") or ""), str(res.get("list_id") or "")
    rows = (h.req("GET", f"{_base(ctx)}/contacts/{cid}/contactLists", headers=_H(ctx)) or {}).get("contactLists") or []
    if not any(str(r.get("list") or "") == lid and str(r.get("status") or "") == "1" for r in rows if isinstance(r, dict)):
        raise hub.ExError("ActiveCampaign doesn't show that contact on the list.", "Check the contact's lists in ActiveCampaign.", "not_found")
    return {}

def verify_enrol(h, p, res, ctx):
    """Phase H: read the automation enrolment back from ActiveCampaign."""
    eid = str(res.get("enrolment_id") or "")
    a = (h.req("GET", f"{_base(ctx)}/contactAutomations/{eid}", headers=_H(ctx)) or {}).get("contactAutomation") or {}
    if str(a.get("id") or "") != eid: raise hub.ExError("ActiveCampaign doesn't show that contact in the automation.", "Check the automation's contacts in ActiveCampaign.", "not_found")
    return {}

def practice(method, url, body):
    if url.endswith("/users/me"): return {"user": {"id": "1", "email": "practice@example.invalid"}}
    if url.endswith("/contacts"): return {"contacts": []}
    if url.endswith("/contact/sync"): return {"contact": {"id": "11"}}
    if url.endswith("/contactAutomations"): return {"contactAutomation": {"id": "21"}}
    return {}

hub.area("activecampaign", "ActiveCampaign", "activecampaign", {
    "find_contact": {"gate": None, "run": run_find, "describe": lambda p: f"Find ActiveCampaign contact {p.get('email')} (read only)"},
    "upsert_contact": {"gate": "write", "run": run_upsert, "verify": verify_contact, "describe": lambda p: f"Create or update ActiveCampaign contact {p.get('email')}"},
    "add_to_list": {"gate": "write", "run": run_list, "verify": verify_list, "describe": lambda p: f"Subscribe contact {p.get('contact_id')} to ActiveCampaign list {p.get('list_id')}"},
    "enrol_automation": {"gate": "send", "run": run_enrol, "verify": verify_enrol, "describe": lambda p: f"Add contact {p.get('contact_id')} to ActiveCampaign automation {p.get('automation_id')} (it may send email)"},
}, practice, live_note="Uses your own API URL and key. Consent and compliance stay yours.", test=_t)
