"""Page capture (Appendix F5.4): the advertiser's OWN public landing pages, never facebook.com/ads/library.
Etiquette: robots.txt honoured for our UA, identifiable UA, <= 1 request/second per host, 60 s budget per page, no login,
a fresh browser context per capture (no cookies across tenants). The primary CTA is clicked ONLY to reveal a modal; every
non-GET request is aborted at the network layer, so a form can never be submitted. Captures are stored under the tenant's
scope_dir("funnel_refs") and are internal reference only (never served)."""
import hashlib, json, re, time, urllib.robotparser
from pathlib import Path
from urllib.parse import urlparse

UA = "MBangAI-FunnelResearch/1.0 (+https://mbangai.com/research-bot)"
PAGE_BUDGET_S = 60
VIEWPORTS = {"desktop": {"width": 1440, "height": 900, "dpr": 1}, "mobile": {"width": 390, "height": 844, "dpr": 2}}
FOLLOW = re.compile(r"thank|confirm|registered|watch|replay|apply|application|book", re.I)
BLOCKED_HOSTS = re.compile(r"(?:^|\.)facebook\.com$|(?:^|\.)fb\.com$|(?:^|\.)instagram\.com$", re.I)
_last_hit = {}

JS_INVENTORY = r"""() => {
 const cs = (el) => { if (!el) return null; const s = getComputedStyle(el); return {font: s.fontFamily, size: s.fontSize, weight: s.fontWeight,
   tracking: s.letterSpacing, color: s.color, bg: s.backgroundColor, bgimg: s.backgroundImage, radius: s.borderRadius, pad: s.padding, transform: s.textTransform}; };
 const q = (s) => document.querySelector(s);
 const imgs = [...document.images].slice(0, 120).map(i => ({src: i.currentSrc || i.src, w: i.naturalWidth, h: i.naturalHeight, alt: i.alt || ''}));
 const fields = [...document.querySelectorAll('input,select,textarea')].filter(x => !['hidden','submit','button'].includes((x.type||'').toLowerCase()))
   .map(x => ({name: x.name || x.id || x.type, type: x.type || x.tagName.toLowerCase(), visible: !!(x.offsetWidth || x.offsetHeight)}));
 const scripts = [...document.scripts].map(s => s.src).filter(Boolean);
 const inline = [...document.scripts].map(s => s.textContent || '').join('\n').slice(0, 200000);
 return {styles: {h1: cs(q('h1')), h2: cs(q('h2')), body: cs(document.body), button: cs(q('button, .btn, a[class*=cta], a[class*=button]')),
                  label: cs(q('[class*=eyebrow], [class*=label], [class*=kicker]')), card: cs(q('[class*=card]'))},
         fonts: [...document.fonts].filter(f => f.status === 'loaded').map(f => f.family + ' ' + f.weight),
         images: imgs, fields, videos: [...document.querySelectorAll('iframe, video')].map(v => v.src || v.currentSrc || '').slice(0, 10),
         scripts, inline_events: (inline.match(/fbq\(\s*['"]track(?:Custom)?['"]\s*,\s*['"](\w+)/g) || []).slice(0, 20),
         links: [...document.querySelectorAll('a[href]')].map(a => ({href: a.href, text: (a.innerText || '').trim().slice(0, 80)})).slice(0, 300),
         height: document.documentElement.scrollHeight};
}"""
JS_DIGITS = r"""() => { const el = document.querySelector('[class*=countdown],[id*=countdown],[class*=timer],[id*=timer],[data-countdown]');
 return el ? (el.innerText || '').replace(/\D/g, '') : ''; }"""


class CaptureRefused(Exception):
    pass


def tracking_inventory(scripts, inline_events=()):
    s = " ".join(scripts or [])
    return {"meta_pixel": "connect.facebook.net" in s or "fbevents" in s, "gtm": "googletagmanager.com/gtm" in s, "ga": "google-analytics.com" in s or "gtag/js" in s,
            "tiktok": "analytics.tiktok.com" in s, "hyros": "hyros" in s.lower(),
            "custom_events": sorted({re.sub(r".*['\"](\w+)$", r"\1", e) for e in inline_events or []})}


