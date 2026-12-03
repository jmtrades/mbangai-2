"""live-fixes-4 (supersedes the live-fixes-3 gate test). Junior, 3 Dec: members must still get answers grounded in the training, but are
never told which lesson advice comes from. The programme switch used to decide BOTH whether a workspace got the grounded, evidence-backed
path and whether it saw lesson names; E2E Tester 23 (single invite, programme off) got neither. Now grounding does not depend on the
switch (every member workspace gets it), and nothing member-facing is attributed. The true sources stay internal (run output + the
owner-only attribution log). CONTROLLED: no network, no AI."""
import re

import pytest

from operator_ai import config
from tests.test_fixall_core_topics_cited import _wire, ws  # noqa: F401
from tests.test_live_fixes_2 import LIVE_ANSWER, PKG_METHOD, _transcripts

Q = "What's the first step to land a growth partner client? Cite the lessons."


@pytest.mark.parametrize("programme", [True, False])
def test_same_grounded_answer_with_or_without_the_programme_switch(ws, tmp_path, monkeypatch, programme):
    from types import SimpleNamespace as NS
    from operator_ai import index, mbang_method, member_method
    from operator_ai.agents import coach
    monkeypatch.setattr(config, "METHOD_FILE", PKG_METHOD); mbang_method.load.cache_clear()
    root = _transcripts(tmp_path)
    _wire(monkeypatch, [("Unique Mechanism Mastery", "Name the mechanism your offer runs on and repeat it in every ad.")], LIVE_ANSWER, programme)
    monkeypatch.setattr(member_method, "_roots", lambda: (root,))
    monkeypatch.setattr(index, "get_index", lambda *a, **k: NS(search=lambda *a, **k: [], idf=lambda t: 1.0))
    out = coach.run(Q, [], "priya")
    a = out["answer"]
    # grounded in the training in BOTH cases: the Client-fit framework's content, evidence kept internally for the owner
    assert "value per customer" in a, a
    assert out["citations"] and any("client" in (c.get("title") or "").lower() for c in out["citations"]), out.get("citations")
    # ...and attributed in neither: no lesson title, marker, provenance line or "no lesson to cite" note in what the member reads
    assert not re.search(r"\[S\d+\]|From your (?:playbook|programme)|Related lessons|Where this comes from|no lesson to cite|built-in method", a, re.I), a
    mbang_method.load.cache_clear()


def test_single_invite_member_is_grounded_without_the_owner_switch(ws, monkeypatch):
    """The gate: cites_on() (the evidence-backed grounding) is on for a member who is NOT a programme member."""
    from operator_ai import member_method, tenancy
    monkeypatch.setattr(tenancy, "is_programme", lambda: False)
    assert tenancy.is_client() and member_method.cites_on() is True
    monkeypatch.setenv("OPERATOR_PROGRAMME_RETRIEVAL", "0")
    assert member_method.cites_on() is False   # the existing off switch still works


def test_quick_answer_retrieval_is_not_withheld_from_a_non_programme_member(ws, monkeypatch):
    from operator_ai import agent_plus, tenancy
    _wire(monkeypatch, [("Client Fit", "Score each prospect on value per customer and funding ability before you pitch. A slow, scared owner is a poor fit whatever the fee.")], LIVE_ANSWER, False)
    monkeypatch.setattr(tenancy, "is_programme", lambda: False)
    pr = agent_plus.programme_retrieve(Q)
    assert pr is not None and pr["ev"], pr


def test_programme_default_for_new_members_is_unchanged(monkeypatch):
    """No default flip is needed any more: branding (speaking as MBang AI) stays the owner's switch; the training is not behind it."""
    from operator_ai import tenancy
    monkeypatch.delenv("PROGRAMME_DEFAULT_FOR_NEW_MEMBERS", raising=False)
    assert tenancy.programme_default_for_new() is False
