"""Headless check of the locked public front door: sign-in page loads, a wrong password is refused, the real owner
(owner-live; password read from the 600 file, never printed) signs in through the UI and lands in the workspace.
Usage: .venv/bin/python scripts/public_login_check.py https://<public-url> [--shot out.png]"""
import argparse, pathlib, sys
ap = argparse.ArgumentParser(); ap.add_argument("url"); ap.add_argument("--shot", default="")
ap.add_argument("--pw-file", default=str(pathlib.Path(__file__).resolve().parents[1] / "data/live_owner_password.txt"))
a = ap.parse_args(); base = a.url.rstrip("/")
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", headless=True, args=["--no-sandbox"]); pg = b.new_page(extra_http_headers={"bypass-tunnel-reminder": "1", "ngrok-skip-browser-warning": "1"})
    pg.goto(base + "/", wait_until="networkidle")
    pw_in = pg.locator("input[type=password]").first; pw_in.wait_for(timeout=20000)
    user_in = pg.locator("input:not([type=password]):not([type=hidden])").first
    print("sign-in page: OK")
    for sel in ["[class*=demo] button", "text=/role switch|Pitch demo|demo as/i"]:
        if pg.locator(sel).count(): print("NOTE: demo control visible on page (its endpoint is blocked):", sel)
    user_in.fill("owner-live"); pw_in.fill("definitely-wrong-password"); pw_in.press("Enter"); pg.wait_for_timeout(2500)
    me = pg.evaluate("fetch('/api/me').then(r=>r.json())"); print("wrong password refused:", not me.get("user"))
    user_in.fill("owner-live"); pw_in.fill(pathlib.Path(a.pw_file).read_text().strip()); pw_in.press("Enter")
    pg.wait_for_timeout(5000)
    me = pg.evaluate("fetch('/api/me').then(r=>r.json())"); u = me.get("user") or {}
    ok = u.get("username") == "owner-live" and not u.get("demo")
    print("owner signed in:", ok, "| features:", len(me.get("features", [])))
    h = pg.evaluate("fetch('/api/health').then(r=>r.json())"); print("KB chunks:", h.get("chunks"), "| AI:", h.get("llm"))
    ck = [c for c in pg.context.cookies() if c["name"] == "opai_session"]; print("session cookie Secure+HttpOnly:", bool(ck) and ck[0]["secure"] and ck[0]["httpOnly"])
    if a.shot: pg.screenshot(path=a.shot)
    pg.evaluate("fetch('/api/auth/logout',{method:'POST'})"); b.close()
    sys.exit(0 if ok else 1)
