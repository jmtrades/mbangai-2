"""Mobile sign-in fix (8 Dec). On phones the cookie notice ("We only use one essential cookie...") was a fixed box over the bottom of
the screen and sat on top of Sign in, "Create your account" and "Email me a link" until OK was tapped, so a first-time visitor's tap
landed on the notice and nothing happened.

Real browser, the app's own server, first visit (empty localStorage, so the notice is showing), at iPhone SE, iPhone 13 and Pixel 7
sizes. Each main control is scrolled to the BOTTOM edge of the screen (where a fixed notice would sit), must be the top element at
its own centre, and is then tapped with a raw touchscreen tap at that point (no Playwright auto-scrolling or retrying):
  - tapping Sign in must fire POST /api/auth/login
  - tapping "Email me a link" must fire POST /api/signup/start
Also: the sign-up button is on screen at 390x664 without scrolling, the notice only takes taps on OK and its link, and in-app
browsers (Instagram, Facebook, TikTok) get "Open in Safari/Chrome to use Google sign-in" next to the Google button."""
import json
from pathlib import Path
import pytest

pytest.importorskip("playwright.sync_api")
from operator_ai import screens
from tests._ui_server import Server

ROOT = Path(__file__).resolve().parent.parent
DEVICES = {"iphone_se": (375, 667), "iphone_13": (390, 844), "pixel_7": (412, 915)}
UA_IOS = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"
UA_ANDROID = "Mozilla/5.0 (Linux; Android 14; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36"
IN_APP = {
    "instagram": UA_IOS.replace("Version/17.5 Mobile/15E148 Safari/604.1", "Mobile/15E148 Instagram 331.0.0.29.90 (iPhone14,5; iOS 17_5; en_GB; scale=3.00; 1170x2532)"),
    "facebook": UA_IOS.replace("Version/17.5 Mobile/15E148 Safari/604.1", "Mobile/15E148 [FBAN/FBIOS;FBAV/465.0.0.38.109;FBBV/600000000;FBDV/iPhone14,5;FBMD/iPhone;FBSN/iOS;FBSV/17.5;FBLC/en_GB]"),
    "tiktok": UA_ANDROID.replace("Mobile Safari/537.36", "Mobile Safari/537.36 trill_340000 BytedanceWebview/d8a21c6 TikTok/34.0.0"),
}
NOTICE = '[role="region"][aria-label="Cookies"]'
# scroll the control to the bottom edge of the screen (the worst place: where a fixed notice sits) and report what is on top of it.
# Two frames after the scroll: a tap during the layout that follows a sign-in error misses the button and the next screen never opens.
PROBE = """(el) => new Promise((resolve) => { el.scrollIntoView({block: 'end', inline: 'nearest'});
  requestAnimationFrame(() => requestAnimationFrame(() => {
    const r = el.getBoundingClientRect();
    const x = r.left + r.width / 2, y = r.top + r.height / 2; const top = document.elementFromPoint(x, y);
    resolve({x, y, top: r.top, bottom: r.bottom, vh: window.innerHeight, hit: !!top && (top === el || el.contains(top)),
            on_top: top ? (top.getAttribute('data-testid') || top.getAttribute('aria-label') || top.tagName) + ': ' + (top.textContent || '').slice(0, 60) : 'nothing'});
  })); })"""


@pytest.fixture(scope="module")
def server():
    if not screens.CHROME: pytest.skip("no Chrome/Chromium on this machine")
    if not (ROOT / "web/dist/door.html").exists() and not (ROOT / "web/dist/index.html").exists(): pytest.skip("web/dist not built (npm run build)")
    s = Server(prefix="opai_mob_")
    yield s
    s.close()


@pytest.fixture(scope="module")
def browser(server):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=screens.CHROME, headless=True, args=screens.chrome_quiet(offline_proxy=True))
        yield b
        b.close()


def _page(browser, server, size, ua=UA_IOS, route="signin", google=False):
    """A first visit: a brand new browser context (no cookies, empty localStorage), phone size, touch."""
    ctx = browser.new_context(viewport={"width": size[0], "height": size[1]}, device_scale_factor=2, is_mobile=True, has_touch=True, user_agent=ua)
    pg = ctx.new_page()
    if google:   # the Google button only shows when the server has a Google client id; say it has one (nothing is sent to Google)
        pg.route("**/api/signup/mail", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps({"ready": True, "google": True})))
    pg.goto(f"{server.base}/#/{route}")
    pg.wait_for_selector(NOTICE, state="visible", timeout=30000)      # the notice IS showing: this is the state that used to block taps
    assert pg.evaluate("() => localStorage.getItem('cookie_notice_ok')") is None
    return ctx, pg


