"""Regressions found by the real-AI agentic end-to-end run (29 Oct): each was a live failure before the fix."""
from operator_ai import guardrails, voice_style, llm
from operator_ai.agents import sales, coach

def test_lead_scoring_reads_typed_revenue_and_free_text_answers():
    assert sales.money("£15k a month") == 15000 and sales.money("$20,000/mo") == 20000
    assert sales.money("10-20k") == 10000 and sales.money("1.5m a year") == 125000 and sales.money(None) == 0
    s = sales.score_lead({"revenue": "about £15k a month", "capital": "yes, ready", "timeline": "now", "decision": "yes, just me",
                          "bottleneck": "referrals only, no outbound"})
    assert s["score"] == 100 and s["tier"] == "hot"

def test_invented_results_catch_contractions():
    assert guardrails.strip_invented_results("I've helped 12 coaches hit 20k.") .startswith(guardrails.RESULT_PLACEHOLDER)
    assert "insert a real" in guardrails.strip_invented_results("We have generated 300 leads for gyms.")

def test_member_coaching_answer_may_discuss_pricing_but_outreach_may_not():
    t = "Test a 20% price bump; challenge pricing at $50-99 keeps commitment."
    assert guardrails.check(t)["blocked"]
    assert not guardrails.check(t, coaching=True)["blocked"]
    assert guardrails.check(t, coaching=True, prospect=True)["blocked"]          # prospect wins
    assert guardrails.check("I guarantee you'll make $10k", coaching=True)["blocked"]   # claims still block
    assert not guardrails.check_item({"coaching": True, "prospect_facing": False}, "Email reply", t)["blocked"]
    assert guardrails.check_item({"coaching": True, "prospect_facing": True}, "Email reply", t)["blocked"]

def test_citation_never_the_subject_of_a_sentence():
    out = voice_style.lead_cites("Listen. [S2] says webinars suit $500-2000 offers. [S2] calls price the lever. [S3] increase value.\n1. [S4] Do it.")
    assert out == "Listen. Webinars suit $500-2000 offers. [S2] The lesson calls price the lever. [S2] Increase value. [S3]\n1. Do it. [S4]"
    assert voice_style.lead_cites("Fine as is. [S1]") == "Fine as is. [S1]"

def test_best_practice_answer_not_blocked_by_cost_or_fee_words(monkeypatch):
    ans = {"answer": "Listen. Register at Companies House: the fee is small and the costs are clear. Check tax with an accountant. Your move today: pick the name."}
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: (ans, 0.01))
    out = coach._best_practice("How do I set up a UK limited company?")
    assert out and out.startswith(coach.BP_LABEL) and "Companies House" in out

def test_fulfilment_model_uses_the_posted_goal_and_price(monkeypatch):
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    from operator_ai.agents import fulfilment
    seen = {}
    real = fulfilment.money_model
    def spy(goal, price, *a): seen.update(goal=goal, price=price); return real(goal, price, *a)
    monkeypatch.setattr(fulfilment, "money_model", spy)
    monkeypatch.setattr(llm, "available", lambda: False)
    with TestClient(app):   # app startup creates the schema; shutdown stops the workers
      try: fulfilment.run({"name": "DEMO X", "monthly_goal": "30000", "price": "£3,000", "offer": "o", "niche": "n"})
      except Exception: pass   # later steps need the model; only the money model inputs matter here
    assert seen == {"goal": 30000.0, "price": 3000.0}

def test_prospect_copy_rules_from_the_e2e_run():
    import re
    from operator_ai import critique
    assert guardrails.check("I help coaches scale to 50k/mo.", prospect=True)["blocked"]                  # bare k-per-month figure
    assert guardrails.check("Let me make Acme $50k-$100k a month through ads, starting with the leads.", prospect=True)["blocked"]   # P6 item 3
    assert not guardrails.check("Let me help Acme grow through ads, starting with the leads.", prospect=True)["blocked"]
    assert not guardrails.check("Stuck at 8-12% opt-in and 2% sales.")["blocked"]                         # a conversion rate, not a price
    assert guardrails.check("We take 20% of revenue.")["blocked"]
    assert any(re.search(p, "Want to hop on a call?", re.I) for p in critique.SELFISH)

