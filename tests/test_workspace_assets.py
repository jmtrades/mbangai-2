"""Member assets stay private even when the bundle is already compressed in memory."""
import asyncio
import errno
import gzip
import re

import pytest
from fastapi.testclient import TestClient
from playwright.sync_api import expect
from starlette.requests import Request
from starlette.responses import FileResponse

from operator_ai import storage_guard, web_assets
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_enterprise_ui import preference_member, student  # noqa: F401
from tests.test_member_momentum_ui import _ctx


def _get(**headers):
    return Request({
        "type": "http", "method": "GET", "path": "/preview/assets/",
        "headers": [(name.encode(), value.encode()) for name, value in headers.items()],
    })


def test_reused_bytes_have_fresh_privacy_headers_and_invalidate_on_replace(tmp_path):
    path = tmp_path / "chunk-BbC_d-Z8.js"
    path.write_bytes(b"abc" * 4000)
    req = _get(**{"accept-encoding": "br, gzip"})
    private = {"Cache-Control": "private", "Vary": "Cookie"}
    a = web_assets.bundle_response(path, req, private)
    assert gzip.decompress(a.body) == path.read_bytes()
    assert a.headers["content-encoding"] == "gzip"
    assert int(a.headers["content-length"]) == len(a.body)
    assert set(a.headers["vary"].split(", ")) == {"Cookie", "Accept-Encoding"}
    hits = web_assets._gzip.cache_info().hits
    b = web_assets.bundle_response(path, req, {"Cache-Control": "public"})
    assert web_assets._gzip.cache_info().hits == hits + 1
    assert b.headers["vary"] == "Accept-Encoding"
    assert b.headers["cache-control"] == "public" and a.headers["cache-control"] == "private"
    replacement = tmp_path / "new"
    replacement.write_bytes(b"xyz" * 4000)
    replacement.replace(path)
    c = web_assets.bundle_response(path, req, private)
    assert gzip.decompress(c.body) == path.read_bytes() and c.body != a.body


@pytest.mark.parametrize("headers", [
    {}, {"accept-encoding": "br, gzip;q=0"}, {"accept-encoding": "gzip", "range": "bytes=0-2"},
    {"accept-encoding": "gzip", "if-none-match": '"v1"'},
])
def test_other_encodings_ranges_and_conditions_use_file_response(tmp_path, headers):
    path = tmp_path / "styles-ZX8H23V2.css"
    path.write_bytes(b"abc" * 4000)
    assert isinstance(web_assets.bundle_response(path, _get(**headers), {}), FileResponse)


def test_html_and_unversioned_assets_never_enter_byte_cache(tmp_path):
    for name in ("index-ABCDEFGH.html", "config.js", "sw.js", "data-12345678.json"):
        path = tmp_path / name
        path.write_bytes(b"abc" * 4000)
        result = web_assets.bundle_response(path, _get(**{"accept-encoding": "gzip"}), {})
        assert isinstance(result, FileResponse)


def test_cached_workspace_bundle_does_not_bypass_sign_out(app):
    signed_in, _ = owner(app)
    url = re.search(r'src="(/preview/assets/app-[^"]+\.js)"', signed_in.get("/").text)[1]
    req = {"accept-encoding": "gzip"}
    protected = signed_in.get(url, headers=req)
    assert protected.status_code == 200
    assert protected.headers["content-encoding"] == "gzip"
    assert "private" in protected.headers["cache-control"]
    assert {"cookie", "accept-encoding"} <= {v.lower().strip() for v in protected.headers["vary"].split(",")}
    assert TestClient(app).get(url, headers=req).status_code == 404
    assert signed_in.post("/api/auth/logout").is_success
    assert signed_in.get(url, headers=req).status_code == 404


