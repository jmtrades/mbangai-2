"""W1.2: the one review contract. A golden fixture for every asset type passes validate(); each rule is shown to bite."""
import copy

import pytest

from operator_ai import review_contract as RC

CITE = {"ref": "S1", "kind": "lesson", "label": "Programme lesson 12, 04:31", "locator": "lesson-12@04:31", "verbatim": "Lead with the problem the reader already feels."}
SOP = {"ref": "S2", "kind": "sop", "label": "Programme SOP: Sales calls, line 40", "locator": "sops/sales-calls.md:40", "verbatim": "Ask one question, then stop talking."}

TEXTS = {
    "ad": "Tired of chasing clients? Our coaching programme helps personal trainers fill their diary. We cover outreach, offers and sales calls. Click the link to learn more.",
    "funnel_page": "Welcome to our page. We help coaches. Enter your email below to get the guide. We have many years of experience in the industry.",
    "vsl": "Hi, I'm going to talk about our programme. First let me tell you about my background for a few minutes. Then I will explain the offer. Book a call below.",
    "webinar": "Join our free training on Thursday. You will learn our method. We send one reminder email. At the end there is an offer. The replay is up for a week.",
    "loom": "Hey there, I made this video for you. I looked at your website and I think we could help. We do marketing for lots of businesses. Let me know if you want to chat.",
    "dm": "Hey! Hope you're well. I help coaches get more clients with my proven system. Would you be open to a quick call this week?",
    "sales_call": "Rep: So what do you do? Lead: I run a small gym. Rep: Great, let me tell you about our package. It has twelve modules. Lead: How much is it? Rep: Let me finish first.",
    "email": "Subject: Checking in. Hi, just checking in to see if you had any thoughts on my last email. Let me know. Thanks.",
    "landing_page": "The best programme for coaches. Sign up now. We offer coaching, community and templates. Trusted by many. Get started today.",
}
QUOTES = {
    "ad": "Click the link to learn more.", "funnel_page": "We have many years of experience in the industry.",
    "vsl": "First let me tell you about my background for a few minutes.", "webinar": "We send one reminder email.",
    "loom": "We do marketing for lots of businesses.", "dm": "I help coaches get more clients with my proven system.",
    "sales_call": "Great, let me tell you about our package.", "email": "just checking in to see if you had any thoughts on my last email.",
    "landing_page": "Trusted by many.",
}


def golden(kind):
    r = {
        "asset_type": kind, "constraint": "The opening does not name a specific reader or problem.",
        "facts": ["The text names one audience.", "There is one call to action."],
        "assumptions": ["The traffic is cold."],
        "ranked_constraints": ["The opening does not name a specific reader or problem.", "The call to action is vague."],
        "do_not_do_yet": ["Do not raise the budget before the opening is fixed."],
        "attack_point": {"action": "Rewrite the opening and run it for one week against the current one.", "days": 7},
        "confidence": "med", "would_change_my_mind": ["Click-through data showing the opening already holds attention."],
        "line_fixes": [{"quote": QUOTES[kind], "problem": "Vague: it does not say what happens next.", "fix": "Say the one next step and what they get from it.", "citation": dict(CITE)}],
        "scores": {"hook": 4, "clarity": 6.5, "cta": 3}, "citations": [dict(CITE), dict(SOP)], "demo": True,
    }
    if kind == "ad":
        r["variants"] = [{"changed_dimension": "hook", "changes": {"hook": "Personal trainers: is your diary half empty on Mondays?"}},
                         {"changed_dimension": "body", "changes": {"body": "Three things we work on first: who you message, what you offer, how you run the call."}},
                         {"changed_dimension": "cta", "changes": {"cta": "Watch the 4-minute walkthrough."}}]
        r["test_plan"] = {"campaigns": 1, "control": "The current ad, unchanged.", "ad_sets": ["Hook variant", "Body variant", "CTA variant"]}
    if kind == "vsl":
        r["vsl_scope"] = {"scope": "one section", "section": "The first 60 seconds", "reason": "The offer and close are clear; only the opening loses the viewer."}
    if kind == "webinar":
        r["chain"] = [{"step": s, "finding": "Not provided" if s in ("attendance", "retention") else f"Finding for {s}."} for s in RC.WEBINAR_CHAIN]
    if kind == "loom":
        r["line_fixes"][0].update({"t_start": 12.0, "t_end": 17.5})
    return r


@pytest.mark.parametrize("kind", RC.ASSET_TYPES)
def test_golden_fixture_for_every_asset_type_passes(kind):
    r = golden(kind)
    assert RC.validate(r, TEXTS[kind]) == []
    obj = RC.check(r, TEXTS[kind])
    assert isinstance(obj, RC.ReviewResult) and obj.asset_type == kind and obj.as_dict()["constraint"] == r["constraint"]
    for f in obj.line_fixes:
        assert f["quote"] in TEXTS[kind]                     # verbatim from the input


def test_fixture_covers_every_asset_type():
    assert set(TEXTS) == set(QUOTES) == set(RC.ASSET_TYPES) and len(RC.ASSET_TYPES) == 9


def _bad(kind, mutate):
    r = golden(kind); mutate(r); return RC.validate(r, TEXTS[kind])


def test_quote_must_be_verbatim_from_the_input():
    p = _bad("email", lambda r: r["line_fixes"][0].update(quote="just checking in about my last message"))
    assert any("word for word" in x for x in p)
    assert RC.validate(golden("email"), TEXTS["email"].replace("  ", " ")) == []
    r = golden("email"); r["line_fixes"][0]["quote"] = "just checking   in to see if you had any thoughts on my last email."   # whitespace only
    assert RC.validate(r, TEXTS["email"]) == []


