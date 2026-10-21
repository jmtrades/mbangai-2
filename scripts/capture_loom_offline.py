"""Zero-AI Loom walk: drives the LOOM_SCRIPT.md click path at 1280x720 as the DEMO owner and saves screens/live/loom_flow_*.png.
It refuses to run unless the target server reports the AI as disabled (start one with OPERATOR_DISABLE_LLM=1, ideally on a copied
OPERATOR_DATA_DIR), so it can never spend AI credits. It does press demo buttons (Demo run, Ask, Ads build / go-live / roll back on the
mock practice account), which write DEMO rows to that server's database.
Usage: PYTHONPATH=. .venv/bin/python scripts/capture_loom_offline.py http://127.0.0.1:8851 [out_dir]"""
import json, sys, time, urllib.request
from operator_ai.screens import CHROME
from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8851"
OUT = sys.argv[2] if len(sys.argv) > 2 else "screens/live"
h = json.load(urllib.request.urlopen(BASE + "/api/health"))
if h["ai"]["state"] != "disabled": sys.exit(f"refusing: {BASE} has the AI enabled ({h['ai']['state']}); start it with OPERATOR_DISABLE_LLM=1")
SETTLE = "() => !document.querySelector('#main .skel') || document.querySelector('#main .err')"
problems, shots = [], []
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=CHROME, headless=True, args=["--no-sandbox"])
    pg = b.new_context(viewport={"width": 1280, "height": 720}, device_scale_factor=2).new_page()
    pg.on("pageerror", lambda e: problems.append(f"pageerror: {e}")); pg.on("response", lambda r: r.status >= 500 and problems.append(f"HTTP {r.status} {r.url}"))
    pg.on("dialog", lambda d: d.accept())
    def settle(): pg.wait_for_function(SETTLE, timeout=20000); pg.wait_for_timeout(500)
    def tab(name): pg.click(f"#nav button:has-text('{name}')"); settle()
    def shot(name, sel=None):
        if sel: pg.locator(sel).first.scroll_into_view_if_needed(); pg.wait_for_timeout(300)
        f = f"{OUT}/loom_flow_{name}.png"; pg.screenshot(path=f); shots.append(f)
    pg.goto(BASE + "/classic/"); pg.wait_for_selector("#login .roles button", state="attached"); pg.click("#login .roles button:has-text('owner')"); pg.wait_for_selector("#nav button"); settle()
    tab("Day One"); shot("day_one"); shot("day_one_lanes", ".lane >> nth=3"); shot("day_one_handover", "text=The handover")
    tab("Command Centre"); pg.click("#demoBtn"); pg.wait_for_selector("#demoOut .ok, #demoOut .err", timeout=180000); pg.wait_for_timeout(500); shot("demo_run", "#demoOut")
    ai = pg.locator("#demoOut button:has-text('Sales (AI)')"); (ai if ai.count() else pg.locator("#demoOut button:has-text('Sales')")).first.click()
    pg.wait_for_selector("#modal[style*=flex]"); pg.wait_for_timeout(600); shot("sales_reply")
    f = f"{OUT}/loom_flow_sales_precall_brief.png"; pg.locator("#modalc h4:has-text('Pre-call brief')").evaluate("e => e.scrollIntoView({block: 'start'})"); pg.wait_for_timeout(300); pg.screenshot(path=f); shots.append(f)
    chip = pg.locator("#modalc .cite:not(.ext)")
    if chip.count(): chip.first.click(); pg.wait_for_timeout(1200); shot("citation_opened")
    else: problems.append("no citation chip in the sales modal")
    pg.evaluate("document.querySelector('#modal').style.display='none'")
    tab("Student Coach")
    for q, n in (("What are the rules for a Thunder Dome test?", "coach_answer"), ("How do I set up TikTok Shop?", "coach_not_covered")):
        pg.fill("#q", q); pg.click("#ask"); pg.wait_for_function("() => !document.querySelector('#ask').disabled", timeout=60000); pg.wait_for_timeout(1500); shot(n, "#chat .ans:last-of-type")
    tab("Approval Queue"); shot("queue")
    tab("Actions"); shot("actions")
    tab("Ads Ops"); pg.click("button:has-text('Reset practice')"); settle(); shot("ads_before")
    pg.click("button:has-text('Build New Test')"); pg.wait_for_selector("text=Approve go-live", timeout=60000); pg.wait_for_timeout(800); shot("ads_built_paused", "#flowWrap")
    pg.click("button:has-text('Approve go-live')"); pg.wait_for_selector("button:has-text('Roll back')", timeout=30000); pg.wait_for_timeout(800); shot("ads_live_practice", "#flowWrap")
    pg.click("button:has-text('Roll back')"); pg.wait_for_timeout(2000); shot("ads_rolled_back", "#flowWrap")
    tab("Accountability"); shot("accountability")
    tab("Evals"); shot("evals")
    b.close()
print(f"{len(shots)} screenshots"); print("\n".join(problems) or "no problems")
