"""Deep reviews: shape, guardrail screening of rewritten lines, citation verification, personalisation context."""
import re
from operator_ai import deep_review, llm, call_review

T = "\n".join(["Closer: Thanks for jumping on. What made you book the call today?", "Prospect: My show rate is bad, about a third turn up.",
               "Closer: What have you tried so far?", "Prospect: Reminders, but it is too expensive to keep paying a VA.",
               "Closer: Totally fair. What part of the investment is the concern?", "Prospect: I need to think about it."] * 4)
EV = [{"ref": "S1", "title": "Sales SOP", "file": "sops/sales.md", "lines": "1-3", "quote": "Isolate the real objection.", "kind": "sop", "quality": "ok", "score": 1.0}]

def fake(out):
    def chat(system, user, **kw):
        fake.last = (system, user); return out, 1.0
    return chat

def test_call_deep(monkeypatch):
    res = call_review.score(T)
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(deep_review, "_ground", lambda q, k=8: EV)
    monkeypatch.setattr(llm, "chat", fake({
        "verdict": "You found the pain. Then you let price end it [S1] [S9]. Right? Isolate first.", "score": "62",
        "scorecard": [{"stage": "Discovery", "score": 7.6, "why": "Good opener [S1]", "best_line": "What made you book", "missed": ""}],
        "working": ["Asked what they tried"],
        "moments": [{"line": 5, "said": "Totally fair", "better": "I guarantee you'll double your income", "why": "x"},
                    {"line": 6, "said": "ok", "better": "Before you go: is it the money, or whether it works for you?", "why": "Isolate [S1]"}],
        "objections": [{"objection": "too expensive", "line": 4, "type": "price", "handled": "Asked what part", "better_reply": "What would it cost you if the show rate stays at a third?", "move": "Cost of inaction [S1]"}],
        "next_steps": ["Drill the price isolate"], "follow_up": {"subject": "Your show rate", "body": "Hi Priya, thanks for the call."}, "practice": ["Price role-play"]}))
    d = deep_review.call(T, res, "business name: Acme Coaching; tone: warm")
    assert d["score"] == 62 and d["scorecard"][0]["score"] == 8
    assert len(d["moments"]) == 1 and "guarantee" not in d["moments"][0]["better"]          # guarantee line screened out
    assert "[S9]" not in d["verdict"] and "[S1]" in d["verdict"]                             # unknown refs stripped
    assert [s["ref"] for s in d["sources"]] == ["S1"] and d["follow_up"]["note"].startswith("Draft only")
    assert d["disclosure"] == "Written by MBang AI, an AI assistant. Not a person." and "MBang's method" not in d["disclosure"] and "Acme Coaching" in fake.last[1]   # addendum s.1: honest identity line