@pytest.mark.parametrize("started", [False, True])
def test_disk_exhaustion_never_starts_a_second_response(started):
    events = []

    async def fail(scope, receive, send):
        if started:
            await send({"type": "http.response.start", "status": 200, "headers": []})
        raise OSError(errno.ENOSPC, "No space left on device")

    async def capture(event):
        events.append(event)

    call = storage_guard._StorageGuard(fail)({"type": "http", "method": "GET", "path": "/"}, None, capture)
    if started:
        with pytest.raises(OSError):
            asyncio.run(call)
    else:
        asyncio.run(call)
    assert [m["status"] for m in events if m["type"] == "http.response.start"] == [200 if started else 507]


@pytest.mark.parametrize("size", ["desktop", "iphone"])
def test_settings_save_only_confirms_the_submitted_values(student, preference_member, size):
    """Separate DEMO server from the read-only preference tests. No outside requests."""
    service, browser, _ = student
    ctx = _ctx(browser, service, size, preference_member)
    try:
        page = ctx.new_page()
        page.set_default_timeout(45000)
        writes, held, errors = [], [], []
        page.on("pageerror", lambda exc: errors.append(type(exc).__name__))
        original = ctx.request.get(service.base + "/api/settings").json()
        updated = "DEMO Island " + size

        def intercept(route):
            if route.request.method == "GET":
                route.continue_()
                return
            writes.append(route.request.post_data_json)
            if len(writes) == 1:
                held.append(route)
            elif len(writes) == 2:
                # An HTTP success carrying the old settings is not confirmation.
                route.fulfill(status=200, json=original)
            else:
                route.continue_()

        page.route("**/api/settings", intercept)
        page.goto(service.base + "/#/settings", wait_until="domcontentloaded")
        panel = page.get_by_role("region", name="Business preferences")
        brand = panel.get_by_role("textbox", name="Brand name", exact=True)
        save = panel.get_by_role("button", name="Save 1 change", exact=True)
        discard = panel.get_by_role("button", name="Discard", exact=True)
        expect(brand).to_have_value(original["brand"], timeout=45000)
        expect(page.get_by_text("No changes", exact=True)).to_have_count(0)
        expect(save).to_have_count(0)
        tools = page.get_by_role("searchbox", name="Find a practice tool")
        expect(tools).to_be_visible(timeout=30000)
        practice = page.locator("#autonomy input[type=checkbox]").first
        practice.check()
        expect(save).to_have_count(0)
        expect(page.get_by_role("button", name="Save setup", exact=True)).to_be_enabled()
        brand.fill(updated)
        with page.expect_request(lambda r: r.url.endswith("/api/settings") and r.method == "POST"):
            save.evaluate("button => { button.click(); button.click(); }")
        expect(brand).to_be_disabled()
        expect(discard).to_be_disabled()
        expect(page.get_by_role("button", name="Stop everything now", exact=True)).to_be_enabled()
        assert len(held) == len(writes) == 1
        held.pop().fulfill(status=422, json={"detail": "Please check the business name."})
        expect(panel.get_by_role("alert")).to_be_visible()
        expect(brand).to_have_value(updated)
        expect(discard).to_be_enabled()
        discard.click()
        expect(brand).to_have_value(original["brand"])
        expect(panel.get_by_role("alert")).to_have_count(0)
        brand.fill(updated)
        save.click()
        expect(panel.get_by_text("We couldn't confirm the saved settings.", exact=False)).to_be_visible()
        expect(brand).to_have_value(updated)
        expect(panel.get_by_role("status")).to_have_count(0)
        save.click()
        expect(panel.get_by_text("Saved 1 change.", exact=False)).to_be_visible(timeout=15000)
        expect(save).to_have_count(0)
        expect(practice).to_be_checked()
        assert writes == [{"brand": updated}] * 3
        assert ctx.request.get(service.base + "/api/settings").json()["brand"] == updated
        page.reload(wait_until="domcontentloaded")
        expect(brand).to_have_value(updated, timeout=45000)
        expect(practice).not_to_be_checked(timeout=30000)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors
    finally:
        ctx.close()


