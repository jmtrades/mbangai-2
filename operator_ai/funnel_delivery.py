"""Owner-reviewed CRM handoff. Public forms write a pointer, never contact a provider.
The tenant database owns the queue. Delivery keys survive retries and no URL is returned.
"""
import hashlib
import json
import re
import secrets
import time

from fastapi import HTTPException

from . import connections, db, exec_hub as hub, workspace

NATIVE = {
    "ghl_full": "Connected CRM", "activecampaign": "ActiveCampaign", "clickfunnels": "ClickFunnels",
    "keap": "Keap", "pipedrive": "Pipedrive", "salesforce": "Salesforce", "close": "Close",
}


def tables():
    db.x("""CREATE TABLE IF NOT EXISTS funnel_targets (
        slug TEXT PRIMARY KEY, revision TEXT, kind TEXT, destination TEXT, secret TEXT, verified INTEGER)""")
    db.x("""CREATE TABLE IF NOT EXISTS funnel_handoffs (
        event TEXT PRIMARY KEY, slug TEXT, lead_id INTEGER, created REAL, state TEXT, destination TEXT, action TEXT,
        claimed REAL, UNIQUE(slug,lead_id,created))""")
    db.x("CREATE INDEX IF NOT EXISTS funnel_handoffs_by_site ON funnel_handoffs(slug,created)")


def capture(m, lead_id):
    if not lead_id or not m.get("published") or m.get("demo") or (m.get("domain_funnel") or {}).get("sandbox"):
        return
    try:
        from . import sites
        if m.get("tenant", "main") != sites._tid():
            return
        tables()
        db.x("""INSERT OR IGNORE INTO funnel_handoffs(event,slug,lead_id,created,state)
                SELECT ?,?,id,created,'review' FROM leads WHERE id=? AND demo=0 AND email LIKE '%@%'""",
             (secrets.token_hex(16), m["slug"], lead_id))
    except Exception:
        from . import swallowed as sw
        sw.note("funnel_delivery.capture")


def _config(slug):
    tables()
    return db.q("SELECT * FROM funnel_targets WHERE slug=?", (slug,), one=True) or {
        "kind": "local", "revision": "", "destination": "", "verified": 0}


def _ready(kind):
    hub.load_areas()
    cid = hub.AREAS[kind]["conn"]
    if connections.has(cid) and (connections.last_test(cid) or {}).get("ok") and hub.mode(kind) == "live":
        gen = hub.generation(cid)
        if gen != "unreadable":
            return gen
    return ""


def _target(slug, row):
    kind = row["kind"]
    if kind == "local":
        return None
    try:
        val = connections._open(row["secret"].encode())
        if (val["slug"], val["revision"], val["kind"]) == (slug, row["revision"], kind):
            if kind == "webhook" or val["generation"] and val["generation"] == _ready(kind):
                return val
    except Exception:
        pass
    return None


def _parse(url):
    try:
        if not 0 < len(url) <= 2048 or re.search(r"[^!-~]|[\\#]", url):
            raise ValueError()
        u = workspace._syntax_check(url)
        if u.scheme != "https" or u.port not in (None, 443) or "@" in u.netloc or u.path.startswith("//"):
            raise ValueError()
        return u
    except ValueError:
        raise HTTPException(400, "Use a public HTTPS webhook on port 443 without login details or a fragment.") from None


def configure(slug, data, user):
    row = _config(slug)
    kind = data.get("kind")
    if not isinstance(kind, str) or kind not in ("local", "webhook", *NATIVE):
        raise HTTPException(400, "Choose a supported destination.")
    revision = secrets.token_hex(16)
    val = {"slug": slug, "revision": revision, "kind": kind}
    label = ""
    if kind == "webhook":
        url = str(data.get("url") or "").strip()
        label = _parse(url).hostname
        val["url"] = url
    elif kind in NATIVE:
        val["generation"] = _ready(kind)
        if not val["generation"]:
            raise HTTPException(409, "Connect and test this CRM, then enable Live in Connections.")
        label = NATIVE[kind]
    secret = connections._seal(val).decode() if kind != "local" else ""
    args = (revision, kind, label, secret, int(kind in NATIVE), slug)
    if row["revision"] and data.get("revision") == row["revision"]:
        count = db.xn("""UPDATE funnel_targets SET revision=?,kind=?,destination=?,secret=?,verified=?
                         WHERE slug=? AND revision=?""", (*args, row["revision"]))
    elif not row["revision"] and data.get("revision") == "":
        count = db.xn("""INSERT OR IGNORE INTO funnel_targets (revision,kind,destination,secret,verified,slug)
                         VALUES(?,?,?,?,?,?)""", args)
    else:
        count = 0
    if not count:
        raise HTTPException(409, "The destination changed. Refresh and review it again.")
    db.audit(user["username"], "funnel_destination", slug, kind)


