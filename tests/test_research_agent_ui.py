"""Upgrade round, phase E: the research run card in a real browser, at desktop (1440x900) and iPhone (390x844) size.

The app's own server (temp data, AI off) and freshly signed-up DEMO members. One member has a finished research run in a chat and one
that is still going. The finished one shows its steps, the answer with numbered sources that link to the pages, what could not be
read and a next-step button; it is still there after leaving and coming back. The unfinished one shows which step it is on.
Another member and a visitor get nothing."""
import os, re, subprocess, sys, time
from pathlib import Path
import httpx
import pytest

pytest.importorskip("playwright.sync_api")
from operator_ai import screens
from tests._ui_server import Server

ROOT = Path(__file__).resolve().parent.parent
SIZES = {"desktop": (1440, 900), "iphone": (390, 844)}
UA_IOS = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"
INVITE = "from operator_ai import buyer, db\ndb.init()\nprint(buyer.new_invite('researchrun', 7, 'researchrun'))\n"
# Everything on these "pages" is made up. The search and the page reader are stand-ins: nothing here goes to the internet.
SEED = """
import sys, time
from operator_ai import agent, research_agent as RA, tenancy, threads
user = sys.argv[1]
PAGES = {
  "https://zorblax-prices.example/pricing": ("DEMO Zorblax pricing guide", "DEMO Zorblax pricing starts at 149 dollars a month for the starter plan in this made-up guide. The DEMO Zorblax starter plan includes three courses and one website."),
  "https://course-reviews.example/zorblax": ("A DEMO Zorblax review", "In this fictional review, DEMO Zorblax pricing has three plans and the growth plan costs 199 dollars a month."),
  "https://quibble-site.example/pricing": ("DEMO Quibble pricing", "DEMO Quibble pricing begins with a free plan, and the paid plan costs 59 dollars a month on this fictional page."),
  "https://creator-guides.example/quibble": ("DEMO Quibble explained", "A made-up guide: DEMO Quibble pricing for the pro plan is 159 dollars a month with no transaction fee on that plan."),
}
def search(q, n):
    k = "zorblax" if "zorblax" in q.lower() else "quibble"
    return [{"url": "https://down-site.example/" + k, "title": "down"}] + [{"url": u, "title": t} for u, (t, _) in PAGES.items() if k in u]
def fetch(u):
    if "down-site" in u: raise RuntimeError("no answer")
    return {"final_url": u, "title": PAGES[u][0], "text": PAGES[u][1] + " This whole page is a fictional example written for a test, and none of the names on it are real companies or real products."}
RA.SEARCH, RA.FETCH = search, fetch
Q = "compare DEMO Zorblax and DEMO Quibble on pricing"
with tenancy.use(tenancy.login_tenant(user)):
    threads.init()
    done = RA.start(user, Q, background=False)
    assert done["status"] == "done" and len(done["sources"]) == 4, done
    p = RA.plan(Q); p["steps"][0].update(status="done", note="Read 2 pages on 2 sites."); p["steps"][1]["status"] = "running"
    going = {"id": "ab" * 8, "question": Q, "kind": p["kind"], "status": "running", "steps": p["steps"], "sources": done["sources"][:2], "answer": "", "removed": 0, "couldnt": [], "next": [],
             "created": time.time(), "tid": None, "about": "", "error": "", "beat": time.time() + 3600}
    RA._write(RA._path(user, going["id"]), going)
    out = []
    for run in (done, going):
        tid = agent.new_thread({"username": user, "role": "student"}, "DEMO research")
        threads.add_message(tid, "user", Q)
        threads.add_message(tid, "assistant", "Done. The answer is in the card above." if run is done else "Carrying on in the background.",
                            meta={"agent": 1, "status": "done", "events": [{"t": "card", "kind": "research_run", "id": run["id"], "title": Q}]})
        out.append(f"{tid}:{run['id']}")
    print("SEEDED", *out)
"""
JUNK = re.compile(r"\[object Object\]|\bundefined\b|\bNaN\b|(?<![\w'])None(?![\w'])|\*{2,}|Traceback")
BANNED = re.compile(r"(?<![A-Za-z])(claude|gpt(?:-?\d\w*)?|chatgpt|grok|anthropic|openai|xai|lessons?|modules?|cited|citations?|sops?|gohighlevel|highlevel|ghl|haynes)(?![A-Za-z])", re.I)


