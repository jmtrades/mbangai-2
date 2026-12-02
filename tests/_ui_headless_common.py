"""Shared server fixture for the headless UI tests (tests/test_ui_headless*.py). B-03 (2 Dec 2026): the one file took ~400 s
(two full screen sweeps plus the demo run), over CI's 300 s per-file cap, so it is split into three files with the same checks."""
from pathlib import Path
import pytest

from operator_ai import screens
from tests._ui_server import Server
ROOT = Path(__file__).resolve().parent.parent

def make_server():
    if not screens.CHROME: pytest.skip("no Chrome/Chromium on this machine")
    if not (ROOT / "web/dist/index.html").exists(): pytest.skip("web/dist not built (npm run build)")
    s = Server(); s.sessions = {r: s.session(r) for r in screens.ROLES}
    return s


def sweep(server, vp):
    problems, shots, fp = screens.capture(server.base, ROOT / "screens", viewports=[vp], sessions=server.sessions)
    assert not problems, "\n".join(problems)
    owner_n = len([x for x in shots if f"{vp}_owner_" in x])
    assert owner_n >= 20, shots          # the owner reaches every area (was 20 classic tabs)
    assert fp < 3, f"first paint {fp:.1f}s"