def _post(url, event, fields):
    """No redirects, no retries, no provider body or URL in errors."""
    _parse(url)
    try:
        u, ips = workspace.pinned_ips(url)
        conn = workspace._open_pinned(u, ips, timeout=6)
    except Exception:
        return "unreachable"
    try:
        path = (u.path or "/") + ("?" + u.query if u.query else "")
        conn.request("POST", path, body=json.dumps({"id": event, **fields}).encode(),
                     headers={"Content-Type": "application/json", "Idempotency-Key": event})
        status = conn.getresponse().status
        return "accepted" if 200 <= status < 300 else "rejected" if 300 <= status < 500 else "unknown"
    except Exception:
        return "unknown"
    finally:
        conn.close()


def _review(slug, data):
    row = _config(slug)
    if data.get("revision") != row["revision"] or data.get("confirm") is not True:
        raise HTTPException(409, "Refresh and confirm the current destination.")
    val = _target(slug, row)
    if not val:
        raise HTTPException(409, "Review this destination again before sending.")
    return row, val


def test_hook(slug, data, user):
    row, val = _review(slug, data)
    if row["kind"] != "webhook":
        raise HTTPException(400, "Choose a webhook first.")
    result = _post(val["url"], secrets.token_hex(16), {"type": "funnel.test", "slug": slug,
                   "name": "MBang test", "email": "test@example.invalid"})
    db.x("UPDATE funnel_targets SET verified=? WHERE slug=? AND revision=?",
         (int(result == "accepted"), slug, row["revision"]))
    db.audit(user["username"], "funnel_webhook_test", slug, result)
    if result != "accepted":
        raise HTTPException(409, "The webhook did not confirm the test. Check the receiving workflow and its HTTPS address.")


def native_fields(kind, name, email):
    first, _, last = name.partition(" ")
    contact = {"name": name or email, "email": email}
    if kind == "salesforce":
        return "create_record", {"object": "Contact", "fields": {"Email": email, "FirstName": first if last else "", "LastName": last or first or email}}
    if kind == "close":
        return "create_lead", {"name": contact["name"], "contact": contact}
    if kind == "pipedrive":
        return "create", {"kind": "person", **contact}
    if kind == "ghl_full":
        return "upsert_contact", {"firstName": first, "lastName": last, "email": email, "source": "MBang funnel"}
    if kind == "keap":
        return "upsert_contact", {"given_name": first, "family_name": last, "email": email}
    return "upsert_contact", {"first_name": first, "last_name": last, "email": email}


JOIN = """ FROM funnel_handoffs f JOIN leads l
           ON l.id=f.lead_id AND l.created=f.created AND l.demo=0 WHERE f.slug=? """


def _proof(row):
    return hashlib.sha256(json.dumps([row[k] for k in ("event", "name", "email")]).encode()).hexdigest()


def send(slug, event, data, user):
    cfg, val = _review(slug, data)
    kind, rev = cfg["kind"], cfg["revision"]
    row = db.q("SELECT f.event,l.name,l.email" + JOIN + "AND f.event=?", (slug, event), one=True)
    if not row or data.get("proof") != _proof(row):
        raise HTTPException(409, "Review the contact again before sending.")
    name, email = (row["name"] or "").strip(), (row["email"] or "").strip()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(400, "Correct the email address in Leads first.")
    if not db.xn("""UPDATE funnel_handoffs SET state='sending',claimed=?,destination=?,action=NULL
                    WHERE slug=? AND event=? AND state IN ('review','unreachable')
                    AND EXISTS(SELECT 1 FROM funnel_targets WHERE slug=? AND revision=? AND verified=1)""",
                 (time.time(), cfg["destination"], slug, event, slug, rev)):
        raise HTTPException(409, "Already handled or the destination changed. Refresh to check the status.")
    state, action = "unknown", None
    try:
        if kind == "webhook":
            state = _post(val["url"], event, {"type": "funnel.lead", "slug": slug, "name": name, "email": email})
        else:
            op, payload = native_fields(kind, name, email)
            result = hub.propose(kind, op, payload, user)
            if result.get("mode") == "live":
                state, action = result["status"], result["id"]
            else:
                state = "blocked"
    except hub.ExError:
        state = "blocked"
    finally:
        db.x("UPDATE funnel_handoffs SET state=?,action=? WHERE slug=? AND event=?", (state, action, slug, event))
        db.audit(user["username"], "funnel_handoff", event, kind + " " + state)


def dashboard(slug, before=0):
    cfg = _config(slug)
    ready = bool(cfg["verified"] and _target(slug, cfg))
    rows = db.q("SELECT f.event,f.created,f.state,f.action,f.destination,f.claimed,l.name,l.email" + JOIN +
                "AND f.created < ? ORDER BY f.created DESC LIMIT 21", (slug, before or time.time() + 1))
    hub.load_areas()
    for r in rows[:20]:
        r["proof"] = _proof(r)
        if r["action"]:
            action = hub.public(r["action"])
            r["state"] = action["status"] if action and action.get("mode") == "live" else "unknown"
        if r["state"] == "sending" and time.time() - r["claimed"] > 90:
            r["state"] = "unknown"
    return {"revision": cfg["revision"], "kind": cfg["kind"], "destination": cfg["destination"], "ready": ready,
            "providers": [{"id": k, "name": v, "connector": hub.AREAS[k]["conn"]} for k, v in NATIVE.items()],
            "leads": rows[:20], "next": rows[19]["created"] if len(rows) > 20 else None}
