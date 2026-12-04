"""t935u: Wikimedia answers 403 to readers whose user agent has no contact URL, and the robots.txt 403 then made every Wikipedia link
'blocked by robots'. Every reader UA carries the contact URL; the owner view says its approvals count is across all members."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_reader_user_agents_carry_a_contact_url():
    from operator_ai import browse, browser_service, link_reader
    for ua in (browse.UA, browser_service.UA, link_reader.UA):
        assert "MBangAI-reader/1.0" in ua and "+https://mbangai.com/support" in ua
    assert browser_service.ROBOTS_UA == "MBangAI-reader"


def test_owner_approvals_label_says_all_members():
    src = (ROOT / "web/src/views/OwnerInsights.tsx").read_text()
    assert 'label="Approvals waiting (all members)"' in src
    assert "across all members" in src


def test_triage_button_explains_why_it_is_disabled():
    src = (ROOT / "web/src/components/WebinarAttendance.tsx").read_text()
    assert re.search(r"No registrants yet|No one to follow up yet", src)
