"""End-to-end UI flows for the §12 parity screens (headless Chrome, DEMO workspace). Each flow clicks through the real UI against the
running app and screenshots the result. Creates DEMO drafts only (approval queue); nothing is sent. Fails on console errors / 5xx.
Usage: .venv/bin/python scripts/web_flows.py"""
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
BASE = "http://127.0.0.1:8850"; OUT = Path(__file__).resolve().parent.parent / "screens" / "web" / "flows"

def run():
    OUT.mkdir(parents=True, exist_ok=True); fails = []
    with sync_playwright() as p:
        from operator_ai import throttle; throttle.wait()   # screenshots wait while free memory < 2 GB or load is high
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox", "--renderer-process-limit=2", "--disable-gpu"])
        def page(role):
            ctx = b.new_context(viewport={"width": 1440, "height": 1000}, locale="en-GB", timezone_id="Europe/London"); pg = ctx.new_page(); errs = []
            pg.on("console", lambda m: m.type == "error" and errs.append(m.text)); pg.on("response", lambda r: r.status >= 500 and errs.append(f"{r.status} {r.url}"))
            pg.request.post(f"{BASE}/api/auth/demo", data={"role": role}); return pg, errs
        def shot(pg, name, errs):
            pg.wait_for_timeout(600); pg.screenshot(path=str(OUT / f"{name}.png"), full_page=True); print(name, "errors:" if errs else "OK", errs[:3]); fails.extend(errs)

        pg, e = page("student"); pg.goto(f"{BASE}/preview/#/chat"); pg.get_by_role("button", name="New chat").first.click()
        pg.get_by_label("Message").fill("How do I get more people to show up to my calls?"); pg.get_by_role("button", name="Send").click()
        pg.wait_for_selector("text=/Covered|Partly covered|Not covered/", timeout=60000); shot(pg, "chat-answer", e)
        pg.get_by_role("button", name="Voice call", exact=True).click(); pg.get_by_role("checkbox").check(); pg.get_by_role("button", name="Start call").click()
        pg.get_by_label("Say something").fill("What should my show rate be?"); pg.get_by_role("button", name="Say", exact=True).click()
        pg.wait_for_timeout(4000); shot(pg, "voice-call", e); pg.get_by_role("button", name="End call").click(); pg.wait_for_selector("text=Recap"); shot(pg, "voice-recap", e)

        pg, e = page("closer"); pg.goto(f"{BASE}/preview/#/calls"); pg.wait_for_selector("text=1. Consent")
        for cb in pg.get_by_role("checkbox").all(): cb.check()
        pg.get_by_role("button", name="Record consent").click(); pg.wait_for_selector("text=/Recorded #/")
        pg.get_by_role("button", name="Review the call").click(); pg.wait_for_selector("text=Biggest leak", timeout=30000); shot(pg, "call-review", e)
        pg.get_by_role("tab", name="Rep trends").click(); shot(pg, "call-trends", e)

        pg, e = page("owner"); pg.goto(f"{BASE}/preview/#/deck"); pg.get_by_role("button", name="Build the outline").click(); pg.wait_for_selector("text=Canva brief"); shot(pg, "deck-outline", e)
        pg.goto(f"{BASE}/preview/#/workers"); pg.wait_for_selector("text=Lead rescue"); pg.get_by_role("button", name="Lead rescue").click()
        pg.get_by_role("button", name="Run on connector data (DEMO fixture)").click(); pg.wait_for_selector("text=/quiet leads ranked/", timeout=30000); shot(pg, "worker-lead-rescue", e)
        pg.goto(f"{BASE}/preview/#/channels"); pg.get_by_role("button", name="Make a code").click(); pg.wait_for_selector("text=/\\/start [A-F0-9]{6}/")
        pg.get_by_title("Send it as this member").click(); pg.wait_for_timeout(800); pg.get_by_role("button", name="/ask how do I raise my show rate?").click()
        pg.wait_for_selector("text=Waiting for approval", timeout=30000); pg.wait_for_timeout(1500); shot(pg, "telegram-sim", e)
        pg.goto(f"{BASE}/preview/#/console"); pg.get_by_role("tab", name="Recent queries").click(); pg.wait_for_selector("text=Questions"); shot(pg, "console-queries", e)
        pg.get_by_role("tab", name="Engagement alerts").click(); pg.wait_for_selector("text=/Engagement alerts \\(/"); shot(pg, "console-alerts", e)
        pg.get_by_role("tab", name="Connectors and MCP").click(); pg.get_by_role("button", name="Preview").first.click(); pg.wait_for_timeout(800); shot(pg, "console-connectors", e)
        pg.get_by_role("tab", name="Personality").click(); pg.wait_for_selector("text=Owner display name"); shot(pg, "console-personality", e)
        pg.get_by_role("tab", name="Lead magnets").click(); pg.wait_for_timeout(1200); shot(pg, "console-lead-magnets", e)
        pg.get_by_role("tab", name="Integrations").click(); pg.wait_for_selector("text=/Integrations/"); pg.wait_for_timeout(800); shot(pg, "console-integrations", e)
        pg.goto(f"{BASE}/preview/#/channels"); pg.get_by_role("tab", name="Slack").click(); pg.wait_for_timeout(1000); shot(pg, "channels-slack", e)
        pg.get_by_role("tab", name="Phone call").click(); pg.wait_for_timeout(1000); shot(pg, "channels-phone", e)
        b.close()
    if fails: print("FAILED:", len(fails)); sys.exit(1)

if __name__ == "__main__": run()
