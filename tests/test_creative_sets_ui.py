"""Upgrade round, phase C: the creative set in a real browser, at desktop (1440x900) and iPhone (390x844) size.

The app's own server (temp data, AI off) and a freshly signed-up DEMO member with one saved creative set. The member opens the
Brand kit page, opens the set, sees every picture really load, switches size, and every download answers with a real file. Another
member, and a signed-out visitor, get nothing."""
import io, os, re, subprocess, sys, time, zipfile
from pathlib import Path
import httpx
import pytest

pytest.importorskip("playwright.sync_api")
from operator_ai import screens
from tests._ui_server import Server

ROOT = Path(__file__).resolve().parent.parent
SIZES = {"desktop": (1440, 900), "iphone": (390, 844)}
UA_IOS = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"
INVITE = "from operator_ai import buyer, db\ndb.init()\nprint(buyer.new_invite('creativeset', 7, 'creativeset'))\n"
SEED = """
import sys
from operator_ai import creative_sets as CS, inhouse_ad as I, tenancy
user = sys.argv[1]
with tenancy.use(tenancy.login_tenant(user)):
    rec = CS.make(user, I.default_copy("DEMO Zorblax Pilates Reset", "new mums"), title="Ad creatives: DEMO Zorblax Pilates Reset", request="make me ad creatives and a workbook cover", topic="pilates")
    print("SID", rec["id"], rec["drawn"])
"""
JUNK = re.compile(r"\[object Object\]|\bundefined\b|\bNaN\b|(?<![\w'])None(?![\w'])|\*{2,}|Traceback")
BANNED = re.compile(r"(?<![A-Za-z])(claude|gpt(?:-?\d\w*)?|chatgpt|grok|anthropic|openai|xai|lessons?|modules?|cited|citations?|sops?|gohighlevel|highlevel|ghl|haynes)(?![A-Za-z])", re.I)


