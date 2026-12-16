"""Fix + sweep round, 15 Dec 2026, section 3 (shortcuts and endless placeholders).

"Schedules and reports" and "My assistants" only put words in the chat box. Each now opens a real view: the list, its state, pause /
resume, and buttons that hand over to the chat by pre-filling the box (a menu row still never sends a message: QA audit D13).
Self-critique and Coaching showed a pulsing placeholder for ever before anything was checked; they show a plain empty state now.
Checked in a real browser at desktop and iPhone width. Build first: cd web && npm run build."""
import json, re
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "web" / "src"
SCHED = re.compile(r"/api/assistant/agent/schedules(?:/[\w-]+)?(?:\?.*)?$")
ASST = re.compile(r"/api/assistant/agent/assistants(?:\?.*)?$")
SEND = re.compile(r"/api/assistant/agent/threads(?:/\d+/messages)?(?:\?.*)?$")
ONE = {"id": "s1", "title": "DEMO weekly numbers summary", "kind": "prompt", "prompt": "My numbers summary", "label": "Every Monday at 08:00", "active": True,
       "next_run": 1797840780, "thread_id": None, "runs": [], "delivery": "in-app", "paused": [], "version": 1}
HELPER = {"id": "a1", "name": "Hooky", "job": "You write DEMO reel hooks, short and punchy.", "instructions": "", "starters": ["3 hooks for my offer"], "created": 1797000000, "uses": 0, "chats": 0}


def _read(rel): return (SRC / rel).read_text(encoding="utf-8")


# ---------------- source rules (run everywhere, no browser needed) ----------------
def test_menu_rows_open_views_and_never_send_a_message():
    m = _read("components/SimpleMenu.tsx")
    assert '"#/agent?sched=1"' in m and '"#/agent?asst=1"' in m and "onSchedules" in m and "onAssistants" in m
    assert 'ask("Show my schedules")' not in m and 'ask("Show my assistants")' not in m and "allowAsk(" not in m and "?ask=" not in m
    a = _read("views/Agent.tsx")
    assert 'data-testid="open-schedules" onClick={() => openPanel("sched")}' in a and 'data-testid="open-assistants" onClick={() => openPanel("asst")}' in a
    assert "<SchedulesView" in a and "<AssistantsView" in a
    assert "submitRef.current(\"Show my" not in a                       # handing over to the chat pre-fills; the member sends
    p = _read("components/AgentPanels.tsx")
    assert "submitRef" not in p and "/messages" not in p and "/threads" not in p
    assert "timeLimit(" in p and 'data-testid="panel-retry"' in p and "No schedules yet" in p and "No assistants yet" in p


def test_review_screens_have_no_endless_placeholder():
    c = _read("views/Critique.tsx"); k = _read("views/Coaching.tsx")
    assert "Your score shows here" in c and "{!res ? (busy ?" in c
    assert "Your fixes show here" in k and "{!res ? (busy ?" in k
    assert "busy || !err ? <Card><Skeleton" not in k                    # the placeholder used to pulse whenever nothing had been checked


def test_panel_views_name_no_vendor_or_course_terms():
    p = _read("components/AgentPanels.tsx")
    for w in ("Claude", "GPT", "Grok", "Anthropic", "OpenAI", "xAI", "GoHighLevel", "HighLevel", "GHL", "Haynes", "SOP"):
        assert not re.search(rf"\b{re.escape(w)}\b", p), w


# ---------------- real browser ----------------
pw = pytest.importorskip("playwright.sync_api")
from operator_ai import screens   # noqa: E402
from tests._ui_server import Server   # noqa: E402


@pytest.fixture(scope="module")
def server():
    if not screens.CHROME: pytest.skip("no Chrome/Chromium on this machine")
    if not (ROOT / "web/dist/index.html").exists(): pytest.skip("web/dist not built (npm run build)")
    s = Server(prefix="opai_panels1215_"); s.tok = s.session("owner")
    yield s
    s.close()


def _open(p, server, vp):
    b = p.chromium.launch(executable_path=screens.CHROME, headless=True, args=screens.chrome_quiet(offline_proxy=True))
    ctx = b.new_context(viewport=screens.VIEWPORTS[vp])
    ctx.add_cookies([{"name": screens.SESSION_COOKIE, "value": server.tok, "url": server.base}])
    pg = ctx.new_page(); errs = []; sent = []
    pg.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))
    pg.on("console", lambda m: m.type == "error" and "Failed to load resource" not in m.text and errs.append("console: " + m.text[:300]))
    pg.on("request", lambda r: r.method == "POST" and SEND.search(r.url) and sent.append(r.url))
    return b, ctx, pg, errs, sent


def _json(body, status=200):
    return lambda route: route.fulfill(status=status, content_type="application/json", body=json.dumps(body)) if route.request.method == "GET" else route.continue_()


def _main(pg): return pg.inner_text("main")
def _box(pg): return pg.evaluate("() => document.querySelector('textarea[aria-label=Message]')?.value ?? null")
def _no_overflow(pg): assert pg.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"), "the page scrolls sideways"


