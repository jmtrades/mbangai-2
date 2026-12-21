"""Signed-in local Chromium tests. No paid service, send or external workspace."""

from pathlib import Path
import re

import pytest
from playwright.sync_api import sync_playwright, expect
from operator_ai import screens
from tests._ui_server import Server
from tests.test_enterprise_operator import COACH, HOOK, ROI
from tests.test_member_momentum_ui import _ctx, BANNED


@pytest.fixture(scope="module")
def student():
    service = Server(prefix="DEMO_member_ui_")
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                executable_path=screens.CHROME,
                headless=True,
                args=screens.chrome_quiet(offline_proxy=True),
            )
            try:
                yield service, browser, service.session("student")
            finally:
                browser.close()
    finally:
        service.close()


@pytest.mark.parametrize("size", ["desktop", "iphone"])
def test_student_conversation_and_projection(student, size, tmp_path):
    server, browser, session = student
    ctx = _ctx(browser, server, size, session)
    errors = []
    try:
        assert (
            ctx.request.get(server.base + "/api/me").json()["user"]["role"] == "student"
        )
        for key, text, result in (
            ("coach", COACH, "342.86"),
            ("hook", HOOK, "setter sequence"),
            ("roi", ROI, "Revenue calculator"),
        ):
            pg = ctx.new_page()
            pg.on("pageerror", lambda exc: errors.append(type(exc).__name__))
            pg.goto(server.base + "/#/agent")
            field = pg.get_by_role("textbox", name="Message", exact=True)
            field.wait_for(timeout=35000)
            if key == "hook":
                pg.get_by_role("button", name="Switch to light mode").first.click()
            field.fill(text)
            with pg.expect_response(
                lambda r: r.url.endswith("/api/assistant/agent/threads")
                and r.request.method == "POST",
                timeout=30000,
            ) as created:
                field.press("Enter")
            assert created.value.status == 200
            expect(pg.locator("body")).to_contain_text(
                re.compile(re.escape(result), re.I), timeout=55000
            )
            assert not BANNED.search(pg.locator("body").inner_text())
            assert pg.evaluate("document.documentElement.scrollWidth <= innerWidth")
            pg.screenshot(path=str(Path(tmp_path) / f"{size}-{key}.png"))
            if key == "coach":
                expect(pg.locator(".agent-prose ol li")).to_have_count(3)
            if key == "roi":
                expect(pg.get_by_test_id("site-publish")).to_be_visible()
                expect(pg.get_by_test_id("site-share")).to_have_count(0)
                expect(pg.get_by_test_id("site-copy")).to_have_count(0)
                expect(pg.get_by_test_id("site-live")).to_contain_text(
                    "private preview"
                )
                expect(
                    pg.get_by_role("button", name=re.compile("Form entries"))
                ).to_have_count(0)
                expect(
                    pg.get_by_role("link", name="Preview calculator", exact=True)
                ).to_be_visible()
                data = created.value.json()
                api = f"/api/assistant/agent/threads/{data['id']}/messages/{data['message_id']}"
                doc = ctx.request.get(server.base + api).json()
                target = re.search(r"/s/[a-z0-9]+/app", doc["text"])[0]
                response = pg.goto(server.base + target)
                assert response.status == 200
                policy = response.headers["content-security-policy"]
                assert "script-src 'nonce-" in policy and "connect-src 'none'" in policy
                assert (
                    "Peak Ledger Coaching" in pg.locator("body").inner_text()
                    or "PEAK LEDGER COACHING" in pg.locator("body").inner_text()
                )
                for name, amount in (
                    ("current", "10000"),
                    ("fee", "2000"),
                    ("wins", "2"),
                ):
                    pg.locator("#i_" + name).fill(amount)
                assert [pg.locator(f"#o{i}").inner_text() for i in range(3)] == [
                    "$24,000",
                    "$60,000",
                    "$84,000",
                ]
                assert pg.locator("svg rect").count() == 6
                assert (
                    pg.locator("svg rect").last.get_attribute("data-amount")
                    == "$24,000"
                )
                assert pg.evaluate("document.documentElement.scrollWidth <= innerWidth")
                pg.screenshot(
                    path=str(Path(tmp_path) / f"{size}-calculator.png"), full_page=True
                )
                pg.locator("#model").select_option("monthly")
                assert pg.locator("#o0").inner_text() == "$84,000"
                assert pg.locator("#o2").inner_text() == "$144,000"
                pg.locator("#month").focus()
                pg.keyboard.press("Home")
                assert pg.locator("#amount").inner_text() == "$4,000"
                pg.keyboard.press("ArrowRight")
                assert pg.locator("#amount").inner_text() == "$12,000"
                pg.locator("#i_fee").fill("0.01")
                assert pg.locator("#o0").inner_text() == "$0.42"
                pg.locator("#i_wins").fill("2.2")
                assert pg.locator("#o0").inner_text() == "—"
                pg.locator("#reset").click()
                assert pg.locator("#o0").inner_text() == "$0"
                assert pg.locator("#model").input_value() == "once"
                assert pg.locator("#empty").is_visible()
                assert pg.locator("#month").is_disabled()
                pg.locator("#i_wins").fill("-2")
                assert pg.locator("#o0").inner_text() == "—"
                assert pg.locator("[role=alert]").inner_text()
            pg.close()
        assert not errors
    finally:
        ctx.close()


