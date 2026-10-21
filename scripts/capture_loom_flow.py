"""Capture the Loom click path at 1280x720 (2x) on a running server, INCLUDING the interactive states:
Student Coach answer (cited) + out-of-scope refusal, and the Ads Ops go-live flow on the PRACTICE (mock) account
(build PAUSED at $0 -> owner one-tap go-live -> rollback). Writes screens/live/loom_flow_*.png and fails loudly on console errors.
It uses the AI for 2 coach answers + 1 ads build. It touches only the mock ad account (the real-account allowlist is empty).
Usage: PYTHONPATH=. .venv/bin/python scripts/capture_loom_flow.py [base]"""
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright
from operator_ai import screens
base = next((a for a in sys.argv[1:] if not a.startswith("--")), "http://127.0.0.1:8850")
out = Path("screens/live"); out.mkdir(parents=True, exist_ok=True)
errs, shots = [], []
def shot(pg, name):
    f = out / f"loom_flow_{name}.png"; pg.screenshot(path=str(f)); shots.append(str(f))
import httpx, time
for _ in range(30):   # don't record a take while the AI is degraded: wait for a real successful call
    st = httpx.get(base + "/api/health", timeout=10).json().get("ai", {}).get("state")
    if st == "connected": break
    if st in ("checking", None): time.sleep(3); continue
    time.sleep(5)
print("AI state at start:", st)
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=screens.CHROME, headless=True, args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 1280, "height": 720}, device_scale_factor=2); pg = ctx.new_page()
    pg.on("console", lambda m: m.type == "error" and errs.append(m.text)); pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.on("dialog", lambda d: d.accept())
    pg.goto(base + "/classic/"); pg.wait_for_selector("#login .roles button", state="attached")
    if pg.is_visible("#login"): pg.click("#login .roles button:has-text('owner')")
    pg.wait_for_selector("#nav button")
    # 1. Student Coach: covered + not covered
    pg.click("#nav button:has-text('Student Coach')"); pg.wait_for_selector("#q")
    for q, name in (("What are the rules for a Thunder Dome test?", "coach_answer"), ("How do I set up TikTok Shop?", "coach_not_covered")):
        prev = pg.evaluate("() => ((document.querySelector('#tr') || {}).innerText || '').match(/run #(\\d+)/)?.[1] || ''")
        pg.fill("#q", q); pg.click("#ask")
        pg.wait_for_function("prev => { const m = ((document.querySelector('#tr') || {}).innerText || '').match(/run #(\\d+) · (done|failed)/); return m && m[1] !== prev }", arg=prev, timeout=180000)
        pg.wait_for_timeout(800); pg.evaluate("() => { const c = document.querySelector('#chat'); if (c) c.lastElementChild && c.lastElementChild.scrollIntoView({block: 'start'}) }")
        pg.evaluate("() => window.scrollTo(0, 0)"); pg.wait_for_timeout(300); shot(pg, name)
        if "Retrieval-only" in pg.inner_text("#chat"): errs.append(f"{name}: answer was rules-only (AI unavailable during capture)")
    # 2. Ads Ops on the practice account: reset -> build -> go-live -> rollback
    pg.click("#nav button:has-text('Ads Ops')"); pg.wait_for_selector("#abrief")
    pg.click("button:has-text('Reset practice account')"); pg.wait_for_timeout(1200); pg.wait_for_selector("#abrief")
    shot(pg, "ads_before")
    pg.click("button:has-text('Build New Test')")
    pg.wait_for_selector("#flow", timeout=180000); pg.wait_for_timeout(600)
    pg.evaluate("() => document.querySelector('#flowWrap').scrollIntoView({block: 'start'})"); pg.evaluate("() => window.scrollBy(0, -64)"); pg.wait_for_timeout(300)
    shot(pg, "ads_built_paused")
    if "AI unavailable" in pg.inner_text("#res"): errs.append("ads build ran rules-only (AI unavailable during capture)")
    pg.click("button:has-text('Approve go-live')"); pg.wait_for_selector("#st4.live", timeout=20000); pg.wait_for_timeout(600)
    pg.evaluate("() => document.querySelector('#flowWrap').scrollIntoView({block: 'start'})"); pg.evaluate("() => window.scrollBy(0, -64)"); pg.wait_for_timeout(300)
    shot(pg, "ads_live_practice")
    pg.click("#flow button:has-text('Roll back')"); pg.wait_for_function("() => document.querySelector('#st4') && document.querySelector('#st4').innerText.includes('PAUSED')", timeout=20000)
    pg.wait_for_timeout(400); shot(pg, "ads_rolled_back")
    # 3. Actions + audit evidence
    pg.click("#nav button:has-text('Actions')"); pg.wait_for_function(screens.SETTLE_JS); pg.wait_for_timeout(500); shot(pg, "actions")
    pg.click("#nav button:has-text('Approval Queue')"); pg.wait_for_function(screens.SETTLE_JS); pg.wait_for_timeout(500); shot(pg, "queue")
    pg.click("#nav button:has-text('Evals')"); pg.wait_for_function(screens.SETTLE_JS); pg.wait_for_timeout(800); shot(pg, "evals")
    b.close()
print(f"{len(shots)} screenshots"); print("\n".join(shots))
print("console errors:", errs or "none")
sys.exit(1 if errs else 0)