def _py(srv, code, *args):
    r = subprocess.run([sys.executable, "-c", code, *args], cwd=ROOT, env=srv.env, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr[-800:]
    return r.stdout

def _member(srv, n):
    code = (_py(srv, INVITE).strip().splitlines() or [""])[-1]
    assert code.startswith("OPAI-")
    un = f"setcheck{n}x{int(time.time()) % 100000}"
    c = httpx.Client(base_url=srv.base, timeout=120, headers={"Origin": srv.base})
    s = c.post("/api/signup", json={"invite": code, "business": f"DEMO Fictional Creative Co {n}", "display": f"DEMO Member {n}", "username": un, "password": "demo-set-password-1", "accept_terms": True})
    assert s.status_code == 200, s.text[:300]
    tok = c.cookies.get(screens.SESSION_COOKIE)
    assert tok, "signup gave no session cookie"
    return un, tok


@pytest.fixture(scope="module")
def server():
    if not screens.CHROME: pytest.skip("no Chrome/Chromium on this machine")
    if not (ROOT / "web/dist/index.html").exists(): pytest.skip("web/dist not built (npm run build)")
    if "Your creative sets" not in "".join(p.read_text(encoding="utf-8", errors="ignore") for p in (ROOT / "web/dist/assets").glob("*.js")): pytest.skip("web/dist was built before creative sets existed")
    s = Server(prefix="opai_cset_")
    try:
        (un, tok), (_, tok2) = _member(s, 1), _member(s, 2)
        m = re.search(r"SID ([a-f0-9]{16}) (\w+)", _py(s, SEED, un))
        assert m, "the creative set was not saved"
        s.sid, s.drawn, s.members = m.group(1), m.group(2), [tok, tok2]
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


@pytest.mark.parametrize("size", list(SIZES))
def test_the_set_shows_every_picture_and_every_download_opens(server, browser, size):
    from PIL import Image
    ctx = _ctx(browser, server, size, server.members[0]); pg = ctx.new_page(); errs = []
    pg.on("pageerror", lambda e: errs.append(f"pageerror: {str(e)[:200]}"))
    pg.on("console", lambda m: m.type == "error" and not m.text.startswith("Failed to load resource") and errs.append(f"console: {m.text[:200]}"))
    pg.goto(f"{server.base}/#/brand")
    pg.wait_for_selector('[data-testid="creative-sets"]', timeout=60000)
    pg.route("**/creative-sets/*/file/ad-1-*-feed.png", lambda route: route.fulfill(status=503, body=""), times=1)
    pg.click('[data-testid="creative-open"]')
    pg.wait_for_selector('[data-testid="creative-ads"] li', timeout=60000)
    pg.locator('[data-testid="creative-ads"] li').first.scroll_into_view_if_needed()
    pg.get_by_role("button", name="Retry preview").click()
    loaded = "() => { const i = [...document.querySelectorAll('[data-testid=\"creative-set\"] img')]; return i.length >= 5 && i.every(x => { x.loading = 'eager'; return x.complete && x.naturalWidth > 0; }); }"
    pg.wait_for_function(loaded, timeout=60000)
    assert pg.locator('[data-testid="creative-ads"] li').count() == 3                       # three designs
    assert pg.locator('[data-testid="creative-mockups"] li').count() == 2                   # two mockups
    for k, (w, h) in (("story", (1080, 1920)), ("square", (1080, 1080)), ("feed", (1080, 1350))):
        pg.click(f'[data-testid="creative-size-{k}"]'); pg.wait_for_function(loaded, timeout=60000)
        dims = pg.evaluate("() => [...document.querySelectorAll('[data-testid=\"creative-ads\"] img')].map(i => [i.naturalWidth, i.naturalHeight])")
        assert dims == [[w, h]] * 3, (k, dims)                                               # the size tab really changes the pictures
    over = pg.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
    assert over <= 2, f"sideways overflow with the set open: {over}px"
    base = f"{server.base}/api/assistant/creative-sets/{server.sid}"
    view = ctx.request.get(base).json()
    assert view["counts"] == {"ads": 3, "sizes": 3, "previews": 2, "carousel": 0, "thumbnail": 0}, view["counts"]
    for it in view["items"]:                                                                 # every picture download is a real PNG
        r = ctx.request.get(f"{base}/file/{it['file']}"); assert r.status == 200 and r.headers["content-type"] == "image/png"
        assert Image.open(io.BytesIO(r.body())).size == (it["w"], it["h"])
    from pptx import Presentation
    for d in view["docs"]:                                                                   # every PowerPoint and PDF opens and they match
        prs = Presentation(io.BytesIO(ctx.request.get(f"{base}/file/{d['pptx']}").body())); pdf = ctx.request.get(f"{base}/file/{d['pdf']}").body()
        assert pdf.startswith(b"%PDF-") and len(prs.slides) == pdf.count(b"/Type /Page ") == d["pages"]
    z = zipfile.ZipFile(io.BytesIO(ctx.request.get(f"{base}/file/{view['zip']}").body()))
    assert z.testzip() is None and len(z.namelist()) == len(view["items"]) + 2 * len(view["docs"])
    hrefs = pg.evaluate("() => [...document.querySelectorAll('[data-testid=\"creative-set\"] a[download]')].map(a => a.getAttribute('href'))")
    assert len(hrefs) >= 3 + 2 + 2 * len(view["docs"]) + 1 and all(h.startswith(f"/api/assistant/creative-sets/{server.sid}/file/") for h in hrefs)
    txt = pg.evaluate("() => document.body.innerText || ''")
    assert "3 ad designs in 3 sizes and 2 mockups" in txt and "3 designs, 2 mockups" in txt, txt[-900:]   # the counts are really shown
    assert not JUNK.search(txt), JUNK.search(txt).group(0)
    assert not BANNED.search(txt), BANNED.search(txt).group(0)
    assert not errs, errs[:3]
    shots = os.environ.get("DECK_SHOTS")
    if shots:
        Path(shots).mkdir(parents=True, exist_ok=True); pg.locator('[data-testid="creative-set"]').scroll_into_view_if_needed(); pg.screenshot(path=str(Path(shots) / f"creative_set_{size}.png"), full_page=True)
    ctx.close()


def test_another_member_and_a_visitor_get_nothing(server, browser):
    other = _ctx(browser, server, "desktop", server.members[1]); mine = _ctx(browser, server, "desktop", server.members[0])
    base = f"{server.base}/api/assistant/creative-sets/{server.sid}"
    name = mine.request.get(base).json()["items"][0]["file"]
    assert mine.request.get(f"{base}/file/{name}").status == 200
    assert other.request.get(base).status == 404 and other.request.get(f"{base}/file/{name}").status == 404 and other.request.get(f"{base}/file/everything.zip").status == 404
    assert other.request.get(f"{server.base}/api/assistant/creative-sets").json()["sets"] == []
    pg = other.new_page(); pg.goto(server.base + "/#/brand"); pg.wait_for_load_state("networkidle")
    assert pg.locator('[data-testid="creative-sets"]').count() == 0                         # their Brand kit page shows no set of someone else's
    assert other.request.delete(base, headers=server.write_headers(other)).status == 404
    anon = _ctx(browser, server, "desktop", None)
    assert anon.request.get(base).status == 401 and anon.request.get(f"{base}/file/{name}").status == 401
    assert mine.request.get(base).status == 200                                              # and it is still there for its owner
    for c in (other, mine, anon): c.close()
