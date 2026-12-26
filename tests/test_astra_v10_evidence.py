from operator_ai import agent_web, call_excerpt, call_summary, index, llm, web_match


def test_match():
    ceramic = dict(title="DEMO Clay ceramic mugs", n=1)
    shoe = dict(title="DEMO Cloud leather shoes", n=2)
    sources = [ceramic, shoe]
    q = 'Research "DEMO Clay" ceramic cups'
    assert agent_web.matched_sources(q, sources) == [ceramic]
    assert agent_web.matched_sources('Compare "DEMO Clay" and "DEMO Cloud"', sources) == sources
    assert "leather" not in web_match.cited(sources, "DEMO Clay sells leather shoes [2].")[1].get("text", "")


def test_speakers():
    ex = "Rep: What does this cost each month? Prospect: It costs us £200 each month."
    d = call_excerpt._plain(ex)
    assert "£200" not in str(d["lines"])
    d["lines"] = [dict(said="It costs us £200 each month.", change="Change this", better="Tell me why")]
    assert not call_excerpt._usable(d, ex)
    assert "£200" in str(call_excerpt._plain("Rep: It costs £200 per month. Prospect: How does it work?")["lines"])


def test_languages():
    for s in ("réduire", "عروض", "広告", "стоимость"):
        assert s in index.tokens(s)


def test_summary_tail(monkeypatch):
    seen = []
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", lambda sys, msg, **kw: (seen.append(msg) or "", {}))
    call_summary.markdown("Rep: DEMO discussion.\n" * 790 + "Prospect: We agreed to postpone.")
    assert seen and "We agreed to postpone" in seen[0]
