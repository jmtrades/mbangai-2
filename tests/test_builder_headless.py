"""Headless click-through of the AI-departments pitch script on its OWN server (temp data dir, AI disabled), three times in a row,
in Chrome via Playwright. With AI off the run must still finish fast with the labelled rules fallback. Run this file on its own.
15 Nov: signs the DEMO owner in with a minted session (tests/_ui_server.py); the "Pitch demo" button no longer exists."""
import sys
from pathlib import Path
import pytest
pytest.importorskip("playwright.sync_api")
from operator_ai import screens
from tests._ui_server import Server
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

@pytest.fixture(scope="module")
def server():
    if not screens.CHROME: pytest.skip("no Chrome/Chromium on this machine")
    if not (ROOT / "web/dist/index.html").exists(): pytest.skip("web/dist not built (npm run build)")
    s = Server(prefix="opai_builder_ui_"); s.owner = s.session("owner")
    yield s
    s.close()

@pytest.mark.timeout(300)
@pytest.mark.parametrize("n", [1, 2, 3])
def test_pitch_script_click_through(server, n):
    from builder_demo_click import click_through
    r = click_through(server.base, expect_ai=False, session=server.owner)
    assert r["ok"], "\n".join(r["problems"] + r["log"])
    assert r["run_s"] < 10, r