@pytest.mark.parametrize("size", ["desktop", "iphone"])
def test_rapid_enter_only_posts_once_and_allows_next_turn(student, size):
    """Both events can arrive before React commits the disabled state."""
    server, browser, session = student
    ctx = _ctx(browser, server, size, session)
    try:
        page = ctx.new_page()
        sends = []
        endpoint = re.compile(r"/api/assistant/agent/threads(?:/\d+/messages)?$")
        page.on(
            "request",
            lambda req: sends.append(req.url.split("/")[-1])
            if req.method == "POST" and endpoint.search(req.url)
            else None,
        )
        page.goto(server.base + "/#/agent")
        field = page.get_by_role("textbox", name="Message", exact=True)
        for prompt, expected, calls in (
            (COACH, "342.86", ["threads"]),
            (HOOK, "setter sequence", ["threads", "messages"]),
        ):
            expect(field).to_be_enabled(timeout=35000)
            field.fill(prompt)
            # Streaming replies may already include the expected text while
            # the composer is still in Stop mode. Wait for the send control.
            expect(page.get_by_role("button", name="Send", exact=True)).to_be_enabled(
                timeout=35000
            )
            field.evaluate(
                """el => {
                    const keys = {key:'Enter', code:'Enter', bubbles:true, cancelable:true};
                    el.dispatchEvent(new KeyboardEvent('keydown', keys));
                    el.dispatchEvent(new KeyboardEvent('keydown', keys));
                }"""
            )
            expect(page.locator(".agent-prose").last).to_contain_text(
                re.compile(re.escape(expected), re.I), timeout=55000
            )
            assert sends == calls
    finally:
        ctx.close()


