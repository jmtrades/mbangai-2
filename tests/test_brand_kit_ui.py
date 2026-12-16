"""Upgrade round, phase A: the Brand kit page in a real browser, at desktop (1440x900) and iPhone (390x844) size.

The app's own server (temp data, AI off) and two freshly signed-up DEMO member workspaces. For each size: the page opens with no
error and no sideways overflow, a photo chosen in the file picker is saved and really loads as an image, a bad file shows the
server's plain reason, a typed colour is still there after a reload, and the text carries no junk or banned words. Then the
privacy check over real HTTP: the other member and a signed-out visitor cannot open the file's link."""
import io, os, re, subprocess, sys, time
from pathlib import Path
import httpx
import pytest

pytest.importorskip("playwright.sync_api")
from PIL import Image
from operator_ai import screens
from tests._ui_server import Server

ROOT = Path(__file__).resolve().parent.parent
SIZES = {"desktop": (1440, 900), "iphone": (390, 844)}
UA_IOS = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"
INVITE = "from operator_ai import buyer, db\ndb.init()\nprint(buyer.new_invite('brandkit', 7, 'brandkit'))\n"
JUNK = re.compile(r"\[object Object\]|\bundefined\b|\bNaN\b|(?<![\w'])None(?![\w'])|\*{2,}|Traceback")
BANNED = re.compile(r"(?<![A-Za-z])(claude|gpt(?:-?\d\w*)?|chatgpt|grok|anthropic|openai|xai|lessons?|modules?|cited|citations?|sops?|gohighlevel|highlevel|ghl|haynes)(?![A-Za-z])", re.I)


def _png(w, h, colour):
    b = io.BytesIO(); Image.new("RGB", (w, h), colour).save(b, "PNG"); return b.getvalue()


def _member(srv, n):
    r = subprocess.run([sys.executable, "-c", INVITE], cwd=ROOT, env=srv.env, capture_output=True, text=True, timeout=180)
    code = (r.stdout.strip().splitlines() or [""])[-1]
    assert code.startswith("OPAI-"), r.stderr[-600:]
    c = httpx.Client(base_url=srv.base, timeout=120, headers={"Origin": srv.base})
    s = c.post("/api/signup", json={"invite": code, "business": f"DEMO Fictional Brand Co {n}", "display": f"DEMO Member {n}",
                                    "username": f"brandcheck{n}x{int(time.time()) % 100000}", "password": "demo-brand-password-1", "accept_terms": True})
    assert s.status_code == 200, s.text[:300]
    tok = c.cookies.get(screens.SESSION_COOKIE)
    assert tok, "signup gave no session cookie"
    return tok


