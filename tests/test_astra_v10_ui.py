from pathlib import Path
from operator_ai import outreach_loop
import pytest

ROOT = Path(__file__).resolve().parents[1] / "web/src"


@pytest.mark.parametrize("path", ["views/AdsOps.tsx", "views/WebinarOps.tsx"])
def test_prefill(path):
    source = (ROOT / path).read_text()
    assert "touched.current" in source and "onChange=" in source
    assert "setF(p.fields)" not in source and "=> setBrief(p.brief" not in source


@pytest.mark.parametrize("path", ["components/DeepReview.tsx", "views/Console.tsx"])
def test_clipboard(path):
    source = (ROOT / path).read_text()
    assert "await navigator.clipboard.writeText" in source and "Select and copy" in source


def test_labels():
    assert "no AI" not in outreach_loop.TEMPLATE_LABEL
    for path in ("views/Coaching.tsx", "components/CheckinReply.tsx"):
        assert "no AI used" not in (ROOT / path).read_text()
    assert "Standard draft" in (ROOT / "views/Studio.tsx").read_text()
