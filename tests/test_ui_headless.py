"""Headless UI test (app testing, not the desktop browser): runs its OWN server on a spare port with a temp data dir and AI
disabled, signs in as every DEMO role at desktop and mobile size, opens every tab and fails on console errors, page errors,
5xx responses, error states or horizontal overflow. Saves a screenshot of every page to screens/."""
import os, shutil, socket, subprocess, sys, tempfile, time
from pathlib import Path
import pytest, httpx

pytest.importorskip("playwright.sync_api")
from operator_ai import screens
ROOT = Path(__file__).resolve().parent.parent

def _port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p

@pytest.fixture(scope="module")
def server():
    if not screens.CHROME: pytest.skip("no Chrome/Chromium on this machine")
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

@pytest.mark.parametrize("vp", list(screens.VIEWPORTS))
def test_every_page_renders_cleanly(server, vp):
    problems, shots, fp = screens.capture(server, ROOT / "screens", viewports=[vp])
    assert not problems, "\n".join(problems)
    assert len(shots) >= len(screens.TABS["owner"]), shots
    assert fp < 3, f"first paint {fp:.1f}s"

def test_demo_run_path_renders(server):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=screens.CHROME, headless=True, args=["--no-sandbox"])
        pg = b.new_page(viewport=screens.VIEWPORTS["desktop"]); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(server + "/classic/"); pg.click("#login .roles button:has-text('owner')"); pg.wait_for_selector("#demoBtn")
        pg.click("#demoBtn"); pg.wait_for_selector("#demoOut .btns button", timeout=120000)
        txt = pg.inner_text("#demoOut")
        assert "Lead scored" in txt and "PAUSED" in txt and "Rules-only output" in txt   # AI disabled here -> labelled fallback
        pg.screenshot(path=str(ROOT / "screens/desktop_owner_demo-run-result.png"), full_page=True)
        b.close()
    assert not errs, errs
