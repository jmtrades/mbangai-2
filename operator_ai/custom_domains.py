"""Launch package B: members' own domains, one state machine for both hosting paths.

    requested -> awaiting_approval -> pending_dns -> verifying -> ssl_issuing -> live
    errors: dns_mismatch | verification_timeout | ssl_failed | provider_error | removed

Paths
- "netlify": the member's own Netlify account (their OAuth token). Verified against the Netlify API reference (Nov 2026):
  PATCH /api/v1/sites/{site_id} {custom_domain, domain_aliases}; POST /api/v1/sites/{site_id}/ssl provisions the certificate;
  GET /api/v1/sites/{site_id}/ssl shows it. Apex A -> 75.2.60.5 (Netlify load balancer), www CNAME -> <site>.netlify.app.
- "builtin": MBang AI hosting on Render. Render docs (Nov 2026): apex A -> 216.24.57.1, www CNAME -> <service>.onrender.com,
  and the hostname must be added to the service (POST /v1/services/{id}/custom-domains). That last step is an infrastructure
  change, so it is an OWNER approval card (owner_done), never an automatic call. See docs/hosting/CUSTOM_DOMAINS.md.

Rules
- Every domain change (attach, remove) needs the member's approval card first (approve()). Nothing is ever bought here.
- A domain verified in another workspace can't be claimed. Plan limit: price_book plan_features.custom_domains.
- Host routing serves a domain only while it is `live` (resolve()); any other state gets a neutral 404.
- Every transition writes an audit row and a plain-language status. Members never see raw provider errors.
"""
import hashlib, json, os, sqlite3, threading, time
from . import db, domains

STATES = ("requested", "awaiting_approval", "pending_dns", "verifying", "ssl_issuing", "live")
ERRORS = ("dns_mismatch", "verification_timeout", "ssl_failed", "provider_error", "removed")
PATHS = ("netlify", "builtin")
NETLIFY_API = "https://api.netlify.com/api/v1"
NETLIFY_A = domains.NETLIFY_A            # 75.2.60.5
RENDER_A = "216.24.57.1"
FAST, SLOW, FAST_FOR, GIVE_UP, SSL_GIVE_UP, REVERIFY = 120, 900, 3600, 72 * 3600, 24 * 3600, 24 * 3600
NETLIFY_SETUP_TEXT = "Netlify publishing isn't available yet. Use built-in hosting."
_L = threading.Lock()

class DomainError(Exception):
    def __init__(self, msg, code="invalid", status=400): super().__init__(msg); self.code, self.status = code, status


# ------------------------------------------------------------------ storage (box-wide, so cross-tenant claims are visible)
def _path():
    from . import domain_agent
    return domain_agent._path()

def _c():
    c = sqlite3.connect(_path(), timeout=15, isolation_level=None); c.row_factory = sqlite3.Row
    c.execute("PRAGMA busy_timeout=15000")
    c.execute("""CREATE TABLE IF NOT EXISTS custom_domains(domain TEXT PRIMARY KEY, tenant TEXT NOT NULL, slug TEXT, path TEXT NOT NULL,
        primary_host TEXT, state TEXT NOT NULL, detail TEXT, records TEXT, created REAL, updated REAL, since REAL, next_check REAL,
        pending_op TEXT, pending_hash TEXT, requested_by TEXT, owner_done INTEGER DEFAULT 0, ssl_requested REAL, verified_at REAL,
        site_id TEXT, netlify_sub TEXT, checked REAL)""")
    return c

def _row(r):
    if not r: return None
    d = dict(r); d["records"] = json.loads(d.get("records") or "[]"); d["owner_done"] = bool(d.get("owner_done")); return d

def get(domain):
    c = _c()
    try: return _row(c.execute("SELECT * FROM custom_domains WHERE domain=?", (norm(domain),)).fetchone())
    finally: c.close()

def for_tenant(tid):
    c = _c()
    try: return [_row(r) for r in c.execute("SELECT * FROM custom_domains WHERE tenant=? ORDER BY created", (tid,))]
    finally: c.close()

