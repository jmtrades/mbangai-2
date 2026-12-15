"""Upgrade round, phase B: "Customise design" in a real browser, at desktop (1440x900) and iPhone (390x844) size.

The app's own server (temp data, AI off), one freshly signed-up DEMO member with a deck built by the real deck writer. The member
opens the deck in their library, opens Customise design, sees three previews that really draw, picks one, and the PowerPoint they
download is a different file with the same number of slides; the earlier version can be brought back. Another member cannot reach
any of it."""
import io, os, re, subprocess, sys, time
from pathlib import Path
import httpx
import pytest

pytest.importorskip("playwright.sync_api")
from operator_ai import screens
from tests._ui_server import Server

ROOT = Path(__file__).resolve().parent.parent
SIZES = {"desktop": (1440, 900), "iphone": (390, 844)}
UA_IOS = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"
INVITE = "from operator_ai import buyer, db\ndb.init()\nprint(buyer.new_invite('deckdesign', 7, 'deckdesign'))\n"
SEED = """
import json, sys, time
from operator_ai import db, deck_design as DD, full_build, mbang, tenancy
user = sys.argv[1]
with tenancy.use(tenancy.login_tenant(user)):
    mbang.init()
    title, slides = full_build.rules_webinar_slides(request="build a webinar for DEMO Vantablue Agency, lead generation for dentists", ctx="DEMO Vantablue Agency: lead generation for dentists",
                                                    who="dental practice owners", offer="DEMO Vantablue 12 week programme", result="", pain="")
    tok = DD.MEMBER.set(user)
    deck = full_build.deck_files(slides, title, "demo-ui-deck", footer="Edit in your own words"); deck["slides"] = len(slides)
    cols = {r["name"] for r in db.q("PRAGMA table_info(deliverables)")}
    row = {"owner": user, "skill": "webinar", "title": "DEMO Vantablue webinar deck", "request": "build my webinar", "markdown": "# DEMO Vantablue webinar deck", "created": time.time(),
           "meta": json.dumps({"deck": deck, "key": "demo-ui-deck"}), "demo": 0, "run_id": 0}
    row = {k: v for k, v in row.items() if k in cols}
    db.x(f"INSERT INTO deliverables({','.join(row)}) VALUES({','.join('?' * len(row))})", tuple(row.values()))
    print("DID", db.q("SELECT id FROM deliverables ORDER BY id DESC LIMIT 1", one=True)["id"], deck.get("design"))
"""
JUNK = re.compile(r"\[object Object\]|\bundefined\b|\bNaN\b|(?<![\w'])None(?![\w'])|\*{2,}|Traceback")
BANNED = re.compile(r"(?<![A-Za-z])(claude|gpt(?:-?\d\w*)?|chatgpt|grok|anthropic|openai|xai|lessons?|modules?|cited|citations?|sops?|gohighlevel|highlevel|ghl|haynes)(?![A-Za-z])", re.I)


def _py(srv, code, *args):
    r = subprocess.run([sys.executable, "-c", code, *args], cwd=ROOT, env=srv.env, capture_output=True, text=True, timeout=240)
    assert r.returncode == 0, r.stderr[-800:]
    return r.stdout

def _member(srv, n):
    code = (_py(srv, INVITE).strip().splitlines() or [""])[-1]
    assert code.startswith("OPAI-")
    un = f"deckcheck{n}x{int(time.time()) % 100000}"
    c = httpx.Client(base_url=srv.base, timeout=120, headers={"Origin": srv.base})
    s = c.post("/api/signup", json={"invite": code, "business": f"DEMO Fictional Deck Co {n}", "display": f"DEMO Member {n}", "username": un, "password": "demo-deck-password-1", "accept_terms": True})
    assert s.status_code == 200, s.text[:300]
    tok = c.cookies.get(screens.SESSION_COOKIE)
    assert tok, "signup gave no session cookie"
    return un, tok


@pytest.fixture(scope="module")
def server():
    if not screens.CHROME: pytest.skip("no Chrome/Chromium on this machine")
    if not (ROOT / "web/dist/index.html").exists(): pytest.skip("web/dist not built (npm run build)")
    if "Customise design" not in "".join(p.read_text(encoding="utf-8", errors="ignore") for p in (ROOT / "web/dist/assets").glob("*.js")): pytest.skip("web/dist was built before Customise design existed")
    s = Server(prefix="opai_deck_")
    try:
        (un, tok), (_, tok2) = _member(s, 1), _member(s, 2)
        m = re.search(r"DID (\d+) True", _py(s, SEED, un))
        assert m, "the seeded deck was not drawn by the design engine"
        s.did, s.members = int(m.group(1)), [tok, tok2]
        yield s
    finally:
        s.close()


