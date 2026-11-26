"""Before/after screenshots for the UI redesign (22 Oct overnight order). DEMO login only (pitch demo workspace, fictional data).
Usage: .venv/bin/python scripts/redesign_shots.py before|after   -> docs/screens/<phase>/<screen>-<role>-<viewport>[-dark].png
Read-only: opens screens, never clicks a run/approve button, no AI calls."""
import json, sys
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
BASE = "http://127.0.0.1:8850"
SHOTS = [("signin", None), ("home", "student"), ("command", "owner"), ("dayone", "owner"), ("coach", "student"), ("chat", "student"), ("reviewer", "student"),
         ("onboarding", "coach"), ("queue", "owner"), ("diagnostic", "coach"), ("console", "owner"), ("settings", "owner"), ("studio", "owner"), ("scorecard", "owner")]
VIEW = {"desktop": (1440, 900), "mobile": (390, 844)}

def main(phase, only=()):
    out = ROOT / "docs" / "screens" / phase; out.mkdir(parents=True, exist_ok=True); rep = []
    from operator_ai import throttle; throttle.wait()
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox", "--renderer-process-limit=2", "--disable-gpu"])
        for scr, role in SHOTS:
            if only and scr not in only: continue
            for vp, (w, h) in VIEW.items():
                for scheme in ("light", "dark"):
                    if vp == "mobile" and scheme == "dark": continue
                    ctx = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=2 if vp == "mobile" else 1, locale="en-GB",
                                        timezone_id="Europe/London", color_scheme=scheme, reduced_motion="reduce")
                    pg = ctx.new_page(); errs = []
                    pg.on("pageerror", lambda e, errs=errs: errs.append(str(e)))
                    try:
                        if role: pg.request.post(BASE + "/api/auth/demo", data=json.dumps({"role": role}), headers={"Content-Type": "application/json"})
                        pg.goto(f"{BASE}/preview/" + (f"#/{scr}" if role else ""))
                        pg.wait_for_selector("h1", timeout=20000)
                        try: pg.wait_for_function("() => !document.querySelector('main .animate-pulse')", timeout=20000)
                        except Exception: pass
                        try: pg.wait_for_load_state("networkidle", timeout=15000)
                        except Exception: pass
                        pg.wait_for_timeout(600)
                        f = out / f"{scr}-{role or 'public'}-{vp}{'-dark' if scheme == 'dark' else ''}.png"
                        pg.screenshot(path=str(f), full_page=(vp == "desktop" and scr not in ("signin",)))
                        rep.append({"file": str(f.relative_to(ROOT)), "errors": errs, "h1": pg.inner_text("h1")[:80]})
                    except Exception as e:
                        rep.append({"screen": scr, "vp": vp, "scheme": scheme, "skipped": type(e).__name__})
                    ctx.close()
        b.close()
    (out / "report.json").write_text(json.dumps(rep, indent=1))
    for r in rep: print(r)

if __name__ == "__main__": main(sys.argv[1] if len(sys.argv) > 1 else "before", tuple(sys.argv[2:]))
