"""Headless browser service (w5): the one way every agent, swarm worker and chat tool opens the public web.

Guarantees (each one is tested in tests/test_browser_service.py):
- SSRF guard on EVERY hop: http(s) on 80/443 only, no credentials in URLs, no raw IPs, no internal names (localhost, *.local, *.internal,
  metadata.google.internal, ...), no wildcard-DNS names that embed a private IP (127.0.0.1.nip.io, 10-0-0-1.sslip.io), and the resolved
  address must be public (cloud metadata 169.254.169.254 / fd00:ec2::254 / 100.100.100.200, loopback, RFC1918, CGNAT, link-local,
  multicast and reserved ranges are refused). Redirects are re-checked: plain fetches follow redirects by hand (max 5), and inside
  Chrome every request (documents, sub-resources AND each redirect hop) goes through a route that fetches with redirects disabled,
  checks the Location, and only then lets the browser follow it.
- Per-tenant isolation: every session gets a brand-new incognito browser context (no cookies, storage, service workers, downloads,
  permissions or logins) that is closed when the session ends and is never shared between tenants or jobs. Screenshots are written to
  the tenant's own folder (agent_memory.scope_dir) and served only to that tenant.
- Budgets: per-page timeout, per-session deadline and page cap, per-tenant daily page budget (setting browser_daily_pages, default 300),
  a global cap on concurrent browsers and one browser at a time per tenant. Every page is metered (browser_usage table + audit log).
- Polite: robots.txt is honoured for our user agent, one request per host every ~1.5 s, read-only (no form posts, no clicks, no logins,
  never a bot-check bypass: a captcha / login wall is reported as such and the page is skipped).
Public API (also exposed as clean tool functions in web_tools.py): guard_url, fetch, robots_allowed, Session, read_page, usage_today."""
from __future__ import annotations
import subprocess
import contextvars, hashlib, json, html as _html, ipaddress, os, re, socket, threading, time, urllib.parse, urllib.robotparser
from pathlib import Path