@pytest.mark.parametrize("size", ["desktop", "iphone"])
@pytest.mark.parametrize("member", [False, True], ids=["landing", "workspace"])
def test_missing_build_file_allows_a_manual_reload_without_replaying_an_action(
    student, preference_member, size, member
):
    service, browser, _ = student
    ctx = _ctx(browser, service, size, preference_member if member else None)
    try:
        page = ctx.new_page()
        page.set_default_timeout(40000)
        requests, writes = [], []

        def unavailable(route):
            requests.append("bundle")
            route.fulfill(status=503, body="temporarily unavailable", headers={"Cache-Control": "no-store"})

        def record(req):
            if req.method not in ("GET", "HEAD", "OPTIONS"):
                writes.append(req.method)

        script = "**/assets/app-*.js" if member else "**/assets/door-*.js"
        page.on("request", record)
        page.clock.install()
        page.route(script, unavailable)
        url = service.base + ("/#/settings" if member else "/")
        page.goto(url)
        retry = page.get_by_role("button", name="Reload workspace" if member else "Reload page", exact=True)
        expect(retry).not_to_be_visible()
        page.clock.fast_forward(12000)
        expect(retry).to_be_visible()
        assert requests == ["bundle"] and not writes
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if not member:
            expect(page.locator("#everything")).to_be_visible()
        page.unroute(script, unavailable)
        retry.click()
        if member:
            expect(page.get_by_role("heading", name="Settings", exact=True).first).to_be_visible(timeout=45000)
            expect(page.get_by_text("Automatic actions", exact=True)).to_be_visible(timeout=45000)
        else:
            expect(page.locator('html[data-door-ready="1"]')).to_have_count(1, timeout=30000)
            finder = page.locator("#everything input[type=search]")
            finder.fill("ugc")
            expect(page.locator("#everything")).to_contain_text("1 feature")
        expect(retry).not_to_be_visible()
        assert page.url == url
    finally:
        ctx.close()


@pytest.mark.parametrize("size", ["iphone", "desktop"])
@pytest.mark.parametrize("fault", ["late", "unavailable", "lost-stop"])
def test_owner_can_stop_before_limits_load(student, size, fault):
    """Delay the initial policy read, never the real stop. Check the workspace after a double tap."""
    from tests.test_member_momentum_ui import _member, _py, SEED

    service, browser, _ = student
    user, token = _member(service, 96 if size == "iphone" else 97)
    assert "SEEDED regular" in _py(service, SEED, user, "regular")
    ctx = _ctx(browser, service, size, token)
    path = "/api/assistant/autonomy"
    try:
        page = ctx.new_page()
        page.set_default_timeout(30000)
        reads, writes, held, errors = [], [], [], []
        page.on("pageerror", lambda error: errors.append(type(error).__name__))

        def limits(route):
            reads.append(route.request.method)
            if len(reads) == 1 and fault == "late":
                held.append(route)
            elif fault == "unavailable" or (fault == "lost-stop" and len(reads) == 1):
                route.fulfill(status=503, json={"detail": "Please try again."})
            else:
                route.continue_()

        def pause(route):
            writes.append(route.request.method)
            response = route.fetch()
            assert response.ok and response.json()["paused"] is True
            if fault == "lost-stop":
                route.fulfill(status=502, content_type="text/html", body="Bad Gateway")
            else:
                route.fulfill(response=response)

        before = ctx.request.get(service.base + path).json()
        assert before["paused"] is False
        page.route("**" + path, limits)
        page.route("**" + path + "/kill", pause)
        page.goto(service.base + "/#/settings", wait_until="domcontentloaded")
        panel = page.locator("#autonomy")
        stop = panel.get_by_role("button", name="Stop everything now", exact=True)
        resume = panel.get_by_role("button", name="Resume", exact=True)
        check = panel.get_by_role("button", name="Retry limits", exact=True)
        if fault != "late":
            expect(check).to_be_enabled(timeout=30000)
        expect(stop).to_be_enabled(timeout=30000)
        expect(resume).to_have_count(0)
        expect(panel.get_by_text("Practice only", exact=True)).to_have_count(0)
        assert reads == ["GET"]
        stop.evaluate("button => { button.click(); button.click(); }")
        if fault == "lost-stop":
            expect(panel.get_by_role("alert")).to_contain_text("Refresh to check", timeout=15000)
            expect(resume).to_have_count(0)
            expect(panel.get_by_text("Paused", exact=True)).to_have_count(0)
            assert reads == ["GET"]
            check.click()
        if fault == "unavailable":
            expect(resume).to_be_disabled(timeout=15000)
            expect(check).to_be_enabled(timeout=15000)
            expect(panel.get_by_role("button", name="Save setup")).to_be_disabled()
        else:
            expect(resume).to_be_enabled(timeout=30000)
        if fault == "late":
            # A cancelled request may still have a pre-stop snapshot in transit.
            held.pop().fulfill(json=before)
            page.wait_for_timeout(200)
            expect(resume).to_be_enabled()
        assert ctx.request.get(service.base + path).json()["paused"] is True
        assert writes == ["POST"] and reads == ["GET", "GET"]
        assert not errors and page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    finally:
        ctx.close()


