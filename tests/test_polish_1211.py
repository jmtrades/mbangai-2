from operator_ai import support as S

def test_fallback_topics():
    assert "Manage billing & payment method" in S._support_fallback("how do I change my card")
    assert "Connections" in S._support_fallback("connect ghl popup blocked")
    assert "videos & testimonials" in S._support_fallback("add my loom video")
    assert "Send to the team" in S._support_fallback("hello")

def test_scrub_names_and_sources():
    out = S._support_scrub("Claude says do X. According to the course lessons, do Y. Fine.")
    assert "Claude" not in out and "lesson" not in out.lower()

def test_routes_registered():
    paths = {r.path for r in S.router.routes}
    assert "/api/support/chat" in paths and "/api/owner/support/chat" in paths

def test_answer_without_ai(monkeypatch):
    from operator_ai import llm
    monkeypatch.setattr(llm, "available", lambda *a, **k: False, raising=False)
    monkeypatch.setattr(llm, "_proxied", lambda *a, **k: False, raising=False)
    r = S._support_answer({"message": "how do I connect airtable", "history": [{"role": "user", "text": "hi"}]})
    assert r["reply"] and r["mode"] in ("guide", "fixed")

def test_answer_with_ai(monkeypatch):
    from operator_ai import llm
    monkeypatch.setattr(llm, "available", lambda *a, **k: True, raising=False)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: ("Open Connections and press Connect. GPT-4 rocks.", {}), raising=False)
    r = S._support_answer({"message": "where do I connect slack"})
    assert r["mode"] == "ai" and "GPT" not in r["reply"]

def test_zip_forms_stay_wired():
    import ast
    src = open(__import__("pathlib").Path(__file__).resolve().parents[1] / "operator_ai" / "sites.py").read(); ast.parse(src)
    assert 'submit_url = f"{_live_base()}/s/{slug}/submit"' in src and 'return submit_url if slug else "confirm.html"' in src
