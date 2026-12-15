"""Fix + sweep round, 15 Dec 2026, section 1 bug 1 (seen live on the owner account, 07:30 UK).

The Clients page (#/my-clients) sat on "Loading your dashboard…" with nothing under it. The page now paints its title and the add
form at once, the list has a time limit, and a list that fails or never answers ends in a readable error with a Retry button.
Checked in a real browser with 0 clients, 1 client, the DEMO Zorblax client, old-shape records, a failing list and a list that
never answers, at desktop and iPhone width. Build first: cd web && npm run build."""
import json, re, time
from pathlib import Path
import pytest

pytest.importorskip("playwright.sync_api")
from operator_ai import screens
from tests._ui_server import Server

ROOT = Path(__file__).resolve().parent.parent
DEMO = "DEMO Zorblax Fictional Coaching Test Co"
LIST = re.compile(r"/api/assistant/clients(?:\?.*)?$")
OLD = {"clients": [
    {"id": "old1", "name": None, "profile": "saved as plain text long ago", "dossier": {"note": "an object where text is expected"}, "research_status": None},
    {"name": "a row with no id"}, None, "not a row", 7,
    {"id": "old2", "name": DEMO, "website": 42, "status": None, "sources": "three",
     "profile": {"offer": {"user": 123, "web": {"summary": None}}, "audience": ["a list"], "notes": "not a list"}},
]}


@pytest.fixture(scope="module")
def server():
    if not screens.CHROME: pytest.skip("no Chrome/Chromium on this machine")
    if not (ROOT / "web/dist/index.html").exists(): pytest.skip("web/dist not built (npm run build)")
    s = Server(prefix="opai_clients1215_"); s.tok = s.session("owner")
    yield s
    s.close()


def _open(p, server, vp):
    b = p.chromium.launch(executable_path=screens.CHROME, headless=True, args=screens.chrome_quiet(offline_proxy=True))
    ctx = b.new_context(viewport=screens.VIEWPORTS[vp])
    ctx.add_cookies([{"name": screens.SESSION_COOKIE, "value": server.tok, "url": server.base}])
    pg = ctx.new_page(); errs = []
    pg.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))
    pg.on("console", lambda m: m.type == "error" and "Failed to load resource" not in m.text and errs.append("console: " + m.text[:300]))
    return b, ctx, pg, errs


def _goto(pg, server):
    pg.goto(server.base + "/#/start"); pg.wait_for_selector("main", timeout=30000)
    pg.goto(server.base + "/#/my-clients")
    pg.wait_for_function("() => /Add a client/.test(document.querySelector('main')?.innerText || '')", timeout=30000)


def _main(pg): return pg.inner_text("main")


def _no_overflow(pg):
    assert pg.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"), "the page scrolls sideways"


@pytest.mark.timeout(280)
def test_clients_page_with_no_clients_one_client_and_the_demo_client(server):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b, ctx, pg, errs = _open(p, server, "desktop")
        try:
            # ---- 0 clients: a real empty state with an add button, never a loading line ----
            _goto(pg, server)
            pg.wait_for_selector("[data-testid=clients-add-first]", timeout=20000)
            t = _main(pg)
            assert "No clients yet" in t and "Clients" in t and "Loading your dashboard" not in t and "Loading your clients" not in t, t[:600]
            pg.click("[data-testid=clients-add-first]")
            assert pg.evaluate("() => document.activeElement?.getAttribute('placeholder') || ''").startswith("e.g."), "the add button did not land on the name box"
            # ---- 1 client, added on the page itself ----
            pg.keyboard.type("DEMO Fictional Harbour Dental")
            pg.get_by_role("button", name="Add client").click()
            pg.wait_for_selector("[data-testid=client-card]", timeout=20000)
            assert pg.locator("[data-testid=client-card]").count() == 1 and "DEMO Fictional Harbour Dental" in _main(pg)
            assert "No clients yet" not in _main(pg)
            # ---- the DEMO Zorblax client, saved through the API like an older record made in chat ----
            r = pg.request.post(server.base + "/api/assistant/clients", data=json.dumps({"name": DEMO, "research": False}),
                                headers={**server.write_headers(ctx), "Content-Type": "application/json"})
            assert r.status == 200, r.text()
            pg.reload(); pg.wait_for_selector("[data-testid=client-card]", timeout=30000)
            pg.wait_for_function("() => document.querySelectorAll('[data-testid=client-card]').length === 2", timeout=20000)
            t = _main(pg)
            assert DEMO in t and "Not researched yet" in t and "Loading your dashboard" not in t, t[:800]
            _no_overflow(pg)
            # ---- iPhone width: same list, nothing off the side ----
            pg.set_viewport_size(screens.VIEWPORTS["mobile"]); pg.reload()
            pg.wait_for_function("() => document.querySelectorAll('[data-testid=client-card]').length === 2", timeout=30000)
            _no_overflow(pg)
            assert not errs, errs
        finally:
            b.close()


