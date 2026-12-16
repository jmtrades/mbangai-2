"""Salesforce through OAuth (oauth_connect PROV["salesforce"], PKCE). Every call goes to the org's own instance_url (stored at
connect time), never a hard-coded host. Access tokens refresh before use. Object access follows the member's profile.
  query          run a SOQL query (read)
  create_record  create a Contact, Lead, Account, Opportunity, Task or Event (write gate)
  update_record  change fields on one of those records (write gate)
  run_flow       invoke an existing autolaunched Flow by API name (send gate: a Flow may email or update anything)
We invoke existing automations only; we never author Flows or Apex. Practice never calls Salesforce."""
import os, re, urllib.parse
from .. import connections, exec_hub as hub

F = connections.F
API_VERSION_DEFAULT = "v62.0"
OBJECTS = ("Contact", "Lead", "Account", "Opportunity", "Task", "Event")

def _ver():
    v = (os.environ.get("OPERATOR_SALESFORCE_API_VERSION") or "").strip() or API_VERSION_DEFAULT
    return v if re.fullmatch(r"v[0-9]{2,3}\.[0-9]", v) else API_VERSION_DEFAULT

def instance_ok(u):
    try: x = urllib.parse.urlparse(str(u or ""))
    except ValueError: return False
    h = (x.hostname or "").lower()
    return x.scheme == "https" and not x.path.strip("/") and (h.endswith(".salesforce.com") or h.endswith(".force.com"))

def _base(ctx):
    if ctx["mode"] != "live": return f"https://practice.my.salesforce.com/services/data/{_ver()}"
    u = str(ctx["conn"].get("instance_url") or "").rstrip("/")
    if not instance_ok(u): raise hub.ExError("This Salesforce connection has no valid instance URL.", "Disconnect and connect Salesforce again.", "setup")
    return f"{u}/services/data/{_ver()}"

def _H(ctx): return {"Authorization": f"Bearer {ctx['conn'].get('token')}"} if ctx["mode"] == "live" else {}

def _t(c):
    u = str(c.get("instance_url") or "").rstrip("/")
    if not instance_ok(u): return (False, "Salesforce instance URL is missing; connect again")
    j = hub.Http("salesforce", "live").req("GET", f"{u}/services/oauth2/userinfo", headers={"Authorization": f"Bearer {c['token']}"}) or {}
    return (True, f"Salesforce user {j.get('preferred_username') or j.get('email')} connected") if j.get("user_id") else (False, "Salesforce didn't return your user")

connections.CONN.setdefault("salesforce", dict(label="Salesforce", rows=[], login="Your Salesforce login",
    how="Press Connect and log in to Salesforce.", fields=[F("token", "Access token (filled in by Connect)"),
    F("instance_url", "Instance URL (filled in by Connect)", secret=False)], test=_t))

def _obj(p):
    o = str(p.get("object") or "").strip()
    if o not in OBJECTS: raise hub.ExError(f"Salesforce object '{o}' isn't supported here.", "Use one of: " + ", ".join(OBJECTS), "invalid")
    return o

def _rid(p):
    v = str(p.get("record_id") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9]{15}([A-Za-z0-9]{3})?", v): raise hub.ExError("Missing or invalid Salesforce record id.", "Ids are 15 or 18 letters and digits.", "invalid")
    return v

def _fields(p):
    f = p.get("fields")
    if not isinstance(f, dict) or not f: raise hub.ExError("Give the record's fields.", "For example {LastName: 'Lee', Email: 'sam@example.com'}.", "invalid")
    if any(not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,79}", str(k)) for k in f): raise hub.ExError("A field name isn't a valid Salesforce API name.", "Use API names such as LastName or Custom__c.", "invalid")
    return f

def run_query(h, p, ctx):
    q = str(p.get("soql") or "").strip()
    if not re.match(r"(?i)^select\s", q): raise hub.ExError("Only SELECT queries run here.", "Write a SOQL SELECT.", "invalid")
    j = h.req("GET", f"{_base(ctx)}/query", headers=_H(ctx), params={"q": q}) or {}
    return {"total": j.get("totalSize"), "records": [{k: v for k, v in (r or {}).items() if k != "attributes"} for r in (j.get("records") or [])[:200]]}

def run_create(h, p, ctx):
    o = _obj(p)
    j = h.req("POST", f"{_base(ctx)}/sobjects/{o}/", headers=_H(ctx), json_body=_fields(p)) or {}
    return {"object": o, "id": j.get("id"), "success": bool(j.get("success"))}

def run_update(h, p, ctx):
    o, rid = _obj(p), _rid(p)
    h.req("PATCH", f"{_base(ctx)}/sobjects/{o}/{rid}", headers=_H(ctx), json_body=_fields(p))
    return {"object": o, "id": rid, "updated": True}

def run_flow(h, p, ctx):
    name = str(p.get("flow") or "").strip()
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,79}", name): raise hub.ExError("Give the Flow's API name.", "It's in Setup > Flows (for example Send_Welcome).", "invalid")
    inputs = p.get("inputs") if isinstance(p.get("inputs"), dict) else {}
    j = h.req("POST", f"{_base(ctx)}/actions/custom/flow/{name}", headers=_H(ctx), json_body={"inputs": [inputs]}) or []
    r = (j[0] if isinstance(j, list) and j else j) or {}
    return {"flow": name, "success": bool(r.get("isSuccess")), "outputs": r.get("outputValues") or {}}

def verify_record(h, p, res, ctx):
    """Phase H: read the record back from Salesforce by id. Salesforce answers with the 18-character id, so the first 15 are compared."""
    o, rid = str(res.get("object") or ""), str(res.get("id") or "")
    j = (h.req("GET", f"{_base(ctx)}/sobjects/{o}/{rid}", headers=_H(ctx), params={"fields": "Id"}) or {}) if o in OBJECTS and rid else {}
    got = str(j.get("Id") or "") if isinstance(j, dict) else ""
    if len(rid) < 15 or got[:15] != rid[:15]: raise hub.ExError(f"Salesforce doesn't show that {o or 'record'}.", "Check the record in Salesforce.", "not_found")
    return {"link": f"{str(ctx['conn'].get('instance_url') or '').rstrip('/')}/{got}"}

def practice(method, url, body):
    if url.endswith("/userinfo"): return {"user_id": "005PRACTICE", "preferred_username": "practice@example.invalid"}
    if url.endswith("/query"): return {"totalSize": 0, "records": []}
    if "/actions/custom/flow/" in url: return [{"isSuccess": True, "outputValues": {}}]
    if method == "POST": return {"id": "003PRACTICE000001", "success": True}
    return {}

hub.area("salesforce", "Salesforce", "salesforce", {
    "query": {"gate": None, "run": run_query, "describe": lambda p: "Run a Salesforce SOQL query (read only)"},
    "create_record": {"gate": "write", "run": run_create, "verify": verify_record, "describe": lambda p: f"Create a Salesforce {p.get('object')}"},
    "update_record": {"gate": "write", "run": run_update, "verify": verify_record, "describe": lambda p: f"Update Salesforce {p.get('object')} {p.get('record_id')}"},
    "run_flow": {"gate": "send", "run": run_flow, "no_verify": "A Flow run gives back no record id, so there is nothing in Salesforce to read back.", "describe": lambda p: f"Run the existing Salesforce Flow {p.get('flow')} (it may email or update records)"},
}, practice, live_note="Uses only what your Salesforce profile allows. Creating and updating things in your own account runs straight away; anything sent to other people waits for your approval.", test=_t)
