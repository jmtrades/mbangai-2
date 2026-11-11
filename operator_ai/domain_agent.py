"""Domain agent (domains-v1, 1 Nov 2026): when a funnel needs a domain, the agent does the whole job itself up to the money gate.

  1. candidates(): names generated from the brand / offer / niche (never a protected real-person name)
  2. availability: the registries' public RDAP lookup (read-only, free, no account) via domains.availability
  3. score() + pick: shortest, brandable, .com first, no hyphens/digits, keyword fit
  4. register through a RegistrarAdapter:
       - SandboxRegistrar (DEFAULT, used in tests): records a 'registered' SANDBOX domain in the durable registry. No money, nothing real.
       - PorkbunRegistrar (real-registrar stub): OFF until the owner connects Porkbun API keys. Even then it never buys on its own: it files a
         one-tap owner approval (exec_hub gate 'spend') that shows the exact first-year price from Porkbun's public price list.
  5. DNS: sandbox A/CNAME records pointing the domain at the funnel host (staging serves it by Host header or /d/<domain>/).

Registry storage: DATA_DIR/domains/registry.db (SQLite, WAL), one row per domain across all workspaces, so Host-header routing can find the
tenant + funnel without opening every tenant database. It is listed in the data catalog (data_layer.py) and in every verified backup."""
from __future__ import annotations
import json, re, sqlite3, threading, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from . import config, domains

SANDBOX_LABEL = "SANDBOX: not a real registration, no money spent, does not resolve on the public internet"
PROTECTED = re.compile(r"m-?bang|haynes|fladlien|devin|jeremy|junior", re.I)
STOP = set("the a an and or of for to my our your with in on at by ltd limited llc inc co programme program course system method academy online".split())
TLD_BONUS = {"com": 24, "co.uk": 12, "co": 8, "io": 4, "coach": 6, "academy": 5, "agency": 4, "uk": 6}
PREFIX = ["get", "join", "try", "the"]
SUFFIX = ["hq", "method", "academy", "lab", "pro", "now"]
_L = threading.Lock()

# ------------------------------------------------------------------ durable registry
def _path() -> Path:
    d = Path(config.DATA_DIR) / "domains"; d.mkdir(parents=True, exist_ok=True); return d / "registry.db"

SCHEMA = """CREATE TABLE IF NOT EXISTS domain_registry(domain TEXT PRIMARY KEY, registrar TEXT NOT NULL, status TEXT NOT NULL, tenant TEXT, username TEXT,
  slug TEXT, price REAL, currency TEXT, created REAL, expires REAL, dns TEXT, sandbox INTEGER NOT NULL DEFAULT 1, label TEXT, decided_by TEXT, approval_id TEXT);
CREATE INDEX IF NOT EXISTS domain_registry_tenant ON domain_registry(tenant);
CREATE TABLE IF NOT EXISTS domain_events(id INTEGER PRIMARY KEY, ts REAL, domain TEXT, step TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS _schema_version(store TEXT PRIMARY KEY, version INTEGER, applied REAL);"""
SCHEMA_VERSION = 1

def _c():
    c = sqlite3.connect(_path(), timeout=15, isolation_level=None); c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL"); c.execute("PRAGMA busy_timeout=15000")
    c.executescript(SCHEMA)
    c.execute("INSERT OR IGNORE INTO _schema_version(store,version,applied) VALUES('domains',?,?)", (SCHEMA_VERSION, time.time()))
    return c

def event(domain, step, detail=""):
    with _L:
        c = _c()
        try: c.execute("INSERT INTO domain_events(ts,domain,step,detail) VALUES(?,?,?,?)", (time.time(), domain, step, str(detail)[:500]))
        finally: c.close()

def get(domain):
    c = _c()
    try:
        r = c.execute("SELECT * FROM domain_registry WHERE domain=?", ((domain or "").lower(),)).fetchone()
        return _row(r) if r else None
    finally: c.close()

def _row(r):
    d = dict(r); d["dns"] = json.loads(d.get("dns") or "[]"); d["sandbox"] = bool(d["sandbox"]); return d

