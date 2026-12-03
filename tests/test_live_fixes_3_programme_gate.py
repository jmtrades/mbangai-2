"""live-fixes-3 (#1): live check on 04f06593 as E2E Tester 23 (joined with a single invite): "What's the first step to land a growth
partner client? Cite the lessons." answered from the method with the note "general guidance from the built-in method ... no lesson to
cite". That note is only written when the workspace is NOT a programme member (agent.t_coach: _prog False). Single-invite workspaces are
neutral by design (tenancy.is_programme: community code, the owner's per-workspace switch, or PROGRAMME_DEFAULT_FOR_NEW_MEMBERS, default
off), so lessons are never named there. Same question, same fixtures: programme on -> lesson cites; programme off -> none.
CONTROLLED: no network, no AI."""
import pytest

from operator_ai import config
from tests.test_fixall_core_topics_cited import _wire, ws  # noqa: F401
from tests.test_live_fixes_2 import LIVE_ANSWER, PKG_METHOD, _transcripts

Q = "What's the first step to land a growth partner client? Cite the lessons."


@pytest.mark.parametrize("programme", [True, False])
def test_lesson_cites_follow_the_programme_switch(ws, tmp_path, monkeypatch, programme):
    from types import SimpleNamespace as NS
    from operator_ai import index, mbang_method, member_method
    from operator_ai.agents import coach
    monkeypatch.setattr(config, "METHOD_FILE", PKG_METHOD); mbang_method.load.cache_clear()
    root = _transcripts(tmp_path)
    _wire(monkeypatch, [("Unique Mechanism Mastery", "Name the mechanism your offer runs on and repeat it in every ad.")], LIVE_ANSWER, programme)
    monkeypatch.setattr(member_method, "_roots", lambda: (root,))
    monkeypatch.setattr(index, "get_index", lambda *a, **k: NS(search=lambda *a, **k: [], idf=lambda t: 1.0))
    out = coach.run(Q, [], "priya")
    if programme:
        assert out["citations"] and any("client" in (c.get("title") or "").lower() for c in out["citations"]), out.get("citations")
    else:
        assert not out.get("citations"), out.get("citations")
    mbang_method.load.cache_clear()


def test_single_invite_workspace_is_not_a_programme_member_by_default(monkeypatch):
    from operator_ai import tenancy
    monkeypatch.delenv("PROGRAMME_DEFAULT_FOR_NEW_MEMBERS", raising=False)
    assert tenancy.programme_default_for_new() is False
