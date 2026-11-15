"""Headless click-through of the exact AI-departments pitch script (BUILDER_DEMO_STATUS.md), in Chrome via Playwright.
Fails on: a missing step, console errors, page errors, any 5xx, a banned name on screen, anything marked sent, or a run slower
than the stage limit. Usage: .venv/bin/python scripts/builder_demo_click.py [--base http://127.0.0.1:8850] --session <DEMO owner token> [--times 3] [--shots]"""
import argparse, re, sys, time, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
BANNED = re.compile(r"haynes|fladlien|\bdevin\b|m\s?-?bang(?!\s+AI\b)(?!'s method)|megalodon", re.I)   # the owner product name "MBang AI" is allowed
DEPTS = ["ads", "webinars", "sales", "content", "support"]
STAGE_LIMIT_S = 45   # one agent run, click to result

def click_through(base, preset="physio", agent="dm_setter", shots=None, expect_ai=None, session=None):
    from playwright.sync_api import sync_playwright
    from operator_ai import screens
    log, problems = [], []
    t_all = time.time()
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=screens.CHROME, headless=True, args=["--no-sandbox"])
        ctx = b.new_context(viewport={"width": 1440, "height": 900}); pg = ctx.new_page()
        pg.on("console", lambda m: problems.append(f"console error: {m.text}") if m.type == "error" else None)
        pg.on("pageerror", lambda e: problems.append(f"page error: {e}"))
        pg.on("response", lambda r: problems.append(f"HTTP {r.status} {r.url}") if r.status >= 500 else None)
        def shot(name):
            if shots: pg.screenshot(path=str(pathlib.Path(shots) / f"builder_{name}.png"), full_page=True)
        def step(msg): log.append(f"{time.time() - t_all:5.1f}s  {msg}")
        # 1. signed in as the DEMO owner. The "Pitch demo" button and its sign-in route are gone (launch v2 CP-01), so the caller
        #    passes that owner's session token (tests/_ui_server.py mints one for its temp server) and it goes in as the cookie.
        if not session: raise SystemExit("a DEMO owner session token is required (--session): the pitch-demo sign-in no longer exists")
        ctx.add_cookies([{"name": screens.SESSION_COOKIE, "value": session, "url": base}])
        me = pg.request.get(base + "/api/me").json()
        assert (me or {}).get("user", {}).get("role") == "owner" and me["user"].get("demo"), f"session is not the DEMO owner: {me}"
        pg.goto(base + "/#/start"); pg.wait_for_selector("main", timeout=20000)
        step("signed in to the pitch demo as Owner")
        # 2. open AI departments (the chat is the landing screen since the chat-first redesign, so go by route)
        pg.evaluate("location.hash = '#/builder'"); pg.wait_for_selector('[data-testid="builder-generate"]', timeout=20000)
        if pg.locator('[data-testid="builder-start-over"]').count(): pg.click('[data-testid="builder-start-over"]')
        assert pg.get_by_text("Build a business's AI team").count(), "builder page title missing"
        shot("1_pick"); step("AI departments page open")
        # 3. pick the business and generate its departments
        pg.click(f'[data-testid="preset-{preset}"]'); pg.click('[data-testid="builder-generate"]')
        pg.wait_for_selector('[data-testid="builder-departments"]', timeout=20000)
        for d in DEPTS: assert pg.locator(f'[data-testid="dept-{d}"]').count() == 1, f"department {d} missing"
        summ = pg.inner_text('[data-testid="builder-summary"]'); assert "5 departments" in summ and "10 agents" in summ, summ
        assert "(DEMO)" in pg.inner_text("h1"), "business name not labelled DEMO"
        shot("2_departments"); step(f"generated: {summ.split(' · Department')[0]}")
        # 4. open one agent: job, guardrails, DEMO input
        pg.click(f'[data-testid="agent-{agent}"]'); pg.wait_for_selector('[data-testid="agent-demo-input"]')
        di = pg.inner_text('[data-testid="agent-demo-input"]'); assert "DEMO" in di, di
        step("agent opened with DEMO input")
        # 5. run it on DEMO data
        t = time.time(); pg.click('[data-testid="agent-run"]')
        pg.wait_for_selector('[data-testid="agent-result"], [role="alert"]', timeout=STAGE_LIMIT_S * 1000)
        took = time.time() - t
        assert pg.locator('[data-testid="agent-result"]').count(), "run ended in an error: " + pg.inner_text("main")[:400]
        res = pg.inner_text('[data-testid="agent-result"]'); outs = pg.locator('[data-testid="agent-output"]')
        assert "Sent: 0" in res, res; assert outs.count() >= 1
        ai = "AI" if "Live AI pass" in res else "rules fallback"
        if expect_ai is not None: assert (ai == "AI") == expect_ai, f"expected AI={expect_ai}, got {ai}: {res}"
        for i in range(outs.count()):
            o = outs.nth(i).inner_text(); assert re.search(r"Queue #\d+|Held until edited", o), o
        plan = pg.inner_text('[data-testid="agent-plan"]')
        assert took < STAGE_LIMIT_S, f"run took {took:.1f}s"
        pg.wait_for_timeout(300); shot("3_agent_result"); step(f"agent ran in {took:.1f}s ({ai}); {outs.count()} drafts queued, Sent: 0")
        # 6. approval queue shows the drafts
        pg.get_by_role("button", name="Review in the queue").click(); pg.wait_for_function("location.hash.includes('queue')")
        pg.wait_for_timeout(1500); q = pg.inner_text("main")
        shot("4_queue"); step("approval queue open")
        # 7. back and start over (resets the builder demo)
        pg.evaluate("location.hash = '#/builder'"); pg.wait_for_selector('[data-testid="builder-generate"], [data-testid="builder-start-over"]', timeout=20000)
        text = pg.inner_text("body")
        b.close()
    for m in BANNED.finditer(summ + di + res + plan + q + text): problems.append(f"banned name on screen: {m.group(0)}")
    if "Reply to" not in q and agent == "dm_setter": problems.append("queue page does not show the DM setter drafts")
    return {"ok": not problems, "problems": problems, "log": log, "ai": ai, "run_s": round(took, 1), "total_s": round(time.time() - t_all, 1)}

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--base", default="http://127.0.0.1:8850"); ap.add_argument("--times", type=int, default=1)
    ap.add_argument("--agent", default="dm_setter"); ap.add_argument("--preset", default="physio"); ap.add_argument("--shots", action="store_true")
    ap.add_argument("--session", default="", help="session token of the DEMO owner on that server")
    a = ap.parse_args(); bad = 0
    shots = pathlib.Path(__file__).resolve().parent.parent / "screens"; shots.mkdir(exist_ok=True)
    for i in range(a.times):
        try: r = click_through(a.base, a.preset, a.agent, shots if a.shots else None, session=a.session)
        except Exception as e: r = {"ok": False, "problems": [f"{type(e).__name__}: {e}"], "log": [], "ai": "-", "run_s": None, "total_s": None}
        print(f"run {i + 1}/{a.times}: {'CLEAN' if r['ok'] else 'FAILED'} · agent {r['ai']} in {r['run_s']}s · total {r['total_s']}s")
        for l in r["log"]: print("   ", l)
        for pbl in r["problems"]: print("   !!", pbl)
        bad += not r["ok"]
    sys.exit(1 if bad else 0)
