"""Web app builder: 'Connect your domain' for what MBang AI builds (apps, sites, funnels) on the member-app hosting path.

Flow (nothing is bought, no DNS is ever changed by us; the member adds records at their own registrar):
    pending_dns  -> dns_verified -> tls_waiting_approval   (hosting not approved yet: Beta, stops here honestly)
                                 -> tls_issuing -> live    (hosting approved: Cloudflare for SaaS custom hostname + DV certificate)
    removed
1. connect(): validates the hostname, refuses platform hosts and hosts another workspace has claimed (here or in custom_domains),
   and returns the exact records to add:
     - subdomain (www.example.com, app.example.com): CNAME <sub> -> TARGET
     - apex (example.com): ALIAS/ANAME @ -> TARGET if the registrar supports CNAME flattening; otherwise use www and forward the apex
     - ownership: TXT _mbang-verify.<host> = "mbang-verify=<random token for this workspace and host>"
2. verify(): real DNS lookups (DNS-over-HTTPS, injectable resolver for tests) for the CNAME/flattened A and the TXT token.
3. TLS: once DNS verifies, the certificate step goes through webapp_publish.gate(). With hosting not approved it parks in
   tls_waiting_approval with a plain Beta message; with hosting approved it calls the adapter's add_hostname() / hostname_status().
TARGET is OPERATOR_WEBAPP_CNAME_TARGET (the Cloudflare for SaaS fallback origin), default connect.mbangai.com; that name only starts
answering once Junior approves hosting and its one DNS record is added, which is why publishing is labelled Beta."""
import ipaddress
import json
import os
import re
import secrets
import sqlite3
import threading
import time

from . import webapp_publish as P

STATES = ("pending_dns", "dns_verified", "tls_waiting_approval", "tls_issuing", "live", "removed")
LABEL = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)$")
MIN_RECHECK = 10
MAX_PER_TENANT = 10
_L = threading.Lock()


class DomainError(Exception):
    def __init__(self, msg, status=400): super().__init__(msg); self.status = status


def target():
    return (os.environ.get("OPERATOR_WEBAPP_CNAME_TARGET") or "connect.mbangai.com").strip().lower().rstrip(".")


def _path():
    from . import domain_agent
    return domain_agent._path()


def _c():
    c = sqlite3.connect(str(_path()), timeout=15, isolation_level=None); c.row_factory = sqlite3.Row
    c.execute("PRAGMA busy_timeout=15000")
    c.execute("""CREATE TABLE IF NOT EXISTS webapp_domains(host TEXT PRIMARY KEY, tenant TEXT NOT NULL, app TEXT, state TEXT NOT NULL,
        token TEXT NOT NULL, detail TEXT, provider_ref TEXT, provider_records TEXT, created REAL, updated REAL, checked REAL)""")
    c.execute("CREATE INDEX IF NOT EXISTS webapp_domains_tenant ON webapp_domains(tenant)")
    return c


def norm(h):
    h = str(h or "").strip().lower()
    for p in ("https://", "http://"):
        if h.startswith(p): h = h[len(p):]
    h = h.split("/")[0].split("?")[0].split("#")[0].rstrip(".")
    if ":" in h: raise DomainError("Leave out the port; just the domain, like www.yourbrand.com.")
    try: h = h.encode("idna").decode("ascii")
    except UnicodeError: raise DomainError("That domain name isn't valid.")
    return h


def check_host(h):
    h = norm(h)
    try: ipaddress.ip_address(h); raise DomainError("Use a domain name, not an IP address.")
    except ValueError: pass
    labels = h.split(".")
    if len(h) > 253 or len(labels) < 2 or not all(LABEL.match(x) for x in labels) or not re.match(r"^(xn--)?[a-z][a-z0-9-]*$", labels[-1]):
        raise DomainError("That doesn't look like a domain. Use something like www.yourbrand.com.")
    if labels[-1] in ("local", "localhost", "internal", "test", "invalid", "example", "onion", "arpa"):
        raise DomainError("That domain can't be used on the public web.")
    bad = _platform_hosts()
    if any(h == b or h.endswith("." + b) for b in bad):
        raise DomainError("That address belongs to MBang AI or its hosting, so it can't be connected.")
    return h