@pytest.mark.timeout(280)
def test_schedules_shortcut_opens_a_real_view_and_sends_nothing(server):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b, ctx, pg, errs, sent = _open(p, server, "desktop")
        try:
            # ---- the menu row, from another page: lands on the view, with no schedules yet (real backend) ----
            pg.goto(server.base + "/#/help"); pg.wait_for_selector("[data-testid=simple-menu]", timeout=30000)
            pg.click("[data-testid=simple-menu]"); pg.get_by_role("menuitem", name=re.compile("Schedules and reports")).click()
            pg.wait_for_selector("[data-testid=sched-empty]", timeout=30000)
            t = _main(pg)
            assert "Work that runs on a timer" in t and "No schedules yet" in t and "Loading" not in t, t[:600]
            assert pg.evaluate("() => location.hash") == "#/agent?sched=1"
            assert _box(pg) is None, "the message box shows under the Schedules view"
            # ---- "Set one up in chat" pre-fills the box; the member sends ----
            pg.click("[data-testid=sched-new]")
            pg.wait_for_function("() => (document.querySelector('textarea[aria-label=Message]')?.value || '').startsWith('Every Monday')", timeout=20000)
            assert not sent, sent
            # ---- one schedule: its state, and Pause really saves ----
            patched = []
            def one(route):
                rq = route.request
                if rq.method == "GET": return route.fulfill(status=200, content_type="application/json", body=json.dumps({"items": [ONE]}))
                if rq.method == "PATCH":
                    patched.append(json.loads(rq.post_data or "{}"))
                    return route.fulfill(status=200, content_type="application/json", body=json.dumps({"schedule": {**ONE, "active": False, "next_run": None}}))
                return route.continue_()
            pg.route(SCHED, one)
            pg.goto(server.base + "/#/agent?sched=1"); pg.reload()
            pg.wait_for_selector("[data-testid=sched-row]", timeout=30000)
            t = _main(pg)
            assert "DEMO weekly numbers summary" in t and "Every Monday at 08:00" in t and "Not run yet" in t, t[:700]
            assert "Next run Mon 21 Dec, 08:13 UK time" in t, t[:700]          # 1797840780 = Mon 21 Dec 2026 08:13 in London, whatever the device clock zone
            pg.get_by_role("button", name="Pause", exact=True).click()
            pg.get_by_role("button", name="Resume", exact=True).wait_for(timeout=20000)
            assert patched == [{"active": False}] and "Paused" in _main(pg)
            # ---- "Manage in chat" hands over with the words in the box, not sent ----
            pg.get_by_role("button", name="Manage in chat").click()
            pg.wait_for_function("() => document.querySelector('textarea[aria-label=Message]')?.value === 'Show my schedules'", timeout=20000)
            assert not sent, sent
            assert not errs, errs
        finally:
            b.close()


@pytest.mark.timeout(280)
def test_assistants_shortcut_opens_a_real_view_at_phone_width(server):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b, ctx, pg, errs, sent = _open(p, server, "mobile")
        try:
            pg.goto(server.base + "/#/agent?asst=1")
            pg.wait_for_selector("[data-testid=asst-empty]", timeout=30000)
            assert "No assistants yet" in _main(pg) and "Helpers with their own job" in _main(pg)
            _no_overflow(pg)
            pg.route(ASST, _json({"items": [HELPER]}))
            pg.reload(); pg.wait_for_selector("[data-testid=asst-row]", timeout=30000)
            t = _main(pg)
            assert "@Hooky" in t and "DEMO reel hooks" in t and "Not used yet" in t, t[:600]
            _no_overflow(pg)
            pg.get_by_role("button", name="Use in chat").click()
            pg.wait_for_function("() => document.querySelector('textarea[aria-label=Message]')?.value === '@Hooky '", timeout=20000)
            assert not sent, sent
            assert not errs, errs
        finally:
            b.close()


@pytest.mark.timeout(280)
def test_a_failing_or_silent_list_ends_in_an_error_with_retry(server):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b, ctx, pg, errs, sent = _open(p, server, "desktop")
        try:
            pg.route(SCHED, _json({"detail": "The list could not be read just now."}, status=500))
            pg.goto(server.base + "/#/agent?sched=1")
            pg.wait_for_selector("[data-testid=panel-error]", timeout=60000)
            assert "No schedules yet" not in _main(pg) and "Loading your schedules" not in _main(pg)
            pg.unroute(SCHED); pg.route(SCHED, _json({"items": [ONE]}))
            pg.click("[data-testid=panel-retry]")
            pg.wait_for_selector("[data-testid=sched-row]", timeout=30000)
            # a list that never answers stops at the time limit instead of loading for ever
            limit = int(re.search(r"PANEL_TIMEOUT_MS = (\d+)", _read("components/AgentPanels.tsx")).group(1))
            assert limit <= 30000
            pg.unroute(ASST); pg.route(ASST, lambda route: None)   # never answered
            pg.goto(server.base + "/#/agent?asst=1"); pg.reload()
            pg.wait_for_selector("[data-testid=panel-error]", timeout=limit + 20000)
            assert "taking longer than it should" in _main(pg)
        finally:
            b.close()


@pytest.mark.timeout(280)
def test_review_screens_settle_without_a_pulsing_placeholder(server):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b, ctx, pg, errs, sent = _open(p, server, "desktop")
        try:
            # a failed check leaves the pane empty (the DEMO login runs a sample check on arrival): the page must still settle
            pg.route(re.compile(r"/api/(critique|coaching)(?:\?.*)?$"), lambda route: route.fulfill(status=500, content_type="application/json", body='{"detail": "Not checked."}') if route.request.method == "POST" else route.continue_())
            for key, title in (("critique", "Self-critique"), ("coaching", "Coaching")):
                pg.goto(server.base + "/#/" + key)
                pg.wait_for_function("w => (document.querySelector('main')?.innerText || '').includes(w)", arg=title, timeout=30000)
                pg.wait_for_function(screens.SETTLE_JS, timeout=20000)
                assert not pg.query_selector("main .animate-pulse"), key
        finally:
            b.close()
