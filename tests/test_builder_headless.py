"""Headless click-through of the AI-departments pitch script on its OWN server (temp data dir, AI disabled), three times in a row,
in Chrome via Playwright. With AI off the run must still finish fast with the labelled rules fallback. Run this file on its own."""
import os, shutil, socket, subprocess, sys, tempfile, time
from pathlib import Path
import pytest, httpx
pytest.importorskip("playwright.sync_api")
from operator_ai import screens
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

def _port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p

@pytest.fixture(scope="module")
def server():
    if not screens.CHROME: pytest.skip("no Chrome/Chromium on this machine")
    port, d = _port(), tempfile.mkdtemp(prefix="opai_builder_ui_")
    env = {**os.environ, "OPERATOR_DATA_DIR": d, "OPERATOR_DISABLE_LLM": "1", "OPERATOR_PORT": str(port)}
    env.pop("OPERATOR_DEMO_DB", None)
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

@pytest.mark.parametrize("n", [1, 2, 3])
def test_pitch_script_click_through(server, n):
    if not (ROOT / "web/dist/index.html").exists(): pytest.skip("web/dist not built (npm run build)")
    from builder_demo_click import click_through
    r = click_through(server, expect_ai=False)
    assert r["ok"], "\n".join(r["problems"] + r["log"])
    assert r["run_s"] < 10, r
