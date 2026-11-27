"""Tour screenshots: DEMO workspace only (/api/auth/demo -> separate demo DB). Fails on banned names, console errors or a non-demo session."""
import os
import re, sys, json
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from playwright.sync_api import sync_playwright
BASE = "http://127.0.0.1:8850"; import os; OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "media_tour") + "/"; os.makedirs(OUT, exist_ok=True)
BANNED = re.compile(r"haynes|fladlien|\bdevin\b|m\s?-?bang(?!\s+AI\b)(?!'s method)|megalodon", re.I)   # the owner product name "MBang AI" is allowed
ONLY = set(sys.argv[1:])
SHOTS = [("signin", None, None, 0), ("dayone", "owner", "dayone", 0), ("coach", "student", "coach", 0), ("onboarding", "coach", "onboarding", 0),
         ("reviewer", "student", "reviewer", 0), ("reviewer-ex", "student", "reviewer", 1), ("queue", "owner", "queue?item=4136", 0),
         ("accountability", "coach", "accountability", 0), ("command", "owner", "command", 0)]
from operator_ai import throttle; throttle.wait()
probs = []
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox", "--renderer-process-limit=2", "--disable-gpu", "--autoplay-policy=no-user-gesture-required"])
    for name, role, scr, scroll in SHOTS:
        if ONLY and name not in ONLY: continue
        ctx = b.new_context(viewport={"width": 1600, "height": 900}, device_scale_factor=1.2, locale="en-GB", timezone_id="Europe/London", reduced_motion="reduce")
        pg = ctx.new_page(); errs = []
        pg.on("console", lambda m, errs=errs: m.type == "error" and errs.append(m.text)); pg.on("pageerror", lambda e, errs=errs: errs.append(str(e)))
        if role:
            pg.request.post(BASE + "/api/auth/demo", data=json.dumps({"role": role}), headers={"Content-Type": "application/json"})
            me = pg.request.get(BASE + "/api/me").json()
            if not me["user"].get("demo"): probs.append(f"{name}: NOT a demo session"); ctx.close(); continue
            pg.goto(f"{BASE}/preview/#/{scr}"); pg.wait_for_selector("main h1", timeout=20000)
            pg.wait_for_function("() => !document.querySelector('main .animate-pulse')", timeout=25000)
        else:
            pg.goto(f"{BASE}/preview/"); pg.wait_for_selector("text=Sign in", timeout=20000)
        pg.wait_for_timeout(1200)
        if scroll: pg.evaluate("document.querySelector('[aria-label=\"Example creatives\"]').scrollIntoView({block:'center'})"); pg.wait_for_timeout(800)
        pg.screenshot(path=OUT + name + ".png")
        t = pg.inner_text("body"); bn = BANNED.findall(t)
        if bn or errs: probs.append(f"{name}: banned={bn} errors={errs[:3]}")
        ctx.close()
    b.close()
print("problems:", probs or "none")