@pytest.mark.parametrize("size", ["iphone", "desktop"])
def test_stop_after_resume_is_a_new_decision(student, size):
    """Three intentional changes inside a single deduplication window must all take effect."""
    from tests.test_member_momentum_ui import _member, _py, SEED

    service, browser, _ = student
    user, token = _member(service, 98 if size == "iphone" else 99)
    assert "SEEDED regular" in _py(service, SEED, user, "regular")
    ctx = _ctx(browser, service, size, token)
    path = "/api/assistant/autonomy"
    try:
        page = ctx.new_page()
        page.set_default_timeout(30000)
        page.clock.set_fixed_time("2026-12-18T12:00:00Z")
        page.goto(service.base + "/#/settings/autonomy", wait_until="domcontentloaded")
        panel = page.locator("#autonomy")
        stop = panel.get_by_role("button", name="Stop everything now", exact=True)
        resume = panel.get_by_role("button", name="Resume", exact=True)
        save = panel.get_by_role("button", name="Save setup", exact=True)
        expect(save).to_be_enabled(timeout=30000)
        keys = set()
        for action, control, paused in [("kill", stop, True), ("resume", resume, False), ("kill", stop, True)]:
            with page.expect_response(lambda r: r.url.endswith(path) and r.request.method == "GET") as refresh:
                with page.expect_response(service.base + path + "/" + action) as result:
                    control.click()
                assert result.value.ok
                assert result.value.header_value("idempotent-replay") is None
                key = result.value.request.header_value("idempotency-key")
                assert key and key not in keys
                keys.add(key)
            assert refresh.value.json()["paused"] is paused
            expect(resume if paused else stop).to_be_enabled(timeout=15000)
            assert ctx.request.get(service.base + path).json()["paused"] is paused
    finally:
        ctx.close()


@pytest.mark.parametrize("permission", ["no-settings", "no-owner"])
def test_initial_settings_requests_wait_for_session_permissions(student, preference_member, permission):
    service, browser, _ = student
    ctx = _ctx(browser, service, "iphone", preference_member)
    try:
        page = ctx.new_page()
        reads, me = [], []

        def restricted(route):
            me.append(route)

        def record(route):
            reads.append(route.request.url.split("/api/")[-1])
            route.continue_()

        for endpoint in ("settings", "assistant/autonomy", "office/rules?choices_only=1"):
            page.route("**/api/" + endpoint, record)
        page.route("**/api/me", restricted)
        with page.expect_request("**/api/me"):
            page.goto(service.base + "/#/settings", wait_until="commit")
        page.wait_for_timeout(300)
        assert me and not reads
        original = ctx.request.get(service.base + "/api/me").json()
        if permission == "no-settings":
            original["features"] = [v for v in original["features"] if v != "settings"]
        else:
            original["user"]["role"] = "student"
        for route in me:
            route.fulfill(json=original)
        if permission == "no-owner":
            expect(page.get_by_role("textbox", name="Brand name", exact=True)).to_be_visible(timeout=30000)
            assert reads == ["settings"]
        else:
            expect(page.get_by_text("Loading your workspace…", exact=True)).to_have_count(0, timeout=30000)
            page.wait_for_timeout(600)
            assert not reads
        expect(page.get_by_role("button", name="Stop everything now", exact=True)).to_have_count(0)
    finally:
        ctx.close()


