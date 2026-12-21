"""Signed-in client switching and lost status reads at desktop and phone width."""
from pathlib import Path

import pytest

from tests.test_member_momentum_ui import Server, _ctx, _member, _py, screens

SEED = """
from operator_ai import client_memory, credits, tenancy
import sys
user = {"username": sys.argv[1], "role": "owner"}
with tenancy.use(tenancy.login_tenant(user["username"])):
    credits.set_plan("membership", by="DEMO isolated workspace")
    client_memory.add(user, "Tideway Studio", research=False)
    first, _ = client_memory.add(user, "Tideway", research=False)
    client_memory.set_fields(user, first["id"], {"offer":"Coastal printmaking workshop",
        "audience":"first-time printmakers", "mechanism":"Cut the block; Ink the block; Pull the print",
        "objections":"Can I make a print if I have never drawn before?"})
"""


def test_switch_and_reload_never_mix_a_pack_or_replay_a_build():
    if not screens.CHROME or not (Path(__file__).parents[1] / "web/dist/index.html").exists():
        pytest.skip("Requires the built web UI and Chromium")
    from playwright.sync_api import sync_playwright
    srv = Server(prefix="DEMO_client_work_")
    try:
        user, session = _member(srv, 53)
        _py(srv, SEED, user)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=screens.CHROME, headless=True,
                                         args=screens.chrome_quiet(offline_proxy=True))
            # The second device must recover the saved figures from the first.
            for size in ("desktop", "iphone"):
                ctx = _ctx(browser, srv, size, session)
                try:
                    _exercise(ctx.new_page(), srv.base, size)
                finally:
                    ctx.close()
            browser.close()
    finally:
        srv.close()


def _exercise(page, base, size):
    page.set_default_timeout(30000)
    errors, builds = [], []
    page.on("pageerror", lambda exc: errors.append(type(exc).__name__))
    page.on("request", lambda req: builds.append(req.method)
            if req.url.endswith("/api/fulfilment") and req.method == "POST" else None)
    page.goto(base + "/#/fulfilment")
    select = page.get_by_role("combobox", name="Client", exact=True)
    select.select_option(label="Tideway")
    goal = page.get_by_label("Monthly goal", exact=True)
    assert goal.input_value() == ("20000" if size == "desktop" else "45000")
    goal.fill("45000")
    page.get_by_label("Offer price", exact=True).fill("5000")
    page.get_by_label("Booked calls", exact=True).fill("80")
    page.get_by_label("Attended", exact=True).fill("24")
    sales = page.get_by_label("Sales", exact=True)
    sales.fill("25")
    build = page.get_by_role("button", name="Build the client pack", exact=True)
    assert build.is_disabled()
    sales.fill("6")
    select.select_option(label="Tideway Studio")
    assert goal.input_value() == "20000" and page.get_by_label("Booked calls", exact=True).input_value() == ""
    select.select_option(label="Tideway")
    assert goal.input_value() == "45000"
    build.click()
    forecast = page.get_by_text("Forecast for Tideway", exact=True)
    # On the returning device an older pack may already be visible.
    page.wait_for_function("() => !document.querySelector('select[aria-label=Client]')?.disabled", timeout=60000)
    forecast.first.wait_for(timeout=60000)
    page.get_by_text("24 of 80 (30.0%)", exact=True).first.wait_for()
    assert "Can I make a print if I have never drawn before?" in page.locator("body").inner_text()
    if size == "iphone":
        page.get_by_role("button", name="Conservative", exact=True).click()
        assert page.get_by_text("7.5%", exact=True).first.is_visible()
    assert not page.evaluate("document.documentElement.scrollWidth > window.innerWidth")
    select.select_option(label="Tideway Studio")
    page.get_by_text("No client pack yet", exact=True).first.wait_for()
    assert forecast.count() == 0
    page.reload()
    select.select_option(label="Tideway")
    forecast.first.wait_for()
    assert goal.input_value() == "45000"
    assert page.get_by_label("Booked calls", exact=True).input_value() == ""
    assert builds == ["POST"] and not errors
    if size == "iphone":
        _interrupt_polling(page, select)
    assert not errors


def _interrupt_polling(page, select):
    # Simulate a status outage, with one accepted build. The button must only resume the GET.
    posts, polls = [], []
    def accept(route):
        posts.append(route.request.post_data_json["for_client"])
        route.fulfill(json={"run_id": 99199919})
    def poll(route):
        polls.append(route.request.method)
        if len(polls) < 4:
            return route.fulfill(status=503, json={"detail": "DEMO unavailable"})
        route.fulfill(json={"id": 99199919, "status": "done", "started": 1,
                            "output": {"deliverables": [{"id": 998844}]}})
    page.route("**/api/assistant/ask", accept)
    page.route("**/api/runs/99199919", poll)
    page.route("**/api/assistant/deliverables/998844", lambda route: route.fulfill(json={
        "id": 998844, "title": "Tideway test delivery", "skill_title": "Delivery plan",
        "created": 1, "skill": "client_plan", "body": "Test document", "meta": {"ai": False}}))
    page.get_by_role("button", name="Generate the delivery plan", exact=True).click()
    page.get_by_role("button", name="Check progress", exact=True).click()
    page.get_by_text("Tideway test delivery", exact=True).first.wait_for()
    assert posts == [select.input_value().split("/")[-1]] and polls == ["GET"] * 4
    select.select_option(label="Tideway Studio")
    assert not page.get_by_text("Tideway test delivery", exact=True).count()
