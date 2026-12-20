"""The agent's own read-only browser. Opens a public page in a fresh headless Chrome (no cookies, no logins, no storage, no downloads,
no form submits), reads the visible text and takes desktop + phone screenshots so the reviewers can work on the real page.
SSRF guard: http(s) on 80/443 only, public addresses only, every request the page makes is re-checked; one browser at a time.
Round on 53d72055, C-7: Chrome no longer resolves any name itself. Every request goes through pin_proxy, which resolves the name once,
refuses a non-public answer and connects to the address it checked, so a name cannot answer "public" for the check and "127.0.0.1"
for the connect (DNS rebinding). The per-request route check stays as the first line; its verdicts now expire after HOST_OK_TTL.
Also: plain web research (DuckDuckGo HTML results), read-only."""
import hashlib, html, os, re, threading, time, urllib.parse
from contextlib import contextmanager
from contextvars import ContextVar
from . import settings, workspace

from . import browser_pool as _pool
_SEM = _pool.POOL   # the same Chromium budget browser_service uses
HARD_LIMIT_S = 90   # a single page read is killed after this (a hung renderer must not hold the slot)
from .chrome_bin import path as _chrome_path
CHROME = _chrome_path()   # /usr/bin/google-chrome on Linux (unchanged); Chrome/Edge install path on Windows
MAX_TEXT = 20000
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36 MBangAI-reader/1.0 (+https://mbangai.com/support; read-only)"   # t935u: a contact URL, as Wikimedia's robot policy requires (403 without it)
_HOST_OK = {}          # host -> (verdict, checked at)
HOST_OK_TTL = 30.0     # seconds a verdict is reused (it had no expiry: one public answer covered every later request to that name)

class BrowseError(Exception): pass

import ipaddress, socket
FAKE_IP = ipaddress.ip_network("198.18.0.0/15")   # this box's egress tunnel answers DNS with fake IPs in this range; the tunnel resolves for real outside
def check(url):
    """workspace.check_url (scheme/port/credentials/raw-IP/internal-name refusals + public-address check), allowing the box's fake-IP egress range only."""
    try: return workspace.check_url(url)
    except ValueError as e:
        from . import egress_dns
        if "non-public" not in str(e) or not egress_dns.tunnel_mode(): raise
        u = workspace.check_url(url, resolve=False)
        ips = {ipaddress.ip_address(i[4][0].split("%")[0]) for i in socket.getaddrinfo(u.hostname, None)}
        if ips and all(ip in FAKE_IP for ip in ips) and egress_dns.public_name(u.hostname)[0]: return u
        raise

def enabled(): return settings.get("agent_browse_enabled", True) is not False
def shots_dir():
    from .agent_memory import scope_dir
    return scope_dir("agent_shots")
def shot_path(name):
    if not re.fullmatch(r"[a-f0-9]{16}_(?:desk|phone)\.jpg", name or ""): return None
    p = shots_dir() / name; return p if p.exists() else None

def _host_ok(url):
    try: u = urllib.parse.urlsplit(url)
    except Exception: return False
    if u.scheme in ("data", "blob", "about"): return True
    if u.scheme not in ("http", "https"): return False
    h = u.hostname or ""
    hit = _HOST_OK.get(h)
    if hit is not None and time.time() - hit[1] < HOST_OK_TTL: return hit[0]
    try: check(url); ok = True
    except Exception: ok = False
    if len(_HOST_OK) > 2000: _HOST_OK.clear()
    _HOST_OK[h] = (ok, time.time()); return ok

def launch_args(tag):
    """Chrome's flags for one page read. The pin proxy is not optional: if it cannot start, the read fails rather than run unpinned."""
    from . import pin_proxy
    return ["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--mute-audio", "--disable-extensions",
            "--js-flags=--max-old-space-size=256", *pin_proxy.chrome_args(), "--" + tag]

def open_error(e):
    """SSRF and private-address refusals stay 'public web pages'. A DNS or connect blip does not, so a plain read can still run."""
    s = str(e or "").lower()
    if any(x in s for x in ("does not resolve", "doesn't resolve", "did not resolve", "name or service", "nodename", "temporary failure in name")):
        return BrowseError("That site's address didn't resolve just now. Try again in a minute.")
    if any(x in s for x in ("timed out", "timeout", "couldn't reach", "could not be reached", "connection refused", "network is unreachable")):
        return BrowseError("I couldn't reach that site just now. Try again in a minute.")
    if any(x in s for x in ("non-public", "raw ip", "internal", "credentials", "only http", "only ports", "localhost", "refused")):
        return BrowseError(f"I can only open public web pages ({e}).")
    return BrowseError(f"I couldn't reach that site just now ({type(e).__name__}).")


def read(url, shots=True, timeout_s=25, charge=True):
    """-> {url, final_url, title, text, words, shots: {desk, phone}, links, ms}. charge=False: the caller holds the page's credits
    itself (AJ-10: the chat's _open_page gives them back when the page can't be opened)."""
    if not enabled(): raise BrowseError("Page reading is switched off in this workspace.")
    try: check(url)
    except Exception as e: raise open_error(e) from None
    from . import usage as _um
    if charge:
        try: _um.record("browser_page", 1, url[:120], enforce=True)
        except _um.UsageLimit as e: raise BrowseError(str(e)) from None
    if not _SEM.acquire(timeout=90): raise BrowseError("The browser is busy with another page. Try again in a minute.")
    t0 = time.time(); tag = "opai-read=" + hashlib.sha1(f"{url}{t0}{threading.get_ident()}".encode()).hexdigest()[:12]
    _pool.note(tag)
    import subprocess
    wd = threading.Timer(HARD_LIMIT_S, lambda: subprocess.run(["pkill", "-9", "-f", tag], timeout=10, capture_output=True)); wd.daemon = True
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path=CHROME, headless=True, args=launch_args(tag))   # C-7: all traffic through the pin proxy
            wd.start()
            try:
                ctx = b.new_context(viewport={"width": 1366, "height": 900}, user_agent=UA, accept_downloads=False, java_script_enabled=True,
                                    service_workers="block", permissions=[])
                def route(r):
                    if r.request.method not in ("GET", "HEAD", "OPTIONS") and r.request.resource_type == "document": return r.abort()
                    return r.continue_() if _host_ok(r.request.url) else r.abort()
                ctx.route("**/*", route)
                pg = ctx.new_page(); pg.set_default_timeout(timeout_s * 1000)
                try: pg.goto(url, wait_until="domcontentloaded", timeout=timeout_s * 1000)
                except Exception as e:
                    low = str(e).lower()
                    if "timeout" in low:
                        raise BrowseError("That page took too long to answer. Try again in a minute.") from None
                    raise BrowseError("I couldn't open that page (it didn't load).") from None
                try: pg.wait_for_load_state("networkidle", timeout=6000)
                except Exception: pass
                pg.wait_for_timeout(900)
                final = pg.url
                if not _host_ok(final): raise BrowseError("That page redirected somewhere I won't open.")
                title = (pg.title() or "")[:200]
                text = pg.evaluate("() => (document.body && document.body.innerText) || ''")[:MAX_TEXT]
                links = pg.evaluate("() => Array.from(document.querySelectorAll('a[href]')).slice(0, 400).map(a => [a.innerText.trim().slice(0, 80), a.href]).filter(x => x[0] && x[1].startsWith('http')).slice(0, 60)")
                vids = pg.evaluate("() => Array.from(document.querySelectorAll('video, iframe[src*=youtube], iframe[src*=vimeo], iframe[src*=wistia], iframe[src*=loom], iframe[src*=vidalytics]')).length")
                forms = pg.evaluate("() => document.querySelectorAll('form, input[type=email]').length")
                out = {"url": url, "final_url": final, "title": title, "text": re.sub(r"\n\s*\n+", "\n", text).strip(), "links": links, "videos": vids, "forms": forms}
                if shots:
                    key = hashlib.sha1(f"{final}{time.time()}".encode()).hexdigest()[:16]
                    pg.screenshot(path=str(shots_dir() / f"{key}_desk.jpg"), type="jpeg", quality=70)
                    pg.set_viewport_size({"width": 390, "height": 844}); pg.wait_for_timeout(700)
                    pg.screenshot(path=str(shots_dir() / f"{key}_phone.jpg"), type="jpeg", quality=70)
                    out["shots"] = {"desk": f"/api/assistant/agent/shots/{key}_desk.jpg", "phone": f"/api/assistant/agent/shots/{key}_phone.jpg"}
            finally:
                b.close()
    except BrowseError: raise
    except Exception as e:
        raise BrowseError("I couldn't open that page just now. Paste the copy instead and I'll review it.") from e
    finally:
        wd.cancel(); _pool.forget(tag)
        try: _SEM.release()
        except ValueError: pass
    out["words"] = len(out["text"].split()); out["ms"] = int((time.time() - t0) * 1000)
    try:
        from . import web_fetch
        web_fetch.log("browse", url, 200, "ok", out["ms"])
    except Exception:
        pass
    return out

