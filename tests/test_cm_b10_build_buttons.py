"""MF-B10: Build buttons on the Webinars and VSL funnels pages, plus FIX_ALL P1-9 O2 (light webinars on the Webinars list).

API: the page payload builds through the same routes as before. "Script and slides only" (the default: A5, hosting only on an explicit
choice) launches the same metered webinar skill run as the chat / Webinar ops and never takes the 1,650-credit hosted hold. "Hosted" and
the VSL funnel ask for the cost confirmation first (nothing built, nothing held), then build exactly once; short of credits it parks one
paused row. Light webinar list rows carry their own /api/webinar/{id} endpoint and the card reads that, never the hosted builder's route.
Headless: a charged member's #/webinars and #/funnels render a Build button and the estimate with no console errors and no 404s.
DEMO client workspaces; the real builders are replaced by a fake (no AI, no network, no Stripe)."""
import re, time, uuid
from pathlib import Path
import pytest
from fastapi import HTTPException
from operator_ai import tenancy, db, credits, price_book, paused_builds as PB, cost_confirm as CC
from operator_ai import webinarrun as W, vslfunnel as VF

ROOT = Path(__file__).resolve().parent.parent
PW = "correct-horse-battery-1"
BUILT, LAUNCHED = [], []
U = {"username": "boss", "role": "client_owner"}


def fake_build(user, a, thread_id=None, **extra):
    BUILT.append((user["username"], a.get("topic") or a.get("offer")))
    return {"slug": "s" + uuid.uuid4().hex[:6], "title": "built"}


