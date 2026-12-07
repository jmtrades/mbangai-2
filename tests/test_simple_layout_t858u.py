"""t858u (2 Dec 2026): the simple layout is the default member UI: one chat as home, a thin rail (new chat, search, history) and ONE menu
holding everything else; unproven agentic features are listed as "Coming soon" and can't be clicked; the classic layout stays one click away
and every existing #/route still resolves. Static checks on the web source (the headless UI sweep covers rendering)."""
import re
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web" / "src"
read = lambda p: (WEB / p).read_text(encoding="utf-8")


def test_simple_is_the_default_and_classic_is_reversible():
    s = read("lib/layout.ts")
    assert 'localStorage.getItem(KEY) !== "classic"' in s   # anything but an explicit "classic" choice is simple
    assert "setSimple(false)" in read("components/SimpleMenu.tsx") and "setSimple(true)" in read("views/Agent.tsx")


def test_everyone_lands_on_the_chat_in_simple_mode():
    a = read("App.tsx")
    # ui-search-fixes (2 Dec): the chat is the landing page in BOTH layouts (a stale "classic" choice landed members on #/start)
    assert re.search(r'const first = allowed\.some\(\(s\) => s\.key === "agent"\) \? allowed\.find\(\(s\) => s\.key === "agent"\)', a)
    assert 'data-testid="simple-shell"' in a and "Back to chat" in a   # other screens: a slim bar, no second sidebar
    assert "can={has}" in a   # the menu only lists screens this role can open


def test_one_menu_lists_the_rest_and_marks_unproven_agentic_features():
    m = read("components/SimpleMenu.tsx")
    for k in ("connections", "settings", "queue", "help", "start"): assert f'key: "{k}"' in m
    soon = re.search(r"COMING_SOON[^=]*= \[(.*?)\];", m, re.S).group(1)
    for label in ("Autopilot goals", "Your computer", "Phone line"): assert label in soon
    assert "Voice and video calls" not in soon and "label: VIDEO_CALL.menu" in m   # t990u: the row works and opens /video-call
    assert 'aria-disabled="true"' in m and "onClick" not in m.split("COMING_SOON.map")[1].split("</div>")[0]


def test_simple_home_is_one_question_and_one_box():
    g = read("views/Agent.tsx")
    home = g.split('data-testid="simple-home"')[1].split("  );\n")[0]
    assert "{composer}" in home and "QuickWin" not in home and "Checklist" not in home and "ScalingWelcome" not in home
    assert "First win in 10 minutes" in home and "#/deliverables" in home
    assert 'data-testid="simple-rail"' in g and "<SimpleMenu" in g
