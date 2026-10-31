"""w5 (H) hiring: JD + rubric, listing queued as a draft (never posted), screening with evidence, public candidate search, fairness."""
import json, pytest
from operator_ai import hiring, db

@pytest.fixture(autouse=True, scope="module")
def _db(): db.init()

def test_jd_families():
    jd = hiring.draft_jd("appointment setter", company="Acme Coaching")
    assert jd["family"] == "setter" and "Acme Coaching" in jd["text"] and abs(sum(c["weight"] for c in jd["rubric"]) - 10) < 1e-9
    assert hiring.draft_jd("short form video editor")["family"] == "editor"
    g = hiring.draft_jd("bookkeeper"); assert g["family"] == "generic" and g["title"] == "Bookkeeper" and "bookkeeper" in g["rubric"][0]["signals"]
    assert "$" not in jd["text"]
    with pytest.raises(ValueError): hiring.draft_jd(" ")

def test_rubric_refuses_protected_traits():
    with pytest.raises(ValueError): hiring.check_rubric([{"criterion": "Young and energetic", "weight": 2, "signals": []}])
    with pytest.raises(ValueError): hiring.screen([{"name": "a", "text": "x"}], [{"criterion": "Native speaker", "weight": 1, "signals": []}])

def test_listing_is_a_draft_not_posted():
    qid = hiring.queue_listing(hiring.draft_jd("virtual assistant"), board="OnlineJobs.ph")
    q = db.q("SELECT * FROM queue WHERE id=?", (qid,), one=True)
    assert q["status"] == "pending" and "not posted" in q["channel"] and q["subject"].startswith("[DRAFT]") and q["demo"] == 0

def test_screen_scores_with_evidence():
    jd = hiring.draft_jd("appointment setter")
    csv_text = ("name,experience,notes\nAva,2 years DM setting for a high-ticket fitness coach,uses GoHighLevel and Calendly daily; clear written English\n"
                "Ben,Barista,looking for anything; call 07700 900123\n")
    r = hiring.screen(csv_text, jd["rubric"])
    assert [x["name"] for x in r] == ["Ava", "Ben"] and r[0]["score"] > r[1]["score"]
    crm = next(c for c in r[0]["criteria"] if c["criterion"] == "CRM & tools"); assert crm["score"] > 0 and "gohighlevel" in crm["evidence"]
    assert all("not a rejection" in x["decision"] for x in r) and "07700 900123" not in json.dumps(r)
    blocks = hiring.parse_applicants("Cara: I edit reels in Premiere\n\nDan: TikTok editor, CapCut")
    assert [b["name"] for b in blocks] == ["Cara", "Dan"]

def test_find_candidates_public_snippets_only():
    jd = hiring.draft_jd("short form video editor")
    hits = [{"title": "Jo - Reels & TikTok editor | Upwork", "url": "https://www.upwork.com/freelancers/~01abc?x=1", "snippet": "Short-form editor, Premiere and CapCut, hooks that hold retention. jo@example.com"},
            {"title": "Jobs", "url": "https://www.upwork.com/jobs/video", "snippet": ""},
            {"title": "LI", "url": "https://www.linkedin.com/in/someone", "snippet": "editor"}]
    r = hiring.find_candidates(jd, search=lambda q, n: hits)
    assert len(r) == 1 and r[0]["fit"] > 0 and r[0]["label"].startswith("REAL") and r[0]["contacted"] is False and "jo@example.com" not in json.dumps(r)

def test_jd_uses_llm_payload(monkeypatch):
    from operator_ai import llm
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: ({"summary": "AI summary.", "responsibilities": ["Do X"], "requirements": ["Know Y"]}, 0.3))
    jd = hiring.draft_jd("video editor")
    assert jd["summary"] == "AI summary." and "Do X" in jd["text"]

def _rub():
    return hiring.draft_jd("appointment setter")["rubric"]

def test_ai_screen_needs_verbatim_quotes(monkeypatch):
    from operator_ai import llm
    rub = _rub(); c0, c1 = rub[0]["criterion"], rub[1]["criterion"]
    def fake(system, user, json_mode=False, **k):
        return {"criteria": [{"criterion": c0, "score": 5, "quote": "ran inbound calls for a gym for two years", "reason": "direct"},
                             {"criterion": c1, "score": 5, "quote": "I am the best closer alive", "reason": "made up"}]}, 0.2
    monkeypatch.setattr(llm, "chat", fake)
    res = hiring.screen([{"name": "Ana", "text": "I ran inbound calls for a gym for two years."}], rub, ai=True)[0]
    rows = {r["criterion"]: r for r in res["criteria"]}
    assert res["method"] == "ai_evidence"
    assert rows[c0]["score"] == 5 and rows[c0]["basis"] == "ai_quote" and "ran inbound calls" in rows[c0]["evidence"]
    assert rows[c1]["basis"] == "keywords"          # invented quote rejected
    assert "first pass" in res["decision"]

def test_ai_screen_rejects_protected_and_falls_back(monkeypatch):
    from operator_ai import llm
    rub = _rub(); c0 = rub[0]["criterion"]
    monkeypatch.setattr(llm, "chat", lambda *a, **k: ({"criteria": [{"criterion": c0, "score": 5, "quote": "young woman with lots of energy"}]}, 0.1))
    res = hiring.screen([{"name": "Bo", "text": "Young woman with lots of energy."}], rub, ai=True)[0]
    assert res["method"] == "keywords" and all(r["basis"] == "keywords" for r in res["criteria"])
    def boom(*a, **k): raise llm.LLMError("down")
    monkeypatch.setattr(llm, "chat", boom)
    base = hiring.screen([{"name": "Bo", "text": "Booked calls daily."}], rub, ai=False)[0]
    assert hiring.screen([{"name": "Bo", "text": "Booked calls daily."}], rub, ai=True)[0]["score"] == base["score"]