@pytest.fixture
def ws(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    with db.use(db.DB): db.init()
    t = f"b10{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "B10 Co (TEST)", "client", owner_username="boss", owner_password=PW)
    BUILT.clear(); LAUNCHED.clear()
    monkeypatch.setattr(PB, "_build_fn", lambda action: fake_build)
    monkeypatch.setattr(W, "state", lambda m, u=None: {"slug": m["slug"]})
    monkeypatch.setattr(VF, "state", lambda m, u=None: {"slug": m["slug"]})
    from operator_ai import runtime
    monkeypatch.setattr(runtime, "launch", lambda fn, *a, **k: LAUNCHED.append((getattr(fn, "__name__", ""), a)) or 4242)
    with tenancy.use(t):
        assert price_book.v2_enabled() and credits._charged()
        credits.set_plan("growth"); credits._wallet()
        yield t


def _bal(): return float(credits.balance()["balance"])
def _holds(action): return db.q("SELECT COUNT(*) n FROM credit_holds WHERE action=?", (action,), one=True)["n"]
def _rows(action):
    PB._init(); return db.q("SELECT COUNT(*) n FROM paused_builds WHERE action=?", (action,), one=True)["n"]


def _confirmed(n): return CC.set_header(str(n))


PAGE = {"topic": "how busy dads lose 10 kg without the gym", "who": "busy dads over 35", "offer": "12-week coaching"}


@pytest.mark.parametrize("payload", [{**PAGE, "build": "script"}, dict(PAGE)])
def test_script_only_runs_the_metered_script_build_and_never_the_hosted_hold(ws, payload):
    before = _bal()
    r = W.api_build(dict(payload), U)
    assert r == {"build": "script", "run_id": 4242}
    assert len(LAUNCHED) == 1 and LAUNCHED[0][0] == "run" and LAUNCHED[0][1][2] == ["webinar"]       # the same skill run as Webinar ops
    text = LAUNCHED[0][1][0]
    assert "busy dads over 35" in text and "12-week coaching" in text and not W.wants_hosting(text)
    assert BUILT == [] and _holds("webinar_build") == 0 and _rows("webinar_build") == 0 and _bal() == before


def test_unknown_choice_is_refused(ws):
    with pytest.raises(HTTPException) as e: W.api_build({**PAGE, "build": "everything"}, U)
    assert e.value.status_code == 400 and LAUNCHED == [] and BUILT == []


def test_hosted_asks_for_confirmation_first_and_holds_nothing(ws):
    before = _bal()
    with pytest.raises(CC.ConfirmCost) as e: W.api_build({**PAGE, "build": "hosted"}, U)
    assert e.value.credits == 1650 and e.value.body()["code"] == "confirm_cost"
    assert BUILT == [] and LAUNCHED == [] and _holds("webinar_build") == 0 and _rows("webinar_build") == 0 and _bal() == before


def test_hosted_confirmed_builds_exactly_once(ws):
    before = _bal(); tok = _confirmed(1650)
    try: r = W.api_build({**PAGE, "build": "hosted"}, U)
    finally: CC.reset(tok)
    assert r["slug"] and BUILT == [("boss", PAGE["topic"])] and LAUNCHED == []
    assert _bal() == before - 1650 and db.q("SELECT COUNT(*) n FROM credit_holds WHERE action='webinar_build' AND status='committed'", one=True)["n"] == 1
    assert _rows("webinar_build") == 0


def test_hosted_confirmed_but_short_parks_one_row(ws):
    b = _bal(); credits.grant(-(b - 100), why="test drain")
    tok = _confirmed(1650)
    try:
        r1 = W.api_build({**PAGE, "build": "hosted"}, U); r2 = W.api_build({**PAGE, "build": "hosted"}, U)   # a double tap
    finally: CC.reset(tok)
    assert r1.status_code == 202 and r2.status_code == 202 and BUILT == [] and _rows("webinar_build") == 1 and _bal() == 100


VSL = {"offer": "12-week 1:1 fat-loss coaching", "price": "£3,000", "who": "busy dads over 35", "result": "lose 10 kg in 12 weeks"}


def test_vsl_page_build_confirms_then_builds_once(ws):
    before = _bal()
    with pytest.raises(CC.ConfirmCost) as e: VF.api_build(dict(VSL), U)
    assert e.value.credits == 1100 and BUILT == [] and _holds("funnel_build") == 0
    tok = _confirmed(1100)
    try: r = VF.api_build(dict(VSL), U)
    finally: CC.reset(tok)
    assert r["slug"] and len(BUILT) == 1 and _bal() == before - 1100 and _rows("funnel_build") == 0


def test_light_webinar_rows_name_their_own_endpoint(ws, monkeypatch):
    from operator_ai import webinar_system as WS
    ev = {"id": "ev123", "title": "Quick one", "when": {"picked": False, "label": "Not scheduled yet"}, "status": "draft", "variant": "recorded",
          "variant_label": "Recorded", "site": {"slug": "site-abc"}, "room": "/w/ev123/room", "next_step": "Pick a date and time."}
    monkeypatch.setattr(WS, "mine", lambda u: [ev])
    rows = W.api_list(U)["webinars"]
    light = [w for w in rows if w.get("depth") == "light"]
    assert len(light) == 1 and light[0]["api"] == "/api/webinar/ev123" and light[0]["id"] == "ev123"


def test_light_rows_never_fetch_the_hosted_route():
    src = (ROOT / "web/src/components/WebinarRunCard.tsx").read_text(encoding="utf-8")
    screen = src[src.index("export function WebinarsScreen"):]
    assert 'depth === "light" ? <LightWebinarCard' in screen                       # light rows get their own card
    light = src[src.index("export function LightWebinarCard"):src.index("export function WebinarsScreen")]
    assert "w.api ?? `/api/webinar/${w.id}`" in light and "${API}" not in light   # never /api/assistant/webinarrun/{site slug}


def test_pages_source_has_build_cards():
    wr = (ROOT / "web/src/components/WebinarRunCard.tsx").read_text(encoding="utf-8")
    vs = (ROOT / "web/src/components/VslFunnelCard.tsx").read_text(encoding="utf-8")
    assert "<WebinarBuildCard onBuilt={load} />" in wr and 'useState<"script" | "hosted">("script")' in wr and "build: choice" in wr
    assert 'key: "webinar_build"' in wr and 'key: "webinar_script"' in wr
    assert "<VslBuildCard onBuilt={load} />" in vs and 'key: "funnel_build"' in vs and "`${API}/build`" in vs
    for s in (wr, vs):   # no provider names or internal labels in the new copy
        assert not re.search(r"(?i)\b(grok|xai|openai|anthropic|haynes|kajabi)\b", s)


# ------------------------------------------------------------------ headless: both pages render a Build button and an estimate
def test_pages_render_build_button_and_estimate_headless():
    pytest.importorskip("playwright.sync_api")
    from operator_ai import screens
    if not screens.CHROME: pytest.skip("no Chrome/Chromium on this machine")
    dist = ROOT / "web/dist/index.html"
    if not dist.exists(): pytest.skip("web/dist not built (npm run build)")
    src = [ROOT / "web/src/components/WebinarRunCard.tsx", ROOT / "web/src/components/VslFunnelCard.tsx"]
    if dist.stat().st_mtime < max(p.stat().st_mtime for p in src): pytest.skip("web/dist is older than the page sources (npm run build)")
    from playwright.sync_api import sync_playwright
    from tests._ui_server import Server
    s = Server()
    try:
        import subprocess, sys   # an invite minted in a child process bound to the server's data dir (as tests/_ui_server.py mints sessions)
        mint = "from operator_ai import buyer, db\nwith db.use(db.DB):\n    db.init(); print(buyer.new_invite('test', 7, 'test'))\n"
        out = subprocess.run([sys.executable, "-c", mint], cwd=ROOT, env=s.env, capture_output=True, text=True, timeout=120)
        code = (out.stdout.strip().splitlines() or [""])[-1]; assert code, out.stderr[-400:]
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path=screens.CHROME, headless=True, args=screens.chrome_quiet(offline_proxy=True))
            ctx = b.new_context(viewport=screens.VIEWPORTS["desktop"])
            un = f"b10-member-{int(time.time() * 1000) % 100000}"
            r = ctx.request.post(s.base + "/api/signup", data={"invite": code, "business": "B10 Coaching", "display": "B10", "username": un,
                                                               "password": "b10-member-password-1", "accept_terms": True})
            assert r.status == 200, r.text()
            pg = ctx.new_page(); errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.on("console", lambda m: m.type == "error" and errs.append("console: " + m.text))
            pg.on("response", lambda r: (r.status >= 500 or (r.status == 404 and "/webinarrun/" in r.url)) and errs.append(f"HTTP {r.status} {r.url}"))
            pg.goto(s.base + "/#/webinars"); later = pg.get_by_text("Skip for now")   # a new member's first-run setup sits on top
            try: later.wait_for(timeout=15000); later.click(); later.wait_for(state="hidden", timeout=15000)
            except Exception: pass
            for route, form, btn, cost in (("webinars", "webinar-build", "webinar-build-submit", "cost-webinar_script"),
                                           ("funnels", "vsl-build", "vsl-build-submit", "cost-funnel_build")):
                pg.goto(s.base + f"/#/{route}")
                pg.wait_for_selector(f'[data-testid="{form}"]', timeout=30000)
                assert pg.locator(f'[data-testid="{btn}"]').inner_text().strip() == "Build"
                pg.wait_for_selector(f'[data-testid="{form}"] [data-testid="{cost}"]', timeout=30000)
                assert "credits" in pg.inner_text(f'[data-testid="{cost}"]')
                txt = pg.inner_text("main")
                assert "Something went wrong" not in txt and "Error ref" not in txt, (route, txt[:600])
            pg.goto(s.base + "/#/webinars"); pg.wait_for_selector('[data-testid="webinar-build"]', timeout=30000)
            pg.click('[data-testid="webinar-build-hosted"]')   # the explicit hosted choice shows the hosted price instead
            pg.wait_for_selector('[data-testid="webinar-build"] [data-testid="cost-webinar_build"]', timeout=30000)
            assert "1,650" in pg.inner_text('[data-testid="cost-webinar_build"]')
            assert not errs, errs
            b.close()
    finally:
        s.close()