def _platform_hosts():
    hs = {"mbangai.com", "onrender.com", "workers.dev", "pages.dev", "netlify.app", target()}
    try:
        from . import custom_domains
        hs |= custom_domains._platform_hosts()
    except Exception: pass
    return {x for x in hs if x}


def is_apex(h):
    try:
        from . import domains
        return domains.apex(h) == h
    except Exception:
        return h.count(".") == 1


def records(host, token):
    t = target()
    if is_apex(host):
        main = [{"type": "ALIAS", "host": "@", "value": t, "ttl": 3600,
                 "note": "Called ALIAS, ANAME or 'CNAME flattening' depending on your registrar. If yours has none, connect www."
                         + host + " instead and forward " + host + " to it."}]
    else:
        main = [{"type": "CNAME", "host": host.split(".")[0] if host.count(".") >= 2 and is_apex(host.split(".", 1)[1]) else host,
                 "value": t, "ttl": 3600}]
    return main + [{"type": "TXT", "host": f"_mbang-verify.{host}", "value": f"mbang-verify={token}", "ttl": 3600,
                    "note": "Proves this domain is yours."}]


# ------------------------------------------------------------------ DNS (DNS-over-HTTPS; tests inject a resolver)
_TYPES = {"A": 1, "CNAME": 5, "TXT": 16}

def doh(name, typ):
    import httpx
    try:
        j = httpx.get("https://dns.google/resolve", params={"name": name, "type": typ}, timeout=8,
                      headers={"accept": "application/dns-json"}).json()
    except Exception:
        return None
    out = []
    for a in j.get("Answer") or []:
        if a.get("type") != _TYPES[typ]: continue
        d = str(a.get("data", ""))
        out.append(d.strip('"').replace('" "', "") if typ == "TXT" else d.rstrip(".").lower())
    return out


def check_dns(host, token, resolver=None):
    """(ok, problems). Points-at check: CNAME == target, or (apex/flattened) the A records equal target's A records."""
    r = resolver or doh
    probs = []
    t = target()
    cn = r(host, "CNAME")
    if cn is None: return False, ["I couldn't reach DNS just now. I'll try again."]
    pointed = t in cn
    if not pointed:
        got_a, want_a = r(host, "A") or [], r(t, "A") or []
        pointed = bool(got_a) and bool(want_a) and set(got_a) == set(want_a)
        if not pointed:
            probs.append(f"{host} doesn't point to {t} yet" + (f" (it points to {', '.join(cn or got_a)})" if (cn or got_a) else "") + ".")
    txt = r(f"_mbang-verify.{host}", "TXT")
    if txt is None: return False, ["I couldn't reach DNS just now. I'll try again."]
    if f"mbang-verify={token}" not in txt: probs.append(f"The TXT record at _mbang-verify.{host} isn't showing yet.")
    return (not probs), probs


# ------------------------------------------------------------------ storage + flow
def _row(r):
    if not r: return None
    d = dict(r); d["provider_records"] = json.loads(d.get("provider_records") or "[]"); return d


def get(host):
    c = _c()
    try: return _row(c.execute("SELECT * FROM webapp_domains WHERE host=?", (norm(host),)).fetchone())
    finally: c.close()


def for_tenant(tenant):
    c = _c()
    try: return [_row(r) for r in c.execute("SELECT * FROM webapp_domains WHERE tenant=? AND state!='removed' ORDER BY created", (tenant,))]
    finally: c.close()


def _save(d):
    c = _c()
    try:
        c.execute("""INSERT OR REPLACE INTO webapp_domains(host, tenant, app, state, token, detail, provider_ref, provider_records, created, updated, checked)
                     VALUES (?,?,?,?,?,?,?,?,?,?,?)""", (d["host"], d["tenant"], d.get("app"), d["state"], d["token"], d.get("detail"),
                     d.get("provider_ref"), json.dumps(d.get("provider_records") or []), d["created"], time.time(), d.get("checked")))
    finally: c.close()


