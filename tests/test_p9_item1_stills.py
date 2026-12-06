"""P9 #1: a matched visual note puts sealed `stills` into the member output on both paths (/api/coach run view and chat), also for a
member who is NOT a programme member (no citation card). Model calls are mocked."""
import json
from types import SimpleNamespace as NS
from operator_ai import agent, llm, member_method, tenancy, visual_knowledge as vk
from operator_ai.agents import coach
import pytest


@pytest.fixture(autouse=True)
def _member_stills_on(monkeypatch):
    """MASTER_ALL NEW-14: these tests cover the licensed path (NJ-13 switch on, each still approved by hand); the default (off) is
    tests/test_new14_no_source_stills.py. The automatic brand / third-party checks still run."""
    from operator_ai import visual_knowledge as _VK
    monkeypatch.setattr(_VK, "member_stills_on", lambda: True)
    monkeypatch.setattr(_VK, "still_approved", lambda frame: True)


TOK = "/api/coach/still/" + "B" * 80
META = {"_visual": "w1", "title": "Programme library: High-ticket ads playbook (ad creative)", "kind": "reference",
        "text": "Facebook ad creative for a coaching offer: a split-screen first frame, a bold caption pill and the offer in the opening line."}


class R:
    def __init__(self): self.notes = []; self.llm_used = []
    def note(self, t): self.notes.append(t)
    def tool(self, name, args, fn, summarize=None): return fn()


def _mock(monkeypatch, programme):
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    monkeypatch.setattr(member_method, "cites_on", lambda: programme)
    monkeypatch.setattr(member_method, "notes_meta", lambda q: [META])
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(coach, "vision_on", lambda: True)
    monkeypatch.setattr(coach, "_client_business", lambda *a: "")
    monkeypatch.setattr(coach, "_member_memory", lambda h: "")
    monkeypatch.setattr(vk, "pick_frames", lambda q, nm, *a, **k: [{"ref": "S1", "wid": "w1", "sha256": "h1", "bytes": b"img", "mime": "image/jpeg"}])
    monkeypatch.setattr(vk, "frames_for", lambda wid, *a: [{"sha256": "h1", "show_ok": True}])
    monkeypatch.setattr(vk, "brand_ok", lambda f: True)
    monkeypatch.setattr(vk, "read_frame", lambda f, *a: b"img")
    monkeypatch.setattr(vk, "still_url", lambda wid, sha: TOK)
    calls = []
    def vision(sysp, user, imgs, **k):
        calls.append(len(imgs))
        return json.dumps({"answer": "Open on a split-screen first frame with a bold caption pill, then state the offer in the first line [S1]. Keep one call to action."})
    monkeypatch.setattr(llm, "vision", vision)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: ({"answer": "text only"}, 0.0))
    return calls


def test_non_programme_member_gets_the_still(monkeypatch):
    calls = _mock(monkeypatch, programme=False)
    r = R()
    ans = coach._best_practice("What should my Facebook ad image look like for a coaching offer?", r, [])
    assert ans and calls == [1]
    assert getattr(r, "member_stills", None) == [TOK]


def test_programme_member_gets_the_still_even_if_the_cite_is_dropped(monkeypatch):
    _mock(monkeypatch, programme=True)
    monkeypatch.setattr(member_method, "public_cites", lambda nm, used, a: [])   # the citation does not survive verification
    r = R()
    coach._best_practice("What should my Facebook ad image look like for a coaching offer?", r, [])
    assert r.member_stills == [TOK]


def test_text_fallback_sets_no_stills(monkeypatch):
    _mock(monkeypatch, programme=False)
    monkeypatch.setattr(llm, "vision", lambda *a, **k: "not json")
    r = R()
    coach._best_practice("What should my Facebook ad image look like for a coaching offer?", r, [])
    assert not getattr(r, "member_stills", None)


def test_brand_flagged_frame_is_never_shown(monkeypatch):
    _mock(monkeypatch, programme=False)
    monkeypatch.setattr(vk, "brand_ok", lambda f: False)
    assert coach.member_stills(NS(vision_frames=[{"ref": "S1", "wid": "w1", "sha256": "h1"}])) == []


def test_run_output_uses_member_stills_and_member_view_keeps_them():
    import inspect
    assert 'getattr(r, "member_stills", None)' in inspect.getsource(coach._run)
    from operator_ai import app as A
    out = A.member_run_view({"agent": "coach", "output": {"answer": "x", "stills": [TOK], "citations": []}})["output"]
    assert out["stills"] == [TOK]


def test_chat_emits_a_stills_card_without_citations():
    card = agent.stills_card({"stills": [TOK, "https://evil.example/a.png"]}, [])
    assert card == {"t": "card", "kind": "stills", "urls": [TOK], "label": "From the programme library"}   # NEW-14: a source frame is never "Illustrative example"
    assert agent.stills_card({"stills": [TOK]}, [{"still": TOK}]) is None   # already on the citation card
    assert agent.stills_card({}, []) is None


def test_web_renders_the_stills_card():
    src = open("web/src/views/Agent.tsx", encoding="utf-8").read()
    assert 'c.kind === "stills"' in src and "StillStrip" in src
    s2 = open("web/src/components/sources.tsx", encoding="utf-8").read()
    assert "StillStrip" in s2 and "Illustrative example" not in s2
    assert "programme library" not in s2   # t963u: the member UI never names the programme library