_SCACHE, _SCACHE_TTL = {}, 1800   # many members asking the same thing in one hour = one engine hit (and less rate-limiting at launch)
_STRIP = lambda s: html.unescape(re.sub(r"<[^>]+>", "", s or "")).strip()

_SEARCH_DEADLINE = ContextVar("search_deadline", default=None)


@contextmanager
def search_deadline(deadline):
    """Share one fallback time budget across engines in this request only."""
    old = _SEARCH_DEADLINE.get()
    token = _SEARCH_DEADLINE.set(min(deadline, old) if old is not None else deadline)
    try:
        yield
    finally:
        _SEARCH_DEADLINE.reset(token)


def _engine_options():
    end = _SEARCH_DEADLINE.get()
    if end is None:
        return {"timeout": 15, "follow_redirects": True}
    left = end - time.monotonic()
    if left < 0.5:
        raise BrowseError("The search time limit was reached.")
    # The HTTP client uses separate connect and read timeouts.
    return {"timeout": min(left / 2, 4), "follow_redirects": False}


def _ddg_html(q, n, hx):
    r = hx.post("https://html.duckduckgo.com/html/", data={"q": q}, headers={"User-Agent": UA.split(" MBangAI")[0]}, **_engine_options())
    out = []
    for blk in re.split(r'<div class="result results_links', r.text)[1:]:
        m = re.search(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', blk, re.S) or re.search(r'href="([^"]+)"[^>]*class="result__a"[^>]*>(.*?)</a>', blk, re.S)
        if not m: continue
        href = html.unescape(m.group(1))
        if "uddg=" in href: href = urllib.parse.unquote(urllib.parse.parse_qs(urllib.parse.urlsplit(href).query).get("uddg", [href])[0])
        if "duckduckgo.com/y.js" in href or not href.startswith("http"): continue
        sn = re.search(r'class="result__snippet"[^>]*>(.*?)</a>', blk, re.S)
        out.append({"title": _STRIP(m.group(2))[:160], "url": href, "snippet": _STRIP(sn.group(1) if sn else "")[:300]})
        if len(out) >= n: break
    return out

