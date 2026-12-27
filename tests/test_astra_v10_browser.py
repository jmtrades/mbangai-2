"""Local built client interaction contracts. Network fixtures only simulate timing and availability."""
import pytest
from playwright.sync_api import sync_playwright, expect

from operator_ai import screens
from tests._ui_server import Server


@pytest.fixture(scope="module")
def app():
    server = Server()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=screens.CHROME,
                                         args=screens.chrome_quiet(offline_proxy=True))
            try:
                yield server.base, browser, server.session("owner")
            finally:
                browser.close()
    finally:
        server.close()


@pytest.fixture(params=[(1440, 940), (390, 844)])
def page(app, request):
    base, browser, session = app
    width, height = request.param
    context = browser.new_context(base_url=base, viewport={"width": width, "height": height})
    context.add_cookies([{"name": screens.SESSION_COOKIE, "value": session, "url": base}])
    tab = context.new_page()
    tab.set_default_timeout(30000)
    errors = []
    tab.on("response", lambda r: r.status >= 500 and errors.append(r.status))
    tab.on("pageerror", lambda e: errors.append("uncaught"))
    tab.on("console", lambda msg: msg.type == "error" and errors.append("console"))
    try:
        yield tab
        assert not errors
    finally:
        context.close()


def _enable_prefill_view(route):
    # Only the rendered UI switches modes. All backend data remains DEMO.
    response = route.fetch()
    data = response.json()
    data["user"]["demo"] = False
    route.fulfill(response=response, json=data)


@pytest.mark.parametrize("view,field", [("ads", "Brief"), ("webinar", "Webinar title")])
def test_delayed_prefill(page, view, field):
    page.route("**/api/me", _enable_prefill_view)
    waiting = []
    page.route("**/api/prefill/*", lambda route: waiting.append(route))
    page.goto("/#/"+view)
    control = page.get_by_label(field, exact=True)
    control.fill("DEMO typed text")
    assert waiting
    with page.expect_response("**/api/prefill/*"):
        waiting[0].fulfill(json={"brief": "DEMO late", "fields": {"title": "DEMO late", "registrants": 123},
                                 "label": "DEMO late"})
    if view == "webinar":
        expect(page.get_by_label("Registered so far")).to_have_value("123")
    else:
        page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
    expect(control).to_have_value("DEMO typed text")


def test_clipboard_feedback(page):
    page.add_init_script("""Object.defineProperty(navigator, "clipboard", {
        value: {writeText: async () => { if (!window.permitCopy) throw Error("denied"); }}})""")
    page.route("**/api/minis", lambda r: r.fulfill(json={"minis": [
        {"slug": "demo-hooks-abcd", "id": 1, "name": "DEMO Hooks", "topics": ["hooks"],
         "status": "preview", "stats": {"sessions": 0, "questions": 0, "leads": 0}, "embed": "DEMO"}
    ]}))
    page.goto("/#/console")
    page.get_by_text("Lead magnets", exact=True).first.click()
    page.get_by_role("button", name="Copy", exact=True).click()
    page.get_by_role("button", name="Select and copy", exact=True).click()
    page.evaluate("window.permitCopy = true")
    page.get_by_role("button", name="Select and copy", exact=True).click()
    expect(page.get_by_role("button", name="Copied", exact=True)).to_be_visible()
