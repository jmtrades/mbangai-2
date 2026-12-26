from operator_ai import sites


def test_saved_brand(monkeypatch):
    monkeypatch.setattr(sites, "_signup_name", lambda: "")
    monkeypatch.setattr(sites, "_tenant_name", lambda: "")
    saved = {"brand": "Your programme"}
    assert sites.page_copy("webinar", saved)["brand"] == "Your business"
    assert saved["brand"] == "Your programme"
    assert sites.page_copy("webinar", {"brand": "DEMO Course Studio"})["brand"] == "DEMO Course Studio"


def test_saved_unverified(monkeypatch):
    from operator_ai import app, db
    monkeypatch.setattr(db, "q", lambda *args, **kwargs: None)
    record = {"agent": "coach", "output": {"answer": "The course material doesn't cover this. [S2]"}}
    answer = app._clean_saved_answer(record)["output"]["answer"]
    assert "doesn’t show whether" in answer and "I've flagged" not in answer