def _save(d, previous=None):
    with _L:
        c = _c()
        try:
            cols = [k for k in d if k != "records"] + ["records"]
            vals = [d[k] for k in cols if k != "records"] + [json.dumps(d.get("records") or [])]
            if previous is None:
                c.execute(f"INSERT OR REPLACE INTO custom_domains({','.join(cols)}) VALUES({','.join('?' * len(cols))})", vals)
                return
            if d["state"] == "requested":
                sql = (f"INSERT INTO custom_domains({','.join(cols)}) VALUES({','.join('?' * len(cols))}) "
                       "ON CONFLICT(domain) DO UPDATE SET " + ",".join(k+"=excluded."+k for k in cols)
                       + " WHERE custom_domains.state='removed'")
            else:
                sql = "UPDATE custom_domains SET " + ",".join(k+"=?" for k in cols) + " WHERE domain=? AND tenant=? AND updated=?"
                vals.extend([d["domain"], d["tenant"], previous])
            if not c.execute(sql, vals).rowcount:
                raise DomainError("The domain changed. Refresh before trying again.", "changed", 409)
        finally: c.close()

def _move(d, state, detail, actor="system", **kw):
    """The one place a state changes: audit row + plain-language detail."""
    previous = d.get("updated")
    old = d.get("state"); d.update(kw, state=state, detail=detail, updated=time.time())
    if state != old: d["since"] = time.time()
    _save(d, previous)
    try: db.audit(str(actor)[:80], "domain_state", f"domain:{d['domain']}", f"{old or '-'} -> {state}")
    except Exception: pass
    return d


# ------------------------------------------------------------------ helpers
def norm(d):
    d = str(d or "").strip().lower().rstrip(".")
    for p in ("https://", "http://"):
        if d.startswith(p): d = d[len(p):]
    return d.split("/")[0]

def _tid():
    from . import sites
    return sites._tid()

def _is_apex(d): return domains.apex(d) == d

def builtin_target():
    """Render sets RENDER_EXTERNAL_HOSTNAME (e.g. mbang-ai.onrender.com) on web services; OPERATOR_CUSTOM_DOMAIN_TARGET overrides."""
    return (os.environ.get("OPERATOR_CUSTOM_DOMAIN_TARGET") or os.environ.get("RENDER_EXTERNAL_HOSTNAME") or "").strip().lower().rstrip(".")

def records(d, path, sub=None, primary="apex"):
    """The exact records the member adds at their registrar."""
    tgt = sub if path == "netlify" else builtin_target()
    a = NETLIFY_A if path == "netlify" else RENDER_A
    if _is_apex(d):
        return [{"type": "A", "host": "@", "value": a, "ttl": 3600, "note": "or ALIAS/ANAME @ -> " + (tgt or "the target below") + " if your registrar offers it"},
                {"type": "CNAME", "host": "www", "value": tgt, "ttl": 3600}]
    return [{"type": "CNAME", "host": d[: -len(domains.apex(d)) - 1], "value": tgt, "ttl": 3600}]

def netlify_available():
    from . import oauth_connect
    return not oauth_connect.missing("netlify")

def limit():
    """custom_domains allowed on this workspace's plan (None = unlimited / not a charged workspace)."""
    from . import credits, price_book
    try:
        if not credits._charged(): return None
        return price_book.features(credits._wallet()["plan"]).get("custom_domains", 0)
    except Exception: return 0

def _active(rows): return [r for r in rows if r["state"] != "removed"]

def _hash(d, op): return hashlib.sha256(json.dumps([d["domain"], d["tenant"], d.get("slug"), d["path"], d.get("primary_host"), op], sort_keys=True).encode()).hexdigest()[:24]

def status_text(d):
    s, recs = d["state"], d.get("records") or []
    if s == "awaiting_approval" or d.get("pending_op") == "remove":
        return ("Approve this change to " + ("remove " if d.get("pending_op") == "remove" else "connect ") + d["domain"] + ".")
    if s in ("pending_dns", "verifying", "dns_mismatch"):
        n = len(recs)
        base = f"Add {'these ' + str(n) + ' records' if n > 1 else 'this record'} at your registrar. We check every few minutes; this usually takes under an hour, up to 48 hours."
        return base + (f" {d['detail']}" if d.get("detail") and d["detail"] not in base else "")
    return d.get("detail") or ""