def test_ad_kind_uses_a_real_rubric():
    from operator_ai import critique
    r = critique.score("Coaches: stuck at 2% sales? Click to see the fix.", "ad")
    assert r.get("kind", "offer_hook") == "offer_hook" and len(critique.RUBRICS["offer_hook"]["rules"]) > 2

def test_workspace_planner_drops_guessed_web_reads_and_unasked_drafts(monkeypatch):
    from operator_ai import workspace, llm, demo_ai
    monkeypatch.setattr(demo_ai, "gate", lambda: (True, False))
    monkeypatch.setattr(demo_ai, "call", lambda fn, demo, deadline=None: fn())
    plan = {"steps": [{"tool": "web_read", "url": "https://www.google.com/search?q=x", "why": "guess"}, {"tool": "draft_message", "why": "x"}]}
    monkeypatch.setattr(llm, "chat", lambda *a, **k: (plan, 0))
    steps = workspace.plan_ai("Write a 3-step show-up plan for a webinar, with the reasoning.", [])
    assert [s["tool"] for s in steps] == ["kb_search"]

def test_partial_answer_gets_a_labelled_gap_fill(monkeypatch):
    from operator_ai.agents import coach
    import inspect
    src = inspect.getsource(coach)
    assert "Answer ONLY this missing part" in src and "best_practice_addendum" in src

def test_followup_detection_and_previous_turn():
    from operator_ai.agents import coach
    h = [{"role": "user", "content": "What should my webinar title be?"}, {"role": "assistant", "content": "Lead with the negative anchor. [S1]"}]
    assert coach._prev_turn(h) == ("What should my webinar title be?", "Lead with the negative anchor. ")
    assert coach._is_followup("Give me two more options, punchier.")
    assert not coach._is_followup("How do I structure the pitch section of a webinar for cold traffic when my show rate is low and the offer is new to the market?")

def test_call_review_flags_guarantees_on_the_call():
    from operator_ai import call_review
    flags = call_review.compliance("Rep: Our programme is the best, we guarantee results.\nProspect: I need to think about it.")
    assert flags and flags[0]["line"] == 1

def test_promise_examples_dropped_but_course_numbers_kept():
    from operator_ai.agents import coach
    t = "1. 'How New Coaches Book 5 High-Paying Clients in the Next 30 Days'\n2. 'The Brutal Truth New Coaches Ignore Before They Burn Out'\nAim for 300 sign-ups. [S1]\n3. \"Stop Wasting Months – Your First 10k\""
    out = coach.drop_promise_examples(t)
    assert "Brutal Truth" in out and "300 sign-ups" in out and "30 Days" not in out and "10k" not in out

def test_cited_course_numbers_survive_promise_filter():
    from operator_ai.agents import coach
    t = "The course frames it as 'from $50k to $100k a month' for agency owners. [S2]"
    assert coach.drop_promise_examples(t, keep_cited=True) == t

def test_gap_examples_screened():
    from operator_ai.agents import coach
    assert coach._safe_examples(["The Broken Launch Fix New Coaches Miss", "Blueprint To Your First 10k", "5 Clients in 30 Days"]) == ["The Broken Launch Fix New Coaches Miss"]
    assert "First 10k" not in coach.drop_promise_examples("1. Ditch The Struggle: Blueprint To First 10k.\n2. The Zero Fix.")

def test_rules_only_answer_reads_as_prose():
    from operator_ai.agents import coach
    out = coach.polish_extract(['- "So the people that actually get on the call and show up, see?" [S1]',
                                '- "and the more you have people engaging prior to the call occurring, the higher the likelihood they show up." [S4]',
                                '- "So the close rate stems off of the people of the people that we get on the sales call, right?" [S1]'])
    assert any(l.startswith("- The more you have people engaging") and l.endswith("[S4]") for l in out)
    assert all(not l[2].islower() for l in out) and not any("right?" in l or "see?" in l for l in out)
    assert "of the people of the people" not in " ".join(out)

def test_a_stated_price_is_not_a_promise():
    from operator_ai.agents import coach
    t = '1. "The investment is £1,500 for the eight weeks. Want me to walk you through why?"\n2. "Most coaches who join make $10,000 a month"'
    out = coach.drop_promise_examples(t)
    assert "£1,500" in out and "$10,000" not in out
    assert coach._safe_examples(["It's £1,500, and here's exactly what that covers"]) == ["It's £1,500, and here's exactly what that covers"]