@pytest.mark.parametrize("size", ["desktop", "iphone"])
def test_permitted_settings_reads_overlap_entry_download_without_repeating(student, preference_member, size):
    """Hold the entry file, then prove the app consumed the same four responses."""
    from collections import Counter
    from urllib.parse import urlsplit

    service, browser, _ = student
    ctx = _ctx(browser, service, size, preference_member)
    try:
        page = ctx.new_page()
        held, seen, errors = [], [], []
        endpoints = {"/api/me", "/api/settings", "/api/assistant/autonomy", "/api/office/rules?choices_only=1"}

        def record(request):
            url = urlsplit(request.url)
            path = url.path + ("?" + url.query if url.query else "")
            if path in endpoints:
                seen.append((request.method, path))

        page.on("request", record)
        page.on("pageerror", lambda error: errors.append(type(error).__name__))
        page.route("**/assets/app-*.js", lambda route: held.append(route))
        with page.expect_request("**/assets/app-*.js", timeout=30000), page.expect_response(
            "**/api/settings", timeout=30000
        ) as response:
            page.goto(service.base + "/#/settings", wait_until="commit")
        assert response.value.ok and held
        assert seen[0] == ("GET", "/api/me")
        assert Counter(seen) == Counter(("GET", path) for path in endpoints)
        for route in held:
            route.continue_()
        expect(page.get_by_role("button", name="Stop everything now", exact=True)).to_be_enabled(timeout=30000)
        expect(page.get_by_role("searchbox", name="Find a practice tool")).to_be_editable(timeout=30000)
        expect(page.get_by_role("textbox", name="Brand name", exact=True)).to_be_editable(timeout=30000)
        assert Counter(seen) == Counter(("GET", path) for path in endpoints)
        assert not errors
        assert page.evaluate("typeof window.__initialSettings") == "undefined"
    finally:
        ctx.close()


@pytest.mark.parametrize("change", ["navigation", "expiry"])
def test_settings_startup_reads_are_discarded_on_navigation_or_expiry(student, preference_member, change):
    service, browser, _ = student
    ctx = _ctx(browser, service, "iphone", preference_member)
    try:
        page = ctx.new_page()
        held, answers = [], []

        def settings(route):
            answers.append(route.request.method)
            response = route.fetch()
            data = response.json()
            data["brand"] = "DEMO Old" if len(answers) == 1 else "DEMO Current"
            route.fulfill(response=response, json=data)

        page.clock.install()
        page.route("**/assets/app-*.js", lambda route: held.append(route))
        page.route("**/api/settings", settings)
        with page.expect_response("**/api/settings", timeout=30000):
            page.goto(service.base + "/#/settings", wait_until="commit")
        if change == "navigation":
            page.evaluate("location.hash = '#/agent'")
        else:
            page.clock.fast_forward(9000)
        page.wait_for_function("typeof window.__initialSettings === 'undefined'")
        if change == "navigation":
            page.evaluate("location.hash = '#/settings'")
        assert held
        for route in held:
            route.continue_()
        expect(page.get_by_role("textbox", name="Brand name", exact=True)).to_have_value("DEMO Current", timeout=30000)
        assert answers == ["GET", "GET"]
    finally:
        ctx.close()
