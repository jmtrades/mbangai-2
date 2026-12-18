"""ClickFunnels 2.0 through OAuth (oauth_connect PROV["clickfunnels"]). The token is per member; the workspace is the member's own
team domain (https://<team>.myclickfunnels.com) and numeric workspace id, which they paste on the card. API v2. Endpoints:
verify against developers.myclickfunnels.com before go-live (OPERATOR_CLICKFUNNELS_AUTHORIZE_URL / _TOKEN_URL override the OAuth ones).
  list_contacts   recent contacts in the workspace (read)
  upsert_contact  create or update a contact by email (write gate)
  apply_tag       tag a contact, which may start a workflow (send gate)
Publishing a brand-new funnel isn't possible through the public API; build funnels in ClickFunnels. Practice never calls out."""
import re, urllib.parse
from .. import connections, exec_hub as hub

F = connections.F

def team_ok(u):
    try: x = urllib.parse.urlparse(str(u or ""))
    except ValueError: return False
    return (x.scheme == "https" and not x.path.strip("/") and not (x.params or x.query or x.fragment)
            and bool(re.fullmatch(r"[a-z0-9-]+\.myclickfunnels\.com", x.netloc.lower())))

def _base(ctx):
    if ctx["mode"] != "live": return "https://practice.myclickfunnels.com/api/v2"
    u = str(ctx["conn"].get("team_url") or "").strip().rstrip("/")
    if not team_ok(u): raise hub.ExError("The ClickFunnels team URL isn't set.", "Paste your team URL, e.g. https://yourteam.myclickfunnels.com.", "setup")
    return u + "/api/v2"

def _ws(ctx):
    w = str(ctx["conn"].get("workspace_id") or "").strip() if ctx["mode"] == "live" else "1"
    if not w.isdigit(): raise hub.ExError("The ClickFunnels workspace id isn't set.", "Paste the numeric workspace id from ClickFunnels.", "setup")
    return w

def _H(ctx): return {"Authorization": f"Bearer {ctx['conn'].get('token')}"} if ctx["mode"] == "live" else {}

def _t(c):
    u = str(c.get("team_url") or "").rstrip("/"); w = str(c.get("workspace_id") or "")
    if not team_ok(u) or not w.isdigit(): return (False, "Add your ClickFunnels team URL and workspace id")
    j = hub.Http("clickfunnels", "live").req("GET", f"{u}/api/v2/workspaces/{w}", headers={"Authorization": f"Bearer {c['token']}"}) or {}
    return (True, f"ClickFunnels workspace {j.get('name') or w} connected") if str(j.get("id") or "") == w else (False, "ClickFunnels didn't return that workspace")

connections.CONN.setdefault("clickfunnels", dict(label="ClickFunnels", rows=[], login="Your ClickFunnels account",
    how="Press Connect, then paste your team URL and workspace id.",
    fields=[F("token", "Access token (filled in by Connect)"), F("team_url", "Team URL (https://<team>.myclickfunnels.com)", secret=False),
            F("workspace_id", "Workspace id (a number)", secret=False)], test=_t))

def run_list(h, p, ctx):
    j = h.req("GET", f"{_base(ctx)}/workspaces/{_ws(ctx)}/contacts", headers=_H(ctx)) or []
    rows = j if isinstance(j, list) else (j.get("data") or j.get("contacts") or [])
    return {"contacts": [{"id": c.get("id"), "email": c.get("email_address"), "name": " ".join(x for x in (c.get("first_name"), c.get("last_name")) if x)} for c in rows[:50]]}

def run_upsert(h, p, ctx):
    e = str(p.get("email") or "").strip()
    if "@" not in e: raise hub.ExError("Give the contact's email.", "ClickFunnels matches contacts by email.", "invalid")
    c = {"email_address": e}
    for k in ("first_name", "last_name", "phone_number"):
        if p.get(k): c[k] = str(p[k])
    j = h.req("POST", f"{_base(ctx)}/workspaces/{_ws(ctx)}/contacts/upsert", headers=_H(ctx), json_body={"contact": c}) or {}
    return {"contact_id": j.get("id")}

def run_tag(h, p, ctx):
    cid, tid = str(p.get("contact_id") or "").strip(), str(p.get("tag_id") or "").strip()
    if not cid.isdigit() or not tid.isdigit(): raise hub.ExError("Give numeric contact_id and tag_id.", "Both come from ClickFunnels.", "invalid")
    j = h.req("POST", f"{_base(ctx)}/contacts/{cid}/applied_tags", headers=_H(ctx), json_body={"contacts_applied_tag": {"tag_id": int(tid)}}) or {}
    return {"applied_tag_id": j.get("id"), "contact_id": cid}

def verify_contact(h, p, res, ctx):
    """Phase H: read the contact back from ClickFunnels before chat says it was saved."""
    cid = str(res.get("contact_id") or "")
    j = h.req("GET", f"{_base(ctx)}/contacts/{cid}", headers=_H(ctx)) or {}
    if not isinstance(j, dict) or str(j.get("id") or "") != cid: raise hub.ExError("ClickFunnels doesn't show that contact.", "Check Contacts in ClickFunnels.", "not_found")
    return {}

def verify_tag(h, p, res, ctx):
    """Phase H: read the contact's applied tags back (the same path the tag was posted to) and look for the one just made."""
    aid, cid = str(res.get("applied_tag_id") or ""), str(res.get("contact_id") or "")
    j = h.req("GET", f"{_base(ctx)}/contacts/{cid}/applied_tags", headers=_H(ctx)) or []
    rows = j if isinstance(j, list) else (j.get("data") or j.get("applied_tags") or [])
    if not aid or not any(str(r.get("id") or "") == aid for r in rows if isinstance(r, dict)):
        raise hub.ExError("ClickFunnels doesn't show that tag on the contact.", "Check the contact's tags in ClickFunnels.", "not_found")
    return {}

def practice(method, url, body):
    if url.endswith("/contacts"): return []
    if "/workspaces/" in url and method == "GET": return {"id": 1, "name": "Practice workspace"}
    return {"id": 701}

hub.area("clickfunnels", "ClickFunnels", "clickfunnels", {
    "list_contacts": {"gate": None, "run": run_list, "describe": lambda p: "List recent ClickFunnels contacts (read only)"},
    "upsert_contact": {"gate": "write", "run": run_upsert, "verify": verify_contact, "describe": lambda p: f"Create or update ClickFunnels contact {p.get('email')}"},
    "apply_tag": {"gate": "send", "run": run_tag, "verify": verify_tag, "describe": lambda p: f"Tag ClickFunnels contact {p.get('contact_id')} with tag {p.get('tag_id')} (may start a workflow)"},
}, practice, live_note="Funnels themselves are built in ClickFunnels. Creating and updating things in your own account runs straight away; anything sent to other people waits for your approval.", test=_t)
