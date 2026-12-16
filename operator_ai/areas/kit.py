"""Kit (ConvertKit) through OAuth (oauth_connect PROV["kit"], scope `public`), API v4. Access tokens refresh before use.
  list_tags         tags in the account (read)
  upsert_subscriber create or update a subscriber by email (write gate)
  tag_subscriber    tag a subscriber by email (write gate)
  create_broadcast  draft a broadcast (write gate; no send time, so nothing goes out)
  send_broadcast    schedule a drafted broadcast for now (send gate)
  create_tag        t945: create a tag (internal setup, no tap)
  untag_subscriber  t945: remove a tag from a subscriber (internal setup, no tap)
  list_sequences    t945: email sequences (read)
  add_to_sequence   t945: add a subscriber to a sequence (send gate: they get its emails)
Kit's API can't build sequences; they're written in Kit and run from here.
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

def run_create_tag(h, p, ctx):
    name = str(p.get("name") or p.get("tag") or "").strip()
    if not name: raise hub.ExError("What should the tag be called?", "Give the tag name.", "invalid")
    j = h.req("POST", f"{API}/tags", headers=_H(ctx), json_body={"name": name[:255]}) or {}
    return {"tag_id": (j.get("tag") or {}).get("id"), "name": name}

def run_untag(h, p, ctx):
    tid = _num(p, "tag_id", "tag")
    j = h.req("GET", f"{API}/subscribers", headers=_H(ctx), params={"email_address": _email(p)}) or {}
    sub = (j.get("subscribers") or [{}])[0].get("id")
    if not sub: raise hub.ExError("That email isn't a Kit subscriber.", "Check the address.", "invalid")
    h.req("DELETE", f"{API}/tags/{tid}/subscribers/{sub}", headers=_H(ctx))
    return {"tag_id": tid, "subscriber_id": sub, "removed": True}

def run_sequences(h, p, ctx):
    j = h.req("GET", f"{API}/sequences", headers=_H(ctx)) or {}
    return {"sequences": [{"id": s.get("id"), "name": s.get("name"), "hold": s.get("hold")} for s in j.get("sequences") or []]}

def run_add_seq(h, p, ctx):
    sid = _num(p, "sequence_id", "sequence")
    j = h.req("POST", f"{API}/sequences/{sid}/subscribers", headers=_H(ctx), json_body={"email_address": _email(p)}) or {}
    return {"sequence_id": sid, "subscriber_id": (j.get("subscriber") or {}).get("id"), "email": _email(p)}

def verify_sub(h, p, res, ctx):
    """Phase H: read the subscriber back from Kit before chat says it was saved."""
    sid = str(res.get("subscriber_id") or "")
    s = (h.req("GET", f"{API}/subscribers/{sid}", headers=_H(ctx)) or {}).get("subscriber") or {}
    if str(s.get("id") or "") != sid: raise hub.ExError("Kit doesn't show that subscriber.", "Check Subscribers in Kit.", "not_found")
    return {}

def verify_tag(h, p, res, ctx):
    """Phase H: read the subscriber's tags back and look for the tag."""
    sid, tid = str(res.get("subscriber_id") or ""), str(res.get("tag_id") or "")
    rows = ((h.req("GET", f"{API}/subscribers/{sid}/tags", headers=_H(ctx)) or {}).get("tags") or []) if sid else []
    if not any(str(t.get("id") or "") == tid for t in rows if isinstance(t, dict)): raise hub.ExError("Kit doesn't show that tag on the subscriber.", "Check the subscriber's tags in Kit.", "not_found")
    return {}

def _broadcast(h, res, ctx):
    bid = str(res.get("broadcast_id") or "")
    b = (h.req("GET", f"{API}/broadcasts/{bid}", headers=_H(ctx)) or {}).get("broadcast") or {}
    if str(b.get("id") or "") != bid: raise hub.ExError("Kit doesn't show that broadcast.", "Check Broadcasts in Kit.", "not_found")
    return b

def verify_broadcast(h, p, res, ctx):
    """Phase H: read the drafted broadcast back from Kit."""
    _broadcast(h, res, ctx); return {}

def verify_send(h, p, res, ctx):
    """Phase H: read the broadcast back; it must now carry a send time."""
    if not _broadcast(h, res, ctx).get("send_at"): raise hub.ExError("Kit doesn't show a send time on that broadcast.", "Check the broadcast in Kit before sending again.", "not_found")
    return {}

def practice(method, url, body):
    if url.endswith("/sequences"): return {"sequences": [{"id": 40, "name": "Practice welcome sequence", "hold": False}]}
    if "/sequences/" in url: return {"subscriber": {"id": 20}}
    if url.endswith("/tags") and method == "POST": return {"tag": {"id": 11, "name": (body or {}).get("name")}}
    if "/subscribers?" in url or (url.endswith("/subscribers") and method == "GET"): return {"subscribers": [{"id": 20}]}
    if method == "DELETE": return {}
    if url.endswith("/account"): return {"account": {"id": 1, "name": "Practice"}, "user": {"email": "practice@example.invalid"}}
    if url.endswith("/tags"): return {"tags": [{"id": 10, "name": "practice"}]}
    if url.endswith("/subscribers"): return {"subscriber": {"id": 20, "state": "active"}}
    if url.endswith("/broadcasts"): return {"broadcast": {"id": 30}}
    return {"broadcast": {"id": 30, "send_at": (body or {}).get("send_at")}}

hub.area("kit", "Kit", "kit", {
    "list_tags": {"gate": None, "run": run_tags, "describe": lambda p: "List your Kit tags (read only)"},
    "upsert_subscriber": {"gate": "write", "run": run_sub, "verify": verify_sub, "describe": lambda p: f"Add or update Kit subscriber {p.get('email')}"},
    "tag_subscriber": {"gate": "write", "run": run_tag, "verify": verify_tag, "describe": lambda p: f"Tag Kit subscriber {p.get('email')} with tag {p.get('tag_id')}"},
    "create_broadcast": {"gate": "write", "run": run_broadcast, "verify": verify_broadcast, "describe": lambda p: f"Draft Kit broadcast '{p.get('subject')}'"},
    "send_broadcast": {"gate": "send", "run": run_send, "verify": verify_send, "describe": lambda p: f"Send Kit broadcast {p.get('broadcast_id')} now"},
    "create_tag": {"gate": "write", "run": run_create_tag, "no_verify": "Kit has no read for a single tag; it only lists tags a page at a time.", "describe": lambda p: f"Create Kit tag '{p.get('name') or p.get('tag')}'"},
    "untag_subscriber": {"gate": "write", "run": run_untag, "no_verify": "It removes a tag, so there is nothing left in Kit to read back.", "describe": lambda p: f"Remove tag {p.get('tag_id')} from Kit subscriber {p.get('email')}"},
    "list_sequences": {"gate": None, "run": run_sequences, "describe": lambda p: "List your Kit sequences (read only)"},
    "add_to_sequence": {"gate": "send", "run": run_add_seq, "no_verify": "Kit has no read that shows which sequences one subscriber is in.", "describe": lambda p: f"Add {p.get('email')} to Kit sequence {p.get('sequence_id')}: they'll get its emails"},
}, practice, live_note="Consent and compliance stay yours. Each send waits for your approval.", test=_t)