def _py(srv, code, *args):
    r = subprocess.run([sys.executable, "-c", code, *args], cwd=ROOT, env=srv.env, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr[-800:]
    return r.stdout

def _member(srv, n):
    code = (_py(srv, INVITE).strip().splitlines() or [""])[-1]
    assert code.startswith("OPAI-")
    un = f"runcheck{n}x{int(time.time()) % 100000}"
    c = httpx.Client(base_url=srv.base, timeout=120, headers={"Origin": srv.base})
    s = c.post("/api/signup", json={"invite": code, "business": f"DEMO Fictional Research Co {n}", "display": f"DEMO Member {n}", "username": un, "password": "demo-run-password-1", "accept_terms": True})
    assert s.status_code == 200, s.text[:300]
    tok = c.cookies.get(screens.SESSION_COOKIE)
    assert tok, "signup gave no session cookie"
    return un, tok


@pytest.fixture(scope="module")
def server():
    if not screens.CHROME: pytest.skip("no Chrome/Chromium on this machine")
    if not (ROOT / "web/dist/index.html").exists(): pytest.skip("web/dist not built (npm run build)")
    if "research-run" not in "".join(p.read_text(encoding="utf-8", errors="ignore") for p in (ROOT / "web/dist/assets").glob("*.js")): pytest.skip("web/dist was built before research runs existed")
    s = Server(prefix="opai_rrun_")
    try:
        (un, tok), (_, tok2) = _member(s, 1), _member(s, 2)
        m = re.search(r"SEEDED (\d+):([a-f0-9]{16}) (\d+):([a-f0-9]{16})", _py(s, SEED, un))
        assert m, "the research runs were not saved"
        s.done, s.going, s.members = (m.group(1), m.group(2)), (m.group(3), m.group(4)), [tok, tok2]
        yield s
    finally:
        s.close()


@pytest.fixture(scope="module")
def browser(server):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=screens.CHROME, headless=True, args=screens.chrome_quiet(offline_proxy=True))
        yield b
        b.close()


def _ctx(browser, server, size, tok):
    w, h = SIZES[size]
    kw = {"viewport": {"width": w, "height": h}}
    if size == "iphone": kw.update(device_scale_factor=2, is_mobile=True, has_touch=True, user_agent=UA_IOS)
    ctx = browser.new_context(**kw)
    if tok: ctx.add_cookies([{"name": screens.SESSION_COOKIE, "value": tok, "url": server.base}])
    return ctx


@pytest.mark.parametrize("size", list(SIZES))
def test_a_finished_run_shows_steps_answer_sources_and_next_step_and_is_there_on_return(server, browser, size):
    ctx = _ctx(browser, server, size, server.members[0]); pg = ctx.new_page(); errs = []
    pg.on("pageerror", lambda e: errs.append(f"pageerror: {str(e)[:200]}"))
    pg.on("console", lambda m: m.type == "error" and not m.text.startswith("Failed to load resource") and errs.append(f"console: {m.text[:200]}"))
    tid, rid = server.done
    card = '[data-testid="research-run"]'
    for visit in ("first", "back again"):                                               # leave and come back: the run is saved, not held in the page
        pg.goto(f"{server.base}/#/agent?t={tid}")
        pg.wait_for_selector(f'{card}[data-status="done"]', timeout=60000)
        skip = pg.get_by_role("button", name="Skip for now")                             # a brand-new member is offered setup first; they skip it
        if visit == "first":
            try: skip.wait_for(timeout=8000); skip.click(); pg.wait_for_selector('[aria-labelledby="onb-title"]', state="detached", timeout=15000)
            except Exception: pass
        assert pg.locator('[data-testid="research-progress"]').inner_text() == "Finished", visit
        steps = pg.locator('[data-testid="research-steps"] li')
        assert steps.count() == 4 and [steps.nth(i).get_attribute("data-status") for i in range(4)] == ["done"] * 4, visit
        ans = pg.locator('[data-testid="research-answer"]').inner_text()
        assert "149 dollars a month" in ans and "59 dollars a month" in ans and "DEMO Zorblax" in ans and "DEMO Quibble" in ans, ans[:300]
        links = pg.eval_on_selector_all('[data-testid="research-sources"] a', "els => els.map(a => [a.getAttribute('href'), a.getAttribute('target'), a.getAttribute('rel')])")
        assert [l[0] for l in links] == ["https://zorblax-prices.example/pricing", "https://course-reviews.example/zorblax", "https://quibble-site.example/pricing", "https://creator-guides.example/quibble"], links
        assert all(l[1] == "_blank" and "noopener" in l[2] for l in links)
        marks = pg.eval_on_selector_all('[data-testid="research-answer"] a', "els => els.map(a => a.getAttribute('href'))")
        assert marks and set(marks) <= {l[0] for l in links}                              # each source number in the answer opens its page
        assert "down-site.example" in pg.locator('[data-testid="research-couldnt"]').inner_text()
        if visit == "first": pg.goto("about:blank")                                       # the member leaves the app altogether
    over = pg.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
    assert over <= 2, f"sideways overflow with the research card: {over}px"
    box = pg.locator(card).bounding_box(); w = SIZES[size][0]
    assert box and box["x"] >= 0 and box["x"] + box["width"] <= w + 1, box
    txt = pg.locator(card).inner_text()
    assert not JUNK.search(txt), JUNK.search(txt).group(0)
    assert not BANNED.search(txt), BANNED.search(txt).group(0)
    assert "Nothing was submitted, posted, bought or signed into" in txt
    shots = os.environ.get("DECK_SHOTS")
    if shots:
        Path(shots).mkdir(parents=True, exist_ok=True); pg.locator(card).scroll_into_view_if_needed(); pg.screenshot(path=str(Path(shots) / f"research_run_{size}.png"), full_page=True)
    nxt = pg.locator('[data-testid="research-next"] button')
    assert nxt.count() >= 1 and nxt.first.inner_text().strip()
    nxt.first.click()                                                                    # the next step is one tap: it lands in the message box, the member sends it
    pg.wait_for_function("() => (document.querySelector('textarea[aria-label=\"Message\"]')?.value || '').startsWith('make a slide deck about compare DEMO Zorblax')", timeout=30000)
    assert not errs, errs[:3]
    ctx.close()