from .chrome_bin import path as _chrome_path
CHROME = _chrome_path()   # Chrome, Chromium or Playwright's Chromium, whichever this host has (chrome_bin)
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36 MBangAI-reader/1.0 (+https://mbangai.com/support; read-only)"   # t935u: a contact URL, as Wikimedia's robot policy requires (403 without it)
ROBOTS_UA = "MBangAI-reader"
MAX_BYTES = 2_000_000
MAX_TEXT = 20000
MAX_REDIRECTS = 5
PAGE_TIMEOUT_S = 20
SESSION_DEADLINE_S = 120
WATCHDOG_GRACE_S = 60
SESSION_PAGES = 12
DAILY_PAGES = 300
GLOBAL_BROWSERS = int(os.environ.get("OPERATOR_BROWSERS", "3"))   # 8-core / 16 GB box: ~400 MB per Chrome; overflow falls back to plain reads
HOST_GAP_S = 1.5
FAKE_IP = ipaddress.ip_network("198.18.0.0/15")   # the box's egress tunnel answers DNS with addresses here; it resolves for real outside

BLOCKED_NETS = [ipaddress.ip_network(n) for n in (
    "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12", "192.0.0.0/24", "192.0.2.0/24",
    "192.168.0.0/16", "198.51.100.0/24", "203.0.113.0/24", "224.0.0.0/4", "240.0.0.0/4", "255.255.255.255/32",
    "::/128", "::1/128", "fc00::/7", "fe80::/10", "ff00::/8", "64:ff9b::/96", "100::/64", "2001:db8::/32", "fd00:ec2::/32")]
METADATA_IPS = {"169.254.169.254", "169.254.170.2", "100.100.100.200", "fd00:ec2::254", "192.0.0.192"}
BLOCKED_HOSTS = re.compile(r"(?:^|\.)(?:localhost|local|internal|intranet|lan|home|corp|localdomain|home\.arpa|in-addr\.arpa|ip6\.arpa)$"
                           r"|^(?:metadata|metadata\.google\.internal|instance-data|kubernetes(?:\.default)?(?:\.svc)?)$|(?:^|\.)localtest\.me$", re.I)
# the workspace's own front doors (tailnet / funnel / ngrok tunnels) resolve to PUBLIC relay IPs, so they are refused by name
OWN_TUNNEL_HOSTS = re.compile(r"(?:^|\.)(?:ts\.net|tailscale\.(?:net|com|io)|ngrok(?:-free)?\.(?:io|app|dev)|ngrok\.pizza|localhost\.run|lhr\.life|loca\.lt|trycloudflare\.com)$", re.I)
WILDCARD_DNS = re.compile(r"(?:^|\.)(?:nip\.io|sslip\.io|xip\.io|traefik\.me|lvh\.me|vcap\.me|localhost\.run)$", re.I)
EMBEDDED_V4 = re.compile(r"(?<![\d])(\d{1,3})[.-](\d{1,3})[.-](\d{1,3})[.-](\d{1,3})(?![\d])")
ALLOW_TEST_HOSTS: set[str] = set()   # tests only: hostnames served by a local fixture server

class BrowseError(Exception):
    def __init__(self, msg, kind="blocked"):
        super().__init__(msg); self.kind = kind

# ------------------------------------------------------------------ SSRF guard
def ip_blocked(ip) -> bool:
    ip = ipaddress.ip_address(str(ip).split("%")[0].strip("[]"))
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped: ip = ip.ipv4_mapped
    if str(ip) in METADATA_IPS: return True
    if any(ip in n for n in BLOCKED_NETS if n.version == ip.version): return True
    return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified

def _tunnel():
    from . import egress_dns
    return egress_dns.tunnel_mode()

def _resolve(host):
    try: return {i[4][0] for i in socket.getaddrinfo(host, None)}
    except Exception: raise BrowseError("That address doesn't resolve.", "dns")

def guard_url(url, resolve=True):
    """Raise BrowseError unless the URL is a public http(s) page. Returns the parsed URL."""
    raw = (url or "").strip()
    if any(ch in raw for ch in "\r\n\t\x00\\"): raise BrowseError("That link has characters I won't open.")
    try: u = urllib.parse.urlsplit(raw)
    except ValueError: raise BrowseError("That isn't a valid link.")
    if u.scheme not in ("http", "https") or not u.hostname: raise BrowseError("I only open public web pages (http or https).")
    if u.username is not None or u.password is not None: raise BrowseError("Links with a username or password in them are refused.")
    try: port = u.port
    except ValueError: raise BrowseError("That link has an invalid port.")
    host = u.hostname.rstrip(".").lower()
    if f"{host}:{port}" in ALLOW_TEST_HOSTS: return u
    if port not in (None, 80, 443): raise BrowseError("I only open pages on the normal web ports (80/443).")
    try:
        ipaddress.ip_address(host.strip("[]")); raise BrowseError("Raw IP addresses are refused; use the site's name.")
    except ValueError: pass
    if re.fullmatch(r"(?:0x[0-9a-f]+|\d+)(?:\.(?:0x[0-9a-f]+|\d+)){0,3}", host, re.I): raise BrowseError("Raw IP addresses are refused; use the site's name.")
    if "." not in host or BLOCKED_HOSTS.search(host): raise BrowseError("Internal or private hostnames are refused.")
    if OWN_TUNNEL_HOSTS.search(host): raise BrowseError("That's a private tunnel address, so it's refused.")
    if WILDCARD_DNS.search(host):
        m = EMBEDDED_V4.search(host)
        if not m or ip_blocked(".".join(m.groups())): raise BrowseError("That hostname points at a private address, so it's refused.")
    if resolve:
        ips = _resolve(host)
        fake = [i for i in ips if ipaddress.ip_address(i.split("%")[0]) in FAKE_IP]
        if fake and len(fake) == len(ips) and _tunnel():   # egress tunnel: the fake answer says nothing, so check the name's REAL records
            from . import egress_dns
            ok, why = egress_dns.public_name(host)
            if ok: return u
            raise BrowseError(f"That site {why}, so it's refused.")
        if not ips or any(ip_blocked(i) for i in ips): raise BrowseError("That site resolves to a private or internal address, so it's refused.")
    return u

def safe(url) -> bool:
    try: guard_url(url); return True
    except BrowseError: return False

def capabilities() -> dict:
    """Package 39: what the web side can really do on THIS host. Plain guarded fetch always; the headless browser only where Chrome and
    Playwright exist (and then `unverified` until the chrome-marked tests ran here); interactive browsing and a native desktop are
    unsupported by design and are never faked from the read-only reader."""
    import importlib.util
    chrome, pw = Path(CHROME).exists(), importlib.util.find_spec("playwright") is not None
    linux = os.name != "nt" and __import__("sys").platform.startswith("linux")
    if chrome and pw and linux: br = {"state": "unverified", "why": "Chrome + Playwright present; read-only; run the chrome-marked tests to verify here"}
    elif not chrome: br = {"state": "unsupported", "why": f"no Chrome at {CHROME} on this host"}
    elif not pw: br = {"state": "unsupported", "why": "playwright is not installed"}
    else: br = {"state": "unsupported", "why": "the sandboxed browser job runs on Linux only"}
    return {"platform": "windows" if os.name == "nt" else __import__("sys").platform,
            "fetch_readonly": {"state": "available", "why": "guarded GET (SSRF guard on every hop, robots honoured, metered); no JavaScript"},
            "browser_readonly": br,
            "browser_interactive": {"state": "unsupported", "why": "by design: GET/HEAD only, no form posts, logins, typing or bot-check bypass"},
            "native_desktop": {"state": "unsupported", "why": "there is no desktop: the headless reader is not presented as one"},
            "session_isolation": {"state": br["state"] if br["state"] != "unsupported" else "unsupported", "why": "one fresh incognito context per session, closed on exit"}}

# ------------------------------------------------------------------ politeness: robots + per-host rate limit
_ROBOTS: dict[str, tuple[float, object]] = {}
_HOST_LAST: dict[str, float] = {}
_HL = threading.Lock()

def _pace(host):
    with _HL:
        now = time.time(); wait = _HOST_LAST.get(host, 0) + HOST_GAP_S - now
        _HOST_LAST[host] = max(now, _HOST_LAST.get(host, 0) + HOST_GAP_S)
    if wait > 0: time.sleep(min(wait, HOST_GAP_S * 4))

def robots_allowed(url) -> bool:
    u = urllib.parse.urlsplit(url); base = f"{u.scheme}://{u.netloc}"
    hit = _ROBOTS.get(base)
    if not hit or time.time() - hit[0] > 3600:
        rp = urllib.robotparser.RobotFileParser()
        try:
            r = _get(base + "/robots.txt", check_robots=False, max_bytes=300_000, timeout=8)
            if r["status"] in (401, 403): rp.disallow_all = True
            elif r["status"] >= 400: rp.allow_all = True
            else: rp.parse(r["text"].splitlines())
        except BrowseError: rp.allow_all = True        # unreachable robots.txt = no rules published
        _ROBOTS[base] = hit = (time.time(), rp)
    rp = hit[1]
    return rp.can_fetch(ROBOTS_UA, url) and rp.can_fetch("*", url) if not getattr(rp, "allow_all", False) else True

# ------------------------------------------------------------------ plain fetch (no JS), redirects followed by hand
def _get(url, check_robots=True, max_bytes=MAX_BYTES, timeout=12, accept="text/html,application/xhtml+xml,*/*;q=0.5", want_raw=False):
    """security-audit S-01: the connection goes through pin_proxy (the name is resolved ONCE, checked, and that address is dialled), so a
    name that answers a public address to guard_url and 127.0.0.1 / 169.254.169.254 to a second lookup (DNS rebinding) can't reach this
    host's own ports or the cloud metadata service. trust_env=False: no HTTP(S)_PROXY / NO_PROXY from the environment can bypass it."""
    import httpx
    from . import pin_proxy
    cur = url
    for hop in range(MAX_REDIRECTS + 1):
        u = guard_url(cur)
        if check_robots and not robots_allowed(cur): raise BrowseError(f"{u.hostname}'s robots.txt asks bots not to read that page, so I skipped it.", "robots")
        _pace(u.hostname)
        try:
            with httpx.Client(proxy=pin_proxy.url(), trust_env=False, follow_redirects=False, timeout=timeout, headers={"User-Agent": UA, "Accept": accept, "Accept-Language": "en"}) as c:
                with c.stream("GET", cur) as r:
                    if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                        cur = urllib.parse.urljoin(cur, r.headers["location"]); continue
                    body = b""
                    for chunk in r.iter_bytes():
                        body += chunk
                        if len(body) >= max_bytes: break
                    return {"url": url, "final_url": cur, "status": r.status_code, "headers": dict(r.headers), "text": body[:max_bytes].decode(r.encoding or "utf-8", "replace"), "hops": hop,
                            **({"raw": body[:max_bytes]} if want_raw or "pdf" in (r.headers.get("content-type") or "").lower() or body[:5] == b"%PDF-" else {})}
        except BrowseError: raise
        except Exception as e: raise BrowseError("That page didn't answer.", "network") from e
    raise BrowseError("Too many redirects.", "redirects")

def main_html(htm):
    """gp4: the page's main content for research reads (no menus, headers, footers, cookie banners): <main> / <article> / role=main, nav etc. stripped."""
    m = (re.search(r"(?is)<main\b[^>]*>(.*)</main>", htm or "") or re.search(r"(?is)<[a-z]+\b[^>]*\brole=[\"']main[\"'][^>]*>(.*)", htm or "")
         or re.search(r"(?is)<article\b[^>]*>(.*)</article>", htm or ""))
    body = m.group(1) if m else (htm or "")
    return re.sub(r"(?is)<(nav|header|footer|aside|form|dialog)\b[^>]*>.*?</\1>", " ", body)

def _require_page(status, headers, text=""):
    """An error document is neither evidence nor a billable page read.

    The connection guard can return its own 403. Chromium can also surface its
    short refusal as ordinary body text when a navigation fails.
    """
    pin = (headers or {}).get("x-mbang-pin", "")
    if pin == "refused":
        raise BrowseError("That address was refused. Please share a public page.", "blocked")
    if pin or str(text).lstrip().startswith("Refused by the page reader:"):
        raise BrowseError("I couldn't reach that site. Paste the text or attach a screenshot.", "network")
    if status in (401, 403):
        raise BrowseError("That site restricted access. Paste the text or attach a screenshot.", "restricted")
    if status in (404, 410):
        raise BrowseError("That page wasn't found. Check the link and try again.", "not_found")
    if status == 429:
        raise BrowseError("That site is limiting requests. Try later or paste the text.", "rate_limit")
    if not 200 <= status < 300 or status in (204, 205):
        raise BrowseError("That page didn't load. Try again or paste the text.", "network")


def fetch(url, tenant=None, max_bytes=MAX_BYTES, timeout=12, main_only=False):
    """Guarded, metered, robots-respecting GET without a browser. -> {final_url, status, title, text, meta, links}.
    main_only=True (research): the text is the page's main content when it has enough of it."""
    _charge(tenant, 1)
    t0 = time.time()
    r = _get(url, max_bytes=max_bytes, timeout=timeout)
    _require_page(r["status"], r.get("headers"), r.get("text", ""))
    if r.get("raw"):   # deep-research: a public PDF (report, deck, price list) is read as text, never run
        text = pdf_text(r["raw"])
        _meter(tenant, "fetch", r["final_url"], int((time.time() - t0) * 1000))
        first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
        return {"url": url, "final_url": r["final_url"], "status": r["status"], "title": first[:120] or r["final_url"].rsplit("/", 1)[-1], "text": text[:MAX_TEXT],
                "meta": {}, "links": [], "hops": r["hops"], "wall": None, "pdf": True}
    title, text, meta, links = parse_html(r["text"], r["final_url"])
    if main_only:
        mt = parse_html(main_html(r["text"]), r["final_url"])[1]
        if len(mt) >= 400: text = mt
    _meter(tenant, "fetch", r["final_url"], int((time.time() - t0) * 1000))
    return {"url": url, "final_url": r["final_url"], "status": r["status"], "title": title, "text": text[:MAX_TEXT], "meta": meta, "links": links, "hops": r["hops"],
            "wall": wall_kind(title, text, r["final_url"])}

JS_SHELL = re.compile(r"enable javascript|you need to enable javascript|javascript is required", re.I)
READABLE_MIN = 400

def _needs_browser(page):
    """A plain GET that returned a bot wall is left as-is (never bypassed). Short text or a JavaScript shell gets one browser read."""
    if not page or page.get("pdf"): return False
    if page.get("wall") in ("bot_check", "login_wall"): return False
    blob = f"{page.get('title') or ''}\n{page.get('text') or ''}"
    if JS_SHELL.search(blob): return True
    return len(page.get("text") or "") < READABLE_MIN

def fetch_readable(url, tenant=None, timeout=12):
    """Public page read for competitor research: guarded plain fetch first, then one read-only browser pass when the HTML is a
    JavaScript shell or too thin to use. Bot checks and login walls are reported, never bypassed. Browser busy / missing Chrome
    falls back to the plain read so the caller can skip the page cleanly."""
    page = None
    err = None
    try:
        page = fetch(url, tenant, timeout=timeout, main_only=True)
    except TypeError:
        page = fetch(url)   # a test double may only accept the URL
    except BrowseError as e:
        err = e
        if e.kind in ("robots", "blocked", "input", "restricted", "rate_limit"): raise
    if page and not _needs_browser(page):
        page["via"] = "plain"
        return page
    if page and page.get("wall") in ("bot_check", "login_wall"):
        page["via"] = "plain"
        return page
    try:
        rendered = read_page(url, tenant, shots=False, phone=False, timeout_s=min(PAGE_TIMEOUT_S, 12))
        rendered["via"] = "browser"
        if page:
            rendered.setdefault("meta", page.get("meta") or {})
            rendered.setdefault("links", page.get("links") or [])
        return rendered
    except BrowseError as e:
        if page:
            page["via"] = "plain"
            page["fallback"] = e.kind or "browser"
            return page
        if err: raise err
        raise

def pdf_text(raw, pages=40):
    """Text of a PDF with poppler's pdftotext (first `pages` pages, 30 s cap); '' when it can't be read.
    On a host with no pdftotext program (a Windows dev machine; the deploy image installs poppler-utils) the plain
    reader below is used instead, so a simple text PDF still reads rather than coming back empty."""
    import tempfile
    try:
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "in.pdf")
            with open(src, "wb") as f: f.write(raw)
            r = subprocess.run(["pdftotext", "-layout", "-l", str(pages), src, "-"], capture_output=True, timeout=30)
            return re.sub(r"[ \t]+", " ", r.stdout.decode("utf-8", "replace")).strip()
    except FileNotFoundError: return _pdf_text_plain(raw)
    except Exception: return ""


