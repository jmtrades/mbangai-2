"""Headless UI test (app testing, not the desktop browser): runs its OWN server on a spare port with a temp data dir and AI
disabled, signs in as every DEMO role at desktop and mobile size, opens every screen that role can reach in the hash-routed app
(the list is read from web/src/App.tsx) and fails on console errors, page errors, 5xx responses, error states, a screen that
redirects elsewhere, or horizontal overflow. Saves a screenshot of every page to screens/.
Rewritten 15 Nov for the current app: /classic/, the in-page role buttons and the demo sign-in route are gone (launch v2 CP-01)."""
import time
from pathlib import Path
import pytest

pytest.importorskip("playwright.sync_api")
from operator_ai import screens
from tests._ui_server import Server
ROOT = Path(__file__).resolve().parent.parent

@pytest.fixture(scope="module")
def server():
    if not screens.CHROME: pytest.skip("no Chrome/Chromium on this machine")
    if not (ROOT / "web/dist/index.html").exists(): pytest.skip("web/dist not built (npm run build)")
    s = Server(); s.sessions = {r: s.session(r) for r in screens.ROLES}
    yield s
    s.close()

@pytest.mark.timeout(600)   # one browser sweep of every screen for 5 roles (~95 s alone); the suite's 150 s hang guard is too tight under load
@pytest.mark.parametrize("vp", list(screens.VIEWPORTS))
def test_every_page_renders_cleanly(server, vp):
    problems, shots, fp = screens.capture(server.base, ROOT / "screens", viewports=[vp], sessions=server.sessions)
    assert not problems, "\n".join(problems)
    owner_n = len([x for x in shots if f"{vp}_owner_" in x])
    assert owner_n >= 20, shots          # the owner reaches every area (was 20 classic tabs)
    assert fp < 3, f"first paint {fp:.1f}s"

@pytest.mark.timeout(300)
def test_demo_run_path_renders(server):
    """The end-to-end DEMO pipeline (lead -> sales -> onboarding -> mock ads, all PAUSED -> webinar -> reporting) runs with AI off
    and its run renders on Watch it work with every step, the hot lead score and the practice-mode line."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=screens.CHROME, headless=True, args=screens.chrome_quiet(offline_proxy=True))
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