def _ddg_lite(q, n, hx):
    r = hx.post("https://lite.duckduckgo.com/lite/", data={"q": q}, headers={"User-Agent": UA.split(" MBangAI")[0]}, **_engine_options())
    links = re.findall(r"<a[^>]+href=\"([^\"]+)\"[^>]*class=['\"]result-link['\"][^>]*>(.*?)</a>", r.text, re.S)
    snips = re.findall(r"class=['\"]result-snippet['\"][^>]*>(.*?)</td>", r.text, re.S)
    out = []
    for i, (href, title) in enumerate(links):
        href = html.unescape(href)
        if "uddg=" in href: href = urllib.parse.unquote(urllib.parse.parse_qs(urllib.parse.urlsplit(href).query).get("uddg", [href])[0])
        if href.startswith("//"): href = "https:" + href
        if not href.startswith("http") or "duckduckgo.com" in href: continue
        out.append({"title": _STRIP(title)[:160], "url": href, "snippet": _STRIP(snips[i] if i < len(snips) else "")[:300]})
        if len(out) >= n: break
    return out

def _bing(q, n, hx):
    import base64
    r = hx.get("https://www.bing.com/search", params={"q": q, "setlang": "en"}, headers={"User-Agent": UA.split(" MBangAI")[0], "Accept-Language": "en-GB,en;q=0.8"}, **_engine_options())
    out = []
    for blk in re.split(r'<li class="b_algo"', r.text)[1:]:
        m = re.search(r'<h2[^>]*>\s*<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', blk, re.S)
        if not m: continue
        href = html.unescape(m.group(1))
        if "bing.com/ck/a" in href:   # click-tracking wrapper: the real URL is base64 in u=a1...
            u = urllib.parse.parse_qs(urllib.parse.urlsplit(href).query).get("u", [""])[0]
            try: href = base64.urlsafe_b64decode(u[2:] + "=" * (-len(u[2:]) % 4)).decode() if u.startswith("a1") else ""
            except Exception: href = ""
        if not href.startswith("http"): continue
        sn = re.search(r"<p[^>]*>(.*?)</p>", blk, re.S)
        out.append({"title": _STRIP(m.group(2))[:160], "url": href, "snippet": _STRIP(sn.group(1) if sn else "")[:300]})
        if len(out) >= n: break
    return out