_PDF_ESC = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f", b"(": b"(", b")": b")", b"\\": b"\\"}


def _pdf_text_plain(raw, max_streams=400, max_out=2_000_000):
    """No-dependency fallback for pdf_text: the literal strings shown by Tj / TJ / ' in each content stream (plain or
    Flate-packed). It reads PDFs whose fonts use a standard encoding; anything it can't read as mostly printable text
    comes back as '' (the same answer pdftotext gives for an unreadable file), never as noise."""
    import zlib
    try:
        out, size = [], 0
        for n, m in enumerate(re.finditer(rb"<<(.{0,2000}?)>>\s*stream\r?\n(.*?)\r?\n?endstream", raw or b"", re.S)):
            if n >= max_streams or size > max_out: break
            head, body = m.group(1), m.group(2)
            if b"/FlateDecode" in head:
                try: body = zlib.decompressobj().decompress(body, max_out)
                except zlib.error: continue
            elif b"/Filter" in head: continue
            if b"BT" not in body: continue
            line = []
            for t in re.finditer(rb"\((?:\\.|[^\\()])*\)\s*(?:Tj|'|\")|\[(?:[^\]\\]|\\.)*\]\s*TJ|T\*|ET", body, re.S):
                tok = t.group(0)
                if tok in (b"T*", b"ET"):
                    if line: out.append(b"".join(line)); line = []
                    continue
                for s in re.finditer(rb"\(((?:\\.|[^\\()])*)\)", tok, re.S):
                    txt = re.sub(rb"\\([0-7]{1,3}|.)", lambda e: bytes([int(e.group(1), 8) & 255]) if e.group(1)[:1].isdigit()
                                 else _PDF_ESC.get(e.group(1), e.group(1)), s.group(1), flags=re.S)
                    line.append(txt); size += len(txt)
                if not tok.endswith(b"TJ"): out.append(b"".join(line)); line = []
            if line: out.append(b"".join(line))
        text = re.sub(r"[ \t]+", " ", b"\n".join(out).decode("latin-1")).strip()
        if not text: return ""
        printable = sum(1 for c in text if c.isprintable() or c in "\n\t")
        return text if printable / len(text) >= 0.9 else ""
    except Exception: return ""

