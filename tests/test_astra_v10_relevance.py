from types import SimpleNamespace

from operator_ai import member_method as mm


def test_relevance(monkeypatch):
    from operator_ai import config, index, mbang_method
    text = "Keep the hook short and test new ads every week. Compare the result against the previous ad before changing anything else."
    chunk = SimpleNamespace(path=str(config.TRANSCRIPTS_DIR) + "/DEMO.txt", title="DEMO", quality="ok", text=text, id="DEMO")
    hit = dict(chunk=chunk, score=0.95)
    monkeypatch.setattr(index, "course_index", lambda: SimpleNamespace(search=lambda *a, **k: [hit.copy()]))
    monkeypatch.setattr(mbang_method, "source_docs", lambda *a: None)
    monkeypatch.setattr(mm, "is_business", lambda q: True)
    assert not mm.notes_meta("squeaky office door")
    assert mm.notes_meta("How do I write a hook for my ads?")
    hit.update(coverage=0.65)
    assert not mm.notes_meta("How do I write a hook for my ads?")
    hit.update(score=8.0)
    assert mm.notes_meta("How do I write a hook for my ads?")
