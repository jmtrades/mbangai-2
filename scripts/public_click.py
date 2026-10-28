"""Headless click-through of EVERY screen through the PUBLIC URL as the real owner (owner-live; password read from the 600 file,
never printed). Per screen: load time, API calls (status + duration), console errors, error boxes, empty states. Then clicks every
SAFE visible button/tab on the screen (anything that could send, spend AI budget, write real data, connect, delete or sign out is
skipped by label) and records what each click did. Nothing is sent; no agent runs are started.
Output: qa/public_click.json (+ screenshots in qa/click/). Usage: .venv/bin/python scripts/public_click.py https://<public-url> [--screens a,b]"""
import json, re, sys, time, pathlib
from playwright.sync_api import sync_playwright
ROOT = pathlib.Path(__file__).resolve().parents[1]; OUT = ROOT / "qa"; SHOTS = OUT / "click"; SHOTS.mkdir(parents=True, exist_ok=True)
BASE = sys.argv[1].rstrip("/"); ONLY = sys.argv[sys.argv.index("--screens") + 1].split(",") if "--screens" in sys.argv else None
NAME = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else "public_click.json"
PW = (ROOT / "data/live_owner_password.txt").read_text().strip()
UNSAFE = re.compile(r"send|approve|reject|delete|remove|reset|sign ?out|log ?out|connect|disconnect|save|upload|import|sync|start|stop|burst|"
                    r"publish|go live|record|call|run|ask|generate|build|create|review|score|draft|write|rewrite|translate|answer|submit|apply|"
                    r"restore|backup|revoke|invite|pay|buy|enable|disable|switch|turn|archive|clear|retry|test|check|verify|refresh|launch|"
                    r"add|new|edit|onboard|fill|grade|critique|forecast|plan|analy|diagnos|transcrib|clone|consent|rotate|purge|reindex|rebuild|"
                    r"mark|assign|book|schedule|claim|export|download|copy|play|speak|listen|mic|voice|tts|go\b|▶", re.I)
SCREENS = ["home","live","lab","dayone","command","builder","workspace","chat","coach","profile","workers","reviewer","coaching","students",
           "accountability","onboarding","checkin","voice","crm","studio","leads","sales","critique","calls","deck","chain","webinar","ads",
           "fulfilment","diagnostic","scorecard","console","kbimport","inbox","channels","queue","actions","evals","audit","settings"]