def public(d):
    """Member view: plain text, records, no provider JSON."""
    if not d: return None
    return {"domain": d["domain"], "path": d["path"], "state": d["state"], "status": status_text(d), "records": d.get("records") or [],
            "hostname": ("www." if d.get("primary_host") == "www" and _is_apex(d["domain"]) else "") + d["domain"],
            "primary": d.get("primary_host"), "slug": d.get("slug"), "awaiting_owner": d["path"] == "builtin" and not d.get("owner_done") and d["state"] in ("pending_dns", "verifying", "ssl_issuing"),
            "pending_op": d.get("pending_op"), "retry": d["state"] in ("verification_timeout", "ssl_failed", "provider_error", "dns_mismatch"),
            "card": ({"hash": d.get("pending_hash"), "summary": ("Remove " if d.get("pending_op") == "remove" else "Connect ") + d["domain"]
                      + (" from" if d.get("pending_op") == "remove" else " to") + f" your funnel '{d.get('slug')}' ("
                      + ("your Netlify account" if d["path"] == "netlify" else "MBang AI hosting") + ")"} if d.get("pending_op") else None)}


# ------------------------------------------------------------------ requests and approval
def request(domain, slug, path, user, primary="apex"):
    """Member asks to use their domain for a funnel. Creates the record and the approval card; changes nothing outside yet."""
    d = norm(domain)
    if not domains.DOMAIN.match(d): raise DomainError(f"'{d}' doesn't look like a domain. Use something like yourbrand.com or join.yourbrand.com.")
    if path not in PATHS: raise DomainError("Choose Netlify or built-in hosting.")
    if path == "netlify" and not netlify_available(): raise DomainError(NETLIFY_SETUP_TEXT, "setup_required", 409)
    if path == "builtin" and not builtin_target(): raise DomainError("Built-in hosting for own domains isn't configured on this server yet.", "setup_required", 409)
    if primary not in ("apex", "www"): primary = "apex"
    if d.startswith("www.") and _is_apex(d[4:]):
        d, primary = d[4:], "www"
    if d in _platform_hosts() or d.startswith("www."):
        raise DomainError("Use your own root domain or a subdomain such as join.yourbrand.com.")
    tid = _tid()
    cur = get(d)
    if cur and cur["tenant"] != tid and cur["state"] != "removed":
        raise DomainError("That domain is already connected to another workspace.", "claimed", 409)
    if cur and cur["state"] != "removed":
        raise DomainError("This address is already attached or under review. Refresh to see its status before changing it.", "claimed", 409)
    mine = [r for r in _active(for_tenant(tid)) if r["domain"] != d]
    lim = limit()
    if lim is not None and len(mine) + 1 > lim:
        raise DomainError("Your plan includes " + (f"{lim} own domain" + ("s" if lim != 1 else "") if lim else "no own domains (a free MBang AI address is included)")
                          + ". Upgrade to add another.", "plan_limit", 402)
    now = time.time()
    row = {"domain": d, "tenant": tid, "slug": slug, "path": path, "primary_host": primary, "state": "requested", "detail": "", "records": [],
           "created": now, "updated": now, "since": now, "next_check": None, "pending_op": None, "pending_hash": None,
           "requested_by": (user or {}).get("username"), "owner_done": 0, "ssl_requested": None, "verified_at": None, "site_id": None, "netlify_sub": None, "checked": None}
    _move(row, "requested", "Request received.", (user or {}).get("username") or "member")
    row["pending_op"] = "attach"; row["pending_hash"] = _hash(row, "attach")
    return public(_move(row, "awaiting_approval", "Waiting for your approval.", (user or {}).get("username") or "member"))

def request_remove(domain, user):
    d = _own(domain)
    if d["state"] in ("removed", "requested", "awaiting_approval", "applying") or d.get("pending_op"):
        raise DomainError("Refresh to review the current domain status.", "state", 409)
    # The domain remains in its actual verification state until detachment is approved.
    d["pending_op"] = "remove"; d["pending_hash"] = _hash(d, "remove")
    return public(_move(d, d["state"], "Waiting for your approval to remove it.", (user or {}).get("username") or "member"))

def _own(domain):
    d = get(domain)
    if not d or d["tenant"] != _tid(): raise DomainError("I can't find that domain in this workspace.", "not_found", 404)
    return d

def approve(domain, user, card_hash, yes=True, netlify=None):
    """The member's tap on the approval card, for exactly what the card showed (card_hash)."""
    d = _own(domain); who = (user or {}).get("username") or "member"
    if not d.get("pending_op") or (d["state"] != "awaiting_approval" and d["pending_op"] != "remove"): raise DomainError("There's nothing waiting for approval on this domain.", "state", 409)
    if not card_hash or type(yes) is not bool or card_hash != d.get("pending_hash") or card_hash != _hash(d, d["pending_op"]): raise DomainError("That approval doesn't match this change. Open the card again.", "binding", 409)
    op = d["pending_op"]; d["pending_op"] = None; d["pending_hash"] = None
    if not yes:
        if op == "remove":
            state = d["state"] if d["state"] != "awaiting_approval" else "pending_dns"
            return public(_move(d, state, "Removal cancelled.", who, next_check=time.time()))
        return public(_move(d, "removed", "Not approved, nothing changed.", who))
    _move(d, "applying", "Applying your approved change.", who, next_check=None)
    if op == "remove": return public(_remove(d, who, netlify))
    return public(_attach(d, who, netlify))