STATUS = {
    "pending_dns": "Add the records below at your domain registrar. DNS changes can take from a few minutes to 48 hours.",
    "dns_verified": "Your DNS is set up correctly.",
    "tls_waiting_approval": "Your DNS is set up correctly. Going live with HTTPS is in Beta and switches on once hosting is approved; nothing else is needed from you.",
    "tls_issuing": "Your DNS is set up correctly. We're issuing the HTTPS certificate now; this usually takes a few minutes.",
    "live": "Live with HTTPS.",
    "removed": "Disconnected. You can remove the records at your registrar.",
}


def public(d):
    return {"host": d["host"], "app": d.get("app"), "state": d["state"], "status": STATUS.get(d["state"], ""),
            "detail": d.get("detail") or "", "records": records(d["host"], d["token"]) + (d.get("provider_records") or []),
            "label": "Beta", "checked": d.get("checked")}


def _claimed_elsewhere(host, tenant):
    try:
        from . import custom_domains
        other = custom_domains.get(host)
        if other and other.get("state") != "removed" and other.get("tenant") != tenant: return True
    except Exception: pass
    return False


def connect(tenant, host, app=None):
    host = check_host(host)
    app = re.sub(r"[^a-z0-9-]", "", str(app or "").lower())[:60] or None
    with _L:
        cur = get(host)
        if cur and cur["state"] != "removed":
            if cur["tenant"] != tenant: raise DomainError("That domain is already connected to another workspace.", 409)
            if app and app != cur.get("app"): cur["app"] = app; _save(cur)
            return public(cur)
        if _claimed_elsewhere(host, tenant): raise DomainError("That domain is already connected to another workspace.", 409)
        if len(for_tenant(tenant)) >= MAX_PER_TENANT: raise DomainError(f"You can connect up to {MAX_PER_TENANT} domains.")
        now = time.time()
        d = {"host": host, "tenant": tenant, "app": app, "state": "pending_dns", "token": secrets.token_hex(16), "created": now, "checked": None}
        _save(d)
    return public(d)


def _own(tenant, host):
    d = get(host)
    if not d or d["state"] == "removed" or d["tenant"] != tenant: raise DomainError("That domain isn't connected here.", 404)
    return d


def verify(tenant, host, resolver=None, http=None, now=None):
    d = _own(tenant, host)
    now = now or time.time()
    if d.get("checked") and 0 <= now - d["checked"] < MIN_RECHECK: return public(d)   # one DNS check per domain every 10s
    d["checked"] = now
    if d["state"] in ("pending_dns", "dns_verified", "tls_waiting_approval"):
        ok, probs = check_dns(d["host"], d["token"], resolver)
        if not ok:
            d["state"], d["detail"] = "pending_dns", " ".join(probs)
            _save(d); return public(d)
        d["state"], d["detail"] = "dns_verified", ""
    if d["state"] in ("dns_verified", "tls_waiting_approval"):
        try: a = P.gate(http)
        except P.NeedsHostingApproval as e:
            d["state"], d["detail"] = "tls_waiting_approval", str(e)
            _save(d); return public(d)
        try:
            r = a.add_hostname(d["host"])
            d["provider_ref"], d["provider_records"], d["state"], d["detail"] = r.get("ref"), r.get("records") or [], "tls_issuing", ""
            ref = P.ref_for(d["tenant"], d["app"]) if d.get("app") else None
            if ref and hasattr(a, "route"): a.route(d["host"], ref)
        except Exception:
            d["detail"] = "The hosting provider didn't accept the domain yet. I'll try again."
            _save(d); return public(d)
    if d["state"] == "tls_issuing" and d.get("provider_ref"):
        try:
            a = P.gate(http); r = a.hostname_status(d["provider_ref"])
            d["provider_records"] = r.get("records") or d.get("provider_records") or []
            if r.get("status") == "active" and r.get("ssl_status") == "active": d["state"], d["detail"] = "live", ""
        except P.NeedsHostingApproval as e: d["detail"] = str(e)
        except Exception: d["detail"] = "Couldn't check the certificate just now. I'll try again."
    _save(d)
    return public(d)


def remove(tenant, host):
    d = _own(tenant, host)
    d["state"], d["detail"] = "removed", ""
    _save(d)
    return public(d)
