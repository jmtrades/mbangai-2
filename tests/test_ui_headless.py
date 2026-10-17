"""Headless UI smoke test (app testing, not the desktop browser): runs its OWN server on a spare port with a temp data dir and AI
disabled, signs in as each DEMO role, opens every tab it can see and fails on console errors, page errors or 5xx responses."""
import os, shutil, socket, subprocess, sys, time, tempfile
from pathlib import Path
import pytest, httpx

CHROME = shutil.which("google-chrome") or shutil.which("chromium")
pw = pytest.importorskip("playwright.sync_api")
ROOT = Path(__file__).resolve().parent.parent

def _port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p

@pytest.fixture(scope="module")
def server():
    if not CHROME: pytest.skip("no Chrome/Chromium on this machine")
    port, d = _port(), tempfile.mkdtemp(prefix="opai_ui_")
    env = {**os.environ, "OPERATOR_DATA_DIR": d, "OPERATOR_DISABLE_LLM": "1", "OPERATOR_PORT": str(port)}
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "operator_ai.app:app", "--host", "127.0.0.1", "--port", str(port)], cwd=ROOT, env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    for _ in range(120):
        try:
            if httpx.get(base + "/ready", timeout=2).status_code == 200: break
        except Exception: pass
        time.sleep(0.5)
    yield base
    p.terminate(); p.wait(10); shutil.rmtree(d, ignore_errors=True)

TABS = {"owner": ["Command Centre", "Student Coach", "Work Reviewer", "Sales Agent", "Webinar Ops", "Ads Ops", "Onboarding", "Accountability", "Weekly Check-in",
                  "Client Fulfilment", "Approval Queue", "Actions", "Evals", "Settings", "Audit Log"],
        "setter": ["Student Coach", "Work Reviewer", "Sales Agent", "Webinar Ops", "Approval Queue"],
        "closer": ["Sales Agent", "Approval Queue"], "coach": ["Onboarding", "Accountability", "Client Fulfilment", "Approval Queue"], "student": ["Student Coach", "Weekly Check-in"]}

@pytest.mark.parametrize("role", list(TABS))
def test_every_tab_renders_without_errors(server, role):
    with pw.sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, headless=True, args=["--no-sandbox"])
        pg = b.new_page(viewport={"width": 1440, "height": 900})
        errs = []
        pg.on("console", lambda m: m.type == "error" and errs.append(f"console: {m.text}"))
        pg.on("pageerror", lambda e: errs.append(f"pageerror: {e}"))
        pg.on("response", lambda r: r.status >= 500 and errs.append(f"{r.status} {r.url}"))
        t = time.time(); pg.goto(server + "/"); pg.wait_for_selector("#login .roles button, #nav button", timeout=15000)
        first_paint = time.time() - t
        pg.click(f"#login .roles button:has-text('{role}')"); pg.wait_for_selector("#nav button", timeout=15000)
        for tab in TABS[role]:
            pg.click(f"#nav button:has-text('{tab}')")
            pg.wait_for_function("() => !document.querySelector('#main .skel') || document.querySelector('#main .empty, #main table, #main textarea, #main input, #main .err')", timeout=15000)
            pg.wait_for_timeout(300)
            assert not pg.query_selector("#main .err"), f"{role}/{tab} shows an error: {pg.inner_text('#main .err')}"
        b.close()
    assert not errs, errs
    assert first_paint < 3, f"first paint {first_paint:.1f}s"

def test_demo_run_path_renders(server):
    with pw.sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, headless=True, args=["--no-sandbox"])
        pg = b.new_page(); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(server + "/"); pg.click("#login .roles button:has-text('owner')"); pg.wait_for_selector("#demoBtn")
        pg.click("#demoBtn"); pg.wait_for_selector("#demoOut .btns button", timeout=120000)
        txt = pg.inner_text("#demoOut")
        assert "Lead scored" in txt and "PAUSED" in txt and "Rules-only output" in txt   # AI disabled here -> labelled fallback
        b.close()
    assert not errs, errs