def _attach(d, who, netlify=None):
    if d["path"] == "netlify":
        try:
            nc = netlify or NetlifyClient.for_member()
            from . import settings
            slug = str(d["slug"])
            sid = settings.get(f"ex_netlify_site_live_{slug}", None)
            if not sid and slug.isdecimal(): sid = settings.get(f"ex_netlify_site_live_goal-{slug}",None)
            sid = sid or d.get("site_id")
            if not sid: return _move(d, "provider_error", "That funnel isn't published to your Netlify account yet. Publish it to Netlify first, then retry.", who)
            apex_ = d["domain"]; www = f"www.{apex_}" if _is_apex(apex_) else None
            primary, alias = (www, apex_) if (d.get("primary_host") == "www" and www) else (apex_, www)
            j = nc.attach(sid, primary, [alias] if alias else [])
            sub = j.get("default_domain") or f"{j.get('name') or sid}.netlify.app"
            d.update(site_id=sid, netlify_sub=sub)
            recs = records(d["domain"], "netlify", sub)
        except NetlifyError as e:
            return _move(d, "provider_error", e.safe, who)
    else:
        recs = records(d["domain"], "builtin")
        _owner_card(d)
    return _move(d, "pending_dns", "", who, records=recs, next_check=time.time() + FAST)

def _remove(d, who, netlify=None):
    if d["path"] == "netlify" and d.get("site_id"):
        try: (netlify or NetlifyClient.for_member()).detach(d["site_id"], d["domain"])
        except NetlifyError as e: return _move(d, "provider_error", "We couldn't detach it from Netlify: " + e.safe, who)
    return _move(d, "removed", "Removed. Your DNS records weren't touched; delete them at your registrar if you no longer need them.", who, next_check=None)

def retry(domain, user):
    d = _own(domain)
    if d["state"] not in ("verification_timeout", "ssl_failed", "provider_error", "dns_mismatch"): raise DomainError("Nothing to retry.", "state", 409)
    d["created"] = d["since"] = time.time()
    if d["state"] == "provider_error" and not d.get("records"):
        d["pending_op"] = "attach"; d["pending_hash"] = _hash(d, "attach")
        return public(_move(d, "awaiting_approval", "Waiting for your approval.", (user or {}).get("username")))
    return public(_move(d, "pending_dns", "Checking again.", (user or {}).get("username"), next_check=time.time(), ssl_requested=None))


# ------------------------------------------------------------------ owner infrastructure card (built-in path)
def _owner_card(d):
    try:
        from . import notifications
        with db.use(db.DB):
            for u in db.q("SELECT username FROM users WHERE role='owner'") or []:
                notifications.add(u["username"], f"Switch on {d['domain']} for a member",
                                  href="/api/owner/domains/pending", kind="action",
                                  body=f"Add {d['domain']} (and www.{d['domain']} if it is a root domain) as custom domains on the Render service, then mark it done.")
    except Exception: pass
    try: db.audit("system", "domain_owner_card", f"domain:{d['domain']}", "render custom domain needed")
    except Exception: pass

def owner_pending():
    c = _c()
    try: return [public(_row(r)) | {"tenant": r["tenant"]} for r in c.execute("SELECT * FROM custom_domains WHERE path='builtin' AND owner_done=0 AND state IN ('pending_dns','verifying','ssl_issuing','dns_mismatch')")]
    finally: c.close()

def owner_mark_done(domain, owner):
    """The owner added the hostname to Render (dashboard or API, done by a person). Audited; never automatic."""
    d = get(domain)
    if not d: raise DomainError("No such domain.", "not_found", 404)
    d["owner_done"] = 1
    return public(_move(d, d["state"], d.get("detail") or "", (owner or {}).get("username") or "owner"))