res = {"base": BASE, "screens": {}, "started": time.strftime("%F %T %Z")}
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", headless=True, args=["--no-sandbox", "--disable-gpu"])
    ctx = b.new_context(viewport={"width": 1440, "height": 1000}, extra_http_headers={"ngrok-skip-browser-warning": "1"}, locale="en-GB", timezone_id="Europe/London")
    pg = ctx.new_page(); pg.set_default_timeout(20000); cur = {"api": [], "console": [], "pageerr": []}
    t0s = {}
    pg.on("request", lambda r: t0s.__setitem__(id(r), time.time()))
    def on_resp(r):
        if "/api/" in r.url or r.status >= 400:
            cur["api"].append({"url": r.url.replace(BASE, ""), "status": r.status, "s": round(time.time() - t0s.get(id(r.request), time.time()), 2), "m": r.request.method})
    pg.on("response", on_resp)
    pg.on("console", lambda m: m.type == "error" and cur["console"].append(m.text[:300]))
    pg.on("pageerror", lambda e: cur["pageerr"].append(str(e)[:300]))
    pg.goto(BASE + "/", wait_until="networkidle")
    signin = {"pitch_demo_visible": pg.get_by_text("Pitch demo").count() > 0, "classic_link_visible": pg.get_by_text("Use the classic interface").count() > 0}
    pg.screenshot(path=str(SHOTS / "_signin.png"))
    pg.get_by_label("Username").fill("owner-live"); pg.get_by_label("Password").fill(PW); pg.get_by_role("button", name="Sign in").click()
    pg.wait_for_timeout(4000); signin["signed_in"] = pg.get_by_label("Password").count() == 0; res["signin"] = signin; print("signin", signin, flush=True)
    for key in (ONLY or SCREENS):
        cur["api"].clear(); cur["console"].clear(); cur["pageerr"].clear(); t = time.time()
        pg.goto(f"{BASE}/#/{key}"); 
        try: pg.wait_for_load_state("networkidle", timeout=45000)
        except Exception: pass
        try: pg.locator("main [aria-busy=true]").first.wait_for(state="detached", timeout=30000)  # no eval: the app's CSP blocks it
        except Exception: pass
        load = round(time.time() - t, 1); pg.wait_for_timeout(800)
        main = pg.locator("main")
        alerts = [a.inner_text()[:200] for a in main.locator("[role=alert]").all() if a.is_visible()]
        empties = [e.inner_text().replace("\n", " / ")[:160] for e in main.locator("div.border-dashed").all() if e.is_visible()]
        title = pg.title(); pg.screenshot(path=str(SHOTS / f"{key}.png"), full_page=True)
        r = {"title": title, "load_s": load, "alerts": alerts, "empties": empties, "api_errors": [a for a in cur["api"] if a["status"] >= 400],
             "slow_api": [a for a in cur["api"] if a["s"] > 3], "console": list(cur["console"]), "pageerr": list(cur["pageerr"]), "clicks": [], "skipped": []}
        # safe clicks
        labels = []; idx = {}
        for i, bt in enumerate(main.locator("button, [role=tab]").all()):
            try:
                if not bt.is_visible() or not bt.is_enabled(): continue
                lab = (bt.inner_text() or bt.get_attribute("aria-label") or bt.get_attribute("title") or "").strip().replace("\n", " ")[:60]
            except Exception: continue
            if not lab: continue
            (r["skipped"] if UNSAFE.search(lab) else labels).append(lab); idx.setdefault(lab, i)
        for lab in list(dict.fromkeys(labels))[:25]:
            cur["api"].clear(); cur["console"].clear(); cur["pageerr"].clear()
            if "-v" in sys.argv: print("   click", lab, flush=True)
            try:
                el = main.locator("button, [role=tab]").nth(idx[lab])  # same element we labelled (accessible names differ from inner text)
                got = (el.inner_text() or el.get_attribute("aria-label") or el.get_attribute("title") or "").strip().replace("\n", " ")[:60]
                if got != lab: el = main.locator("button, [role=tab]").filter(has_text=lab.split(" ")[0]).first
                before = main.inner_text()[:20000]; tc = time.time(); el.click(timeout=5000); pg.wait_for_timeout(900)
                try: pg.wait_for_load_state("networkidle", timeout=15000)
                except Exception: pass
                after = main.inner_text()[:20000]
                al = [a.inner_text()[:160] for a in main.locator("[role=alert]").all() if a.is_visible()]
                c = {"label": lab, "changed": before != after or pg.url.split("#")[-1] != f"/{key}", "s": round(time.time() - tc, 1),
                     "alerts": [a for a in al if a not in alerts], "api_errors": [a for a in cur["api"] if a["status"] >= 400], "console": list(cur["console"]), "pageerr": list(cur["pageerr"])}
                r["clicks"].append(c)
                if pg.url.split("#")[-1] != f"/{key}": pg.goto(f"{BASE}/#/{key}"); pg.wait_for_timeout(1500)
                pg.keyboard.press("Escape")
            except Exception as e:
                r["clicks"].append({"label": lab, "error": str(e).split("\n")[0][:160]})
        res["screens"][key] = r
        bad = len(r["alerts"]) + len(r["api_errors"]) + len(r["console"]) + len(r["pageerr"]) + sum(1 for c in r["clicks"] if c.get("error") or c.get("alerts") or c.get("api_errors") or c.get("pageerr"))
        print(f"{key:15s} load {load:5.1f}s alerts {len(r['alerts'])} empties {len(r['empties'])} apiErr {len(r['api_errors'])} slow {len(r['slow_api'])} console {len(r['console'])} clicks {len(r['clicks'])} dead {sum(1 for c in r['clicks'] if 'changed' in c and not c['changed'])} bad {bad}", flush=True)
        json.dump(res, open(OUT / NAME, "w"), indent=1)
        time.sleep(2)
    b.close()
res["finished"] = time.strftime("%F %T %Z"); json.dump(res, open(OUT / NAME, "w"), indent=1)