def test_a_run_still_going_shows_which_step_it_is_on(server, browser):
    ctx = _ctx(browser, server, "iphone", server.members[0]); pg = ctx.new_page()
    tid, rid = server.going
    pg.goto(f"{server.base}/#/agent?t={tid}")
    pg.wait_for_selector('[data-testid="research-run"][data-status="running"]', timeout=60000)
    assert pg.locator('[data-testid="research-progress"]').inner_text() == "Step 2 of 4"
    steps = pg.locator('[data-testid="research-steps"] li')
    assert [steps.nth(i).get_attribute("data-status") for i in range(4)] == ["done", "running", "pending", "pending"]
    assert "You can leave this page" in pg.locator('[data-testid="research-run"] [role="status"]').inner_text()
    assert pg.locator('[data-testid="research-answer"]').count() == 0 and pg.locator('[data-testid="research-next"]').count() == 0
    shots = os.environ.get("DECK_SHOTS")
    if shots: pg.screenshot(path=str(Path(shots) / "research_run_going_iphone.png"), full_page=True)
    ctx.close()


def test_another_member_and_a_visitor_get_nothing(server, browser):
    mine = _ctx(browser, server, "desktop", server.members[0]); other = _ctx(browser, server, "desktop", server.members[1]); anon = _ctx(browser, server, "desktop", None)
    api = f"{server.base}/api/assistant/research-runs"; rid = server.done[1]
    for c in (mine, other): c.request.get(f"{server.base}/api/me")
    assert mine.request.get(f"{api}/{rid}").status == 200 and rid in [r["id"] for r in mine.request.get(api).json()["runs"]]
    assert other.request.get(f"{api}/{rid}").status == 404 and other.request.get(api).json()["runs"] == []
    assert other.request.delete(f"{api}/{rid}", headers=server.write_headers(other)).status == 404
    assert anon.request.get(f"{api}/{rid}").status == 401 and anon.request.get(api).status == 401
    pg = other.new_page(); pg.goto(f"{server.base}/#/agent?t={server.done[0]}"); pg.wait_for_load_state("networkidle")
    assert pg.locator('[data-testid="research-run"]').count() == 0 and "149 dollars" not in pg.evaluate("() => document.body.innerText || ''")
    assert mine.request.get(f"{api}/{rid}").json()["status"] == "done"                  # untouched for its owner
    assert mine.request.delete(f"{api}/{rid}", headers=server.write_headers(mine)).status == 200
    assert mine.request.get(f"{api}/{rid}").status == 404
    for c in (mine, other, anon): c.close()
