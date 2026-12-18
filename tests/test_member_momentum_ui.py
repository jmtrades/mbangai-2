"""Upgrade round, phase F: the home panel in a real browser, at desktop (1440x900) and iPhone (390x844) size.

The app's own server (temp data, AI off) and freshly signed-up DEMO members. A brand-new member with an offer saved sees one first
win. A member who has been here for a few weeks sees where they left off, today's next steps with the reason, their goal, the days
they were here, a milestone (once), the weekly question and last week's recap; answering and dismissing work. Another member sees
none of it."""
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
INVITE = "from operator_ai import buyer, db\ndb.init()\nprint(buyer.new_invite('homepanel', 7, 'homepanel'))\n"
SEED = """
import sys, time
from operator_ai import agent, db, member_memory, tenancy, workers, member_onboard
user, mode = sys.argv[1], sys.argv[2]
DAY = 86400.0; now = time.time()
with tenancy.use(tenancy.login_tenant(user)):
    workers.put_profile(user, {"business_name": "DEMO Zorblax Pilates", "offer": "a 6-week pilates reset for new mums", "niche": "postnatal pilates", "goal_90d": "sign 20 new members"}, user)
    try:
        mine = member_onboard._mine(user); mine["done"] = now; mine["skipped"] = True; member_onboard._put_mine(user, mine, user)
    except Exception as e: print("ONB", repr(e)[:200])
    if mode == "regular":
        for d in (1, 7, 8, 9, 14, 21):
            db.x("INSERT INTO audit(ts,actor,action,target,detail) VALUES(?,?,?,?,?)", (now - d * DAY, user, "active_day", "user:1", ""))
        for text, key, d in (("Ad creative set: DEMO Pilates Reset", "creative_set:abc", 8), ("Brand kit saved (colours, fonts, logo, voice)", "brand_kit:me", 1)):
            mid = member_memory.save(user, "deliverable", text, "auto", None, key=key)
            db.x("UPDATE member_memory SET created=?, updated=? WHERE id=?", (now - d * DAY, now - d * DAY, mid))
        tid = agent.new_thread({"username": user, "role": "student"}, "DEMO webinar outline")
        db.x("UPDATE threads SET updated=? WHERE id=?", (now - 2 * DAY, tid))
    print("SEEDED", mode)
"""
JUNK = re.compile(r"\[object Object\]|\bundefined\b|\bNaN\b|(?<![\w'])None(?![\w'])|\*{2,}|Traceback")
BANNED = re.compile(r"(?<![A-Za-z])(claude|gpt(?:-?\d\w*)?|chatgpt|grok|anthropic|openai|xai|lessons?|modules?|cited|citations?|sops?|gohighlevel|highlevel|ghl|haynes)(?![A-Za-z])", re.I)
PUSHY = re.compile(r"don'?t (?:lose|break|miss)|last chance|hurry|running out|you(?:'ve| have)? missed|falling behind|act now|we miss you|limited time", re.I)