def robots_allows(url, fetch=None):
    """fetch(robots_url) -> text or None (404 -> allowed). Network errors deny (be conservative)."""
    p = urlparse(url)
    robots = f"{p.scheme}://{p.netloc}/robots.txt"
    try:
        txt = fetch(robots) if fetch else _get_text(robots)
    except Exception:
        return False
    if txt is None: return True
    rp = urllib.robotparser.RobotFileParser(); rp.parse(txt.splitlines())
    return rp.can_fetch(UA, url) and rp.can_fetch("MBangAI-FunnelResearch", url)


def _get_text(url):
    import requests
    _throttle(url)
    r = requests.get(url, headers={"User-Agent": UA}, timeout=10, allow_redirects=True)
    if r.status_code == 404 or r.status_code == 410: return None
    if r.status_code >= 400: raise IOError(r.status_code)
    return r.text[:200000]


def _throttle(url, gap=1.0, sleep=time.sleep):
    h = urlparse(url).hostname or ""
    wait = _last_hit.get(h, 0) + gap - time.time()
    if wait > 0: sleep(wait)
    _last_hit[h] = time.time()


def _dir(tenant_dir, url):
    if tenant_dir is None:
        from ..agent_memory import scope_dir
        tenant_dir = scope_dir("funnel_refs")
    d = Path(tenant_dir) / hashlib.sha256(url.encode()).hexdigest()[:16]
    d.mkdir(parents=True, exist_ok=True)
    return d


def _public(url):
    """SSRF guard (P8): public http(s) addresses only, via the shared browse.check (scheme/port/credentials/raw-IP/internal names)."""
    try:
        from .. import browse
        browse.check(url); return True
    except Exception:
        return False


def capture(url, tenant_dir=None, robots_fetch=None, chrome=None, follow=True, max_pages=3, launch=None, allow_private=False):
    """-> {"url", "dir", "pages": [{role, url, html, shots, inventory, modal, countdown, tracking}], "blocked": [non-GET requests aborted]}"""
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname: raise CaptureRefused("Only public web pages (http or https) can be captured.")
    if BLOCKED_HOSTS.search(p.hostname): raise CaptureRefused("Ad Library and social pages aren't captured; paste the advertiser's own landing page instead.")
    if not allow_private and not _public(url): raise CaptureRefused("Only public web addresses can be captured.")
    if not robots_allows(url, robots_fetch): raise CaptureRefused("The site's robots.txt doesn't allow our research bot on this page.")
    d = _dir(tenant_dir, url)
    blocked, pages, seen = [], [], set()
    if launch is None:
        from playwright.sync_api import sync_playwright
        from ..chrome_bin import path as _cp
        pw = sync_playwright().start()
        from ..chrome_bin import quiet_args
        local = (p.hostname or "").lower() in ("localhost", "127.0.0.1", "::1")
        browser = pw.chromium.launch(executable_path=chrome or _cp(), args=quiet_args(offline_proxy=local))
    else:
        pw, browser = None, launch()
    try:
        queue = [(url, "register")]
        while queue and len(pages) < max_pages:
            u, role = queue.pop(0)
            if u in seen: continue
            if u != url and not robots_allows(u, robots_fetch): continue
            seen.add(u)
            if not allow_private and not _public(u): continue
            rec = _capture_one(browser, u, role, d, blocked, len(pages), allow_private)
            pages.append(rec)
            if follow and role == "register":
                host = urlparse(url).hostname
                for a in rec["inventory"].get("links") or []:
                    h = a.get("href") or ""
                    if urlparse(h).hostname == host and (FOLLOW.search(h) or FOLLOW.search(a.get("text") or "")) and h.split("#")[0] != url:
                        r2 = "confirm" if re.search(r"thank|confirm|registered", h + a.get("text", ""), re.I) else ("watch" if re.search(r"watch|replay", h, re.I) else "apply")
                        queue.append((h.split("#")[0], r2))
    finally:
        try: browser.close()
        finally:
            if pw: pw.stop()
    meta = {"url": url, "captured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "pages": [{k: v for k, v in pg.items() if k != "html"} for pg in pages],
            "blocked": blocked, "ua": UA}
    (d / "capture.json").write_text(json.dumps(meta, default=str)[:2_000_000], encoding="utf-8")
    return {"url": url, "dir": str(d), "pages": pages, "blocked": blocked}


