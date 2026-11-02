"""Own-domain flow for funnels: availability (RDAP, the registries' public lookup), price (Porkbun's public price list),
checkout hand-off links (the user buys and pays on the registrar's site themselves; we never pay), DNS records, and verification
over DNS-over-HTTPS. Nothing here needs an account or a key."""
from __future__ import annotations
import json, re, threading, time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote
import httpx
_TO = httpx.Timeout(10, connect=5)   # bound at import so stubs/monkeypatched clients still get it

UA = {"User-Agent": "OperatorAI-domain-check/1.0"}
DOMAIN = re.compile(r"^(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")
NETLIFY_A = "75.2.60.5"
_price_cache = {"at": 0, "p": {}}; _lock = threading.Lock()

def norm(d):
    d = (d or "").strip().lower()
    d = re.sub(r"^https?://", "", d).split("/")[0].split("?")[0].strip(".")
    return d if DOMAIN.match(d) else None

def apex(d):
    parts = d.split(".")
    two = ".".join(parts[-2:])
    return ".".join(parts[-3:]) if two in ("co.uk", "org.uk", "me.uk", "com.au", "co.nz", "co.za") and len(parts) >= 3 else two

def tld(d):
    a = apex(d); return a.split(".", 1)[1]

def availability(d, client=None):
    """'available' | 'taken' | 'unknown' from RDAP (404 = not registered)."""
    try:
        r = (client or httpx).get(f"https://rdap.org/domain/{quote(apex(d))}", headers=UA, timeout=_TO, follow_redirects=True)
        if r.status_code == 404: return "available"
        if r.status_code == 200: return "taken"
    except Exception: pass
    return "unknown"

def prices(client=None):
    with _lock:
        if time.time() - _price_cache["at"] < 6 * 3600 and _price_cache["p"]: return _price_cache["p"]
    try:
        r = (client or httpx).post("https://api.porkbun.com/api/json/v3/pricing/get", json={}, headers=UA, timeout=_TO)
        j = r.json()
        if j.get("status") == "SUCCESS":
            with _lock: _price_cache.update(at=time.time(), p=j.get("pricing") or {})
    except Exception: pass
    return _price_cache["p"]

def price(d, client=None):
    p = (prices(client) or {}).get(tld(d))
    if not p: return None
    return {"registration": p.get("registration"), "renewal": p.get("renewal"), "currency": "USD", "source": "Porkbun public price list"}

def checkout(d):
    """Registrar pages with the domain prefilled. The user signs in and pays there."""
    a = apex(d)
    return [{"name": "Porkbun", "url": f"https://porkbun.com/checkout/search?q={quote(a)}"},
            {"name": "Namecheap", "url": f"https://www.namecheap.com/domains/registration/results/?domain={quote(a)}"},
            {"name": "Cloudflare", "url": f"https://www.cloudflare.com/domains/search/?q={quote(a)}"}]

def check(d, client=None):
    d = norm(d)
    if not d: return None
    return {"domain": apex(d), "status": availability(d, client), "price": price(d, client), "checkout": checkout(d)}

def suggest(brand, n=6):
    base = re.sub(r"[^a-z0-9]+", "", re.sub(r"\b(?:the|ltd|limited|llc|inc|co)\b", "", (brand or "").lower()))[:40] or "myoffer"
    names = [base + ".com", base + ".co.uk", "get" + base + ".com", base + "hq.com", "join" + base + ".com", base + ".co"]
    return names[:n]

DEADLINE = 25   # fix5: a slow registry/price feed once held a chat turn for 527s; the whole check now has a hard ceiling

def check_many(ds, client=None, deadline=None):
    from concurrent.futures import wait
    lim = DEADLINE if deadline is None else deadline
    ex = ThreadPoolExecutor(7)
    try:
        pf = ex.submit(prices, client); wait([pf], timeout=min(10, lim))
        ds = [x for x in (norm(d) for d in ds) if x]
        futs = {ex.submit(check, d, client): d for d in ds}
        wait(list(futs), timeout=lim)
        out = []
        for f, d in futs.items():
            r = f.result() if f.done() and not f.exception() else None
            out.append(r or {"domain": apex(d), "status": "unknown", "price": price_cached(d), "checkout": checkout(d)})
        return out
    finally: ex.shutdown(wait=False, cancel_futures=True)

def price_cached(d):
    p = (_price_cache["p"] or {}).get(tld(d))
    return {"registration": p.get("registration"), "renewal": p.get("renewal"), "currency": "USD", "source": "Porkbun public price list"} if p else None

def records(d, mode, target=None):
    """mode 'netlify': A/CNAME at the registrar. mode 'forward': registrar URL forwarding to the hosted funnel URL."""
    a = apex(d); sub = d[:-len(a)].rstrip(".")
    if mode == "netlify":
        if sub: return [{"type": "CNAME", "host": sub, "value": target, "ttl": 3600}]
        return [{"type": "A", "host": "@", "value": NETLIFY_A, "ttl": 3600}, {"type": "CNAME", "host": "www", "value": target, "ttl": 3600}]
    return [{"type": "URL forward (301)", "host": sub or "@", "value": target}, *([] if sub else [{"type": "URL forward (301)", "host": "www", "value": target}])]

def doh(name, typ, client=None):
    try:
        j = (client or httpx).get("https://dns.google/resolve", params={"name": name, "type": typ}, headers=UA, timeout=10).json()
        return [x.get("data", "").rstrip(".").lower() for x in j.get("Answer") or [] if x.get("type") == {"A": 1, "CNAME": 5}[typ]]
    except Exception: return None

def verify(dom, client=None):
    """dom = site.meta['domain']. Returns (ok, detail). Checks the live DNS / forward against the records we gave."""
    d = dom["name"]; mode = dom["mode"]
    if mode == "netlify":
        bad = []
        for r in dom["records"]:
            name = apex(d) if r["host"] == "@" else f"{r['host']}.{apex(d)}"
            got = doh(name, "A" if r["type"] == "A" else "CNAME", client)
            if got is None: return False, "DNS lookup failed, I'll try again."
            if r["value"].lower().rstrip(".") not in got: bad.append(f"{r['type']} {r['host']} → {', '.join(got) or 'nothing yet'}")
        return (not bad), ("All records resolve." if not bad else "Not live yet: " + "; ".join(bad))
    try:
        r = (client or httpx).get(f"http://{d}/", headers=UA, timeout=12, follow_redirects=False)
        loc = r.headers.get("location", "")
        if r.status_code in (301, 302, 307, 308) and loc.rstrip("/").startswith(dom["target"].rstrip("/").rsplit("/", 1)[0]): return True, f"{d} forwards to your funnel."
        return False, f"{d} answers but doesn't forward to the funnel yet (got HTTP {r.status_code})."
    except Exception:
        return False, f"{d} doesn't resolve yet (new domains and DNS changes can take up to a few hours)."
