"""Headless screenshots of the new React preview (/preview/) with Chrome at /usr/bin/google-chrome.
Signs in to the DEMO workspace per role, opens each screen, waits for data, fails on console errors / HTTP 5xx / banned names.
Usage: .venv/bin/python scripts/web_shots.py [screen ...]   (screens: command coach queue diagnostic)"""
import re, sys, json, time
from pathlib import Path
from playwright.sync_api import sync_playwright
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

BASE = "http://127.0.0.1:8850"
OUT = Path(__file__).resolve().parent.parent / "screens" / "web"
# Which role views each screen (owner for owner screens; student for the student-facing coach view too).
# Entries: role, or (role, hash query, file suffix) to open a specific saved item. All read-only: nothing is clicked, no AI runs.
PLAN = {"dayone": ["owner"], "reviewer": ["owner", "student"], "critique": ["setter"], "sales": ["setter", "owner"], "accountability": ["coach"], "onboarding": ["coach"], "checkin": ["student", "coach"], "webinar": ["owner"], "ads": ["owner"], "fulfilment": ["coach"], "evals": ["owner"], "audit": ["owner"], "command": ["owner"], "coach": ["student", "coach"],
        "queue": ["owner", ("owner", "item=4137", "-asset"), ("owner", "item=4136", "-showup"), ("coach", "", "")], "diagnostic": ["coach"],
        "chain": ["owner", "coach", ("owner", "step=5", "-step5")], "coaching": ["student", "coach"], "students": ["coach", "owner"], "leads": ["setter", "owner"],
        "actions": ["owner"], "settings": ["owner"],
        "chat": ["student", "owner"], "profile": ["student"], "workers": ["owner", "student"], "calls": ["closer", "owner"], "deck": ["student", "owner"],
        "channels": ["owner"], "console": ["owner"], "pipeline": ["owner"]}   # G35: pipeline + calls checked at 390px for overflow and overlap
VIEWPORTS = {"desktop": (1440, 900), "mobile": (390, 844)}
BANNED_ALL = re.compile(r"haynes|fladlien|\bdevin\b", re.I)                   # never on any MBang-facing screen
BANNED_STUDENT = re.compile(r"haynes|fladlien|\bdevin\b|m\s?-?bang|megalodon", re.I)   # student views: no source or business names

# G35: scrolled to the bottom, the floating "I'm stuck" button must not cover any control in the page (bounding-box intersection)
STUCK_OVERLAP = """() => { window.scrollTo(0, document.documentElement.scrollHeight); const s = document.querySelector('[data-stuck-button]'); if (!s) return false;
  const a = s.getBoundingClientRect(); return [...document.querySelectorAll('main button, main input, main select, main textarea, main a')].some((e) => {
  const b = e.getBoundingClientRect(); return b.width > 0 && b.height > 0 && a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom; }); }"""

def shoot(screens):
    OUT.mkdir(parents=True, exist_ok=True); report = []
    with sync_playwright() as p:
        from operator_ai import throttle; throttle.wait()   # screenshots wait while free memory < 2 GB or load is high
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox", "--renderer-process-limit=2", "--disable-gpu"])
        for scr in screens:
            for entry in PLAN[scr]:
                role, query, suffix = (entry, "", "") if isinstance(entry, str) else entry
                for vp, (w, h) in VIEWPORTS.items():
                    ctx = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=2 if vp == "mobile" else 1, locale="en-GB", timezone_id="Europe/London")
                    pg = ctx.new_page(); errs = []
                    pg.on("console", lambda m, errs=errs: m.type == "error" and errs.append("console: " + m.text))
                    pg.on("pageerror", lambda e, errs=errs: errs.append(f"pageerror: {e}"))
                    pg.on("response", lambda r, errs=errs: r.status >= 500 and errs.append(f"HTTP {r.status} {r.url}"))
                    pg.request.post(BASE + "/api/auth/demo", data=json.dumps({"role": role}), headers={"Content-Type": "application/json"})
                    t = time.time(); pg.goto(f"{BASE}/preview/#/{scr}" + (f"?{query}" if query else ""))
                    pg.wait_for_selector("main h1", timeout=20000)
                    pg.wait_for_function("() => !document.querySelector('main .animate-pulse')", timeout=25000)
                    pg.wait_for_timeout(400)
                    ready_s = round(time.time() - t, 2)
                    f = OUT / f"{scr}-{role}{suffix}-{vp}.png"; pg.screenshot(path=str(f), full_page=True)
                    text = pg.inner_text("body")
                    banned = (BANNED_STUDENT if role == "student" else BANNED_ALL).findall(text)
                    report.append({"screen": scr, "role": role, "viewport": vp, "file": str(f.relative_to(OUT.parent.parent)), "ready_s": ready_s, "errors": errs, "banned_names": banned,
                                   "demo_label": "DEMO" in text.upper(), "h_overflow": pg.evaluate("document.documentElement.scrollWidth > window.innerWidth + 1"),
                                   "stuck_overlap": pg.evaluate(STUCK_OVERLAP)})
                    ctx.close()
        b.close()
    rp = OUT / "report.json"; old = json.loads(rp.read_text()) if rp.exists() else []
    done = {r["file"] for r in report}
    rp.write_text(json.dumps([r for r in old if r["file"] not in done] + report, indent=1))
    return report

if __name__ == "__main__":
    rep = shoot(sys.argv[1:] or list(PLAN))
    for r in rep: print(r["file"], r["ready_s"], "OK" if not (r["errors"] or r["banned_names"] or r["h_overflow"] or r["stuck_overlap"]) else f"PROBLEM {r['errors']} {r['banned_names']} overflow={r['h_overflow']} stuck_overlap={r['stuck_overlap']}")
    sys.exit(1 if any(r["errors"] or r["banned_names"] or r["h_overflow"] for r in rep) else 0)