@pytest.fixture(scope="module")
def browser(server):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=screens.CHROME, headless=True, args=screens.chrome_quiet(offline_proxy=True))
        yield b
        b.close()


def _ctx(browser, server, size, tok):
    w, h = SIZES[size]
    kw = {"viewport": {"width": w, "height": h}}
    if size == "iphone": kw.update(device_scale_factor=2, is_mobile=True, has_touch=True, user_agent=UA_IOS)
    ctx = browser.new_context(**kw)
    if tok: ctx.add_cookies([{"name": screens.SESSION_COOKIE, "value": tok, "url": server.base}])
    return ctx


def _slides(data):
    from pptx import Presentation
    return len(Presentation(io.BytesIO(data)).slides)


@pytest.mark.parametrize("size", list(SIZES))
def test_customise_design_shows_three_previews_and_redraws_the_downloads(server, browser, size):
    ctx = _ctx(browser, server, size, server.members[0]); pg = ctx.new_page(); errs = []
    pg.on("pageerror", lambda e: errs.append(f"pageerror: {str(e)[:200]}"))
    pg.on("console", lambda m: m.type == "error" and not m.text.startswith("Failed to load resource") and errs.append(f"console: {m.text[:200]}"))
    base = f"{server.base}/api/assistant/deliverables/{server.did}"
    before = ctx.request.get(base + "/deck.pptx").body()
    info0 = ctx.request.get(base + "/deck/design").json()
    pg.goto(f"{server.base}/#/deliverables?id={server.did}")
    pg.wait_for_selector('[data-testid="deck-design-open"]', timeout=60000)
    pg.click('[data-testid="deck-design-open"]')
    pg.wait_for_selector('[data-testid="deck-design-options"] li', timeout=60000)
    assert pg.locator('[data-testid="deck-design-options"] li').count() == 3
    pg.wait_for_function("() => { const i = [...document.querySelectorAll('[data-testid=\"deck-design-options\"] img')]; return i.length === 6 && i.every(x => x.complete && x.naturalWidth > 0); }", timeout=30000)
    over = lambda: pg.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
    assert over() <= 2, f"sideways overflow with the three designs open: {over()}px"
    use = pg.locator('[data-testid^="deck-design-use-"]').first
    style = use.get_attribute("data-testid").rsplit("-", 1)[-1]
    assert style != info0["current"]["style"]
    with pg.expect_response(lambda r: r.url.endswith("/deck/design") and r.request.method == "POST") as resp:
        use.click()
    assert resp.value.status == 200, resp.value.text()[:300]
    pg.wait_for_selector('[data-testid="deck-design-note"]', timeout=30000)
    assert "Your downloads are updated" in pg.inner_text('[data-testid="deck-design-note"]')
    pg.wait_for_selector('[data-testid="deck-design-versions"] li', timeout=15000)
    after = ctx.request.get(base + "/deck.pptx").body()
    assert after != before and _slides(after) == _slides(before) >= 20                # a different file, the same slides
    info = ctx.request.get(base + "/deck/design").json()
    assert info["current"]["style"] == style and len(info["versions"]) == len(info0["versions"]) + 1
    pdf = ctx.request.get(base + "/deck.pdf").body()
    assert pdf.count(b"/Type /Page ") == _slides(after)                               # PDF and PowerPoint still match
    assert over() <= 2
    txt = pg.evaluate("() => document.body.innerText || ''")
    assert not JUNK.search(txt), JUNK.search(txt).group(0)
    assert not BANNED.search(txt), BANNED.search(txt).group(0)
    assert not errs, errs[:3]
    shots = os.environ.get("DECK_SHOTS")
    if shots:
        Path(shots).mkdir(parents=True, exist_ok=True); pg.locator('[data-testid="deck-design"]').scroll_into_view_if_needed(); pg.screenshot(path=str(Path(shots) / f"customise_{size}.png"), full_page=True)
    ctx.close()


def test_another_member_cannot_see_or_change_the_design(server, browser):
    other = _ctx(browser, server, "desktop", server.members[1])
    base = f"{server.base}/api/assistant/deliverables/{server.did}"
    assert other.request.get(base + "/deck/design").status == 404
    assert other.request.get(base + "/deck.pptx").status == 404
    pg = other.new_page(); pg.goto(server.base + "/#/deliverables"); pg.wait_for_load_state("networkidle")       # hands this context its write token
    assert other.request.post(base + "/deck/design", data={"style": "poster"}, headers=server.write_headers(other)).status == 404
    anon = _ctx(browser, server, "desktop", None)
    assert anon.request.get(base + "/deck/design").status == 401
    for c in (other, anon): c.close()