@pytest.mark.timeout(280)
def test_old_shape_records_show_as_cards_and_never_crash_the_page(server):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b, ctx, pg, errs = _open(p, server, "mobile")
        try:
            pg.route(LIST, lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps(OLD)) if route.request.method == "GET" else route.continue_())
            _goto(pg, server)
            pg.wait_for_function("() => document.querySelectorAll('[data-testid=client-card]').length === 2", timeout=20000)
            t = _main(pg)
            assert "Unnamed client" in t and DEMO in t and "[object Object]" not in t and "Something went wrong" not in t, t[:800]
            _no_overflow(pg)
            # a list that is not a list at all is an empty page, not a crash
            pg.unroute(LIST)
            pg.route(LIST, lambda route: route.fulfill(status=200, content_type="application/json", body=json.dumps({"clients": "none"})) if route.request.method == "GET" else route.continue_())
            pg.reload(); pg.wait_for_selector("[data-testid=clients-add-first]", timeout=30000)
            assert "No clients yet" in _main(pg)
            assert not errs, errs
        finally:
            b.close()


@pytest.mark.timeout(280)
def test_a_failing_list_shows_a_readable_error_with_retry_and_retry_works(server):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b, ctx, pg, errs = _open(p, server, "desktop")
        try:
            pg.route(LIST, lambda route: route.fulfill(status=500, content_type="application/json", body='{"detail": ""}') if route.request.method == "GET" else route.continue_())
            _goto(pg, server)
            pg.wait_for_selector("[data-testid=clients-retry]", timeout=20000)
            t = _main(pg)
            assert "Something went wrong on our side" in t and "Add a client" in t, t[:600]          # the title and the add form stay on the page
            assert "Loading your" not in t and "Traceback" not in t and "500" not in t, t[:600]
            pg.unroute(LIST)
            pg.click("[data-testid=clients-retry]")
            pg.wait_for_function("() => !document.querySelector('[data-testid=clients-error]') && /No clients yet|Research/.test(document.querySelector('main')?.innerText || '')", timeout=20000)
            assert not errs, errs
        finally:
            b.close()


@pytest.mark.timeout(280)
def test_a_list_that_never_answers_stops_waiting_and_offers_retry(server):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b, ctx, pg, errs = _open(p, server, "desktop")
        try:
            held = []
            pg.route(LIST, lambda route: held.append(route) if route.request.method == "GET" else route.continue_())   # never answered
            t0 = time.time(); _goto(pg, server)
            t = _main(pg)
            assert "Loading your clients" in t and "Clients" in t and "Add a client" in t and "Loading your dashboard" not in t, t[:600]
            pg.wait_for_selector("[data-testid=loading-slow]", timeout=16000)                         # ~12 s: says it is slow, with Try again
            pg.wait_for_selector("[data-testid=clients-retry]", timeout=14000)                        # ~20 s: stops waiting
            assert time.time() - t0 < 40
            t = _main(pg)
            assert "took too long to load" in t and "Loading your clients" not in t, t[:600]
            pg.unroute(LIST)
            pg.click("[data-testid=clients-retry]")
            pg.wait_for_function("() => !document.querySelector('[data-testid=clients-error]') && /No clients yet|Research/.test(document.querySelector('main')?.innerText || '')", timeout=20000)
            assert not errs, errs
        finally:
            b.close()


def test_the_chunk_reload_guard_is_longer_than_the_chunk_time_limit():
    """A page file that never arrives is given 25 s, then the app reloads ONCE. The guard that stops a second reload was 30 s, so on a
    slow connection (25 s + the reload itself) the page reloaded again and again and never left "Loading your dashboard…"."""
    src = (ROOT / "web/src/App.tsx").read_text(encoding="utf-8")
    guard = re.search(r"CHUNK_RELOAD_GUARD_MS\s*=\s*([\d\s*]+);", src); limit = re.search(r"took too long to load[^\n]*?\)\),\s*(\d+)\)\)\]\);\s*\n\s*return React\.lazy", src)
    assert guard and limit, "the lazy loader changed shape: update this test with it"
    g = eval(guard.group(1), {"__builtins__": {}}); lim = int(limit.group(1))
    assert g >= 4 * lim and "Date.now() - last > CHUNK_RELOAD_GUARD_MS" in src and "last > 30000" not in src, (g, lim)
