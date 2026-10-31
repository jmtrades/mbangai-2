"""Speed path: short questions skip the planner, stream a grounded answer from a cached retrieval, and the turn records first-word / total time + source count."""
from operator_ai import agent_plus as AP, llm
from tests.test_agent import turn, kinds
from tests.test_parity_v3 import client, _no_ai

def test_routing():
    for q in ["What's a good show-up rate?", "How do I handle 'I need to think about it'?", "How long should a VSL be?"]: assert AP.quick_question(q), q
    for q in ["Build my webinar", "Write me 3 hooks for my offer?", "What's the latest news on Meta ads?", "Find my bottleneck: 2000 clicks, 400 leads, 40 calls",
              "Every Monday send me my numbers summary", "Make me a video ad", "What is my 90-day scaling plan?" * 4]: assert not AP.quick_question(q), q

def test_quick_answer_streams_with_sources_and_chip(monkeypatch):
    _no_ai(monkeypatch); o = client("owner")
    ev = [{"ref": "S1", "title": "Show Rate Sales Guide", "file": "f", "lines": "L1-L9", "quote": "Confirm the call twice; a text the morning of lifts show rate.", "kind": "sop", "method": "", "quality": "ok"}]
    calls = {"n": 0}
    def fake_retrieve(q):
        calls["n"] += 1; return {"ev": ev, "covered": True}, calls["n"] > 1
    monkeypatch.setattr(AP, "retrieve", fake_retrieve)
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "stream", lambda *a, **k: iter(["Confirm the call twice ", "and text the morning of. [S1]\n\nNext: add the reminder today."]))
    tid, m = turn(o, "What's a good way to raise show-up rate?")
    assert "card:sources" in kinds(m) and "[S1]" in m["text"]
    meta = m["meta"]; assert meta["sources"] == 1 and meta["first_ms"] is not None and meta["ms"] >= meta["first_ms"]
    assert any(e.get("tool") == "quick_answer" for e in meta["events"] if e["t"] == "step")

def test_cache_is_per_tenant(monkeypatch):
    AP._CACHE.clear()
    AP._CACHE[("owner", AP._norm("How long should a VSL be?"))] = (__import__("time").time(), {"ev": [], "covered": False})
    out, cached = AP.retrieve("how long should a  VSL be")
    assert cached and out["covered"] is False