def test_work_deep(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(deep_review, "_ground", lambda q, k=8: EV)
    monkeypatch.setattr(llm, "chat", fake({"verdict": "Hook is buried [S1].", "working": ["Clear CTA"],
        "fixes": [{"title": "Hook", "before": "Are you a business owner", "after": "Coaches: a third of your calls never show. Here's the fix.", "why": "[S1]"},
                  {"title": "Scarcity", "before": "", "after": "Only 3 spots left, earn $10k guaranteed", "why": ""}],
        "rewrite": "Coaches: a third of your calls never show.", "next_moves": ["Test 2 hooks"]}))
    d = deep_review.work("Are you a business owner who wants growth? Click the link.", "Ad", [], "")
    assert [f["title"] for f in d["fixes"]] == ["Hook"] and d["rewrite"] and d["sources"][0]["ref"] == "S1"

def test_off_returns_none(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: False)
    assert deep_review.call(T, call_review.score(T)) is None and deep_review.work("x", "Ad", []) is None

def test_context_has_tone(monkeypatch):
    from operator_ai import mbang, workers
    monkeypatch.setattr(workers, "get_profile", lambda s: {"data": {"business_name": "Acme" if s == "a" else "Zed", "tone": "warm"}})
    assert "tone: warm" in mbang._context("a") and "Acme" in mbang._context("a") and "Acme" not in mbang._context("b")


def test_outcome_promises_social_proof_and_stray_tags_are_screened():
    from operator_ai import deep_review as d
    assert d._bad("we get your show rate to 70% plus with the programme")
    assert d._bad("Most of the dads we work with felt the same until they saw the math")
    assert d._bad("You'll hit 3x ROAS in a month")
    assert d._bad("Most busy dads we work with feel the same until we show the cost")
    assert not d._bad("Most guys say that at first.")
    assert not d._bad("What would make you feel certain before we set the start date?")
    assert d._clean("Biggest leak. [RULES-ONLY CHECKS][S2] and [RULES] ok.", [])[0] == "Biggest leak. and ok."


def test_swearing_dropped_and_disclosure_is_brand_aware(monkeypatch):
    from operator_ai import deep_review as d
    assert d._clean("Tap the link. No more bullshit. See if you qualify.", [])[0] == "Tap the link. See if you qualify."
    # addendum s.1: the product name "MBang AI" is in every workspace; buyers never see the person (MBang without " AI")
    assert "MBang AI" in d._disclosure() and "MBang AI" in d._style() and "never speak for him" in d._style()
    monkeypatch.setattr(d, "_client", lambda: True)
    assert d._disclosure() == "Written by MBang AI, an AI assistant. Not a person." and "Operator" not in d._style()
    assert "MBang AI" in d._style() and not re.search(r"MBang(?! AI\b)", d._style()), d._style()


def test_ads_scarcity_and_invented_proof_are_scrubbed():
    from operator_ai.mbang import _deurge, _deproof
    t = _deproof(_deurge("Stop the guilt. Limited intake for next cohort. Apply today.\nSpots open for the next group. Apply now.\n"
                         "No fluff. Northside Fitness Coaching (DEMO) has helped dads like you get consistent results. Ready?\n"
                         "| 18-25s | Dads 35-50 are getting consistent results. Stop quitting. |\nBook your spot on the webinar."))
    low = t.lower()
    assert "limited intake" not in low and "spots open" not in low and "has helped" not in low and "are getting" not in low
    assert "Apply today." in t and "Ready?" in t and "| 18-25s | Stop quitting. |" in t and "Book your spot on the webinar." in t


def test_model_quotes_must_exist_in_the_transcript(monkeypatch):
    """Package 34: no invented quotes. A 'said' that is not in the transcript is replaced by the real line it cites, or dropped; best_line is blanked."""
    res = call_review.score(T)
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(deep_review, "_ground", lambda q, k=8: EV)
    monkeypatch.setattr(llm, "chat", fake({
        "verdict": "Isolate first [S1].", "score": 50,
        "scorecard": [{"stage": "Discovery", "score": 6, "why": "ok [S1]", "best_line": "We guarantee a 70% show rate", "missed": ""},
                      {"stage": "Objections", "score": 4, "why": "ok", "best_line": "Totally fair. What part of the investment is the concern?", "missed": ""}],
        "working": [],
        "moments": [{"line": 5, "said": "I promise you'll never lose a lead again", "better": "What part of the investment is the concern?", "why": "x"},
                    {"line": 999, "said": "Words nobody said on this call", "better": "Before you go, is it the money or the fit?", "why": "y"},
                    {"line": 6, "said": "I need to think about it.", "better": "What specifically do you want to think through?", "why": "z"}],
        "objections": [{"objection": "It's a total rip-off", "line": 4, "type": "price", "handled": "x", "better_reply": "What would waiting cost you?", "move": "m"},
                       {"objection": "Made-up objection", "line": None, "type": "other", "handled": "x", "better_reply": "", "move": "m"}],
        "next_steps": [], "follow_up": {"subject": "", "body": ""}, "practice": []}))
    d = deep_review.call(T, res)
    assert [m["line"] for m in d["moments"]] == [5, 6]
    assert d["moments"][0]["said"] == "Totally fair. What part of the investment is the concern?" and d["moments"][0]["quote_corrected"] is True
    assert d["moments"][1]["said"] == "I need to think about it." and "quote_corrected" not in d["moments"][1]
    assert len(d["objections"]) == 1 and d["objections"][0]["objection"] == "Reminders, but it is too expensive to keep paying a VA." and d["objections"][0]["quote_corrected"]
    assert d["scorecard"][0]["best_line"] == "" and d["scorecard"][1]["best_line"].startswith("Totally fair")
    assert not d["quote_check"]["verified"] and {r["where"] for r in d["quote_check"]["removed"]} == {"moments.said", "objections.objection", "scorecard.best_line"}
    assert d["basis"].startswith("model") and call_review.verify_quotes({"deep": d}, T) == []
