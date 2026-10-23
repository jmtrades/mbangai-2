"""Row 34 rules layer (22 Oct): French/Spanish/Portuguese questions are detected, mapped to English programme terms for retrieval,
and the answer carries a note in the student's language. The answer itself stays English: translating it needs AI budget."""
from operator_ai import translate as t

def test_detects_languages_and_leaves_english_alone():
    assert t.detect("Comment améliorer mon taux de présence aux rendez-vous ?") == "fr"
    assert t.detect("¿Cómo hago el seguimiento de los clientes que no responden?") == "es"
    assert t.detect("Como melhorar a taxa de comparecimento nas reuniões?") == "pt"
    for q in ("How do I raise my show rate?", "What should I do on a webinar with no offer?", "ok"): assert t.detect(q) == "en"

def test_glossary_maps_programme_terms():
    lang, q, terms = t.to_english_query("Comment améliorer mon taux de présence aux rendez-vous ?")
    assert lang == "fr" and "show rate" in q and {"from": "taux de présence", "to": "show rate"} in terms
    assert t.to_english_query("How do I raise my show rate?") == ("en", "How do I raise my show rate?", [])

def test_note_is_in_the_students_language_and_honest():
    out = t.wrap("es", {"answer": "x"}); lg = out["language"]
    assert lg["detected"] == "Spanish" and lg["answer_translated"] is False and "presupuesto de IA" in lg["note"] and out["answer"] == "x"

def test_coach_run_uses_the_english_query():
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    from operator_ai import db
    from operator_ai.agents import coach
    with TestClient(app):
        with db.use(db.DB):
            out = coach.run("Comment améliorer mon taux de présence aux rendez-vous ?", no_budget=True)
            if not (isinstance(out, dict) and "language" in out):
                import json; r = db.q("SELECT output FROM runs WHERE agent='coach' ORDER BY id DESC LIMIT 1", one=True); out = json.loads(r["output"])
    assert out["language"]["detected"] == "French" and out["language"]["searched_as"].startswith("show rate") and out.get("citations") is not None

def test_wrap_translated_note_when_done():
    out = t.wrap("fr", {"answer": "x"}, translated=True); lg = out["language"]
    assert lg["answer_translated"] is True and "Réponse traduite" in lg["note"]

def test_translate_answer_keeps_citation_markers_when_budget_on():
    from operator_ai import llm, settings
    if int(settings.get("ai_token_budget", 0) or 0) <= 0 or llm.budget_zero() or not llm.available():
        pytest = __import__("pytest"); pytest.skip("AI budget off")
    text, ok = t.translate_answer("fr", "Raise reply rate with one observation [S1].")
    assert ok and "[S1]" in text and text != "Raise reply rate with one observation [S1]."