# Keep link discovery separate from the 80-link navigation/crawl budget. Many
# stores put their social links after hundreds of product and category links.
_PROFILE = re.compile(
    r"https://(?:www\.)?(?:(?:instagram|facebook|twitter|x)\.com/|tiktok\.com/@|"
    r"youtube\.com/(?:@|user/|channel/)?|linkedin\.com/(?:in|company)/)"
    r"[a-z0-9_][a-z0-9._-]{0,63}/?", re.I | re.ASCII)
_NON_PROFILES = {"share", "sharer.php", "intent", "explore", "reel", "reels", "watch",
                 "shorts", "login", "accounts", "home", "hashtag", "search", "p", "feed"}


def linked_profiles(hrefs):
    """Only links the site actually shows. No tracking parameters, extra fetches,
    verification of account ownership or inference about audiences."""
    found = []
    for href in hrefs:
        if not isinstance(href, str) or not _PROFILE.fullmatch(href):
            continue
        if href.rstrip("/").rsplit("/", 1)[-1].casefold() in _NON_PROFILES:
            continue
        if href not in found:
            found.append(href)
        if len(found) == 12:
            break
    return found


def html_profiles(htm, page_url=""):
    from html.parser import HTMLParser

    class Anchors(HTMLParser):
        base = None

        def handle_starttag(self, tag, attrs):
            if tag == "base" and self.base is None and "href" in dict(attrs):
                self.base = dict(attrs)["href"] or ""
            if tag == "a" and len(hrefs) < 500:
                hrefs.append(dict(attrs).get("href"))

    hrefs = []
    parser = Anchors()
    try:
        parser.feed(htm[:2_000_000])
    except (ValueError, AssertionError):
        return []
    # Browser anchors inherit the document scheme. Expand only explicit
    # network paths on secure pages, then apply the same strict allowlist.
    if page_url and page_url.lower().startswith("https://"):
        try:
            base = urllib.parse.urlsplit(urllib.parse.urljoin(page_url, parser.base or ""))
            if base.scheme == "https" and base.hostname:
                hrefs = ["https:" + h if isinstance(h, str) and h.startswith("//") else h for h in hrefs]
        except ValueError:
            pass  # Invalid base. Only absolute HTTPS links are eligible.
    return linked_profiles(hrefs)


