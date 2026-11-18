"""FINAL A3: unsupported numbers in AI answers are labelled, a price with no currency is not given a £, and the claims guard runs
over AI-suggested copy (18 Nov live test: '£50 a day per ad set from a £500 budget', 'aim above 2%', 'five sales to hit £10k',
'£4,000-£6,000 revenue', webinar headline '5+ online clients in 12 weeks')."""
from operator_ai import guardrails
from operator_ai.agents import coach

NOTES = ["Test two creatives for 10 days before you judge them.", "Book calls from the webinar and follow up within 24 hours."]

def test_ad_budget_split_is_labelled():
    figs = coach.unsourced_figures("Put £50 a day per ad set from your £500 budget.", NOTES, "my budget is £500")
    assert "£50" in figs and "£500" not in figs        # the member's own £500 is supported, £50 a day is not

def test_ctr_percentage_needs_a_stated_percentage():
    assert any("2%" in f for f in coach.unsourced_figures("Aim above 2% CTR.", NOTES, ""))   # a stray '2' in the notes does not count
    assert coach.unsourced_figures("Aim above 2% CTR.", ["A healthy CTR is 2% or more."], "") == []

def test_five_sales_to_hit_10k_is_labelled():
    figs = coach.unsourced_figures("You need five sales to hit £10k.", NOTES, "")
    assert "five sales" in figs and "£10k" in figs           # number words count; '10' in '10 days' no longer supports £10k

def test_income_range_is_labelled():
    assert coach.unsourced_figures("Expect £4,000-£6,000 revenue in month one.", NOTES, "") == ["£4,000-£6,000"]

def test_member_figures_and_supported_ranges_pass():
    assert coach.unsourced_figures("At 2,000 a client, 5 clients is 10,000.", NOTES, "price: 2000; goal 5 clients; 10000 a month") == []

def test_label_line_names_the_figures():
    assert coach.FIG_NOTE_MARK in coach.FIG_NOTE.format(figs="x")

def test_price_without_currency_gets_no_pound_sign():
    out = coach.no_assumed_currency("Charge £2,000 and aim for £10k.", "price: 2000")
    assert "Charge 2,000" in out and "£10k" in out            # their own figure loses the assumed symbol; others stay (labelled)

def test_price_with_currency_is_untouched():
    assert coach.no_assumed_currency("Charge £2,000.", "price: £2000") == "Charge £2,000."
    assert coach.no_assumed_currency("Charge $2,000.", "price: 2000 USD") == "Charge $2,000."

def test_profile_block_says_currency_not_given(monkeypatch):
    from operator_ai import settings
    monkeypatch.setattr(settings, "get", lambda k, d=None: {"offer": "coaching", "price": "2000"} if k == "business" else d)
    assert "never assume pounds or dollars" in coach._client_business()
    monkeypatch.setattr(settings, "get", lambda k, d=None: {"offer": "coaching", "price": "£2000"} if k == "business" else d)
    assert "currency: not given" not in coach._client_business()

def test_claims_guard_catches_result_by_deadline_headline():
    h = "Webinar headline: How to land 5+ online clients in 12 weeks"
    assert any(f["rule"] == "result promised by a deadline" for f in guardrails.scan(h))
    assert guardrails.check(h, client_asset=True)["blocked"]
    assert "[a result you can prove]" in guardrails.strip_result_promises(h) and "12 weeks" not in guardrails.strip_result_promises(h)

def test_other_deadline_promises():
    for t in ("Get 10 new clients in 30 days", "Book twenty calls within two weeks", "Your first £10k in 90 days"):
        assert guardrails.RESULT_DEADLINE.search(t), t

def test_advice_about_the_rule_is_not_rewritten():
    t = "Never promise 5 clients in 30 days in a headline."
    assert guardrails.strip_result_promises(t) == t

def test_suggested_copy_goes_through_strip_invented_results():
    assert "[a result you can prove]" in guardrails.strip_invented_results("Title: 5+ online clients in 12 weeks")

def test_coach_finish_applies_claims_guard_and_currency():
    import inspect
    src = inspect.getsource(coach)
    assert "guardrails.strip_result_promises(answer)" in src and "no_assumed_currency(answer, _known)" in src