# ------------------------------------------------------------------ verification tick (DNS over HTTPS, then TLS, then HTTPS 200)
def _check_dns(d, client=None):
    """(ok, wrong_list, lookup_failed)"""
    wrong = []
    for r in d.get("records") or []:
        name = domains.apex(d["domain"]) if r["host"] == "@" else f"{r['host']}.{domains.apex(d['domain'])}"
        got = domains.doh(name, "A" if r["type"] == "A" else "CNAME", client)
        if got is None: return False, [], True
        if (r["value"] or "").lower().rstrip(".") not in got: wrong.append((r, got))
    return not wrong, wrong, False

TLS_CHECK = "/.well-known/mbang-host"


def tls_pending(host):
    host = norm(host.split(":")[0])
    d = get(host.removeprefix("www."))
    return bool(d and d["path"] == "builtin" and d.get("owner_done") and d.get("verified_at")
                and d["state"] == "ssl_issuing" and public(d)["hostname"] == host)


def _builtin_https(host):
    """Verify our own router with TLS and a pinned public IP. The draft itself stays inaccessible."""
    from . import workspace
    try:
        u, ips = workspace.pinned_ips("https://" + host + TLS_CHECK)
        conn = workspace._open_pinned(u, ips, timeout=8)
        try:
            conn.request("GET", TLS_CHECK)
            r = conn.getresponse()
            return r.status == 204 and r.getheader("X-Funnel-Host") == host
        finally:
            conn.close()
    except Exception:
        return False


def _https_ok(host, client=None):
    """sweep t981u: the member names this host, so it is checked like any member link: public addresses only, and every redirect hop is
    checked again (a redirect to 127.0.0.1 or the cloud metadata address is never followed)."""
    import httpx
    from urllib.parse import urljoin
    url = f"https://{host}/"
    try:
        for _hop in range(4):
            if client is None:
                from . import browser_service
                browser_service.guard_url(url)
            r = (client or httpx).get(url, timeout=15, follow_redirects=False)
            if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                url = urljoin(url, r.headers["location"]); continue
            return r.status_code == 200
        return False
    except Exception: return False

def _say_wrong(wrong):
    out = []
    for r, got in wrong:
        nm = "root (@)" if r["host"] == "@" else r["host"]
        out.append(f"Your {nm} {r['type']} record points to {', '.join(got)}; it should point to {r['value']}." if got else f"Your {nm} {r['type']} record isn't there yet; it should point to {r['value']}.")
    return " ".join(out)

def step(d, now=None, client=None, https=None, netlify=None):
    """Advance one domain by at most one state. Returns the (possibly) new row."""
    now = now or time.time(); https = https or (_builtin_https if d["path"] == "builtin" else _https_ok); s = d["state"]
    nxt = now + (FAST if now - (d.get("since") or now) < FAST_FOR else SLOW)
    if s in ("pending_dns", "verifying", "dns_mismatch"):
        ok, wrong, failed = _check_dns(d, client)
        d["checked"] = now
        if failed: return _move(d, s, "DNS lookup failed, we'll try again.", next_check=nxt)
        if ok:
            if d["path"] == "netlify" and not d.get("ssl_requested"):
                try: (netlify or NetlifyClient.for_member()).provision_ssl(d["site_id"])
                except NetlifyError as e: return _move(d, "provider_error", "Netlify couldn't start the certificate: " + e.safe, next_check=None)
                d["ssl_requested"] = now
            if s == "pending_dns" or s == "dns_mismatch": return _move(d, "verifying", "Records found. Confirming…", next_check=now + 60)
            return _move(d, "ssl_issuing", "DNS is right. Issuing your HTTPS certificate…", next_check=now + 60, verified_at=now)
        if now - (d.get("created") if s == "pending_dns" else d.get("since") or now) > GIVE_UP and s != "dns_mismatch":
            return _move(d, "verification_timeout", "We couldn't see the records after 72 hours. " + _say_wrong(wrong) + " Fix them and press Retry.", next_check=None)
        moved = any(got for _r, got in wrong)
        return _move(d, "dns_mismatch" if moved else (s if s != "dns_mismatch" else "pending_dns"), _say_wrong(wrong), next_check=nxt)
    if s == "ssl_issuing":
        if d["path"] == "builtin" and not d.get("owner_done"):
            return _move(d, s, "DNS is right. Waiting for MBang AI to switch on your domain (usually same day).", next_check=nxt)
        host = f"www.{d['domain']}" if d.get("primary_host") == "www" and _is_apex(d["domain"]) else d["domain"]
        if https(host): return _move(d, "live", f"Live: https://{host}/ is serving your funnel with a valid certificate.", next_check=now + REVERIFY, verified_at=now)
        if now - (d.get("since") or now) > SSL_GIVE_UP: return _move(d, "ssl_failed", "The HTTPS certificate didn't come through in 24 hours. Check no other service (e.g. a CAA record) blocks it, then press Retry.", next_check=None)
        return _move(d, s, "Issuing your HTTPS certificate…", next_check=nxt)
    if s == "live":   # daily re-verification of ownership
        ok, wrong, failed = _check_dns(d, client)
        if failed or ok: return _move(d, s, d.get("detail") or "", next_check=now + REVERIFY, checked=now)
        return _move(d, "dns_mismatch", "Your DNS moved away, so the domain is paused. " + _say_wrong(wrong), next_check=now + FAST, checked=now)
    return d