@pytest.mark.parametrize("days", [6, 15, 7.5, "7", True])
def test_attack_point_is_7_to_14_whole_days(days):
    assert any("7 to 14" in x for x in _bad("dm", lambda r: r["attack_point"].update(days=days)))


def test_core_fields_are_required():
    assert any("do_not_do_yet" in x for x in _bad("dm", lambda r: r.update(do_not_do_yet=[])))
    assert any("exactly one constraint" in x for x in _bad("dm", lambda r: r.update(constraint="")))
    assert any("first ranked constraint" in x for x in _bad("dm", lambda r: r.update(ranked_constraints=["Something else."])))
    assert any("confidence" in x for x in _bad("dm", lambda r: r.update(confidence="certain")))
    assert any("0 to 10" in x for x in _bad("dm", lambda r: r["scores"].update(hook=11)))
    assert any("asset_type" in x for x in _bad("dm", lambda r: r.update(asset_type="poster")))
    assert any("would_change_my_mind" in x for x in _bad("dm", lambda r: r.update(would_change_my_mind=[])))
    assert any("line fix" in x for x in _bad("dm", lambda r: r.update(line_fixes=[])))


def test_ad_variants_change_exactly_one_dimension_and_the_plan_is_one_campaign():
    assert any("exactly 3 variants" in x for x in _bad("ad", lambda r: r["variants"].pop()))
    assert any("exactly one dimension" in x for x in _bad("ad", lambda r: r["variants"][0]["changes"].update(cta="Also a new CTA.")))
    assert any("exactly one dimension" in x for x in _bad("ad", lambda r: r["variants"][1].update(changed_dimension="hook")))
    assert any("changed_dimension" in x for x in _bad("ad", lambda r: r["variants"][2].update(changed_dimension="price", changes={"price": "x"})))
    assert any("one campaign" in x for x in _bad("ad", lambda r: r["test_plan"].update(campaigns=2)))
    assert any("control plus 3 ad sets" in x for x in _bad("ad", lambda r: r["test_plan"].update(ad_sets=["a", "b"])))
    assert any("ads only" in x for x in _bad("email", lambda r: r.update(variants=golden("ad")["variants"])))


def test_vsl_scope_and_webinar_chain():
    assert any("rewrite whole" in x for x in _bad("vsl", lambda r: r["vsl_scope"].update(scope="polish")))
    assert any("reason" in x for x in _bad("vsl", lambda r: r["vsl_scope"].update(reason="")))
    assert any("name the section" in x for x in _bad("vsl", lambda r: r["vsl_scope"].pop("section")))
    assert _bad("vsl", lambda r: r.update(vsl_scope={"scope": "rewrite whole", "reason": "The promise changes, so every section has to follow it."})) == []
    assert any("chain in order" in x for x in _bad("webinar", lambda r: r["chain"].reverse()))
    assert any("chain in order" in x for x in _bad("webinar", lambda r: r["chain"].pop(3)))
    assert any("needs a finding" in x for x in _bad("webinar", lambda r: r["chain"][0].update(finding="")))
    assert any("webinar only" in x for x in _bad("email", lambda r: r.update(chain=golden("webinar")["chain"])))


def test_citations_or_no_source():
    assert any("at least one citation" in x for x in _bad("dm", lambda r: r.update(citations=[])))
    def ns(r):
        r.update(citations=[], no_source=True); r["line_fixes"][0]["citation"] = None
    assert _bad("dm", ns) == []
    assert any("no_source is true but citations" in x for x in _bad("dm", lambda r: r.update(no_source=True)))
    assert any("citation kind" in x for x in _bad("dm", lambda r: r["citations"][0].update(kind="kajabi")))
    assert any("needs verbatim" in x for x in _bad("dm", lambda r: r["citations"][1].update(verbatim="")))
    assert any("needs a citation" in x for x in _bad("dm", lambda r: r["line_fixes"][0].update(citation=None)))


@pytest.mark.parametrize("claim", ["You will make $10,000 a month, guaranteed.", "Guaranteed results or your money back.", "Only 3 spots left, closing tonight!"])
def test_no_income_claim_guarantee_or_fake_scarcity_in_any_rewrite(claim):
    from operator_ai import guardrails
    assert guardrails.scan(claim), f"the copy rules no longer flag: {claim}"
    assert any("copy rules block" in x for x in _bad("dm", lambda r: r["line_fixes"][0].update(fix=claim)))
    assert any("copy rules block" in x for x in _bad("ad", lambda r: r["variants"][0]["changes"].update(hook=claim)))


def test_loom_timestamps_go_together_and_are_ordered():
    assert any("go together" in x for x in _bad("loom", lambda r: r["line_fixes"][0].pop("t_end")))
    assert any("t_start <= t_end" in x for x in _bad("loom", lambda r: r["line_fixes"][0].update(t_start=30, t_end=10)))


def test_check_raises_with_every_problem_listed():
    r = golden("dm"); r["do_not_do_yet"] = []; r["confidence"] = "?"
    with pytest.raises(RC.ReviewInvalid) as e: RC.check(r, TEXTS["dm"])
    assert len(e.value.problems) == 2
    assert RC.validate(copy.deepcopy(golden("dm")), TEXTS["dm"]) == []
