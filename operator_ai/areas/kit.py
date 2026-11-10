"""Kit (ConvertKit) through OAuth (oauth_connect PROV["kit"], scope `public`), API v4. Access tokens refresh before use.
  list_tags         tags in the account (read)
  upsert_subscriber create or update a subscriber by email (write gate)
  tag_subscriber    tag a subscriber by email (write gate)
  create_broadcast  draft a broadcast (write gate; no send time, so nothing goes out)
  send_broadcast    schedule a drafted broadcast for now (send gate)
Practice never calls Kit."""
import time
from .. import connections, exec_hub as hub

F = connections.F
API = "https://api.kit.com/v4"

def _H(ctx): return {"Authorization": f"Bearer {ctx['conn'].get('token')}"} if ctx["mode"] == "live" else {}

def _t(c):
    j = hub.Http("kit", "live").req("GET", f"{API}/account", headers={"Authorization": f"Bearer {c['token']}"}) or {}
    a = j.get("account") or {}
    return (True, f"Kit account {a.get('name') or (j.get('user') or {}).get('email')} connected") if a.get("id") else (False, "Kit didn't return your account")

connections.CONN.setdefault("kit", dict(label="Kit", rows=[], login="Your Kit account",
    how="Press Connect and allow MBang AI to use your Kit account.", fields=[F("token", "Access token (filled in by Connect)")], test=_t))

def _email(p):
    e = str(p.get("email") or "").strip()
    if "@" not in e: raise hub.ExError("Give the subscriber's email address.", "Kit matches subscribers by email.", "invalid")
    return e

def _num(p, k, what):
    v = str(p.get(k) or "").strip()
    if not v.isdigit(): raise hub.ExError(f"Missing or invalid Kit {what} id.", f"Kit {what} ids are numbers.", "invalid")
    return v

def run_tags(h, p, ctx):
    j = h.req("GET", f"{API}/tags", headers=_H(ctx)) or {}
    return {"tags": [{"id": t.get("id"), "name": t.get("name")} for t in j.get("tags") or []]}

def run_sub(h, p, ctx):
    body = {"email_address": _email(p)}
    if p.get("first_name"): body["first_name"] = str(p["first_name"])
    if isinstance(p.get("fields"), dict): body["fields"] = p["fields"]
    j = h.req("POST", f"{API}/subscribers", headers=_H(ctx), json_body=body) or {}
    s = j.get("subscriber") or {}
    return {"subscriber_id": s.get("id"), "state": s.get("state")}

def run_tag(h, p, ctx):
    j = h.req("POST", f"{API}/tags/{_num(p, 'tag_id', 'tag')}/subscribers", headers=_H(ctx), json_body={"email_address": _email(p)}) or {}
    return {"subscriber_id": (j.get("subscriber") or {}).get("id"), "tag_id": _num(p, "tag_id", "tag")}

def run_broadcast(h, p, ctx):
    subject, content = str(p.get("subject") or "").strip(), str(p.get("content") or "").strip()
    if not subject or not content: raise hub.ExError("A broadcast needs a subject and content.", "Give subject and HTML content.", "invalid")
    body = {"subject": subject, "content": content, "description": str(p.get("description") or subject), "public": False, "send_at": None}
    if p.get("preview_text"): body["preview_text"] = str(p["preview_text"])
    if p.get("tag_id"): body["subscriber_filter"] = [{"all": [{"type": "tag", "ids": [int(_num(p, "tag_id", "tag"))]}]}]
    j = h.req("POST", f"{API}/broadcasts", headers=_H(ctx), json_body=body) or {}
    return {"broadcast_id": (j.get("broadcast") or {}).get("id"), "status": "draft"}

def run_send(h, p, ctx):
    bid = _num(p, "broadcast_id", "broadcast")
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    j = h.req("PUT", f"{API}/broadcasts/{bid}", headers=_H(ctx), json_body={"send_at": now}) or {}
    return {"broadcast_id": bid, "send_at": (j.get("broadcast") or {}).get("send_at") or now}

def practice(method, url, body):
    if url.endswith("/account"): return {"account": {"id": 1, "name": "Practice"}, "user": {"email": "practice@example.invalid"}}
    if url.endswith("/tags"): return {"tags": [{"id": 10, "name": "practice"}]}
    if url.endswith("/subscribers"): return {"subscriber": {"id": 20, "state": "active"}}
    if url.endswith("/broadcasts"): return {"broadcast": {"id": 30}}
    return {"broadcast": {"id": 30, "send_at": (body or {}).get("send_at")}}

hub.area("kit", "Kit", "kit", {
    "list_tags": {"gate": None, "run": run_tags, "describe": lambda p: "List your Kit tags (read only)"},
    "upsert_subscriber": {"gate": "write", "run": run_sub, "describe": lambda p: f"Add or update Kit subscriber {p.get('email')}"},
    "tag_subscriber": {"gate": "write", "run": run_tag, "describe": lambda p: f"Tag Kit subscriber {p.get('email')} with tag {p.get('tag_id')}"},
    "create_broadcast": {"gate": "write", "run": run_broadcast, "describe": lambda p: f"Draft Kit broadcast '{p.get('subject')}'"},
    "send_broadcast": {"gate": "send", "run": run_send, "describe": lambda p: f"Send Kit broadcast {p.get('broadcast_id')} now"},
}, practice, live_note="Consent and compliance stay yours. Each send waits for your approval.", test=_t)