def test_member_workspace_gets_labelled_general_guidance_not_a_refusal(monkeypatch):
    from operator_ai import tenancy
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: ({"answer": "Pick one niche. Message 20 people you know today. Your move today: write the list."}, 0.01))
    out = coach._best_practice("How do I get my first 3 clients?")
    assert out and not out.startswith(coach.CLIENT_BP_LABEL) and "20 people" in out   # fix3: no stock banner on member answers
    for bad in ["MBang says pick one niche.", "The course covers this: pick a niche.", "Haynes would say pick a niche."]:
        monkeypatch.setattr(llm, "chat", lambda *a, _b=bad, **k: ({"answer": _b + " Your move today: act."}, 0.01))
        assert coach._best_practice("How do I get my first 3 clients?") is None


def test_goal_in_booked_calls_is_not_read_as_clients():
    from operator_ai import agent_ops
    p = agent_ops.build_plan("Set a goal: book 10 sales calls by end of month", {"username": "nobody"})
    assert p["goal"] == "10 booked sales calls this month" and p["maths"]["mode"] == "calls" and p["maths"]["booked"] == 10
    q = agent_ops.build_plan("get me 10 new clients this month", {"username": "nobody"})
    assert q["goal"] == "10 new clients this month" and "mode" not in q["maths"]


def test_prospect_icp_keeps_the_audience():
    from operator_ai.agent_web import icp_from
    icp, n = icp_from("Find 5 fitness coach prospects on Instagram who coach busy dads.")
    assert n == 5 and icp["niche"] == "fitness coach" and icp["keywords"] == ["busy dads"]


def test_hiring_role_parse():
    from operator_ai.agent_web import _role_from
    assert _role_from("Write a job description for hiring an appointment setter.") == "appointment setter"
    assert _role_from("Hire a closer") == "closer"


def test_search_falls_back_when_first_engine_is_empty(monkeypatch):
    from operator_ai import browse
    browse._SCACHE.clear()
    monkeypatch.setattr(browse, "enabled", lambda: True)
    monkeypatch.setenv("OPERATOR_KEYLESS_SEARCH", "1")      # B-06f: the keyless engines run only when the owner opts in
    monkeypatch.delenv("OPERATOR_SEARCH_PROVIDER", raising=False)
    monkeypatch.setattr(browse, "_ddg_html", lambda q, n, hx: [])
    monkeypatch.setattr(browse, "_ddg_lite", lambda q, n, hx: (_ for _ in ()).throw(RuntimeError("x")))
    monkeypatch.setattr(browse, "_bing", lambda q, n, hx: [{"title": "t", "url": "https://example.com", "snippet": ""}])
    assert browse.search("zz unique q")[0]["url"] == "https://example.com"
    monkeypatch.setattr(browse, "_bing", lambda q, n, hx: [])
    assert browse.search("zz unique q")[0]["url"] == "https://example.com"   # cached
    browse._SCACHE.clear()


def test_buyer_scrub_keeps_feature_key_and_api_paths_working():
    from operator_ai.app import client_scrub_text as f
    out = f('{"features":["leads","mbang"],"u":"/api/mbang/agent/uploads/3","t":"MBang and Haynes said"}')
    assert '"assistant"' in out and "/api/assistant/agent/uploads/3" in out
    assert "mbang" not in out.lower() and "Haynes" not in out


def test_outline_fallback_says_out_of_credits_when_wallet_empty(monkeypatch):
    from operator_ai import agent, credits, llm
    monkeypatch.setattr(credits, "empty", lambda: True)
    monkeypatch.setattr(llm, "available", lambda: False); monkeypatch.setattr(llm, "_proxied", lambda: False)
    said = []
    class _T:
        def say(self, t, pace=True): said.append(t)
        def emit(self, ev, save=True): return ev
        def step(self, *a, **k): pass
    agent._wrap(_T(), [{"tool": "build", "ai": False, "deliverables": [{"title": "Ads & creative"}]}])
    txt = " ".join(said)
    assert "out of AI credits" in txt and "top up" in txt