def parse_html(htm, base=""):
    t = re.search(r"<title[^>]*>(.*?)</title>", htm or "", re.S | re.I)
    meta = {}
    for m in re.finditer(r"<meta\s+[^>]*>", htm or "", re.I):
        tag = m.group(0)
        k = re.search(r'(?:property|name)\s*=\s*["\']([^"\']+)["\']', tag, re.I); v = re.search(r'content\s*=\s*["\']([^"\']*)["\']', tag, re.I)
        if k and v and k.group(1).lower() in ("description", "og:description", "og:title", "og:url", "og:type", "twitter:description", "twitter:title", "og:site_name", "keywords"):
            meta[k.group(1).lower()] = _html.unescape(v.group(1)).strip()[:600]
    links = []
    for m in re.finditer(r'<a\s[^>]*href\s*=\s*["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', htm or "", re.I | re.S):
        href = urllib.parse.urljoin(base, _html.unescape(m.group(1)))
        if href.startswith("http"): links.append([re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", "", m.group(2)))).strip()[:80], href])
        if len(links) >= 80: break
    body = re.sub(r"(?is)<(script|style|noscript|svg|template)[^>]*>.*?</\1>", " ", htm or "")
    body = re.sub(r"(?i)<(br|/p|/h\d|/li|/div|/tr|/section)[^>]*>", "\n", body); body = re.sub(r"<[^>]+>", " ", body)
    body = re.sub(r"[ \t]+", " ", _html.unescape(body)); body = re.sub(r"\n\s*\n+", "\n", body).strip()
    return (_html.unescape(t.group(1)).strip()[:200] if t else ""), body, meta, links

WALL = re.compile(r"\b(?:log ?in to (?:see|continue|view)|sign ?in to (?:continue|see|view)|verify you are human|are you a robot|captcha|unusual traffic|"
                  r"checking your browser|enable javascript and cookies|access denied|just a moment\.\.\.)\b", re.I)
def wall_kind(title, text, url=""):
    """A login wall or bot check is reported, never bypassed."""
    blob = f"{title}\n{(text or '')[:3000]}"
    if re.search(r"captcha|verify you are human|are you a robot|unusual traffic|checking your browser|just a moment", blob, re.I): return "bot_check"
    if WALL.search(blob) or re.search(r"/(?:accounts/)?login|/signin|authwall", url or "", re.I): return "login_wall"
    return None

# ------------------------------------------------------------------ metering + budgets (per tenant database)
def _tenant_key(tenant=None):
    if tenant: return str(tenant)
    try:
        from . import tenancy; t = tenancy.current(); return (t or {}).get("id") if isinstance(t, dict) else (t or "owner")
    except Exception: return "owner"

def _init_usage():
    from . import db
    db.x("CREATE TABLE IF NOT EXISTS browser_usage(id INTEGER PRIMARY KEY, ts REAL, day TEXT, tenant TEXT, kind TEXT, url TEXT, ms INTEGER)")

def usage_today(tenant=None):
    from . import db
    _init_usage(); day = time.strftime("%Y-%m-%d", time.gmtime())
    r = db.q("SELECT COUNT(*) n, COALESCE(SUM(ms),0) ms FROM browser_usage WHERE day=? AND tenant=?", (day, _tenant_key(tenant)), one=True)
    return {"pages": r["n"], "ms": r["ms"], "budget": daily_budget(), "day": day}

def daily_budget():
    try:
        from . import settings; return int(settings.get("browser_daily_pages", DAILY_PAGES) or DAILY_PAGES)
    except Exception: return DAILY_PAGES

def _charge(tenant, n):
    u = usage_today(tenant)
    if u["pages"] + n > u["budget"]:
        raise BrowseError(f"Today's page budget for this workspace is used up ({u['budget']} pages). It resets at midnight UTC, or the owner can raise it in Settings.", "budget")

def _meter(tenant, kind, url, ms):
    from . import db
    _init_usage()
    db.x("INSERT INTO browser_usage(ts,day,tenant,kind,url,ms) VALUES(?,?,?,?,?,?)", (time.time(), time.strftime("%Y-%m-%d", time.gmtime()), _tenant_key(tenant), kind, (url or "")[:300], ms))
    try: db.audit("browser", f"browser_{kind}", (urllib.parse.urlsplit(url).hostname or "")[:120], f"{ms}ms")
    except Exception: pass
    try:
        from . import usage   # enterprise metering (another worker); optional
        if hasattr(usage, "record"): usage.record("browser_page", 1, meta={"kind": kind})
    except Exception: pass

# ------------------------------------------------------------------ the browser session
from . import browser_pool as _pool
_GLOBAL = _pool.POOL   # one pool with browse._SEM; a 4 GB box does not run two Chromium budgets
_TENANT_LOCKS: dict[str, threading.Lock] = {}
_TL = threading.Lock()

def shots_dir():
    from .agent_memory import scope_dir
    return scope_dir("agent_shots")

class Session:
    """with Session(tenant, max_pages=6) as s: page = s.read(url, shots=True)
    One fresh incognito context per session, closed on exit. Never shared across tenants or jobs."""
    def __init__(self, tenant=None, max_pages=SESSION_PAGES, deadline_s=SESSION_DEADLINE_S, page_timeout_s=PAGE_TIMEOUT_S, viewport=(1366, 900), wait_s=90):
        self.tenant = _tenant_key(tenant); self.max_pages, self.deadline_s, self.page_timeout_s = max_pages, deadline_s, page_timeout_s
        self.wait_s = wait_s; self._wd = None; self.killed = False
        self._finished = threading.Event()
        self._driver = None
        self.viewport = viewport; self.pages = 0; self.read_ok = 0; self.blocked: list[str] = []; self._pw = self._b = self._ctx = None
        self.context_id = hashlib.sha1(f"{self.tenant}{time.time()}{os.getpid()}{id(self)}".encode()).hexdigest()[:12]

    def __enter__(self):
        with _TL: lk = _TENANT_LOCKS.setdefault(self.tenant, threading.Lock())
        if not lk.acquire(timeout=self.wait_s): raise BrowseError("This workspace's browser is busy with another job. Try again in a minute.", "busy")
        self._tlock = lk
        if not _GLOBAL.acquire(timeout=self.wait_s):
            lk.release(); raise BrowseError("All browsers are busy right now. Try again in a minute.", "busy")
        _pool.note(f"opai-session={self.context_id}")
        self.t0 = time.time(); self._meter = None
        try:   # billing v2: browser_minute per started minute, unless a parent action (research, funnel...) already holds the credits
            from . import usage, browser_meter
            if not usage.action_active() and not usage.plain_read_take(): self._meter = browser_meter.start(job_id=f"browser:{self.context_id}", detail="browser session")
        except Exception as e:
            _pool.forget(f"opai-session={self.context_id}")
            _GLOBAL.release(); lk.release()
            if type(e).__name__ in ("OutOfCredits", "UsageLimit"): raise BrowseError(str(e), "credits") from None
            if type(e).__name__ == "Stop": raise BrowseError(str(e), "credits") from None   # P0-02: no room left in this message's quote
            raise
        try:
            from playwright.sync_api import sync_playwright
            from . import pin_proxy   # N-3: Chrome AND route.fetch go through the pin proxy; no second lookup of a checked name
            from .inhouse_ad import _chrome_env   # writable HOME/XDG for Chromium (same fix as ad rendering, 13 Nov)
            self._pw = sync_playwright().start()
            # This specific sync_playwright instance owns a single driver subprocess.
            # No browser pool, shared transport or lookup by process name.
            try:
                self._driver = self._pw._impl_obj._connection._transport._proc
            except AttributeError:
                self._driver = None
            self._b = self._pw.chromium.launch(executable_path=CHROME if Path(CHROME).exists() else None, headless=True, proxy=pin_proxy.playwright_proxy(),
                                               args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--mute-audio", "--disable-extensions",
                                                     "--disable-background-networking", "--disable-sync", "--no-first-run", "--js-flags=--max-old-space-size=256",
                                                     *pin_proxy.hardening_args(), f"--opai-session={self.context_id}"],
                                               env=_chrome_env())   # t919u: live launch died with "chrome_crashpad_handler: --database is required" (HOME not writable)
            # Hard watchdog: Playwright's evaluate()/screenshot() have no timeout, so a hung renderer could hold a browser slot forever
            # and block every member's research. At deadline + 60s this session's own Chrome (tagged above) is killed; the pending call
            # then raises, __exit__ runs and the slot is freed.
            self._wd = threading.Timer(self.deadline_s + WATCHDOG_GRACE_S, self._kill); self._wd.daemon = True; self._wd.start()
            self._ctx = self._b.new_context(viewport={"width": self.viewport[0], "height": self.viewport[1]}, user_agent=UA, accept_downloads=False,
                                            java_script_enabled=True, service_workers="block", permissions=[], ignore_https_errors=False)
            self._ctx.set_default_timeout(self.page_timeout_s * 1000)
            self._ctx.route("**/*", self._route)
        except Exception:
            self._close(); raise
        return self

    def __exit__(self, *a): self._close()

    def _kill(self):
        if self._finished.is_set():
            return
        self.killed = True
        if os.name == "nt":   # no pkill; the browser object is closed by _close instead (no headless browser runs here anyway)
            try: self._b and self._b.close()
            except Exception: pass
            return
        try: subprocess.run(["pkill", "-9", "-f", f"opai-session={self.context_id}"], timeout=10, capture_output=True)
        except Exception: pass

        # Chromium can die while the driver is still blocked on a disconnected
        # renderer. Leave time for normal close before breaking that local pipe.
        driver = self._driver
        if driver is not None and not self._finished.wait(2):
            try:
                if driver is self._driver and driver.returncode is None:
                    driver.kill()
            except (OSError, RuntimeError):
                pass

    def _close(self):
        m, self._meter = getattr(self, "_meter", None), None
        if m:
            try:   # AG-19 (DFY A1): a session that read no page (browser didn't start, every page failed) costs 0
                if getattr(self, "read_ok", 0): m.stop("closed")
                else: m.void("nothing read")
            except Exception: pass
        for f in (lambda: self._ctx and self._ctx.close(), lambda: self._b and self._b.close(), lambda: self._pw and self._pw.stop()):
            try: f()
            except Exception: pass
        # Meter-only and partially constructed sessions may never have started a watchdog.
        finished = getattr(self, "_finished", None)
        if finished is not None:
            finished.set()
        if getattr(self, "_wd", None):
            self._wd.cancel()
        self._driver = self._ctx = self._b = self._pw = None
        try: _GLOBAL.release()
        except ValueError: pass
        _pool.forget(f"opai-session={getattr(self, 'context_id', '')}")
        try: self._tlock.release()
        except Exception: pass

    def _route(self, route):
        req = route.request; url = req.url
        try:
            sch = urllib.parse.urlsplit(url).scheme
            if sch in ("data", "blob"): return route.continue_()
            if req.is_navigation_request() and req.method not in ("GET", "HEAD"): self.blocked.append(url[:200]); return route.abort()
            guard_url(url)
            if req.resource_type in ("media", "websocket", "eventsource", "manifest", "other") and not req.is_navigation_request(): return route.abort()
            resp = route.fetch(max_redirects=0, timeout=self.page_timeout_s * 1000)
            loc = resp.headers.get("location")
            if 300 <= resp.status < 400 and loc:
                nxt = urllib.parse.urljoin(url, loc)
                try: guard_url(nxt)                           # the redirect hop is checked before the browser may follow it
                except BrowseError: self.blocked.append(nxt[:200]); raise
            return route.fulfill(response=resp)
        except BrowseError:
            self.blocked.append(url[:200])
            try: return route.abort("blockedbyclient")
            except Exception: return None
        except Exception:
            try: return route.abort()
            except Exception: return None

    def read(self, url, shots=True, phone=True, wait_ms=900, honor_robots=True):
        """-> {url, final_url, title, text, words, links, meta, videos, forms, shots{desk,phone}, wall, ms, status}

        honor_robots=False is only for one URL the member pasted. SSRF checks still run. Research crawls keep the default."""
        if self.pages >= self.max_pages: raise BrowseError(f"This job's page budget ({self.max_pages} pages) is used up.", "budget")
        if time.time() - self.t0 > self.deadline_s: raise BrowseError("This job ran out of time.", "deadline")
        guard_url(url)
        if honor_robots and not robots_allowed(url): raise BrowseError(f"{urllib.parse.urlsplit(url).hostname}'s robots.txt asks bots not to read that page, so I skipped it.", "robots")
        _charge(self.tenant, 1); self.pages += 1
        t0 = time.time(); _pace(urllib.parse.urlsplit(url).hostname or "")
        pg = self._ctx.new_page()
        pg.on("popup", lambda p: p.close())
        try:
            nav = None
            try: nav = pg.goto(url, wait_until="domcontentloaded", timeout=self.page_timeout_s * 1000)
            except Exception as e:
                low = str(e).lower()
                if "timeout" in low: raise BrowseError("That page took too long to answer.", "timeout") from None
                if "resolve" in low or "name not resolved" in low: raise BrowseError("That address doesn't resolve.", "dns") from None
                raise BrowseError("I couldn't reach that site.", "network") from None
            status = int(getattr(nav, "status", 0) or 0)
            _require_page(status, getattr(nav, "headers", {}))
            try: pg.wait_for_load_state("networkidle", timeout=5000)
            except Exception: pass
            pg.wait_for_timeout(wait_ms)
            final = pg.url
            if not safe(final): raise BrowseError("That page redirected somewhere I won't open.", "redirect")
            title = (pg.title() or "")[:200]
            text = re.sub(r"\n\s*\n+", "\n", pg.evaluate("() => (document.body && document.body.innerText) || ''")[:MAX_TEXT]).strip()
            links = pg.evaluate("() => Array.from(document.querySelectorAll('a[href]')).slice(0, 500).map(a => [a.innerText.trim().slice(0, 80), a.href]).filter(x => x[1].startsWith('http'))")
            profiles = linked_profiles(link[1] for link in links)
            links = links[:80]
            meta = pg.evaluate("() => Object.fromEntries(Array.from(document.querySelectorAll('meta[name],meta[property]')).map(m => [(m.getAttribute('property')||m.getAttribute('name')||'').toLowerCase(), (m.getAttribute('content')||'').slice(0,600)]).filter(x => /^(description|og:|twitter:|keywords)/.test(x[0])))")
            vids = pg.evaluate("() => document.querySelectorAll('video, iframe[src*=youtube], iframe[src*=vimeo], iframe[src*=wistia], iframe[src*=loom], iframe[src*=vidalytics]').length")
            forms = pg.evaluate("() => document.querySelectorAll('form, input[type=email]').length")
            _require_page(status, {}, text)
            out = {"url": url, "final_url": final, "title": title, "text": text, "words": len(text.split()), "links": links, "meta": meta, "videos": vids, "forms": forms,
                   "wall": wall_kind(title, text, final), "context": self.context_id, "tenant": self.tenant, "status": status}
            if profiles and not out["wall"]:
                out["linked_profiles"] = profiles
            if shots:
                key = hashlib.sha1(f"{self.tenant}{final}{time.time()}".encode()).hexdigest()[:16]
                pg.screenshot(path=str(shots_dir() / f"{key}_desk.jpg"), type="jpeg", quality=70)
                out["shots"] = {"desk": f"/api/assistant/agent/shots/{key}_desk.jpg"}
                if phone:
                    pg.set_viewport_size({"width": 390, "height": 844}); pg.wait_for_timeout(600)
                    pg.screenshot(path=str(shots_dir() / f"{key}_phone.jpg"), type="jpeg", quality=70)
                    out["shots"]["phone"] = f"/api/assistant/agent/shots/{key}_phone.jpg"
            if not out["wall"] and (text or vids or forms):
                self.read_ok += 1   # AG-19: error and access pages are never billable
            return out
        except BrowseError: raise
        except Exception as e: raise BrowseError("I couldn't open that page just now.", "error") from e
        finally:
            ms = int((time.time() - t0) * 1000)
            try: pg.close()
            except Exception: pass
            try: _meter(self.tenant, "page", url, ms)
            except Exception: pass
            if "out" in locals(): out["ms"] = ms

def read_page(url, tenant=None, shots=True, phone=True, timeout_s=PAGE_TIMEOUT_S, honor_robots=True):
    """One page in its own isolated session. honor_robots=False only for a URL the member pasted."""
    with Session(tenant, max_pages=1, page_timeout_s=timeout_s) as s: return s.read(url, shots=shots, phone=phone, honor_robots=honor_robots)

def ask_llm(system, user, json_mode=False, max_tokens=900):
    """llm.chat returns (text_or_json, secs); W5 modules want just the payload. Raises like llm.chat."""
    from . import llm
    out = llm.chat(system, user, json_mode=json_mode, max_tokens=max_tokens)
    out = out[0] if isinstance(out, tuple) else out
    if json_mode and isinstance(out, str): out = json.loads(out)
    return out

def _llm_locals():
    from . import llm
    return getattr(llm._OFF, "on", False), getattr(llm._DEMO, "on", None)

def run_in_thread(fn, *a, **kw):
    """Playwright's sync API refuses to run inside an asyncio loop; tool callers from async code use this (keeps the tenant context
    and the caller's AI gates: llm.offline() / llm.demo_proxy() are thread-locals, so they are carried across explicitly)."""
    ctx = contextvars.copy_context(); box = {}; off, demo = _llm_locals()
    def target():
        from . import llm
        llm._OFF.on, llm._DEMO.on = off, demo
        try: box["v"] = ctx.run(fn, *a, **kw)
        except BaseException as e: box["e"] = e
    th = threading.Thread(target=target, daemon=True); th.start(); th.join()
    if "e" in box: raise box["e"]
    return box["v"]

_SEARCH_LAST = [0.0]
SEARCH_GAP_S = 1.5
def search(q, n=6, retries=1):
    """Polite web search (DuckDuckGo HTML via browse.search): paced between calls, one gentle retry, metered as a 'search'."""
    from . import browse
    if hasattr(browse, "enabled") and not browse.enabled(): raise BrowseError("Web research is switched off in this workspace.", "search")
    for i in range(retries + 1):
        gap = SEARCH_GAP_S - (time.time() - _SEARCH_LAST[0])
        if gap > 0: time.sleep(gap)
        _SEARCH_LAST[0] = time.time()
        try:
            out, eng = None, "duckduckgo"   # keyless engine (browse.search_provider) unless a search API is configured
            try:   # deep-research: the configured search API (Brave / SerpAPI, env names in lead_search) first, keyless engines after
                from . import lead_search as _ls
                if _ls.connected():
                    out = _ls.search(q, n); eng = _ls.provider()[0] or "api"
            except Exception: out = None
            if not out and eng == "duckduckgo": out = browse.search(q, n)   # B-06f: keyless only when no search API is configured
            elif not out: out = []
            try: _meter(None, "search", eng, 0)
            except Exception: pass
            return out
        except Exception as e:
            if i >= retries: raise BrowseError(str(e) or "Web search didn't answer just now.", "search")
            time.sleep(3 * (i + 1))