def _py(srv, code, *args):
    r = subprocess.run([sys.executable, "-c", code, *args], cwd=ROOT, env=srv.env, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr[-800:]
    return r.stdout

def _member(srv, n):
    code = (_py(srv, INVITE).strip().splitlines() or [""])[-1]
    assert code.startswith("OPAI-")
    un = f"homecheck{n}x{int(time.time()) % 100000}"
    c = httpx.Client(base_url=srv.base, timeout=120, headers={"Origin": srv.base})
    s = c.post("/api/signup", json={"invite": code, "business": f"DEMO Fictional Home Co {n}", "display": f"DEMO Member {n}", "username": un, "password": "demo-home-password-1", "accept_terms": True})
    assert s.status_code == 200, s.text[:300]
    tok = c.cookies.get(screens.SESSION_COOKIE)
    assert tok, "signup gave no session cookie"
    return un, tok


@pytest.fixture(scope="module")
def server():
    if not screens.CHROME: pytest.skip("no Chrome/Chromium on this machine")
    if not (ROOT / "web/dist/index.html").exists(): pytest.skip("web/dist not built (npm run build)")
    if "home-momentum" not in "".join(p.read_text(encoding="utf-8", errors="ignore") for p in (ROOT / "web/dist/assets").glob("*.js")): pytest.skip("web/dist was built before the home panel existed")
    s = Server(prefix="opai_home_")
    try:
        s.members = {}
        for name, mode in (("new", "new"), ("desktop", "regular"), ("iphone", "regular"), ("other", "none")):
            un, tok = _member(s, len(s.members) + 1); s.members[name] = tok
            if mode != "none": assert f"SEEDED {mode}" in _py(s, SEED, un, mode)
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

def _open(pg, server):
    pg.goto(f"{server.base}/#/agent")
    try:
        skip = pg.get_by_role("button", name="Skip for now"); skip.wait_for(timeout=4000); skip.click()
    except Exception: pass
    pg.wait_for_selector('[data-testid="home-momentum"]', timeout=60000)


def test_a_new_member_sees_one_first_win_written_from_their_offer(server, browser):
    ctx = _ctx(browser, server, "iphone", server.members["new"]); pg = ctx.new_page()
    _open(pg, server)
    fw = pg.locator('[data-testid="home-first-win"]')
    assert "first win" in fw.inner_text().lower() and "a 6-week pilates reset for new mums" in fw.inner_text()
    assert fw.locator("button").inner_text().strip() == "Make them now"
    assert pg.locator('[data-testid="home-milestone"]').count() == 0 and pg.locator('[data-testid="home-checkin"]').count() == 0 and pg.locator('[data-testid="home-recap"]').count() == 0
    assert pg.locator('[data-testid="home-week"] [data-on="1"]').count() == 1            # today
    shots = os.environ.get("DECK_SHOTS")
    if shots: Path(shots).mkdir(parents=True, exist_ok=True); pg.locator('[data-testid="home-momentum"]').scroll_into_view_if_needed(); pg.screenshot(path=str(Path(shots) / "home_first_win_iphone.png"), full_page=True)
    ctx.close()


@pytest.mark.parametrize("size", list(SIZES))
def test_a_returning_member_sees_their_own_next_steps_progress_and_week(server, browser, size):
    ctx = _ctx(browser, server, size, server.members[size]); pg = ctx.new_page(); errs = []
    pg.on("pageerror", lambda e: errs.append(f"pageerror: {str(e)[:200]}"))
    pg.on("console", lambda m: m.type == "error" and not m.text.startswith("Failed to load resource") and errs.append(f"console: {m.text[:200]}"))
    _open(pg, server)
    panel = pg.locator('[data-testid="home-momentum"]')
    assert pg.locator('[data-testid="home-first-win"]').count() == 0                      # they have made things: no first-win card
    # Keep every previous detail/interaction assertion, now also require a compact first view.
    assert not pg.locator('[data-testid="home-progress"]').is_visible()
    assert pg.locator('[data-testid="home-next"] li').count() == 1
    panel.locator("summary").filter(has_text="Recent work and progress").click()
    assert pg.locator('[data-testid="home-progress"]').is_visible()
    res = pg.locator('[data-testid="home-resume"]').inner_text()
    assert "DEMO webinar outline" in res and "2 days ago" in res and "Brand kit saved" in res and "made yesterday" in res
    nxt = pg.locator('[data-testid="home-next"] li')
    assert 1 <= nxt.count() <= 3
    first = nxt.first.inner_text()
    assert "Make ad creatives in your brand" in first and 'You made "Brand kit saved" yesterday.' in first       # the reason is what they did
    assert "sign 20 new members" in pg.locator('[data-testid="home-progress"]').inner_text() and "2 made so far" in pg.locator('[data-testid="home-progress"]').inner_text()
    assert pg.locator('[data-testid="home-week"] span[data-on]').count() == 7
    ms = pg.locator('[data-testid="home-milestone"]').inner_text()
    assert "First piece made" in ms and "Brand kit saved" in ms
    assert "last week" in pg.locator('[data-testid="home-recap"]').inner_text().lower() and "You were here on" in pg.locator('[data-testid="home-recap"]').inner_text()
    over = pg.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
    assert over <= 2, f"sideways overflow with the home panel: {over}px"
    box = panel.bounding_box(); assert box and box["x"] >= 0 and box["x"] + box["width"] <= SIZES[size][0] + 1, box
    txt = panel.inner_text()
    for rx in (JUNK, BANNED, PUSHY): assert not rx.search(txt), rx.search(txt).group(0)
    assert "Nothing is emailed or texted" in txt
    shots = os.environ.get("DECK_SHOTS")
    if shots: Path(shots).mkdir(parents=True, exist_ok=True); panel.scroll_into_view_if_needed(); pg.screenshot(path=str(Path(shots) / f"home_panel_{size}.png"), full_page=True)
    pg.locator('[data-testid="home-milestone"] button').click()                           # celebrated once...
    pg.wait_for_selector('[data-testid="home-milestone"]', state="detached", timeout=30000)
    pg.locator('[data-testid="home-checkin"] button', has_text="I'm stuck").click()        # the weekly question, one tap
    pg.wait_for_function("() => (document.querySelector('[data-testid=\"home-checkin\"]')?.innerText || '').includes(\"where you're stuck\")", timeout=30000)
    pg.wait_for_function("() => (document.querySelector('[data-testid=\"home-next\"] li')?.innerText || '').includes(\"Tell me where you're stuck\")", timeout=30000)
    n0 = pg.locator('[data-testid="home-next"] li').count()
    pg.locator('[data-testid="home-next"] li button[title="Not now"]').first.click()       # "not now" takes a step away without a fuss
    pg.wait_for_function("() => !(document.querySelector('[data-testid=\"home-next\"]')?.innerText || '').includes(\"Tell me where you're stuck\")", timeout=30000)
    assert pg.locator('[data-testid="home-next"] li').count() <= n0
    pg.reload(); pg.wait_for_selector('[data-testid="home-momentum"]', timeout=60000)      # ...and after coming back it is not celebrated again
    assert pg.locator('[data-testid="home-milestone"]').count() == 0 and pg.locator('[data-testid="home-checkin"]').count() == 0
    assert not errs, errs[:3]
    ctx.close()


def test_another_member_and_a_visitor_see_none_of_it(server, browser):
    other = _ctx(browser, server, "desktop", server.members["other"]); anon = _ctx(browser, server, "desktop", None)
    api = f"{server.base}/api/assistant/home"
    h = other.request.get(api).json()
    assert h["progress"]["made_total"] == 0 and h["resume"] is None and h["milestones"] == [] and "Pilates" not in other.request.get(api).text()
    assert anon.request.get(api).status == 401
    other.request.get(f"{server.base}/api/me")
    assert anon.request.post(f"{api}/checkin", data={"answer": "good"}).status in (401, 403)
    assert other.request.post(f"{api}/checkin", data={"answer": "nonsense"}, headers=server.write_headers(other)).status == 400
    for c in (other, anon): c.close()
