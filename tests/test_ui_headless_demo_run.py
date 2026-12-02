"""Headless UI test (app testing, not the desktop browser): runs its OWN server on a spare port with a temp data dir and AI
disabled, signs in as every DEMO role at desktop and mobile size, opens every screen that role can reach in the hash-routed app
(the list is read from web/src/App.tsx) and fails on console errors, page errors, 5xx responses, error states, a screen that
redirects elsewhere, or horizontal overflow. Saves a screenshot of every page to screens/.
Rewritten 15 Nov for the current app: /classic/, the in-page role buttons and the demo sign-in route are gone (launch v2 CP-01).
B-03: split in three (CI 300 s per-file cap); this file: the DEMO run path."""
import time
import pytest

pytest.importorskip("playwright.sync_api")
from operator_ai import screens
from tests import _ui_headless_common as _c
ROOT = _c.ROOT

@pytest.fixture(scope="module")
def server():
    s = _c.make_server()
    yield s
    s.close()

@pytest.mark.timeout(300)
def test_demo_run_path_renders(server):
    """The end-to-end DEMO pipeline (lead -> sales -> onboarding -> mock ads, all PAUSED -> webinar -> reporting) runs with AI off
    and its run renders on Watch it work with every step, the hot lead score and the practice-mode line."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=screens.CHROME, headless=True, args=["--no-sandbox"])
        ctx = b.new_context(viewport=screens.VIEWPORTS["desktop"])
        ctx.add_cookies([{"name": screens.SESSION_COOKIE, "value": server.sessions["owner"], "url": server.base}])
        pg = ctx.new_page(); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("response", lambda r: r.status >= 500 and errs.append(f"HTTP {r.status} {r.url}"))
        pg.goto(server.base + "/#/start"); pg.wait_for_selector("main", timeout=20000)
        assert pg.request.post(server.base + "/api/demo/run").status == 403        # CSRF guard is on: no token, no run
        r = pg.request.post(server.base + "/api/demo/run", headers=server.write_headers(ctx)); assert r.status == 200, r.text()
        rid = r.json()["run_id"]
        for _ in range(120):
            run = pg.request.get(server.base + f"/api/runs/{rid}").json()
            if run.get("status") != "running": break
            time.sleep(1)
        assert run["status"] == "done", run.get("status")
        assert not run.get("llm"), run.get("llm")      # AI disabled here -> rules-only run, never labelled as AI
        pg.goto(server.base + f"/#/watch?id={rid}")
        pg.wait_for_function("() => /Done/.test(document.querySelector('main')?.innerText || '')", timeout=30000)
        txt = pg.inner_text("main")
        for step in ("Agent.sales", "Agent.onboarding", "Agent.ads ops", "Agent.webinar ops", "Agent.accountability"):
            assert step in txt, (step, txt[:600])
        assert "PAUSED" in txt and '"tier":"hot"' in txt and "Practice mode: nothing is sent." in txt, txt[:800]
        (ROOT / "screens").mkdir(exist_ok=True)
        pg.screenshot(path=str(ROOT / "screens/desktop_owner_demo-run-result.png"), full_page=True)
        b.close()
    assert not errs, errs
