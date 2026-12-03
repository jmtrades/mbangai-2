"""B-06g: the "Coming soon" labelling audit (Junior's decision t854u/t858u, recorded in member_features.COMING_SOON).

Every unproven agentic capability is either backed by a check (member_features.PROVEN: the test file exists) or listed in COMING_SOON with
a reason; the one menu shows exactly the labelled ones greyed and not clickable; and chat never starts one for a member: the member
computer's route stays shut without the computer, goals don't start from a member's chat, and a database web app gets a plain
"Coming soon" sentence instead of a build."""
import re
from pathlib import Path

from operator_ai import goals, member_features as MF, system_builder as S
from operator_ai.agentpc import chat as A

ROOT = Path(__file__).resolve().parents[1]
MENU = (ROOT / "web" / "src" / "components" / "SimpleMenu.tsx").read_text(encoding="utf-8")
MEMBER = {"username": "m1", "role": "member"}


def test_every_capability_is_proven_or_coming_soon_with_a_reason():
    assert MF.COMING_SOON and MF.PROVEN and not set(MF.COMING_SOON) & set(MF.PROVEN)
    for k, v in MF.COMING_SOON.items(): assert len(v["why"]) > 20, k
    for k, v in MF.PROVEN.items(): assert (ROOT / v["test"]).is_file(), (k, v["test"])
    for must in ("autopilot.goals", "computer", "voice.calls", "phone.line", "publish.social", "ads.spend_changes", "send.sms_whatsapp", "calendar.booking_notify"):
        assert must in MF.COMING_SOON or must in MF.PROVEN, must


def test_the_menu_greys_out_exactly_the_labelled_capabilities():
    block = MENU[MENU.index("export const COMING_SOON"):MENU.index("];", MENU.index("export const COMING_SOON"))]
    labels = set(re.findall(r'label: "([^"]+)"', block))
    assert labels == {v["label"] for v in MF.COMING_SOON.values() if v["label"]}
    assert 'aria-disabled="true"' in MENU and 'data-testid="coming-soon"' in MENU
    row = MENU[MENU.index("COMING_SOON.map"):MENU.index("))}", MENU.index("COMING_SOON.map"))]
    assert "onClick" not in row and "href" not in row   # not clickable


def test_chat_never_starts_a_coming_soon_capability_for_a_member(monkeypatch):
    monkeypatch.setattr(A, "enabled_for", lambda u: False)            # Render: no member computer
    assert A.route("use my computer to scrape https://example.com into a csv", None, MEMBER) is None
    assert goals.route("hire me a VA and find me 10 prospects and draft openers", None, MEMBER) is None
    r = S.build(MEMBER, "Build me a working booking app with a database", "webapp")
    assert r["status"] == "beta" and "/api/mbang/webapps/studio" in r["text"] and not r["files"]   # launch-push: web apps are Beta, not Coming soon
    assert MF.beta("build.webapp") and not MF.coming_soon("build.webapp") and MF.coming_soon("computer")
