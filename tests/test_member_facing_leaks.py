"""Member screens must not name lessons, SOPs, citations or the programme library.

Staff-only branches (useStaffSources: the platform owner or a coach, with no member workspace) may.
The public landing page and /privacy are not in this set. pytest-xdist is not installed with
requirements.lock, so the file-grouping hook has to be optional or the suite cannot collect.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Copy a signed-in member reads with no staff-source gate. Landing.tsx and brand.ts stay as they are.
MEMBER_COPY = (
    "web/src/views/Knowledge.tsx",
    "web/src/components/buyer.tsx",
    "web/src/lib/docs.ts",
    "web/src/components/media.tsx",
    "web/src/components/AgentPlus.tsx",
    "web/src/views/OpsClients.tsx",
)
BANNED = ("SOP", "programme library", "module notes", "the lessons")


def _code(rel):
    import re
    text = (ROOT / rel).read_text(encoding="utf-8")
    text = re.sub(r"/\*[\s\S]*?\*/", "", text)
    return re.sub(r"//.*?$", "", text, flags=re.M)


def test_xdist_scheduler_hook_is_optional_without_the_plugin():
    from tests.conftest import pytest_xdist_make_scheduler as fn
    assert fn.pytest_impl["optionalhook"] is True


def test_member_copy_does_not_name_programme_internals():
    for rel in MEMBER_COPY:
        code = _code(rel)
        for bad in BANNED:
            assert bad not in code, (rel, bad)


def test_coach_citation_words_follow_staff_sources_not_the_workspace_role():
    """A member workspace owner has role 'owner'. That used to show 'not cited' on a partial answer."""
    src = _code("web/src/views/Coach.tsx")
    assert "showSources && covered !== null" in src
    assert "staff && covered" not in src
    assert "general expertise (not cited)" in src   # still there, only on the staff-sources branch


def test_approval_rules_research_line_does_not_say_lessons():
    from operator_ai.automation import INTERNAL
    assert "lesson" not in INTERNAL["research"][1].lower()


def test_capability_cards_a_member_sees_do_not_say_sop():
    import json
    from operator_ai.mbang import capabilities
    blob = json.dumps(capabilities())
    assert "SOP" not in blob and "sop" not in blob.lower()


def test_critique_names_sops_only_for_staff_sources():
    src = _code("web/src/views/Critique.tsx")
    assert "useStaffSources()" in src
    assert "signed SOPs" in src
    assert "your copy rules" in src