def test_member_can_search_during_load_recover_and_filter_rules_without_writing(
    student,
):
    from tests.test_member_momentum_ui import _member, _py, SEED

    server, browser, _ = student
    username, token = _member(server, 19)
    assert "SEEDED regular" in _py(server, SEED, username, "regular")
    ctx = _ctx(browser, server, "iphone", token)
    try:
        page = ctx.new_page()
        writes, errors, held = [], [], []
        page.on("pageerror", lambda error: errors.append(type(error).__name__))

        def observe(request):
            if request.method != "GET" and any(
                path in request.url
                for path in ("/api/office/rules", "/api/owner/connections")
            ):
                writes.append(request.method)

        def hold_once(route):
            if not held:
                held.append(route)
            else:
                route.continue_()

        page.on("request", observe)
        page.route("**/api/owner/connections", hold_once)
        page.goto(server.base + "/#/connections", wait_until="domcontentloaded")
        search = page.get_by_role("textbox", name="Search connectors")
        search.fill("CRM", timeout=25000)
        expect(search).to_be_focused()
        expect(page.get_by_test_id("conn-search-empty")).to_have_count(0)
        expect(page.get_by_test_id("conn-ghl")).to_have_count(0)
        assert held
        held[0].fulfill(status=500, json={"detail": "Could not load your tools."})
        retry = page.get_by_role("alert").get_by_role("button", name="Try again")
        retry.click(timeout=12000)
        expect(page.get_by_test_id("conn-ghl")).to_be_visible(timeout=18000)
        expect(search).to_have_value("CRM")
        expect(page.get_by_test_id("conn-stripe")).to_have_count(0)
        page.goto(server.base + "/#/rules")
        page.get_by_role("button", name="Find a tool").click(timeout=25000)
        field = page.get_by_role("searchbox", name="Filter tools")
        expect(field).to_be_focused()
        rows = page.locator("main table tbody tr")
        expect(rows.first).to_be_visible(timeout=20000)
        count = rows.count()
        assert count > 10
        field.fill("CRM")
        crm = page.get_by_role("combobox", name="Rule for Your CRM", exact=True)
        expect(crm).to_be_enabled()
        expect(rows.filter(has=crm)).to_contain_text("booking appointments")
        expect(rows.filter(has=crm)).to_contain_text("sending messages")
        heading = page.get_by_test_id("simple-shell").locator("header p").first
        expect(heading).to_have_text("Approval rules")
        assert heading.evaluate(
            "e => e.scrollWidth <= e.clientWidth && e.scrollHeight <= e.clientHeight + 1"
        )
        field.fill("DEMO-no-such-tool")
        expect(rows).to_have_count(0)
        expect(page.get_by_text("No tools match.", exact=False)).to_be_visible()
        field.fill("")
        expect(rows).to_have_count(count)
        for width in (320, 390, 768, 1440):
            page.set_viewport_size({"width": width, "height": 844})
            # The native button name includes both the visible account initial and Menu.
            expect(page.get_by_test_id("simple-menu").first).to_have_accessible_name(
                re.compile(r".+Menu", re.I)
            )
            # The overflow wrapper protects unusually wide content. The normal rule list
            # must still fit at every breakpoint without scrolling inside the card.
            assert rows.first.evaluate(
                """row => { const table = row.closest('table'), wrapper = table.parentElement;
                  return table.scrollWidth <= table.clientWidth + 1 &&
                         wrapper.scrollWidth <= wrapper.clientWidth + 1; }"""
            )
            controls = rows.get_by_role("combobox")
            expect(controls.first).to_be_enabled()
            assert controls.count() == count
            assert controls.evaluate_all(
                """items => items.every(item => {
                  const rect = item.getBoundingClientRect();
                  return rect.left >= 0 && rect.right <= innerWidth && rect.height >= 43;
                })"""
            )
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors and not writes
    finally:
        ctx.close()


@pytest.mark.parametrize("size", ["iphone", "desktop"])
def test_rules_failure_keeps_stop_and_filter_available(student, size):
    from tests.test_member_momentum_ui import _member, _py, SEED

    server, browser, _ = student
    username, token = _member(server, 23 if size == "iphone" else 24)
    assert "SEEDED regular" in _py(server, SEED, username, "regular")
    ctx = _ctx(browser, server, size, token)
    try:
        page = ctx.new_page()
        errors, writes, reads = [], [], []
        page.on("pageerror", lambda err: errors.append(type(err).__name__))

        def observe(request):
            if "/api/office/" in request.url or "/autonomy" in request.url:
                (reads if request.method == "GET" else writes).append(
                    request.url.split("?")[0].split("/")[-1]
                )

        page.on("request", observe)
        page.route(
            "**/api/office/rules",
            lambda route: route.fulfill(status=503, json={"detail": "Rules temporarily unavailable."}),
            times=1,
        )
        page.goto(server.base + "/#/rules", wait_until="domcontentloaded")
        retry = page.get_by_role("alert").get_by_role("button", name="Try again")
        expect(retry).to_be_visible(timeout=15000)
        field = page.get_by_role("searchbox", name="Filter tools")
        field.fill("CRM")
        stop = page.get_by_role("button", name="Stop everything now")
        expect(stop).to_be_enabled(timeout=10000)
        assert "automation" not in reads
        expect(page.get_by_label("Monthly ad-spend cap", exact=False)).to_have_count(0)
        retry.click()
        expect(page.get_by_role("combobox", name="Rule for Your CRM", exact=True)).to_be_enabled(timeout=15000)
        expect(field).to_have_value("CRM")
        controls = page.get_by_role("button", name="Limits and tools", exact=True)
        controls.click()
        expect(controls).to_have_attribute("aria-expanded", "true")
        expect(page.get_by_label("Monthly ad-spend cap", exact=False)).to_be_visible()
        controls.click()
        panel = page.get_by_role("button", name="Internal tasks and approvals")
        panel.click()
        expect(page.get_by_test_id("automation-settings").get_by_role("radio").first).to_be_visible(timeout=12000)
        assert reads.count("automation") == 1
        panel.click()
        expect(stop).to_be_enabled()
        assert not errors and not writes
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    finally:
        ctx.close()


