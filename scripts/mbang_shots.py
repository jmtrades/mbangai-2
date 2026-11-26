"""Before/after screenshots for the MBang AI redesign (29 Oct). Pitch demo login only (fictional data). Read-only.
Usage: .venv/bin/python scripts/mbang_shots.py before|after [outdir]"""
import json, sys
from pathlib import Path
from playwright.sync_api import sync_playwright
BASE = "http://127.0.0.1:8850"
SHOTS = [("signin", None), ("ask", "owner"), ("capabilities", "owner"), ("deliverables", "owner"), ("deliverables?id=2", "owner"), ("command", "owner"), ("home", "student"), ("coach", "student"), ("chat", "student"), ("reviewer", "student"),
         ("students", "owner"), ("queue", "owner"), ("leads", "owner"), ("onboarding", "coach"), ("settings", "owner")]
def main(phase, outdir):
    out = Path(outdir) / phase; out.mkdir(parents=True, exist_ok=True); errs_all = {}
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox", "--disable-gpu"])
        for scr, role in SHOTS:
            for vp, (w, h) in {"desktop": (1440, 900), "mobile": (390, 844)}.items():
                if vp == "mobile" and scr not in ("ask", "deliverables?id=2", "command", "home", "signin", "coach"): continue
                ctx = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=1, locale="en-GB", timezone_id="Europe/London", reduced_motion="reduce")
                pg = ctx.new_page(); errs = []
                pg.on("pageerror", lambda e, errs=errs: errs.append(str(e)))
                if role: pg.request.post(BASE + "/api/auth/demo", data=json.dumps({"role": role}), headers={"Content-Type": "application/json"})
                pg.goto(f"{BASE}/preview/" + (f"#/{scr}" if role else ""), wait_until="networkidle"); pg.wait_for_timeout(1800)
                f = out / f"{scr.replace('?id=', '-doc')}-{vp}.png"; pg.screenshot(path=str(f), full_page=True); print(f)
                if errs: errs_all[f"{scr}-{vp}"] = errs
                ctx.close()
        b.close()
    print("ERRORS", json.dumps(errs_all))
if __name__ == "__main__": main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "/workspace/strategy/MBANG_PITCH/redesign")