def _tap(pg, selector):
    """Raw touchscreen tap at the control's centre after scrolling it to the bottom edge. No auto-wait, no re-scroll, no retry."""
    el = pg.locator(selector).first
    el.wait_for(state="visible", timeout=15000)
    at = el.evaluate(PROBE)
    assert at["hit"], f"{selector} is covered at its centre by [{at['on_top']}] with the cookie notice showing ({at})"
    assert 0 <= at["top"] and at["bottom"] <= at["vh"] + 1, at
    pg.touchscreen.tap(at["x"], at["y"])


def _overlap(pg, selector):
    return pg.evaluate("""([a, b]) => { const A = document.querySelector(a).getBoundingClientRect(), el = document.querySelector(b);
        el.scrollIntoView({block: 'end'}); const B = el.getBoundingClientRect(), N = document.querySelector(a).getBoundingClientRect();
        return !(N.right <= B.left || N.left >= B.right || N.bottom <= B.top || N.top >= B.bottom); }""", [NOTICE, selector])


def test_highlevel_signin_resumes_only_the_fixed_connection_after_mfa(server, browser):
    ctx, pg = _page(browser, server, DEVICES["iphone_13"], google=True)
    try:
        pg.goto(server.base + "/oauth/crm/start?area=ghl_full&next=//example.invalid")
        pg.get_by_test_id("crm-signin").wait_for()
        google = pg.get_by_test_id("google-signin").locator("a").first
        assert google.get_attribute("href") == "/api/auth/google/start?intent=signin-crm"
        pg.route("**/api/auth/login", lambda r: r.fulfill(json={"ok": True}) if r.request.post_data_json.get("code") == "123456"
                 else r.fulfill(status=401, json={"detail": "Enter your 6-digit code"}))
        target = server.base + "/oauth/crm/start?area=ghl_full"
        pg.route(target, lambda r: r.fulfill(content_type="text/plain", body="Resumed"))
        pg.fill("#si-user", "test-owner")
        pg.fill("#si-pw", "test-only")
        button = pg.locator('form[aria-label="Sign in"] button[type="submit"]')
        button.click()
        pg.fill("#si-code", "123456")
        button.click()
        pg.wait_for_url(target)
        assert pg.locator("body").inner_text().strip() == "Resumed"
    finally:
        ctx.close()


@pytest.mark.timeout(300)
@pytest.mark.parametrize("device", list(DEVICES))
def test_sign_in_tap_fires_login_with_the_notice_showing(server, browser, device):
    ctx, pg = _page(browser, server, DEVICES[device], ua=UA_ANDROID if device == "pixel_7" else UA_IOS)
    try:
        submit = 'form[aria-label="Sign in"] button[type="submit"]'
        pg.fill("#si-user", "first.visit@example.test"); pg.fill("#si-pw", "not-a-real-password-1")
        assert not _overlap(pg, submit), "the cookie notice overlaps the Sign in button"
        # Wait for the 401 to land before the next tap. Tapping "Create your account" while the form is still
        # re-rendering the error drops the navigation, and the signup field never appears.
        with pg.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/api/auth/login"), timeout=20000) as resp:
            _tap(pg, submit)
        assert resp.value.status == 401, resp.value.status
        sent = resp.value.request.post_data_json
        assert sent["username"] == "first.visit@example.test", sent
        assert pg.locator(NOTICE).is_visible()        # the tap went to Sign in, not to the notice: it is still there, untouched
        # "Create your account" under the form is reachable the same way and opens sign-up
        _tap(pg, 'form[aria-label="Sign in"] button:has-text("Create your account")')
        pg.wait_for_selector('[data-testid="signup-email"]', timeout=30000)
    finally:
        ctx.close()


@pytest.mark.timeout(300)
@pytest.mark.parametrize("device", list(DEVICES))
def test_email_me_a_link_tap_fires_signup_start_with_the_notice_showing(server, browser, device):
    ctx, pg = _page(browser, server, DEVICES[device], ua=UA_ANDROID if device == "pixel_7" else UA_IOS, route="signup")
    try:
        submit = '[data-testid="signup-email"] button[type="submit"]'
        pg.fill("#su-name", "Pat Example"); pg.fill("#su-email", f"pat.{device}@example.test")
        pg.locator('[data-testid="signup-email"] input[type="checkbox"]').check()
        assert pg.locator(submit).inner_text().strip() == "Email me a link"
        assert not _overlap(pg, submit), "the cookie notice overlaps the Email me a link button"
        with pg.expect_request(lambda r: r.method == "POST" and r.url.endswith("/api/signup/start"), timeout=15000) as req:
            _tap(pg, submit)
        sent = req.value.post_data_json
        assert sent["email"] == f"pat.{device}@example.test" and sent["display"] == "Pat Example" and sent["accept_terms"] is True, sent
    finally:
        ctx.close()


