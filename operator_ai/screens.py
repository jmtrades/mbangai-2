"""Headless page capture + layout checks (Playwright, system Chrome) for the current hash-routed app (web/src/App.tsx).
Used by tests/test_ui_headless.py (temp server) and scripts/capture_screens.py. The app has no in-page role switcher or demo
sign-in any more (launch v2 CP-01), so the caller passes a signed-in session cookie per role (`sessions={role: token}`).
Navigation is read-only: it only changes location.hash, never clicks action buttons."""
import re, time
from pathlib import Path

from .chrome_bin import path as _chrome_path, available as _chrome_ok, quiet_args as chrome_quiet
CHROME = _chrome_path() if _chrome_ok() else None
ROOT = Path(__file__).resolve().parent.parent
ROLES = ["owner", "coach", "setter", "closer", "student"]
VIEWPORTS = {"desktop": {"width": 1440, "height": 900}, "mobile": {"width": 390, "height": 844}}
EXTRA_VIEWPORTS = {"loom": {"width": 1280, "height": 720}}   # Loom recording frame (1280x720); opt-in, not part of the default sweep
SESSION_COOKIE = "opai_session"
# a screen has settled when nothing in the page still says it is loading (skeletons / "Loading…" lines)
SETTLE_JS = """() => { const t = (document.querySelector('main') || document.body).innerText || '';
  return !/(^|\\n)\\s*Loading[^\\n]{0,40}…/.test(t) && !document.querySelector('.animate-pulse, [aria-busy=true]'); }"""
ERROR_SEL = "[role=alert].border-bad"   # ui.tsx ErrorBox: a screen that failed to load its data

def slug(t): return re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")

_ROW = re.compile(r'\{\s*key:\s*"([\w-]+)",\s*label:\s*"([^"]+)",\s*feature:\s*(ASK_FEATURE|"[\w-]+"),\s*group:\s*"[^"]*",\s*el:\s*(\w+)')
# HTTP 4xx the app treats as a normal state, not a fault: OpsKit views (components/OpsKit.tsx `empty404`) read 404 as "none yet"
EXPECTED_4XX = [(404, re.compile(r"/api/ops/"))]
def app_screens(root=ROOT):
    """(SCREENS, OWNER_WS) as [(key, label, feature, component)], read from web/src/App.tsx so the sweep follows the real navigation."""
    src = (Path(root) / "web" / "src" / "App.tsx").read_text(encoding="utf-8")
    ask = re.search(r'ASK_FEATURE\s*=\s*"([\w-]+)"', (Path(root) / "web" / "src" / "lib" / "brand.ts").read_text(encoding="utf-8")).group(1)
    head, _, ows = src.partition("const OWNER_WS")
    rows = lambda s: [(k, l, ask if f == "ASK_FEATURE" else f.strip('"'), el) for k, l, f, el in _ROW.findall(s)]
    return rows(head.split("export const SCREENS", 1)[1]), rows(ows.split("];", 1)[0])

def member_hidden(root=ROOT):
    src = (Path(root) / "web" / "src" / "App.tsx").read_text(encoding="utf-8")
    m = re.search(r"export const MEMBER_HIDDEN\s*=\s*\[([^\]]*)\]", src)
    return re.findall(r'"([\w-]+)"', m.group(1)) if m else []

def allowed_screens(me, root=ROOT):
    """The same rule as App(): SCREENS whose feature the member has (Credits only inside a client workspace), plus the owner
    versions of the Workspace pages when there is no client workspace."""
    feats = {("mbang" if f == "assistant" else f) for f in (me.get("features") or [])}
    screens, owner_ws = app_screens(root)
    tenant = bool(me.get("tenant"))
    hidden = member_hidden(root) if tenant else []   # F-149: App.tsx MEMBER_HIDDEN
    base = [s for s in screens if s[2] in feats and (s[0] != "credits" or tenant) and s[0] not in hidden]
    demo = bool((me.get("user") or {}).get("demo"))
    if not tenant: base += [o for o in owner_ws if o[2] in feats and not any(b[0] == o[0] for b in base) and not (o[0] == "members" and demo)]
    seen, out = set(), []
    for s in base:
        if s[0] not in seen: seen.add(s[0]); out.append(s)
    return out