def tick(now=None, client=None):
    now = now or time.time(); n = 0
    c = _c()
    try: due = [_row(r) for r in c.execute("SELECT * FROM custom_domains WHERE next_check IS NOT NULL AND next_check<=? AND state IN ('pending_dns','verifying','ssl_issuing','live','dns_mismatch')", (now,))]
    finally: c.close()
    for d in due:
        try:
            from . import tenancy
            ctx = tenancy.use(d["tenant"]) if d["tenant"] not in ("main", None) else None
        except Exception: ctx = None
        try:
            if ctx:
                with ctx: step(d, now, client)
            else: step(d, now, client)
            n += 1
        except Exception: pass
    return n


# ------------------------------------------------------------------ host routing
def _platform_hosts():
    hs = set()
    try:
        from . import oauth_connect
        hs |= {x.split(":")[0] for x in oauth_connect.allowed_hosts()}
    except Exception: pass
    for k in ("OPERATOR_PUBLIC_URL", "RENDER_EXTERNAL_HOSTNAME"):
        v = norm(os.environ.get(k) or "")
        if v: hs.add(v.split(":")[0])
    return {h[4:] if h.startswith("www.") else h for h in hs if h}
def resolve(host):
    """(known, row): known=True when this host is a custom domain at all; row only when it is live (else a neutral 404)."""
    h = norm((host or "").split(":")[0])
    if h.startswith("www."): h = h[4:]
    if not h or h in _platform_hosts(): return False, None   # the app's own hosts never touch the registry
    try: d = get(h)
    except Exception: return False, None
    if not d or d["state"] == "removed": return False, None
    return True, (d if d["state"] == "live" and d.get("slug") else None)


# ------------------------------------------------------------------ Netlify client (member token; mocked in tests)
class NetlifyError(Exception):
    def __init__(self, safe): super().__init__(safe); self.safe = safe

class NetlifyClient:
    def __init__(self, token, http=None): self.token, self.http = token, http

    @classmethod
    def for_member(cls):
        if not netlify_available(): raise NetlifyError(NETLIFY_SETUP_TEXT)
        from . import connections
        tok = connections.get("netlify", "token")
        if not tok: raise NetlifyError("Connect your Netlify account first.")
        return cls(tok)

    def _req(self, method, path, body=None):
        import httpx
        try: r = (self.http or httpx).request(method, NETLIFY_API + path, json=body, headers={"Authorization": f"Bearer {self.token}"}, timeout=20)
        except Exception: raise NetlifyError("Netlify didn't answer. We'll keep your settings; press Retry in a minute.")
        if r.status_code == 401: raise NetlifyError("Netlify says the connection expired. Reconnect Netlify, then retry.")
        if r.status_code == 422: raise NetlifyError("Netlify refused that domain (it may already be used by another Netlify site).")
        if r.status_code >= 400: raise NetlifyError(f"Netlify returned an error ({r.status_code}).")
        try: return r.json()
        except Exception: return {}

    def attach(self, site_id, primary, aliases):
        return self._req("PATCH", f"/sites/{site_id}", {"custom_domain": primary, "domain_aliases": list(aliases)})

    def detach(self, site_id, domain):
        j = self._req("GET", f"/sites/{site_id}")
        keep = [a for a in (j.get("domain_aliases") or []) if norm(a) not in (domain, f"www.{domain}")]
        cd = j.get("custom_domain")
        return self._req("PATCH", f"/sites/{site_id}", {"custom_domain": None if norm(cd or "") in (domain, f"www.{domain}") else cd, "domain_aliases": keep})

    def provision_ssl(self, site_id):
        return self._req("POST", f"/sites/{site_id}/ssl")