def search_provider():
    """B-06f: which engine browse.search uses, decided once from settings, never by falling through after a failure:
    'brave' / 'serpapi' when that search API is configured (lead_search: OPERATOR_SEARCH_PROVIDER + its key); otherwise 'keyless'
    (DuckDuckGo, then Bing, scraped) only while OPERATOR_KEYLESS_SEARCH is not '0'; else 'none' (search says it isn't set up).
    Chat's own live web is the model provider's built-in search (grok_web), separate from this."""
    try:
        from . import lead_search as _ls
        if _ls.connected(): return (_ls.provider()[0] or "brave")
    except Exception: pass
    return "keyless" if os.environ.get("OPERATOR_KEYLESS_SEARCH", "1") != "0" else "none"

def _search_fallback(q, n):
    """Brave/SerpAPI rate-limit or 5xx: the model's live web when it is on, otherwise the keyless engines. A generic outage does not come here."""
    try:
        from . import grok_web
        if grok_web.enabled():
            lr = grok_web.ask(q)
            rows = [{"title": s.get("title") or "Result", "url": s.get("url") or "", "snippet": ""} for s in (lr.get("sources") or []) if str(s.get("url") or "").startswith("http")]
            if rows:
                return rows[:n]
    except Exception:
        pass
    if os.environ.get("OPERATOR_KEYLESS_SEARCH", "1") == "0":
        raise BrowseError("Web search didn't answer just now.")
    return _keyless(q, n)


def _keyless(q, n):
    import httpx
    out, errs = [], 0
    with httpx.Client(timeout=15) as hx:
        for fn in (_ddg_html, _ddg_lite, _bing):
            try:
                out = fn(q, n, hx) or []
            except Exception:
                errs += 1
                out = []
            if out:
                break
    if not out and errs:
        raise BrowseError("Web search didn't answer just now.")
    return out


def search(q, n=6):
    """Read-only web research: DuckDuckGo HTML, then DuckDuckGo Lite, then Bing when an engine comes back empty or rate-limited.
    Results are cached for 30 min per query so a room full of members asking the same thing doesn't get the box throttled."""
    import httpx
    if not enabled(): raise BrowseError("Web research is switched off in this workspace.")
    q = re.sub(r"\s+", " ", q or "").strip()[:200]
    if not q: raise BrowseError("Nothing to search for.")
    key, now = (q.lower(), n), time.time()
    hit = _SCACHE.get(key)
    if hit and now - hit[0] < _SCACHE_TTL: return [dict(x) for x in hit[1]]
    prov = search_provider()
    if prov in ("brave", "serpapi"):   # a configured API is the engine. A 429/5xx after retries may fall through to live web, then keyless.
        from . import lead_search as _ls
        try: out = _ls.search(q, n) or []
        except _ls.RateLimited:
            out = _search_fallback(q, n)
        except Exception as e: raise BrowseError("Web search didn't answer just now.") from e
        if out:
            if len(_SCACHE) > 500: _SCACHE.clear()
            _SCACHE[key] = (now, [dict(x) for x in out])
        return out
    if prov != "keyless": raise BrowseError("Web search isn't set up in this workspace yet.")
    out, errs = [], 0
    with httpx.Client(timeout=15) as hx:
        for eng in (_ddg_html, _ddg_lite, _bing):
            try: out = eng(q, n, hx)
            except Exception: errs += 1; continue
            if out: break
    if not out and errs == 3: raise BrowseError("Web search didn't answer just now.")
    if out:
        if len(_SCACHE) > 500: _SCACHE.clear()
        _SCACHE[key] = (now, [dict(x) for x in out])
    return out