def for_tenant(tid):
    c = _c()
    try: return [_row(r) for r in c.execute("SELECT * FROM domain_registry WHERE tenant=? ORDER BY created DESC", (tid,))]
    finally: c.close()

def events(domain):
    c = _c()
    try: return [dict(r) for r in c.execute("SELECT ts,step,detail FROM domain_events WHERE domain=? ORDER BY id", (domain,))]
    finally: c.close()

def delete(domain):
    """Staging QA cleanup only (sandbox rows)."""
    with _L:
        c = _c()
        try:
            c.execute("DELETE FROM domain_registry WHERE domain=? AND sandbox=1", (domain,)); c.execute("DELETE FROM domain_events WHERE domain=?", (domain,))
        finally: c.close()

# ------------------------------------------------------------------ 1-3: candidates, availability, score
def _words(*texts):
    out = []
    for t in texts:
        for w in re.findall(r"[a-z0-9]+", (t or "").lower()):
            if w not in STOP and len(w) > 1 and not PROTECTED.search(w) and w not in out: out.append(w)
    return out

def candidates(brand, offer="", niche="", uk=True, n=24):
    bw = _words(brand); ow = _words(offer); nw = _words(niche)
    base = "".join(bw)[:24] or "".join(ow[:2])[:24] or "myoffer"
    stems = [base]
    if bw and len(bw) > 1: stems.append(bw[0] + bw[-1])
    for k in (ow[:2] + nw[:1]):
        if k not in base and len(base + k) <= 22: stems.append(base + k)
    stems += [p + base for p in PREFIX[:3]] + [base + s for s in SUFFIX[:4]]
    tlds = ["com", "co.uk", "co", "coach"] if uk else ["com", "co", "io", "coach"]
    seen, out = set(), []
    for i, s in enumerate(stems):
        for t in (tlds if i < 2 else tlds[:2]):
            d = f"{s}.{t}"
            if d not in seen and domains.norm(d) and not PROTECTED.search(d): seen.add(d); out.append(d)
    return out[:n]

def score(d, brand="", offer="", niche=""):
    name, t = d.split(".", 1)
    s = 100 - max(0, len(name) - 8) * 2.5 + TLD_BONUS.get(t, 0)
    if "-" in name: s -= 15
    if re.search(r"\d", name): s -= 10
    bw = _words(brand)
    if bw and "".join(bw) in name: s += 12
    if any(w in name for w in _words(offer, niche)): s += 4
    if any(name.startswith(p) for p in PREFIX): s -= 3
    if any(name.endswith(x) for x in SUFFIX): s -= 4
    return round(s, 1)

def held_elsewhere(d, tenant):
    """Registered here (sandbox or real) by a different workspace, or a real registration: this member can't take it."""
    try:
        with _L:
            c = _c()
            try: ex = c.execute("SELECT tenant, sandbox FROM domain_registry WHERE domain=?", (d,)).fetchone()
            finally: c.close()
    except Exception: return False
    return bool(ex) and (ex["tenant"] != tenant or not ex["sandbox"])

def check_all(ds, checker=None, workers=8):
    chk = checker or domains.availability
    with ThreadPoolExecutor(workers) as ex: return dict(zip(ds, ex.map(lambda d: chk(d), ds)))

# ------------------------------------------------------------------ 4: registrar adapters
class RegistrarAdapter:
    name = "base"; sandbox = True
    def configured(self) -> bool: return True
    def quote(self, d): return domains.price(d) or {"registration": None, "currency": "USD", "source": "unknown"}
    def register(self, d, ctx) -> dict: raise NotImplementedError
    def set_dns(self, d, records) -> dict: raise NotImplementedError