def test_unhandled_errors_are_logged_with_ref_and_friendly(tmp_path, monkeypatch):
    import asyncio, json as _j
    from operator_ai import app as A
    monkeypatch.setattr(A, "ERR_LOG", tmp_path / "errors.jsonl")
    class _R:
        method = "POST"; headers = {"x-session": "T.demo.abc"}; cookies = {}
        class url: path = "/api/x"
    try: raise ValueError("boom secret=" + "x" * 500)
    except ValueError as e: resp = asyncio.run(A._unhandled(_R(), e))
    body = _j.loads(resp.body); rec = _j.loads((tmp_path / "errors.jsonl").read_text().splitlines()[0])
    assert resp.status_code == 500 and body["ref"] == rec["ref"] and "went wrong" in body["detail"]
    assert rec["who"] == "member" and rec["type"] == "ValueError" and len(rec["msg"]) <= 300 and rec["path"] == "/api/x"


def test_room_on_one_wifi_is_not_locked_out_by_a_few_typos():
    from operator_ai import auth
    ip = "203.0.113.77"
    for i in range(12): auth.note_failure(ip, f"member{i}")          # 12 different members mistype once each, same venue IP
    assert auth.throttled(ip, "member99") == 0                       # nobody else in the room is blocked
    for _ in range(auth.FAIL_LIMIT): auth.note_failure("198.51.100.9", "victim")
    assert auth.throttled("198.51.100.9", "victim") > 0              # that device is locked for that name
    assert auth.throttled("198.51.100.10", "victim") > 0             # v4 B2 (replaces F-014): 8 fails lock the username on every device
    assert auth.throttled("198.51.100.10", "member99") == 0          # other members on that device are not locked


def test_ad_research_prefers_english_ads_for_a_uk_market():
    from operator_ai import ad_research as R
    de = {"advertiser": "Freeletics", "body": "Hol dir deinen personalisierten Training Coach und komm in die Form deines Lebens.", "headline": "", "days": 309, "multi_versions": True, "copies": 3}
    en = [{"advertiser": f"Coach {i}", "body": f"Busy dads: get fit in 20 minutes a day with your own fitness coach {i}.", "headline": "", "days": 40 + i, "multi_versions": False, "copies": 1} for i in range(3)]
    ws = R.winners([de] + en, "fitness coach", country="GB")
    assert ws[0]["advertiser"].startswith("Coach") and all(not w["foreign"] for w in ws)
    assert not any(w["foreign"] for w in R.winners([de] + en, "fitness coach", country="DE"))   # no language demotion outside English markets
    assert not R.foreign("Tired of feeling like a spectator in your own life? Get your energy back.")

def test_funnel_thank_you_aliases_redirect_to_confirm(monkeypatch):
    from operator_ai import sites
    monkeypatch.setattr(sites, "_meta", lambda slug: {"pages": ["watch", "apply", "confirm"], "kind": "vsl", "copy": {}})
    r = sites.site_page("abc", "thank-you", None); assert r.status_code in (302, 307) and r.headers["location"] == "/s/abc/confirm"
    r = sites.site_page("abc", "thanks", None); assert r.headers["location"] == "/s/abc/confirm"
    import pytest
    from fastapi import HTTPException
    with pytest.raises(HTTPException): sites.site_page("abc", "nope", None)

def test_background_threads_keep_the_member_workspace():
    from operator_ai import ad_research, db
    seen = {}
    with db.use("/tmp/opai-ctx-test.db"):
        ad_research._timed(lambda: seen.setdefault("p", str(db.path())), 5)
    import os
    assert seen["p"] == os.path.normpath("/tmp/opai-ctx-test.db")

def test_office_greeting_small_hours_is_evening():
    from datetime import datetime
    from operator_ai import office
    ts = lambda h: datetime(2026, 11, 1, h, 30, tzinfo=office.TZ).timestamp()
    assert office.greeting({"display": "Sam"}, ts(1)) == "Hello, Sam"   # next-da246 F-30: before 05:00 UK is "Hello"
    # JI-11 (Junior's items d108d5db): with no name the greeting is "Good morning." (never "there", "Live" or "Owner")
    assert office.greeting({}, ts(9)) == "Good morning." and office.greeting({}, ts(14)) == "Good afternoon." and office.greeting({}, ts(20)) == "Good evening."
    # fix prompt v2 B7: a given name or "there", never a TEST marker or a username
    assert office.greeting({"display": "TEST FitLife Owner", "username": "stress12b-fitness"}, ts(9)) == "Good morning, FitLife"
    assert office.greeting({"display": "TEST", "username": "stress12b"}, ts(9)) == "Good morning."
