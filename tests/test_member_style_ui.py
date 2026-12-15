"""Upgrade round, phase D: the Memory page in a real browser, at desktop (1440x900) and iPhone (390x844) size.

The app's own server (temp data, AI off) and freshly signed-up DEMO members. A member opens Memory, adds "I hate emojis. Keep it
short." and sees the two writing rules it gives; the saved items are listed and can be deleted, and the rules go with them.
Another member sees none of it."""
import os, re, subprocess, sys, time
from pathlib import Path
import httpx
import pytest

pytest.importorskip("playwright.sync_api")
from operator_ai import screens
from tests._ui_server import Server

ROOT = Path(__file__).resolve().parent.parent
SIZES = {"desktop": (1440, 900), "iphone": (390, 844)}
UA_IOS = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"
INVITE = "from operator_ai import buyer, db\ndb.init()\nprint(buyer.new_invite('memorypage', 7, 'memorypage'))\n"
JUNK = re.compile(r"\[object Object\]|\bundefined\b|\bNaN\b|(?<![\w'])None(?![\w'])|\*{2,}|Traceback")
BANNED = re.compile(r"(?<![A-Za-z])(claude|gpt(?:-?\d\w*)?|chatgpt|grok|anthropic|openai|xai|lessons?|modules?|cited|citations?|sops?|gohighlevel|highlevel|ghl|haynes)(?![A-Za-z])", re.I)


def _member(srv, n):
    r = subprocess.run([sys.executable, "-c", INVITE], cwd=ROOT, env=srv.env, capture_output=True, text=True, timeout=120)
    code = (r.stdout.strip().splitlines() or [""])[-1]
    assert code.startswith("OPAI-"), r.stderr[-400:]
    un = f"memcheck{n}x{int(time.time()) % 100000}"
    c = httpx.Client(base_url=srv.base, timeout=120, headers={"Origin": srv.base})
    s = c.post("/api/signup", json={"invite": code, "business": f"DEMO Fictional Memory Co {n}", "display": f"DEMO Member {n}", "username": un, "password": "demo-memory-password-1", "accept_terms": True})
    assert s.status_code == 200, s.text[:300]
    tok = c.cookies.get(screens.SESSION_COOKIE)
    assert tok, "signup gave no session cookie"
    return tok


@pytest.fixture(scope="module")
def server():
    if not screens.CHROME: pytest.skip("no Chrome/Chromium on this machine")
    if not (ROOT / "web/dist/index.html").exists(): pytest.skip("web/dist not built (npm run build)")
    if "How I write for you" not in "".join(p.read_text(encoding="utf-8", errors="ignore") for p in (ROOT / "web/dist/assets").glob("*.js")): pytest.skip("web/dist was built before the Memory page existed")
    s = Server(prefix="opai_mem_")
    try:
        s.members = {"desktop": _member(s, 1), "iphone": _member(s, 2), "other": _member(s, 3)}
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
def test_a_member_adds_sees_and_deletes_what_is_remembered(server, browser, size):
    ctx = _ctx(browser, server, size, server.members[size]); pg = ctx.new_page(); errs = []
    pg.on("pageerror", lambda e: errs.append(f"pageerror: {str(e)[:200]}"))
    pg.on("console", lambda m: m.type == "error" and not m.text.startswith("Failed to load resource") and errs.append(f"console: {m.text[:200]}"))
    pg.on("dialog", lambda d: d.accept())
    pg.goto(f"{server.base}/#/memory")
    pg.wait_for_selector('[data-testid="memory-style-empty"]', timeout=60000)             # nothing said yet: no rules, and it says so
    pg.fill('[data-testid="memory-add-text"]', "I hate emojis. Keep it short.")
    pg.click('[data-testid="memory-add"]')
    pg.wait_for_selector('[data-testid="memory-style"] li', timeout=30000)
    rules = pg.locator('[data-testid="memory-style"] li span.font-medium').all_inner_texts()
    assert rules == ["No emojis", "Keep it short"], rules                                 # the rules it gives, in plain words
    pg.wait_for_function("() => (document.querySelector('[data-testid=\"memory-manager\"]')?.innerText || '').includes('I hate emojis. Keep it short.')", timeout=30000)
    api = f"{server.base}/api/assistant/agent/memory"
    assert [x["text"] for x in ctx.request.get(f"{api}/style").json()["rules"]] == ["No emojis", "Keep it short"]
    over = pg.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
    assert over <= 2, f"sideways overflow on the Memory page: {over}px"
    txt = pg.evaluate("() => document.body.innerText || ''")
    assert not JUNK.search(txt), JUNK.search(txt).group(0)
    assert not BANNED.search(txt), BANNED.search(txt).group(0)
    shots = os.environ.get("DECK_SHOTS")
    if shots: Path(shots).mkdir(parents=True, exist_ok=True); pg.screenshot(path=str(Path(shots) / f"memory_{size}.png"), full_page=True)
    pg.click('[data-testid="memory-manager"] button[aria-label="Delete memory"]')         # delete the saved item...
    pg.wait_for_selector('[data-testid="memory-style-empty"]', timeout=30000)             # ...and the rules it gave are gone
    assert ctx.request.get(f"{api}/style").json()["rules"] == []
    assert not any("emoji" in x["text"].lower() for x in ctx.request.get(f"{api}/all").json()["items"])
    assert not errs, errs[:3]
    ctx.close()


def test_another_member_and_a_visitor_see_none_of_it(server, browser):
    mine = _ctx(browser, server, "desktop", server.members["desktop"]); other = _ctx(browser, server, "desktop", server.members["other"])
    api = f"{server.base}/api/assistant/agent/memory"
    for c in (mine, other): c.request.get(f"{server.base}/api/me")                          # a signed-in read first, as the app does, for the write token
    r = mine.request.post(f"{api}/item", data={"kind": "preference", "text": "Never use exclamation marks"}, headers=server.write_headers(mine))
    assert r.status == 200, r.text()[:200]
    mid = r.json()["item"]["id"]
    assert [x["text"] for x in mine.request.get(f"{api}/style").json()["rules"]] == ["No exclamation marks"]
    assert other.request.get(f"{api}/style").json()["rules"] == []
    assert not any("exclamation" in x["text"] for x in other.request.get(f"{api}/all").json()["items"])
    assert other.request.delete(f"{api}/{mid}", headers=server.write_headers(other)).status == 404     # cannot delete someone else's
    assert other.request.patch(f"{api}/{mid}", data={"text": "x y z"}, headers=server.write_headers(other)).status == 404
    anon = _ctx(browser, server, "desktop", None)
    assert anon.request.get(f"{api}/style").status == 401 and anon.request.get(f"{api}/all").status == 401
    assert [x["text"] for x in mine.request.get(f"{api}/style").json()["rules"]] == ["No exclamation marks"]   # still there for its owner
    for c in (mine, other, anon): c.close()