@pytest.mark.timeout(300)
def test_sign_up_button_is_on_screen_at_390x664_without_scrolling(server, browser):
    ctx, pg = _page(browser, server, (390, 664), route="signup")
    try:
        btn = pg.locator('[data-testid="signup-email"] button[type="submit"]')
        btn.wait_for(state="visible", timeout=15000)
        at = btn.evaluate("""(el) => { const r = el.getBoundingClientRect(); const x = r.left + r.width / 2, y = r.top + r.height / 2;
            const top = document.elementFromPoint(x, y); return {y: window.scrollY, top: r.top, bottom: r.bottom, vh: window.innerHeight, x, cy: y,
            hit: !!top && (top === el || el.contains(top))}; }""")
        assert at["y"] == 0, at                                           # nothing was scrolled
        assert at["top"] >= 0 and at["bottom"] <= at["vh"], at            # the whole button is on the 390x664 screen
        assert at["hit"], at                                              # and nothing (the notice included) is on top of it
        pg.fill("#su-name", "Sam Small"); pg.fill("#su-email", "sam.small@example.test")
        pg.locator('[data-testid="signup-email"] input[type="checkbox"]').check()
        at = btn.evaluate("(el) => { const r = el.getBoundingClientRect(); return {x: r.left + r.width / 2, y: r.top + r.height / 2}; }")
        with pg.expect_request(lambda r: r.method == "POST" and r.url.endswith("/api/signup/start"), timeout=15000):
            pg.touchscreen.tap(at["x"], at["y"])
    finally:
        ctx.close()


@pytest.mark.timeout(300)
@pytest.mark.parametrize("route,submit", [("signin", 'form[aria-label="Sign in"] button[type="submit"]'), ("signup", '[data-testid="signup-email"] button[type="submit"]'),
                                          ("join", 'form[aria-label="Join your team"] button[type="submit"]')])
def test_notice_never_overlaps_the_main_button_and_only_ok_and_the_link_take_taps(server, browser, route, submit):
    for size in DEVICES.values():
        ctx, pg = _page(browser, server, size, route=route)
        try:
            pg.wait_for_selector(submit, timeout=15000)
            assert not _overlap(pg, submit), (route, size)
            at = pg.locator(submit).evaluate(PROBE)
            assert at["hit"], (route, size, at)
            pe = pg.evaluate("""(sel) => { const n = document.querySelector(sel); const cs = (e) => getComputedStyle(e).pointerEvents;
                return {bar: cs(n), ok: cs(n.querySelector('button')), link: cs(n.querySelector('a')), text: cs(n.querySelector('p')),
                        pos: getComputedStyle(n).position, h: n.getBoundingClientRect().height, vh: window.innerHeight}; }""", NOTICE)
            assert pe["bar"] == "none" and pe["text"] == "none" and pe["ok"] == "auto" and pe["link"] == "auto", pe
            assert pe["pos"] != "fixed", pe                       # below sm on these views it sits in the page flow, under the form
            assert pe["h"] <= 0.25 * pe["vh"] and pe["h"] <= 96, pe   # a thin bar
            # the main button clears the notice: there is room under the form, so the two never touch even at the page end
            gap = pg.evaluate("""([a, b]) => { window.scrollTo(0, document.body.scrollHeight);
                return document.querySelector(a).getBoundingClientRect().top - document.querySelector(b).getBoundingClientRect().bottom; }""", [NOTICE, submit])
            assert gap >= 8, (route, size, gap)
            pg.locator(NOTICE + " button").tap()                 # OK still works and is remembered
            pg.wait_for_selector(NOTICE, state="detached", timeout=10000)
            assert pg.evaluate("() => localStorage.getItem('cookie_notice_ok')") == "1"
        finally:
            ctx.close()


@pytest.mark.timeout(300)
def test_landing_notice_is_a_thin_bar_that_lets_taps_through(server, browser):
    ctx, pg = _page(browser, server, DEVICES["iphone_13"], route="")
    try:
        pe = pg.evaluate("""(sel) => { const n = document.querySelector(sel); const r = n.getBoundingClientRect();
            return {bar: getComputedStyle(n).pointerEvents, ok: getComputedStyle(n.querySelector('button')).pointerEvents, h: r.height, vh: window.innerHeight}; }""", NOTICE)
        assert pe["bar"] == "none" and pe["ok"] == "auto" and pe["h"] <= 96 and pe["h"] <= 0.25 * pe["vh"], pe
    finally:
        ctx.close()


