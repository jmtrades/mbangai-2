"""Headless page capture + layout checks (Playwright, system Chrome). Used by tests/test_ui_headless.py (temp server) and
scripts/capture_screens.py (live server, read-only navigation: tab clicks only issue GETs)."""
import shutil, time
from pathlib import Path

from .chrome_bin import path as _chrome_path, available as _chrome_ok
CHROME = _chrome_path() if _chrome_ok() else None
TABS = {"owner": ["Day One", "Command Centre", "Student Coach", "Work Reviewer", "Sales Agent", "Webinar Ops", "Ads Ops", "Onboarding", "Accountability", "Weekly Check-in",
                  "Client Fulfilment", "Webinar Chain", "Diagnostic", "Self-Critique", "Coaching", "Approval Queue", "Actions", "Evals", "Settings", "Audit Log"],
        "setter": ["Student Coach", "Work Reviewer", "Sales Agent", "Webinar Ops", "Self-Critique", "Approval Queue"],
        "closer": ["Sales Agent", "Approval Queue"], "coach": ["Onboarding", "Accountability", "Client Fulfilment", "Webinar Chain", "Diagnostic", "Self-Critique", "Coaching", "Approval Queue"], "student": ["Student Coach", "Coaching", "Weekly Check-in"]}
VIEWPORTS = {"desktop": {"width": 1440, "height": 900}, "mobile": {"width": 390, "height": 844}}
EXTRA_VIEWPORTS = {"loom": {"width": 1280, "height": 720}}   # Loom recording frame (1280x720); opt-in, not part of the default sweep
SETTLE_JS = "() => !document.querySelector('#main .skel') || document.querySelector('#main .err')"

def slug(t): return t.lower().replace(" ", "-")

def capture(base, out_dir=None, roles=None, viewports=None, full_page=True):
    """Visit every tab for each role/viewport. Returns (problems, shots, first_paint_s). Never clicks action buttons."""
    from playwright.sync_api import sync_playwright
    out = Path(out_dir) if out_dir else None
    if out: out.mkdir(parents=True, exist_ok=True)
    problems, shots, fp = [], [], None
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, headless=True, args=["--no-sandbox"])
        for vp_name in (viewports or VIEWPORTS):
            for role in (roles or TABS):
                ctx = b.new_context(viewport={**VIEWPORTS, **EXTRA_VIEWPORTS}[vp_name], device_scale_factor=2 if vp_name in ("mobile", "loom") else 1)
                pg = ctx.new_page(); errs = []
                pg.on("console", lambda m: m.type == "error" and errs.append(f"console: {m.text}"))
                pg.on("pageerror", lambda e: errs.append(f"pageerror: {e}"))
                pg.on("response", lambda r: r.status >= 500 and errs.append(f"HTTP {r.status} {r.url}"))
                t = time.time(); pg.goto(base + "/classic/"); pg.wait_for_selector("#login .roles button", state="attached", timeout=20000)
                fp = fp if fp is not None else time.time() - t
                if pg.is_visible("#login"):
                    pg.click(f"#login .roles button:has-text('{role}')")
                else:   # already signed in (shared cookie) -> switch role
                    pg.select_option("#roleSw", role)
                pg.wait_for_selector("#nav button", timeout=20000)
                for tab in TABS[role]:
                    pg.click(f"#nav button:has-text('{tab}')")
                    pg.wait_for_function(SETTLE_JS, timeout=20000); pg.wait_for_timeout(400)
                    where = f"{vp_name}/{role}/{tab}"
                    if pg.query_selector("#main .err"): problems.append(f"{where}: error state shown: {pg.inner_text('#main .err')[:160]}")
                    over = pg.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
                    if over > 2: problems.append(f"{where}: page overflows horizontally by {over}px")
                    if out and (role == "owner" or vp_name in ("desktop", "loom")):
                        f = out / f"{vp_name}_{role}_{slug(tab)}.png"; pg.screenshot(path=str(f), full_page=full_page); shots.append(str(f))
                problems += [f"{vp_name}/{role}: {e}" for e in errs]
                ctx.close()
        b.close()
    return problems, shots, fp