@pytest.mark.parametrize("size,action", [("iphone", "rule"), ("desktop", "pause")])
def test_lost_write_response_requires_checking_saved_state(student, size, action):
    """The server commits one change but the reply never reaches the browser."""
    from tests.test_member_momentum_ui import _member, _py, SEED

    server, browser, _ = student
    username, token = _member(server, 25 if action == "rule" else 26)
    assert "SEEDED regular" in _py(server, SEED, username, "regular")
    ctx = _ctx(browser, server, size, token)
    try:
        page = ctx.new_page()
        page.goto(server.base + "/#/rules", wait_until="domcontentloaded")
        writes = []

        def lose_response(route):
            if route.request.method not in ("PUT", "POST"):
                route.continue_()
                return
            writes.append(route.request.method)
            if len(writes) == 1:
                response = route.fetch(max_redirects=0)
                assert response.status == 200
            if action == "rule":
                route.abort("connectionreset")
            else:
                route.fulfill(status=502, content_type="text/html", body="Bad Gateway")

        field = page.get_by_role("combobox", name="Rule for Your CRM", exact=True)
        if action == "rule":
            page.route("**/api/office/rules/*", lose_response)
            expect(field).to_be_enabled(timeout=15000)
            field.select_option("block")
            message = "We couldn't reach the server to confirm your change."
        else:
            page.route("**/autonomy/kill", lose_response)
            page.get_by_role("button", name="Stop everything now").click(timeout=15000)
            message = "We couldn't confirm the change."
        notice = page.get_by_role("alert").filter(has_text=message)
        expect(notice).to_contain_text("Refresh to check", timeout=12000)
        expect(notice).not_to_contain_text("nothing was saved", ignore_case=True)
        page.reload(wait_until="domcontentloaded")
        if action == "rule":
            expect(field).to_have_value("block", timeout=15000)
        else:
            expect(page.get_by_role("button", name="Resume", exact=True)).to_be_enabled(timeout=15000)
        assert writes == (["PUT"] if action == "rule" else ["POST"])
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    finally:
        ctx.close()


@pytest.mark.parametrize("size", ["desktop", "iphone"])
def test_settings_does_not_repeat_denied_approval_read_on_mount(student, size):
    from tests.test_member_momentum_ui import _member, _py, SEED

    service, browser, _ = student
    user, token = _member(service, 81 if size == "iphone" else 82)
    assert "SEEDED regular" in _py(service, SEED, user, "regular")
    ctx = _ctx(browser, service, size, token)
    try:
        page = ctx.new_page()
        calls = []

        def denied(route):
            calls.append(route.request.method)
            route.fulfill(status=403, json={"detail": "Access denied for this test."})

        page.route("**/api/assistant/autonomy", denied)
        page.goto(service.base + "/#/settings", wait_until="domcontentloaded")
        expect(page.get_by_text("Choose when a lead needs attention", exact=False).first).to_be_visible(timeout=60000)
        expect(page.get_by_text("Try again", exact=True).first).to_be_visible(timeout=30000)
        assert calls == ["GET"]
        expect(page.get_by_text("Automatic actions", exact=True)).to_have_count(0)
        expect(page.get_by_role("button", name="Save setup", exact=True)).to_have_count(0)
    finally:
        ctx.close()


@pytest.fixture(scope="module")
def preference_member(student):
    """Read-only cases share a signup, with a fresh browser context per case.

    The module otherwise makes eleven signups against the same deployment
    and correctly hits the ten-per-hour limit before the last assertion.
    """
    from tests.test_member_momentum_ui import _member, _py, SEED

    service, _, _ = student
    user, token = _member(service, 83)
    assert "SEEDED regular" in _py(service, SEED, user, "regular")
    return token