@pytest.fixture(scope="module")
def server():
    if not screens.CHROME: pytest.skip("no Chrome/Chromium on this machine")
    if not (ROOT / "web/dist/index.html").exists(): pytest.skip("web/dist not built (npm run build)")
    if "BrandKit" not in "".join(p.name for p in (ROOT / "web/dist/assets").glob("BrandKit-*.js")): pytest.skip("web/dist was built before the Brand kit page existed")
    s = Server(prefix="opai_brand_")
    try:
        s.members = [_member(s, 1), _member(s, 2)]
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
def test_brand_kit_page_upload_save_and_layout(server, browser, size, tmp_path):
    ctx = _ctx(browser, server, size, server.members[0]); pg = ctx.new_page(); errs = []
    pg.on("pageerror", lambda e: errs.append(f"pageerror: {str(e)[:200]}"))
    pg.on("console", lambda m: m.type == "error" and not m.text.startswith("Failed to load resource") and errs.append(f"console: {m.text[:200]}"))
    pg.goto(server.base + "/#/brand")
    pg.wait_for_selector('[data-testid="brand-target"]', timeout=60000)
    over = lambda: pg.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
    assert over() <= 2, f"sideways overflow on the empty page: {over()}px"
    assert pg.inner_text("h1").strip() == "Brand kit"
    saved = lambda: ctx.request.get(server.base + "/api/assistant/brand").json()["assets"]
    before = [a["name"] for a in saved()]
    # a real photo, chosen the way a phone does it: through the file picker
    photo = tmp_path / f"DEMO studio photo {size}.png"; photo.write_bytes(_png(900, 600, (190, 24, 93)))
    pg.select_option('[data-testid="brand-role"]', "photo")
    with pg.expect_response(lambda r: "/brand/assets" in r.url and r.request.method == "POST") as up:
        pg.set_input_files('[data-testid="brand-file"]', str(photo))
    assert up.value.status == 200, up.value.text()[:300]
    uploaded = pg.get_by_role("img", name=photo.name, exact=True)
    uploaded.scroll_into_view_if_needed(timeout=30000)
    uploaded.wait_for(state="visible", timeout=30000)
    assert uploaded.evaluate("async i => { await i.decode(); return i.complete && i.naturalWidth > 0; }")
    assert "Main photo" in pg.inner_text('[data-testid="brand-assets"]')
    names = [a["name"] for a in saved()]
    assert len(names) == len(before) + 1 and names.count(photo.name) == 1, names   # saved once, not twice
    accept = pg.get_attribute('[data-testid="brand-file"]', "accept")
    assert accept == "image/png,image/jpeg,image/webp"          # iPhone Safari converts library photos to JPG for this list
    # a file that is not an image: the server's reason is shown, nothing is added
    bad = tmp_path / "not-a-photo.png"; bad.write_bytes(b"this is text, not an image")
    with pg.expect_response(lambda r: "/brand/assets" in r.url and r.request.method == "POST") as up2:
        pg.set_input_files('[data-testid="brand-file"]', str(bad))
    assert up2.value.status == 400
    pg.wait_for_selector('[data-testid="brand-upload-errors"]', timeout=15000)
    assert "damaged or isn't really an image" in pg.inner_text('[data-testid="brand-upload-errors"]')
    assert [a["name"] for a in saved()] == names and pg.locator('[data-testid="brand-assets"] img').count() == len(names)
    # a colour and a niche typed by the member survive a reload
    box = pg.locator('[data-testid="brand-colour-accent"]').locator("xpath=following-sibling::input")
    box.fill("#be185d"); pg.fill('[data-testid="brand-niche"]', "DEMO pilates for new mums"); pg.select_option('[data-testid="brand-vibe"]', "luxury")
    with pg.expect_response(lambda r: r.url.endswith("/brand") and r.request.method == "PATCH") as sv:
        pg.click('[data-testid="brand-save"]')
    assert sv.value.status == 200, sv.value.text()[:300]
    pg.wait_for_selector('[data-testid="brand-note"]', timeout=15000)
    pg.reload(); pg.wait_for_selector('[data-testid="brand-assets"] img', timeout=60000)
    assert pg.input_value('[data-testid="brand-niche"]') == "DEMO pilates for new mums"
    assert pg.input_value('[data-testid="brand-colour-accent"]') == "#be185d" and pg.input_value('[data-testid="brand-vibe"]') == "luxury"
    assert over() <= 2, f"sideways overflow with files on the page: {over()}px"
    txt = pg.evaluate("() => document.body.innerText || ''")
    assert not JUNK.search(txt), JUNK.search(txt).group(0)
    assert not BANNED.search(txt), BANNED.search(txt).group(0)
    assert not errs, errs[:3]
    shots = os.environ.get("BRAND_SHOTS")                        # optional: keep the pictures for the report
    if shots: Path(shots).mkdir(parents=True, exist_ok=True); pg.screenshot(path=str(Path(shots) / f"brand_{size}.png"), full_page=True)
    ctx.close()


def test_another_member_and_a_signed_out_visitor_cannot_open_the_file(server, browser):
    mine = _ctx(browser, server, "desktop", server.members[0])
    kit = mine.request.get(server.base + "/api/assistant/brand").json()
    assert kit["assets"], "the upload test above should have left a file"
    url = server.base + kit["assets"][0]["url"]
    ok = mine.request.get(url)
    assert ok.status == 200 and ok.headers["content-type"].startswith("image/") and ok.headers.get("x-content-type-options") == "nosniff"
    other = _ctx(browser, server, "desktop", server.members[1])
    assert other.request.get(url).status == 404
    assert other.request.get(server.base + "/api/assistant/brand").json()["assets"] == []
    pg = other.new_page(); pg.goto(server.base + "/#/brand"); pg.wait_for_selector('[data-testid="brand-target"]', timeout=60000)   # hands this context its write token
    assert other.request.delete(url, headers=server.write_headers(other)).status == 404
    anon = _ctx(browser, server, "desktop", None)
    assert anon.request.get(url).status == 401
    assert mine.request.get(url).status == 200                  # still there
    for c in (mine, other, anon): c.close()
