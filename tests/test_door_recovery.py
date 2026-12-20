"""Public entry must recover from a missing bundle or an interrupted reply without a second write."""

import secrets

import pytest

pytest.importorskip("playwright.sync_api")
from tests.test_mobile_signin_cookie_notice import browser, server  # noqa: E402, F401


@pytest.fixture(params=[390, 1440])
def visitor(request, server, browser):
    ctx = browser.new_context(viewport={"width": request.param, "height": 880})
    try:
        page = ctx.new_page()
        page.set_default_timeout(20000)
        page.route("**/api/signup/mail", lambda r: r.fulfill(json={"ready": True, "google": False}))
        yield page, server.base
    finally:
        ctx.close()


def _signin(page, base):
    page.goto(base + "/#/signin")
    page.fill("#si-user", "DEMO visitor")
    page.fill("#si-pw", secrets.token_hex(16))
    return page.locator("form button[type=submit]")


def test_login_does_not_redirect_on_failure_and_does_not_expose_server_detail(visitor):
    page, base = visitor
    replies = iter(
        [
            (200, {"ok": False}),
            (200, {"info": "unknown"}),
            (502, {"detail": "INTERNAL_DEMO_TRACE"}),
            (401, {"detail": "Enter your 6-digit code"}),
        ]
    )

    def respond(route):
        status, body = next(replies)
        route.fulfill(status=status, json=body)

    page.route("**/api/auth/login", respond)
    submit = _signin(page, base)
    for _ in range(4):
        with page.expect_response("**/api/auth/login"):
            submit.click()
        page.locator("form [role=alert]").first.wait_for(timeout=6000)
        assert page.url == base + "/#/signin"
        assert page.input_value("#si-user") == "DEMO visitor"
        assert "INTERNAL_DEMO_TRACE" not in page.locator("body").inner_text()
        assert submit.is_enabled()
    page.locator("#si-code").wait_for()


def test_stalled_login_recovers_with_a_single_attempt(visitor):
    page, base = visitor
    pending = []
    page.route("**/api/auth/login", lambda r: pending.append(r))
    page.clock.install()
    submit = _signin(page, base)
    with page.expect_request("**/api/auth/login"):
        page.locator("form").evaluate("(el) => { el.requestSubmit(); el.requestSubmit() }")
    page.wait_for_function("document.querySelector('form button[type=submit]').disabled")
    page.clock.fast_forward(45000)
    alert = page.locator("form [role=alert]").first
    alert.wait_for(timeout=6000)
    assert "sign" in alert.inner_text().lower() and submit.is_enabled()
    assert page.input_value("#si-user") == "DEMO visitor"
    assert len(pending) == 1


def test_signup_waits_for_a_confirmed_result_and_preserves_real_delivery_errors(visitor):
    page, base = visitor
    replies = iter([{"status": "pending"}, {"ok": False, "retry": True, "message": "Please wait."}])
    page.route("**/api/signup/start", lambda r: r.fulfill(json=next(replies)))
    page.goto(base + "/#/signup")
    page.fill("#su-name", "DEMO Visitor")
    page.fill("#su-email", "visitor@example.test")
    form = page.get_by_test_id("signup-email")
    form.locator("input[type=checkbox]").check()
    submit = form.locator("button[type=submit]")
    submit.click()
    form.locator("[role=alert]").first.wait_for(timeout=6000)
    assert page.input_value("#su-name") == "DEMO Visitor"
    assert not page.get_by_test_id("check-mail").count()
    submit.click()
    page.get_by_test_id("check-mail").wait_for()
    assert "Try again in a minute" in page.get_by_test_id("check-mail").inner_text()


def test_missing_public_entry_has_a_manual_reload_without_automatic_navigation(visitor):
    page, base = visitor
    requests = []

    def missing(route):
        requests.append("miss")
        route.abort()

    page.clock.install()
    page.route("**/assets/door-*.js", missing)
    page.goto(base + "/#/signup")
    status = page.locator("#door-start")
    status.wait_for(timeout=6000)
    assert not page.locator("#root").is_visible()
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.clock.fast_forward(13000)
    assert len(requests) == 1
    page.unroute("**/assets/door-*.js", missing)
    status.get_by_role("button", name="Reload page").click()
    page.locator("#su-name").wait_for()
    assert not status.is_visible() and page.url == base + "/#/signup"


def test_mail_unavailable_points_to_recovery_without_claiming_delivery(visitor):
    page, base = visitor
    from operator_ai.signup_mail import MAIL_OFF

    assert "programme" not in MAIL_OFF.lower()
    page.route("**/api/auth/reset/start", lambda r: r.fulfill(status=503, json={"detail": MAIL_OFF}))
    page.goto(base + "/#/reset")
    page.fill("#rs-email", "visitor@example.test")
    form = page.get_by_test_id("reset-email")
    form.locator("button[type=submit]").click()
    alert = form.locator("[role=alert]")
    alert.wait_for()
    assert "recovery code" in alert.inner_text() and "sent" not in alert.inner_text().lower()
    assert page.input_value("#rs-email") == "visitor@example.test"
    assert not page.get_by_test_id("check-mail").count()
    form.get_by_role("button", name="Use a recovery or reset code instead").click()
    page.get_by_test_id("reset-code").wait_for()


def test_login_timeout_covers_stalled_json_after_headers(visitor):
    page, base = visitor
    # Hold the response body after a successful HTTP status. No request goes to an auth server.
    page.add_init_script("""(() => {
        const original = window.fetch;
        window.fetch = (url, options) => {
          if (url !== '/api/auth/login') return original(url, options);
          window.slowReads = (window.slowReads || 0) + 1;
          const stream = new ReadableStream({start(controller) {
            options.signal.addEventListener('abort', () => controller.error(new DOMException('aborted', 'AbortError')));
          }});
          return Promise.resolve(new Response(stream, {status:200}));
        };
    })()""")
    page.clock.install()
    submit = _signin(page, base)
    submit.click()
    page.wait_for_function("window.slowReads===1")
    page.clock.fast_forward(25000)
    page.locator("form [role=alert]").first.wait_for(timeout=6000)
    assert page.evaluate("window.slowReads") == 1
    assert page.input_value("#si-user") == "DEMO visitor"
    assert submit.is_enabled()