def capture(base, out_dir=None, roles=None, viewports=None, full_page=True, sessions=None, limit=None):
    """Visit every screen each role can open, per viewport. Returns (problems, shots, first_paint_s).
    sessions: {role: session token}. A role without one is reported, not skipped silently."""
    from playwright.sync_api import sync_playwright
    out = Path(out_dir) if out_dir else None
    if out: out.mkdir(parents=True, exist_ok=True)
    problems, shots, fp = [], [], None
    sessions = sessions or {}
    with sync_playwright() as p:
        from urllib.parse import urlparse
        host = (urlparse(base).hostname or "").lower()
        b = p.chromium.launch(executable_path=CHROME, headless=True,
                              args=chrome_quiet(offline_proxy=host in ("localhost", "127.0.0.1", "::1")))
        for vp_name in (viewports or VIEWPORTS):
            for role in (roles or ROLES):
                if not sessions.get(role): problems.append(f"{vp_name}/{role}: no signed-in session for this role"); continue
                ctx = b.new_context(viewport={**VIEWPORTS, **EXTRA_VIEWPORTS}[vp_name], device_scale_factor=2 if vp_name in ("mobile", "loom") else 1)
                ctx.add_cookies([{"name": SESSION_COOKIE, "value": sessions[role], "url": base}])
                pg = ctx.new_page(); errs = []
                pg.on("console", lambda m, errs=errs: m.type == "error" and not m.text.startswith("Failed to load resource") and errs.append(f"console: {m.text}"))   # HTTP failures are judged below
                pg.on("pageerror", lambda e, errs=errs: errs.append(f"pageerror: {e}"))
                pg.on("response", lambda r, errs=errs: r.status >= 400 and not any(r.status == c and rx.search(r.url) for c, rx in EXPECTED_4XX) and errs.append(f"HTTP {r.status} {r.url}"))
                me = pg.request.get(base + "/api/me").json()
                if not (me or {}).get("user"): problems.append(f"{vp_name}/{role}: session not accepted by /api/me"); ctx.close(); continue
                t = time.time(); pg.goto(base + "/#/start")
                pg.wait_for_selector("main", timeout=20000); pg.wait_for_function(SETTLE_JS, timeout=20000)
                fp = fp if fp is not None else time.time() - t
                todo = allowed_screens(me)[: limit or None]
                if not todo: problems.append(f"{vp_name}/{role}: no screens allowed")
                for key, label, _f, el in todo:
                    where = f"{vp_name}/{role}/{key}"
                    pg.evaluate("k => { location.hash = '/' + k }", key)
                    try: pg.wait_for_function(SETTLE_JS, timeout=20000)
                    except Exception: problems.append(f"{where}: still loading after 20 s"); continue
                    pg.wait_for_timeout(250)
                    h = pg.evaluate("() => location.hash")
                    if h.split("?")[0] != f"#/{key}" and not el.endswith("Redirect"): problems.append(f"{where}: navigation landed on {h} instead")
                    if pg.query_selector(ERROR_SEL): problems.append(f"{where}: error state shown: {pg.inner_text(ERROR_SEL)[:160]}")
                    over = pg.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
                    if over > 2: problems.append(f"{where}: page overflows horizontally by {over}px")
                    if out and (role == "owner" or vp_name in ("desktop", "loom")):
                        f = out / f"{vp_name}_{role}_{slug(key)}.png"; pg.screenshot(path=str(f), full_page=full_page); shots.append(str(f))
                problems += [f"{vp_name}/{role}: {e}" for e in errs]
                ctx.close()
        b.close()
    return problems, shots, fp
