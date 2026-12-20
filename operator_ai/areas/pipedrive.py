"""Pipedrive through OAuth (oauth_connect PROV["pipedrive"]). Every call goes to the company's own api_domain (stored at connect
time, must be https://*.pipedrive.com). Access tokens refresh before use. Scopes are ticked on the app in Pipedrive's Developer Hub.
  find      search persons, organizations and deals (read)
  create    create a person, organization, deal or activity (write gate)
  update    change fields on one of those, e.g. move a deal: kind=deal stage_id=... (write gate)
  add_note / add_task / pipelines   t941u: notes, tasks (activities) and the stage list
Practice never calls Pipedrive."""
import urllib.parse
from .. import connections, exec_hub as hub

F = connections.F
KINDS = {"person": "persons", "organization": "organizations", "deal": "deals", "activity": "activities", "note": "notes"}   # activity = a task/call/meeting

def domain_ok(u):
    try: x = urllib.parse.urlparse(str(u or ""))
    except ValueError: return False
    h = (x.hostname or "").lower()
    return x.scheme == "https" and not x.path.strip("/") and h.endswith(".pipedrive.com") and x.netloc.lower() == h and not (x.params or x.query or x.fragment)

def _base(ctx, kind=None):
    # https://developers.pipedrive.com/docs/api/v1/Notes and /Users still specify v1.
    version = "v1" if kind == "note" else "v2"
    if ctx["mode"] != "live": return f"https://practice.pipedrive.com/api/{version}"
    u = str(ctx["conn"].get("api_domain") or "").rstrip("/")
    if not domain_ok(u): raise hub.ExError("This Pipedrive connection has no valid company domain.", "Disconnect and connect Pipedrive again.", "setup")
    return f"{u}/api/{version}"

def _H(ctx): return {"Authorization": f"Bearer {ctx['conn'].get('token')}"} if ctx["mode"] == "live" else {}

def _t(c):
    u = str(c.get("api_domain") or "").rstrip("/")
    if not domain_ok(u): return (False, "Pipedrive company domain is missing; connect again")
    d = (hub.Http("pipedrive", "live").req("GET", f"{u}/api/v1/users/me", headers={"Authorization": f"Bearer {c['token']}"}) or {}).get("data") or {}
    return (True, f"Pipedrive user {d.get('email')} connected") if d.get("id") else (False, "Pipedrive didn't return your user")

connections.CONN.setdefault("pipedrive", dict(label="Pipedrive", rows=[], login="Your Pipedrive account",
    how="Press Connect and allow MBang AI to use your Pipedrive company.", fields=[F("token", "Access token (filled in by Connect)"),
    F("api_domain", "Company API domain (filled in by Connect)", secret=False)], test=_t))

def _kind(p):
    k = str(p.get("kind") or "").strip()
    k = {"task": "activity", "org": "organization", "company": "organization", "contact": "person"}.get(k, k)
    if k not in KINDS: raise hub.ExError(f"Pipedrive '{k}' isn't supported here.", "Use person, organization, deal, activity (task) or note.", "invalid")
    return k

def _body(k, p):
    f = dict(p.get("fields") or {}) if isinstance(p.get("fields"), dict) else {}
    if k == "person":
        for old in ("email", "phone"):
            if old in f:
                value = f.pop(old)
                f[old+"s"] = value if isinstance(value, list) else [{"value": str(value), "primary": True, "label": "work"}]
        if p.get("name"): f["name"] = str(p["name"])
        if p.get("email"): f["emails"] = [{"value": str(p["email"]), "primary": True, "label": "work"}]
        if p.get("phone"): f["phones"] = [{"value": str(p["phone"]), "primary": True, "label": "work"}]
    elif k == "organization" and p.get("name"): f["name"] = str(p["name"])
    elif k == "deal":
        if p.get("title"): f["title"] = str(p["title"])
        if p.get("value") is not None: f["value"] = float(p["value"]); f["currency"] = str(p.get("currency") or "USD").upper()[:3]
    elif k == "activity":
        for x in ("subject", "type", "due_date", "due_time", "note"):
            if p.get(x): f[x] = str(p[x])
        if p.get("done") is not None: f["done"] = str(p["done"]).lower() in ("1", "yes", "true")
    elif k == "note" and (p.get("content") or p.get("text")): f["content"] = str(p.get("content") or p.get("text"))
    for x in ("person_id", "org_id", "deal_id", "stage_id"):
        if p.get(x) is not None: f[x] = int(p[x])
    if k == "activity" and "person_id" in f:
        f.setdefault("participants", [{"person_id": f.pop("person_id"), "primary": True}])
    return f

NEED = {"person": "name", "organization": "name", "deal": "title", "activity": "subject", "note": "content"}

def run_find(h, p, ctx):
    term = str(p.get("term") or "").strip()
    if len(term) < 2: raise hub.ExError("Search needs at least 2 characters.", "Give a name, email or deal title.", "invalid")
    j = h.req("GET", f"{_base(ctx)}/itemSearch", headers=_H(ctx), params={"term": term, "item_types": "person,organization,deal", "limit": 20}) or {}
    items = ((j.get("data") or {}).get("items")) or []
    return {"results": [{"type": (i.get("item") or {}).get("type"), "id": (i.get("item") or {}).get("id"), "name": (i.get("item") or {}).get("name") or (i.get("item") or {}).get("title")} for i in items]}