@pytest.mark.parametrize("size", ["desktop", "iphone"])
@pytest.mark.parametrize("denied", [False, True], ids=["deadline", "forbidden"])
def test_preferences_retry_only_a_read_deadline(student, size, denied, preference_member):
    service, browser, _ = student
    token = preference_member
    ctx = _ctx(browser, service, size, token)
    try:
        page = ctx.new_page()
        calls = []
        pending = []

        def preferences(route):
            calls.append(route.request.method)
            if denied:
                route.fulfill(status=403, json={"detail": "Access denied for this test."})
            elif len(calls) == 1:
                # Leave the read unanswered until the browser deadline aborts it.
                # Returning without sleeping also lets the sibling card finish.
                pending.append(route)
            else:
                route.continue_()

        page.route("**/api/settings", preferences)
        page.goto(service.base + "/#/settings", wait_until="domcontentloaded")
        expect(page.get_by_text("Automatic actions", exact=True)).to_be_visible(timeout=60000)
        form = page.get_by_role("textbox", name="Brand name", exact=True)
        retry = page.get_by_text("Try again", exact=True)
        if denied:
            expect(retry.first).to_be_visible(timeout=30000)
            page.wait_for_timeout(1800)
            expect(form).to_have_count(0)
            assert calls == ["GET"]
        else:
            expect(form).to_be_visible(timeout=45000)
            expect(retry).to_have_count(0)
            assert calls == ["GET", "GET"]
        expect(page.get_by_text("Automatic actions", exact=True)).to_have_count(1)
    finally:
        ctx.close()


@pytest.mark.parametrize("size,status", [("iphone", None), ("desktop", 403), ("desktop", 500)],
                         ids=["elapsed", "forbidden", "server-error"])
def test_connections_recovers_only_a_slow_list_read(student, preference_member, size, status):
    """Keep the current search when a stalled first read is cancelled. Never retry a denied read."""
    service, browser, _ = student
    ctx = _ctx(browser, service, size, preference_member)
    try:
        page = ctx.new_page()
        calls, held, writes = [], [], []

        def read(route):
            calls.append(route.request.method)
            if status is not None:
                route.fulfill(status=status, json={"detail": "Request refused for this test."})
            elif len(calls) == 1:
                held.append(route)
            else:
                route.continue_()

        def observe(req):
            if "/api/owner/connections" in req.url and req.method != "GET":
                writes.append(req.method)

        page.on("request", observe)
        page.route("**/api/owner/connections", read)
        page.goto(service.base + "/#/connections", wait_until="domcontentloaded")
        field = page.get_by_role("textbox", name="Search connectors")
        retry = page.get_by_role("alert").get_by_role("button", name="Try again")
        card = page.get_by_test_id("conn-ghl")
        # A 403 deliberately removes owner controls. The initial test assumed it
        # shared the recoverable error card. Keep that assertion for a 500 and
        # additionally prove a denial exposes neither search nor a retry.
        if status == 403:
            alert = page.get_by_role("alert")
            expect(alert).to_have_text("Connections are for the workspace owner.", timeout=30000)
            page.wait_for_timeout(1800)
            expect(field).to_have_count(0)
            expect(retry).to_have_count(0)
            expect(card).to_have_count(0)
            expect(page.get_by_test_id("connections")).to_have_count(0)
            assert calls == ["GET"] and writes == []
            return
        field.fill("CRM", timeout=30000)
        if status == 500:
            expect(retry).to_be_visible(timeout=20000)
            page.wait_for_timeout(1800)
            expect(card).to_have_count(0)
            assert calls == ["GET"]
        else:
            expect(card).to_be_visible(timeout=45000)
            expect(retry).to_have_count(0)
            assert len(held) == 1 and calls == ["GET", "GET"]
            expect(page.get_by_test_id("conn-stripe")).to_have_count(0)
        expect(field).to_have_value("CRM")
        assert writes == []
    finally:
        ctx.close()


@pytest.mark.parametrize("size", ["iphone", "desktop"])
def test_settings_retry_preserves_stop_and_tool_filter_selections(student, preference_member, size):
    service, browser, _ = student
    ctx = _ctx(browser, service, size, preference_member)
    try:
        page = ctx.new_page()
        page.set_default_timeout(30000)
        reads, edits, errors = [], [], []
        page.on("pageerror", lambda error: errors.append(type(error).__name__))

        def load_limits(route):
            if route.request.method != "GET":
                edits.append(route.request.method)
                route.abort()
                return
            reads.append("limits")
            response = route.fetch()
            if reads.count("limits") == 1:
                route.fulfill(response=response, json={**response.json(), "limits": None})
            else:
                route.fulfill(response=response)

        def load_tools(route):
            reads.append("tools")
            if reads.count("tools") == 1:
                route.fulfill(status=503, json={"detail": "Please try again."})
            else:
                route.continue_()

        page.route("**/api/assistant/autonomy", load_limits)
        page.route("**/api/office/rules?choices_only=1", load_tools)
        page.goto(service.base + "/#/settings", wait_until="domcontentloaded")
        stop = page.get_by_role("button", name="Stop everything now", exact=True)
        save = page.get_by_role("button", name="Save setup", exact=True)
        expect(stop).to_be_enabled(timeout=60000)
        expect(save).to_be_disabled()
        page.get_by_role("button", name="Retry limits", exact=True).click()
        retry = page.get_by_role("button", name="Retry tools", exact=True)
        expect(retry).to_be_enabled(timeout=30000)
        expect(save).to_be_disabled()
        retry.click()
        find = page.get_by_role("searchbox", name="Find a practice tool")
        expect(find).to_be_visible(timeout=30000)
        first = page.locator("#autonomy input[type=checkbox]").first
        value = first.is_checked()
        first.click()
        find.fill("DEMO-no-search-results")
        page.get_by_role("button", name="Clear search", exact=True).click()
        assert first.is_checked() != value
        expect(save).to_be_enabled()
        expect(stop).to_be_enabled()
        expect(page.get_by_text("Privacy & data", exact=True).first).to_be_visible(timeout=30000)
        assert reads.count("tools") == reads.count("limits") == 2
        assert not edits and not errors
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    finally:
        ctx.close()


