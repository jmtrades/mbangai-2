"""B-06g (MASTER_LAUNCH_PROMPT_20261202), first part: the classic layout (one tap away in the simple menu) listed "Goals" (the goal
engine, i.e. Autopilot goals: Coming soon) as a normal, clickable screen for members, and had no Coming soon list at all. Members now
get the same greyed, not-clickable list in the classic rail, and Goals is not in their rail, finder or deep links. Owners keep it."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "web" / "src" / "App.tsx").read_text(encoding="utf-8")
MENU = (ROOT / "web" / "src" / "components" / "SimpleMenu.tsx").read_text(encoding="utf-8")


def test_b06g_goals_screen_is_not_offered_to_members():
    keys = re.search(r"MEMBER_COMING_SOON = \[([^\]]*)\]", APP).group(1)
    assert '"goal-engine"' in keys
    base = next(l for l in APP.splitlines() if l.lstrip().startswith("const base = SCREENS.filter"))
    assert "me.tenant && (MEMBER_HIDDEN.includes(s.key) || MEMBER_COMING_SOON.includes(s.key))" in base   # members only (me.tenant)


def test_b06g_classic_rail_shows_the_coming_soon_list_to_members():
    side = APP[APP.index("<Sidebar items="):]
    side = side[:side.index("<TopBar")]
    assert "{me.tenant && <ComingSoonList dark />}" in side


def test_b06g_one_shared_list_greyed_and_not_clickable():
    assert MENU.count("<ComingSoonList") == 1 and MENU.count("{COMING_SOON.map") == 1
    comp = MENU[MENU.index("export function ComingSoonList"):MENU.index("export function SimpleMenu")]
    assert 'aria-disabled="true"' in comp and "onClick" not in comp and "href" not in comp and "<button" not in comp
