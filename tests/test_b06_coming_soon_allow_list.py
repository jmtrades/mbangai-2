"""B-06 (MASTER_LAUNCH_PROMPT_20261202): Junior chose "Coming soon" for unproven agentic features (t854u). The old C-21 rule
("fix or hide, never coming soon") becomes an explicit allow-list: member_features.COMING_SOON. The menu shows exactly those items,
greyed and not clickable, and the decision is recorded in member_features.py. Accidental placeholders are still caught by
scripts/gate_no_placeholder.py (tests/test_gate_no_placeholder.py)."""
import re
from pathlib import Path

from operator_ai import member_features as mf

ROOT = Path(__file__).resolve().parents[1]
MENU = ROOT / "web" / "src" / "components" / "SimpleMenu.tsx"


def _menu_items():
    src = MENU.read_text(encoding="utf-8")
    block = src[src.index("export const COMING_SOON"):]
    block = block[:block.index("];")]
    return re.findall(r'label: "([^"]+)"', block)


def test_b06_menu_coming_soon_items_equal_the_allow_list():
    assert sorted(_menu_items()) == sorted(v["label"] for v in mf.COMING_SOON.values() if v["label"])   # chat-only items have no menu label
    for k in ("autopilot.goals", "computer", "voice.calls", "phone.line"):   # the four the prompt names (E-08); keys from master's B-06g list
        assert mf.coming_soon(k) and mf.COMING_SOON[k]["why"], k


def test_b06_menu_items_are_greyed_and_not_clickable():
    src = MENU.read_text(encoding="utf-8")
    row = src[src.index("{COMING_SOON.map"):]
    row = row[:row.index("))}")]
    assert 'aria-disabled="true"' in row and 'data-testid="coming-soon"' in row
    assert "onClick" not in row and "href" not in row and "<button" not in row.lower()


def test_b06_decision_is_recorded_and_the_old_rule_is_gone():
    doc = mf.__doc__
    assert "t854u" in doc and "COMING_SOON" in doc and "gate_no_placeholder" in doc
    assert 'never shown broken, half-built or "coming soon"' not in doc