@pytest.mark.parametrize("size", ["desktop", "iphone"])
def test_installed_workspace_recovers_without_replaying_member_content(student, preference_member, size):
    """Use the built app on loopback, including a real Chromium service worker."""
    service, browser, _ = student
    ctx = _ctx(browser, service, size, preference_member)
    try:
        page = ctx.new_page()
        page.set_default_timeout(45000)
        page.goto(service.base + "/#/settings", wait_until="domcontentloaded")
        page.evaluate("""async () => {
          const old = await caches.open('coach-shell-v2');
          await old.put('/preview/', new Response('DEMO old session'));
          await caches.open('unrelated');
        }""")
        page.goto(service.base + "/preview/#/settings", wait_until="domcontentloaded")
        # Listen to the browser directly. Polling by evaluating a string can
        # trip the member document's strict script policy on a cold start.
        assert page.evaluate("""() => new Promise(resolve => {
          const sw = navigator.serviceWorker;
          if (sw.controller) return resolve(true);
          const timer = setTimeout(() => resolve(false), 30000);
          sw.addEventListener("controllerchange", () => {
            clearTimeout(timer);
            resolve(!!sw.controller);
          }, { once: true });
        })""")
        assert page.evaluate("async () => (await caches.keys()).includes('unrelated')")
        assert not page.evaluate("async () => (await caches.keys()).includes('coach-shell-v2')")
        search = page.get_by_role("searchbox", name="Find a practice tool")
        show = page.get_by_role("button", name=re.compile(r"^Show all \d+ practice tools$"))
        expect(show).to_be_visible(timeout=30000)
        checkboxes = page.locator("#autonomy label:has(input[type=checkbox])")
        before = checkboxes.count()
        show.click()
        assert checkboxes.count() > before
        controls = page.get_by_role("button", name="Show fewer tools", exact=True)
        group = page.locator('[id="' + controls.get_attribute("aria-controls") + '"]')
        last = group.locator("label").last
        label = last.inner_text().strip()
        last.click()
        controls.click()
        selected = group.get_by_role("checkbox", name=label, exact=True)
        expect(selected).to_be_checked()
        search.fill(label)
        expect(selected).to_be_checked()
        search.fill("")
        expect(selected).to_be_checked()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

        private = page.locator('script[src^="/preview/assets/app-"]').get_attribute("src")
        assert page.evaluate("async p => (await fetch(p)).status", private) == 200
        assert page.evaluate("""async p => {
          const c = await caches.open('coach-shell-v3');
          return !(await c.match(p)) && !(await c.match('/preview/'));
        }""", private)
        ctx.clear_cookies()
        assert page.evaluate("async p => (await fetch(p)).status", private) == 404
        ctx.set_offline(True)
        offline = page.goto(service.base + "/preview/offline", wait_until="domcontentloaded")
        assert offline.status == 503 and offline.from_service_worker
        expect(page.get_by_role("heading", name="We couldn’t open your workspace")).to_be_visible()
        assert "DEMO" not in page.locator("body").inner_text()
        ctx.set_offline(False)
        page.get_by_role("link", name="Open workspace").click()
        expect(page.locator('script[src^="/preview/assets/door-"]')).to_have_count(1)
        expect(page.locator('script[src^="/preview/assets/app-"]')).to_have_count(0)
    finally:
        ctx.close()
