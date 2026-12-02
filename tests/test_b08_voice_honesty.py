"""B-08 (MASTER_LAUNCH_PROMPT_20261202): voice claims match live. Live today: read-aloud is a generic stock voice (working); in-app voice
and video calls have no speech engine on the server; the phone line is off. So: calls and the phone line are Coming soon wherever a
member can reach them, speaking a question is Coming soon (the chat mic is hidden), read-aloud is labelled a standard AI voice (and stays Rolling out while OPERATOR_VOICE_MEMBERS is off), and no
member-visible sentence says or implies MBang's own voice. The public page tagged calls "Rolling out" ("built, being switched on now")."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "web" / "src"
LANDING = (SRC / "door" / "Landing.tsx").read_text(encoding="utf-8")
MENU = (SRC / "components" / "SimpleMenu.tsx").read_text(encoding="utf-8")
APP = (SRC / "App.tsx").read_text(encoding="utf-8")
OWNER_ONLY = {"Console.tsx", "VoiceAgent.tsx", "Channels.tsx", "Chat.tsx", "Inbox.tsx", "MemberCall.tsx"}   # hidden from members (MEMBER_HIDDEN / owner screens)


def test_b08_calls_and_phone_line_are_coming_soon_in_the_member_menu():
    soon = re.findall(r'label: "([^"]+)"', MENU[MENU.index("export const COMING_SOON"):MENU.index("];", MENU.index("export const COMING_SOON"))])
    assert "Voice and video calls" in soon and "Phone line" in soon
    hidden = re.search(r"MEMBER_HIDDEN = \[([^\]]*)\]", APP).group(1)
    assert '"voice"' in hidden and '"channels"' in hidden                       # the #/voice and #/channels deep links are not member screens


def test_b08_public_page_marks_calls_and_speech_in_as_coming_soon():
    assert '["Live voice and video calls with the AI", "S"]' in LANDING and '["Speak your question", "S"]' in LANDING
    assert '"Coming soon" : "Rolling out"' in LANDING and "Voice is rolling out" not in LANDING
    assert '["Hear every answer read aloud", "R"]' in LANDING                    # behind OPERATOR_VOICE_MEMBERS (off): stays Rolling out (G38)
    import importlib, sys
    sys.path.insert(0, str(ROOT / "scripts"))
    pa = importlib.import_module("promise_audit")
    tags = {i: ro for _g, i, ro in pa.landing_items()}
    assert tags["Speak your question"] and tags["Live voice and video calls with the AI"]   # the audit reads "S" as not live


def test_b08_read_aloud_is_labelled_a_standard_ai_voice():
    assert "Standard AI voice, not a copy of anyone's" in MENU
    extras = (SRC / "components" / "AgentExtras.tsx").read_text(encoding="utf-8")
    assert "standard AI voice" in extras and '"AI voice on"' in extras


def test_b08_no_member_visible_copy_implies_mbangs_own_voice():
    pat = re.compile(r"(?:MBang|\{brand\}|\$\{brand\})'?s (?:own |real )?voice|in (?:MBang's|his|her) (?:own )?voice|sounds? (?:just )?like (?:MBang|him|her)\b|voice clone of", re.I)
    bad = []
    for f in list(SRC.rglob("*.tsx")):
        if f.name in OWNER_ONLY: continue
        for m in pat.finditer(f.read_text(encoding="utf-8")):
            bad.append(f"{f.relative_to(ROOT)}: {m.group(0)}")
    assert not bad, bad