class SandboxRegistrar(RegistrarAdapter):
    name = "sandbox"; sandbox = True
    def register(self, d, ctx):
        q = self.quote(d) if ctx.get("price_lookup", True) else {}
        with _L:
            c = _c()
            try:
                ex = c.execute("SELECT * FROM domain_registry WHERE domain=?", (d,)).fetchone()
                if ex and (ex["tenant"] != ctx.get("tenant") or not ex["sandbox"]): raise ValueError(f"{d} is already held in another workspace.")
                now = time.time()
                c.execute("INSERT OR REPLACE INTO domain_registry(domain,registrar,status,tenant,username,slug,price,currency,created,expires,dns,sandbox,label) "
                          "VALUES(?,?,?,?,?,?,?,?,?,?,?,1,?)", (d, "sandbox", "registered", ctx.get("tenant"), ctx.get("username"), ctx.get("slug"),
                          float(q["registration"]) if q.get("registration") else None, q.get("currency") or "USD", now, now + 365 * 86400, "[]", SANDBOX_LABEL))
            finally: c.close()
        event(d, "registered", f"sandbox registrar; reference price {q.get('registration')} {q.get('currency') or ''} (not charged)")
        return {"domain": d, "registrar": "sandbox", "status": "registered", "sandbox": True, "label": SANDBOX_LABEL, "reference_price": q}
    def set_dns(self, d, records):
        with _L:
            c = _c()
            try: c.execute("UPDATE domain_registry SET dns=? WHERE domain=?", (json.dumps(records), d))
            finally: c.close()
        event(d, "dns_set", json.dumps(records)); return {"domain": d, "records": records, "sandbox": True}

class PorkbunRegistrar(RegistrarAdapter):
    """Real-registrar stub (Porkbun API v3 shape). OFF without keys. register() NEVER buys: it files a one-tap owner approval with the exact
    price; the purchase call itself lives in areas/domain_registrar.py and only runs after the owner taps Approve."""
    name = "porkbun"; sandbox = False
    def configured(self):
        try:
            from . import connections
            return connections.has("porkbun")
        except Exception: return False
    def register(self, d, ctx):
        if not self.configured(): raise PermissionError("Real registrar is off: no Porkbun API keys connected. Using the sandbox registrar instead.")
        q = self.quote(d)
        if not q.get("registration"): raise ValueError(f"No public price for {d}; I won't file a purchase without an exact price.")
        from . import exec_hub as hub
        a = hub.propose("domain_registrar", "register", {"domain": d, "price": float(q["registration"]), "currency": q.get("currency") or "USD",
                                                          "renewal": q.get("renewal"), "slug": ctx.get("slug")}, ctx.get("user") or {"username": ctx.get("username"), "role": "owner"},
                        ctx.get("thread_id"))
        event(d, "approval_filed", f"{a.get('id')} {a.get('status')} price {q['registration']} {q.get('currency')}")
        return {"domain": d, "registrar": "porkbun", "status": "awaiting_approval" if a.get("status") == "awaiting" else a.get("status"), "sandbox": False,
                "approval": a, "price": q}
    def set_dns(self, d, records):
        return {"domain": d, "records": records, "sandbox": False, "note": "Applied after the purchase is approved and completes."}

def adapter(which=None):
    if which == "porkbun": return PorkbunRegistrar()
    return SandboxRegistrar()

# ------------------------------------------------------------------ 5: the agent
def funnel_host():
    try:
        from . import oauth_connect
        return (oauth_connect.public_base(None) or "").split("://")[-1].split("/")[0] or "funnels.operator.local"
    except Exception: return "funnels.operator.local"