def _capture_one(browser, u, role, d, blocked, idx, allow_private=False):
    rec = {"role": role, "url": u, "shots": {}}
    started = time.time()
    origin = urlparse(u).hostname
    for vp, spec in VIEWPORTS.items():
        _throttle(u)
        ctx = browser.new_context(viewport={"width": spec["width"], "height": spec["height"]}, device_scale_factor=spec["dpr"], user_agent=UA,
                                  is_mobile=vp == "mobile", has_touch=vp == "mobile", java_script_enabled=True)
        def route(r, *_):
            if r.request.method != "GET":
                blocked.append({"method": r.request.method, "url": r.request.url[:200]}); return r.abort()
            if not allow_private:
                from .. import browse
                if not browse._host_ok(r.request.url):
                    blocked.append({"method": "GET", "url": r.request.url[:200], "why": "non-public"}); return r.abort()
            return r.continue_()
        ctx.route("**/*", route)
        pg = ctx.new_page()
        pg.set_default_timeout(15000)
        try:
            pg.goto(u, wait_until="domcontentloaded", timeout=30000)
            h = pg.evaluate("() => document.documentElement.scrollHeight")
            y = 0
            while y < min(h, 30000) and time.time() - started < PAGE_BUDGET_S - 15:
                y += spec["height"] * 0.8; pg.evaluate(f"window.scrollTo(0,{int(y)})"); pg.wait_for_timeout(120)
            pg.evaluate("window.scrollTo(0,0)"); pg.wait_for_timeout(200)
            shot = d / f"{idx}-{role}-{vp}.png"
            pg.screenshot(path=str(shot), full_page=True)
            rec["shots"][vp] = str(shot)
            if vp == "desktop":
                html = pg.content()
                (d / f"{idx}-{role}.html").write_text(html, encoding="utf-8")
                rec["html"] = html
                inv = pg.evaluate(JS_INVENTORY)
                rec["inventory"] = inv
                rec["tracking"] = tracking_inventory(inv.get("scripts"), inv.get("inline_events"))
                a = pg.evaluate(JS_DIGITS)
                b = a
                until = time.time() + 3.0   # a one-second timer can miss a single 1.1 s sample when the browser is busy
                while time.time() < until and not (a and b and a != b):
                    pg.wait_for_timeout(400)
                    b = pg.evaluate(JS_DIGITS)
                rec["countdown"] = {"present": bool(a or b), "ticking": bool(a and b and a != b)}
                rec["modal"] = _reveal_modal(pg)
        finally:
            ctx.close()
        if time.time() - started > PAGE_BUDGET_S: break
    rec["origin"] = origin
    return rec


def _reveal_modal(pg):
    """Click the first primary CTA that points at an in-page target, to reveal a modal. Never types, never submits."""
    try:
        cta = pg.locator("a[href^='#'], button:not([type=submit])").filter(has_text=re.compile(r"save|reserve|register|join|get|claim|book|apply|watch|yes", re.I)).first
        if cta.count() == 0: return {"opened": False}
        before = pg.url
        cta.click(timeout=3000, no_wait_after=True)
        pg.wait_for_timeout(500)
        opened = pg.evaluate("""() => { const d = document.querySelector('dialog[open], [role=dialog], [class*=modal]');
            if (!d) return null; const st = getComputedStyle(d); if (st.display === 'none' || st.visibility === 'hidden') return null;
            return [...d.querySelectorAll('input,select,textarea')].filter(x => !['hidden','submit','button'].includes((x.type||'').toLowerCase())).map(x => x.name || x.type); }""")
        if pg.url != before: pg.go_back()
        return {"opened": opened is not None, "fields": opened or []}
    except Exception as e:
        return {"opened": False, "error": str(e)[:120]}


def to_teardown(cap, ref_id, evidence=None):
    """Captured pages -> Teardown (teardown.py); raw text goes to the tenant capture dir for originality checks."""
    from . import teardown as T
    td = T.teardown([{"role": p["role"], "html": p.get("html") or ""} for p in cap["pages"]], ref_id, cap["url"], evidence)
    raw = [t for p in cap["pages"] for t in T.raw_text(p.get("html") or "")]
    Path(cap["dir"], "raw_text.json").write_text(json.dumps(raw)[:2_000_000], encoding="utf-8")
    for p, tp in zip(cap["pages"], td["pages"]):
        if p.get("modal", {}).get("opened"): tp["form"]["two_step_modal"] = True
        if p.get("countdown", {}).get("ticking"): tp.setdefault("urgency", {})["countdown_ticking"] = True
    td["tracking_runtime"] = [p.get("tracking") for p in cap["pages"]]
    return td, raw