@pytest.mark.timeout(300)
@pytest.mark.parametrize("app", list(IN_APP))
@pytest.mark.parametrize("route", ["signin", "signup"])
def test_in_app_browsers_are_told_to_open_safari_or_chrome_for_google(server, browser, app, route):
    ctx, pg = _page(browser, server, DEVICES["iphone_13"], ua=IN_APP[app], route=route, google=True)
    try:
        pg.wait_for_selector('[data-testid="google-signin"]', timeout=15000)
        note = pg.locator('[data-testid="google-inapp"]')
        note.wait_for(state="visible", timeout=10000)
        assert "Open in Safari/Chrome to use Google sign-in" in note.inner_text()
        box, g = note.bounding_box(), pg.locator('[data-testid="google-signin"] a[href^="/api/auth/google/start"]').bounding_box()
        assert 0 <= box["y"] - (g["y"] + g["height"]) <= 24, (box, g)      # right under the Google button
    finally:
        ctx.close()


@pytest.mark.timeout(300)
def test_ordinary_phone_browsers_get_no_in_app_note(server, browser):
    for ua in (UA_IOS, UA_ANDROID):
        ctx, pg = _page(browser, server, DEVICES["iphone_13"], ua=ua, google=True)
        try:
            pg.wait_for_selector('[data-testid="google-signin"]', timeout=15000)
            pg.wait_for_timeout(300)
            assert pg.locator('[data-testid="google-inapp"]').count() == 0
        finally:
            ctx.close()


@pytest.mark.parametrize("google", [False, True])
def test_public_pages_fit_narrow_phones(server, browser, google):
    ctx, pg = _page(browser, server, (320, 720), route="", google=google)
    try:
        if google:
            pg.wait_for_selector("#hero-cta[href^='/api/auth/google/start']")
        for route, marker in [("", "#hero-cta"), ("signup", "#su-name"), ("signin", "#si-user"),
                              ("request", "#wl-name"), ("reset", "#rs-email"), ("join", "#nu-name")]:
            if route:
                pg.goto(f"{server.base}/#/{route}")
            pg.locator(marker).wait_for()
            if google and route in ("signup", "signin"):
                pg.get_by_test_id("google-signin").wait_for()
            pg.evaluate("document.fonts.ready.then(() => true)")
            for width in (320, 360, 375, 380, 390, 412):
                pg.set_viewport_size({"width": width, "height": 720})
                layout = pg.evaluate("""() => [document.documentElement.scrollWidth,
                    Math.ceil(document.querySelector('header nav').getBoundingClientRect().right)]""")
                assert max(layout) <= width, (route, width, layout)
            if not route:
                pg.locator('main a[href="#how"]').first.focus()
                pg.keyboard.press("Enter")
                pg.wait_for_selector("#how:focus")
    finally:
        ctx.close()


@pytest.mark.parametrize("button, target", [("Create your account", "#su-name"),
                                            ("Reset your password", "#rs-email"), ("Sign in", "#si-user")])
def test_incomplete_email_link_can_be_left(server, browser, button, target):
    pg = browser.new_page()
    try:
        pg.goto(server.base + "/?source=email&token=incomplete")
        pg.get_by_test_id("verify-missing").wait_for()
        pg.get_by_role("button", name=button, exact=True).click()
        pg.locator(target).wait_for()
        assert "token=" not in pg.url and "source=email" in pg.url
        pg.reload()
        pg.locator(target).wait_for()
    finally:
        pg.close()


def test_waitlist_requires_confirmation_and_keeps_details_on_retry(server, browser):
    pg = browser.new_page()
    try:
        replies = iter(["<html>Loading</html>", '{"ok":false}', '{"ok":true}'])
        pg.route("**/api/signup/request", lambda r: r.fulfill(status=200, body=next(replies)))
        pg.goto(server.base + "/#/request")
        pg.fill("#wl-name", "Test")
        pg.fill("#wl-email", "test@example.com")
        submit = pg.locator("form button[type=submit]")
        for _ in range(2):
            with pg.expect_response("**/api/signup/request"):
                submit.click()
            pg.locator("form[aria-busy=false] [role=alert]").wait_for()
            assert pg.input_value("#wl-email") == "test@example.com"
        submit.click()
        pg.get_by_text("You're on the list.", exact=False).wait_for()
    finally:
        pg.close()


def test_signup_uses_one_status_request_and_notice_stays_on_its_screen(server, browser):
    pg = browser.new_page()
    try:
        requests = []

        def mail(route):
            requests.append(route.request.url)
            route.fulfill(json={"google": True, "ready": False, "message": "Test mail unavailable"})

        pg.route("**/api/signup/mail", mail)
        pg.goto(server.base + "/#/signup")
        pg.get_by_test_id("google-signin").wait_for()
        pg.get_by_text("Test mail unavailable").wait_for()
        assert len(requests) == 1
        pg.goto(server.base + "/#/request")
        pg.locator("#wl-name").wait_for()
        assert "Test mail unavailable" not in pg.locator("main").inner_text()
    finally:
        pg.close()