def acquire(brand, offer="", niche="", *, tenant="main", username="owner", user=None, slug=None, registrar=None, checker=None, uk=True, thread_id=None,
            price_lookup=True, max_checks=12):
    """Decide and act: generate -> check -> score -> pick -> register (sandbox by default) -> DNS. Returns a full trace for the UI and the audit."""
    steps = []
    def step(k, detail): steps.append({"step": k, "detail": detail, "at": time.time()})
    cands = candidates(brand, offer, niche, uk=uk)
    step("candidates", f"{len(cands)} names from brand/offer/niche")
    ranked = sorted(cands, key=lambda d: -score(d, brand, offer, niche))[:max_checks]
    avail = check_all(ranked, checker)
    rows = [{"domain": d, "score": score(d, brand, offer, niche), "status": avail.get(d, "unknown")} for d in ranked]
    for r in rows:   # public RDAP says free but another workspace already holds it here: not available to this member
        if r["status"] == "available" and held_elsewhere(r["domain"], tenant): r["status"] = "held"
    free = [r for r in rows if r["status"] == "available"]
    held = [r["domain"] for r in rows if r["status"] == "held"]
    step("availability", f"{len(free)} of {len(rows)} available via public RDAP (read-only)" + (f"; {len(held)} already held in another workspace" if held else ""))
    if not free:
        return {"ok": False, "why": ("Those names are already taken or held in another workspace. Give me another brand word or a name you like and I'll check it."
                                     if held else "None of the candidate names are available (or the RDAP lookup could not confirm). I never register an unconfirmed name."),
                "candidates": rows, "held": held, "alternatives": [], "steps": steps}
    free.sort(key=lambda r: -r["score"])
    ad = adapter(registrar)
    ctx = {"tenant": tenant, "username": username, "user": user, "slug": slug, "thread_id": thread_id, "price_lookup": price_lookup}
    if not ad.sandbox and not ad.configured():
        step("registrar", "real registrar not connected: falling back to the sandbox registrar"); ad = SandboxRegistrar()
    reg = None
    for i, pick in enumerate(free[:5]):   # first choice taken in another workspace meanwhile: move to the next best available name
        try: reg = ad.register(pick["domain"], ctx); break
        except ValueError as e:
            if "already held" not in str(e): raise
            pick["status"] = "held"; held.append(pick["domain"]); step("held", f"{pick['domain']} is already held in another workspace; trying the next best name")
    if reg is None:
        alts = [r["domain"] for r in free if r["status"] == "available"][:5]
        return {"ok": False, "why": f"{', '.join(held[:3])} {'is' if len(held) == 1 else 'are'} already held in another workspace."
                + (f" Available alternatives: {', '.join(alts)}. Tell me which one to use." if alts else " Give me another name to check."),
                "candidates": rows, "held": held, "alternatives": alts, "steps": steps}
    reason = f"highest score of the available names ({pick['score']}): " + ", ".join(x for x in [
        ".com" if pick["domain"].endswith(".com") else f".{pick['domain'].split('.', 1)[1]}", f"{len(pick['domain'].split('.')[0])} letters",
        "contains the brand" if "".join(_words(brand)) in pick["domain"] else ""] if x)
    if held: reason += f" ({', '.join(held[:2])} {'is' if len(held) == 1 else 'are'} already held in another workspace)"
    step("pick", f"{pick['domain']}: {reason}")
    step("register", f"{reg['registrar']}: {reg['status']}" + (" (SANDBOX)" if reg.get("sandbox") else ""))
    host = funnel_host()
    recs = [{"type": "A", "host": "@", "value": "203.0.113.10", "ttl": 3600, "note": "sandbox placeholder (TEST-NET-3), staging serves it by Host header"},
            {"type": "CNAME", "host": "www", "value": host, "ttl": 3600}]
    dns = ad.set_dns(pick["domain"], recs) if reg["status"] == "registered" else {"records": recs, "pending": True}
    step("dns", f"{len(recs)} records -> {host}" + (" (sandbox)" if reg.get("sandbox") else " (after approval)"))
    return {"ok": True, "domain": pick["domain"], "pick": pick, "reason": reason, "candidates": rows, "registration": reg, "dns": dns, "steps": steps,
            "sandbox": bool(reg.get("sandbox"))}

def attach(domain, slug):
    with _L:
        c = _c()
        try: c.execute("UPDATE domain_registry SET slug=? WHERE domain=?", (slug, domain))
        finally: c.close()
    event(domain, "attached", slug)

def resolve_host(host):
    """Host header -> registry row for a REGISTERED domain (sandbox or real) with a funnel attached, else None."""
    h = (host or "").split(":")[0].lower().strip(".")
    if h.startswith("www."): h = h[4:]
    if not domains.norm(h): return None
    try:   # launch B: a member's own domain is served only while it is `live`; any other state is a neutral 404
        from . import custom_domains as _cd
        known, live = _cd.resolve(h)
        if known: return {"domain": live["domain"], "slug": live["slug"], "status": "registered", "tenant": live["tenant"]} if live else None
    except Exception: pass
    try: r = get(h)
    except Exception: return None
    return r if r and r.get("status") == "registered" and r.get("slug") else None