def run_create(h, p, ctx):
    k = _kind(p); body = _body(k, p)
    if not body.get(NEED[k]): raise hub.ExError(f"A {k} needs a {NEED[k]}.", f"Give the {k}'s {NEED[k]}.", "invalid")
    d = (h.req("POST", f"{_base(ctx, k)}/{KINDS[k]}", headers=_H(ctx), json_body=body) or {}).get("data") or {}
    return {"kind": k, "id": d.get("id")}

def run_update(h, p, ctx):
    k = _kind(p); body = _body(k, p)
    rid = str(p.get("id") or "").strip()
    if not rid.isdigit(): raise hub.ExError(f"Missing or invalid Pipedrive {k} id.", "Pipedrive ids are numbers.", "invalid")
    if not body: raise hub.ExError("Nothing to change.", "Give the fields to update.", "invalid")
    d = (h.req("PUT" if k == "note" else "PATCH", f"{_base(ctx, k)}/{KINDS[k]}/{rid}", headers=_H(ctx), json_body=body) or {}).get("data") or {}
    return {"kind": k, "id": d.get("id") or int(rid)}

def run_deals(h, p, ctx):
    """K-8 weekly report / chat: open deals (read only), newest first."""
    j = h.req("GET", f"{_base(ctx)}/deals", headers=_H(ctx), params={"status": "open", "limit": 100, "sort_by": "update_time", "sort_direction": "desc"}) or {}
    return {"deals": [{"id": d.get("id"), "title": d.get("title"), "value": d.get("value"), "currency": d.get("currency"),
                       "stage": d.get("stage_id"), "updated": d.get("update_time")} for d in j.get("data") or []]}

def run_pipelines(h, p, ctx):
    """Pipelines and their stages (read only): the stage ids a deal can be moved to (update kind=deal stage_id=...)."""
    pipes = (h.req("GET", f"{_base(ctx)}/pipelines", headers=_H(ctx)) or {}).get("data") or []
    stages = (h.req("GET", f"{_base(ctx)}/stages", headers=_H(ctx)) or {}).get("data") or []
    return {"stages": [{"id": s_.get("id"), "name": s_.get("name"), "pipeline": next((x.get("name") for x in pipes if x.get("id") == s_.get("pipeline_id")), s_.get("pipeline_id"))}
                       for s_ in stages]}

def run_note(h, p, ctx):
    """A note on a deal, person or organisation (internal: nobody is contacted)."""
    return run_create(h, {**p, "kind": "note"}, ctx)

def run_task(h, p, ctx):
    """A task (Pipedrive activity, type task unless given) with an optional due date, linked to a deal/person/org."""
    return run_create(h, {**p, "kind": "activity", "type": p.get("type") or "task"}, ctx)

def verify_item(h, p, res, ctx):
    """Phase H: read the item back from Pipedrive by id (and, for a deal that was given a stage, check it is in that stage)."""
    k, rid = str(res.get("kind") or ""), str(res.get("id") or "")
    what = "task" if k == "activity" else (k or "item")
    d = ((h.req("GET", f"{_base(ctx, k)}/{KINDS[k]}/{rid}", headers=_H(ctx)) or {}).get("data") or {}) if k in KINDS and rid else {}
    if not isinstance(d, dict) or not rid or str(d.get("id") or "") != rid: raise hub.ExError(f"Pipedrive doesn't show that {what}.", "Check it in Pipedrive.", "not_found")
    if k == "deal" and p.get("stage_id") is not None and str(d.get("stage_id")) != str(int(p["stage_id"])):
        raise hub.ExError("Pipedrive doesn't show that deal in the new stage.", "Check the deal's stage in Pipedrive.", "not_found")
    return {"link": f"{str(ctx['conn'].get('api_domain') or '').rstrip('/')}/{k}/{rid}"} if k in ("deal", "person", "organization") else {}

def practice(method, url, body):
    if url.endswith("/pipelines"): return {"data": [{"id": 1, "name": "Sales (practice)"}]}
    if url.endswith("/stages"): return {"data": [{"id": 11, "name": "Qualified", "pipeline_id": 1}, {"id": 12, "name": "Proposal", "pipeline_id": 1}]}
    if url.endswith("/deals") and method == "GET": return {"data": []}
    if url.endswith("/users/me"): return {"data": {"id": 1, "email": "practice@example.invalid"}}
    if url.endswith("/itemSearch"): return {"data": {"items": []}}
    return {"data": {"id": 101}}

hub.area("pipedrive", "Pipedrive", "pipedrive", {
    "find": {"gate": None, "run": run_find, "describe": lambda p: f"Search Pipedrive for '{p.get('term')}' (read only)"},
    "deals": {"gate": None, "run": run_deals, "describe": lambda p: "Read your open Pipedrive deals (read only)"},
    "create": {"gate": "write", "run": run_create, "verify": verify_item, "describe": lambda p: f"Create a Pipedrive {p.get('kind')} '{p.get('name') or p.get('title') or p.get('subject')}'"},
    "update": {"gate": "write", "run": run_update, "verify": verify_item, "describe": lambda p: f"Update Pipedrive {p.get('kind')} {p.get('id')}"},
    "pipelines": {"gate": None, "run": run_pipelines, "describe": lambda p: "Read your Pipedrive pipelines and stages (read only)"},
    "add_note": {"gate": "write", "run": run_note, "verify": verify_item, "describe": lambda p: "Add a note in Pipedrive"},
    "add_task": {"gate": "write", "run": run_task, "verify": verify_item, "describe": lambda p: f"Add a Pipedrive task '{p.get('subject')}'"},
}, practice, live_note="Creating and updating things in your own account runs straight away; anything sent to other people waits for your approval.", test=_t)
