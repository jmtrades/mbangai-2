"""fix4: grounded, repeatable money/metric advice (advice_math) and short deliverables shown inline."""
import importlib, os, sqlite3, tempfile
import pytest

F = {"price": 95.0, "units": 40.0, "unit": "consults", "horizon": 90, "budget_month": None, "margin": None, "close": None, "show": None, "ltv": None,
     "sources": {"price": "profile", "goal": "profile"}}

def test_topics():
    from operator_ai import advice_math as A
    assert A.topic("How much should I spend on Facebook ads to start?") == "ad_budget"
    assert A.topic("What should my daily ad budget be?") == "ad_budget"
    assert A.topic("Which metric should I check every Monday?") == "weekly_metric"
    assert A.topic("What number should I track each week?") == "weekly_metric"
    for q in ("Write me 3 hooks for a reel", "how do I handle the price objection?", "Should I boost posts or run ads?"):
        assert A.topic(q) is None

def test_ad_budget_maths_adds_up_and_is_deterministic():
    from operator_ai import advice_math as A
    p = A.ad_budget(dict(F)); q = A.ad_budget(dict(F))
    assert p == q and p["daily"] == 13 and p["ceiling"] == 28 and p["total"] == 40 * 28
    txt = "\n".join(A.describe(p, F))
    assert "£13 a day" in txt and "40 x £28 = £1,120" in txt and "assumption" in txt

def test_budget_cap_margin_close_rate():
    from operator_ai import advice_math as A
    p = A.ad_budget(dict(F, budget_month=200.0, margin=0.6))
    assert p["daily"] == 6 and p["capped"] == (13, 6)
    assert "half of your 60% margin" in p["why_ceiling"]
    p = A.ad_budget(dict(F, price=2000.0, units=10, unit="clients", close=0.25))
    assert p["ceiling"] == 600 and p["per_booking"] == 150 and p["daily"] == 67

def test_ensure_replaces_drifted_figure():
    from operator_ai import advice_math as A
    p = A.ad_budget(dict(F)); p["figs"] = F
    out = A.ensure("Start with £30 a day on Facebook ads.", p)
    assert "£13 a day" in out and "£30 a day" not in out
    assert A.ensure("Start with £13 a day. Then scale.", p).startswith("Start with £13")
    assert A.ensure("Spend a bit and see.", p).startswith("**My call: £13 a day")

def test_metric_specific():
    from operator_ai import advice_math as A
    p = A.weekly_metric(dict(F)); txt = " ".join(A.describe(p, F))
    assert p["target"] == 4 and "consults booked this week" in txt and "14 a week" in txt

@pytest.fixture
def ws(monkeypatch, tmp_path):
    monkeypatch.setenv("OPERATOR_DATA_DIR", str(tmp_path))
    from operator_ai import db, settings, member_memory as MM, advice_math as A
    monkeypatch.setattr(db, "path", lambda: tmp_path / "t.db")
    MM._READY.clear()
    store = {"business": {"price": "£95 first visit (DEMO)", "goal": "40 new nervous-patient consults"}}
    monkeypatch.setattr(settings, "get", lambda k, d=None: store.get(k, d))
    return A, MM, store

def test_figures_from_profile_memory_and_message(ws):
    A, MM, store = ws
    f = A.figures("u1", "How much should I spend on ads?")
    assert f["price"] == 95 and f["units"] == 40 and f["unit"] == "consults" and f["horizon"] == 90
    MM.save("u1", "fact", "My ad budget is £300 a month", "auto", key="my ad budget")
    assert round(A.figures("u1", "")["budget_month"]) == 300
    assert A.figures("u1", "my margin is 50%")["margin"] == 0.5

def test_recommendation_saved_reused_and_changes_flagged(ws):
    A, MM, store = ws
    b1, p1 = A.block("u1", "How much should I spend on Facebook ads to start?")
    assert "ADVICE MATHS" in b1 and "£13 a day" in b1 and "sensitive conditions" in b1
    recs = MM.list_("u1", ["recommendation"])
    assert len(recs) == 1 and "£13 a day" in recs[0]["text"]
    b2, p2 = A.block("u1", "How much should I spend on Facebook ads to start?")
    assert p2["daily"] == p1["daily"] and "same recommendation before" in b2
    MM.save("u1", "fact", "My ad budget is £150 a month", "auto", key="my ad budget")
    b3, p3 = A.block("u1", "How much should I spend on Facebook ads?")
    assert p3["daily"] == 5 and "FIGURES CHANGED" in b3
    assert len(MM.list_("u1", ["recommendation"])) == 1   # one row per topic, updated in place
    MM.edit("u1", recs[0]["id"], "Ad budget: I'm sticking to £10 a day")
    b4, p4 = A.block("u1", "How much should I spend on Facebook ads?")
    assert p4.get("pinned") and "sticking to £10" in b4 and A.ensure("x £10 a day", p4) == "x £10 a day"

def test_inline_short_deliverable_shows_content_and_link():
    from operator_ai.roles import core, chat
    md = ("# Hook bank: DEMO Calm Visit: a slow first check-up\n\n- **Pain:** Hook one here?\n- **Curiosity:** Hook two here?\n- **Contrarian:** Hook three.\n\n"
          "**Built on the growth method** (x)\n\n" + core.MEMBER_DISCLOSURE)
    out = core.inline(md, 7, "hook bank")
    assert "Hook one here?" in out and "Hook three." in out and "(#/deliverables?id=7)" in out
    assert "# Hook bank" not in out and "Drafted by AI" not in out and "Built on" not in out
    long = "# T\n\n" + "\n".join(f"- line {i} " + "x" * 80 for i in range(60))
    o2 = core.inline(long, 8, "email sequence")
    assert len(o2) < 1700 and "full email sequence is saved" in o2 and "id=8" in o2
    assert chat._label("Hook bank: DEMO Calm Visit: a slow") == "hook bank" and chat._label("VSL script") == "VSL script"

def test_member_disclosure_never_says_course(monkeypatch):
    from operator_ai.roles import core
    monkeypatch.setattr(core, "member", lambda: True)
    assert "course" not in core.disclosure().lower()
    assert "course" not in core.evidence_md([{"title": "Hooks"}]).lower()

def test_recommendation_kind_in_memory_ui():
    src = open(os.path.join(os.path.dirname(__file__), "..", "web", "src", "components", "AgentExtras.tsx")).read()
    assert 'recommendation: "My recommendations"' in src

def test_hook_pairs_count_as_one():
    from operator_ai.roles import copywriter as C
    md = "- **Angle:** pain\n- **Hook:** Still putting it off?\n\n- **Angle:** curiosity\n- **Hook:** What if the first 15 minutes was a chat?\n- **Angle:** contrarian\n"
    out = C.norm_hooks(md)
    assert [l for l in out.splitlines() if l.strip()] == ["- **Pain:** Still putting it off?", "- **Curiosity:** What if the first 15 minutes was a chat?"]
    assert C.norm_hooks("- **Pain:** a\n- **Curiosity:** b") == "- **Pain:** a\n- **Curiosity:** b"

def test_metric_block_wording(monkeypatch):
    from operator_ai import advice_math as A
    monkeypatch.setattr(A, "_recall", lambda *a, **k: None); monkeypatch.setattr(A, "_save", lambda *a, **k: None)
    monkeypatch.setattr(A, "figures", lambda u, q: dict(F))
    b, p = A.block("u", "Which metric should I check every Monday?")
    assert "enquiry-to-booking" in b and "margin, close rate" not in b

def test_member_money_question_never_gets_planner_one_liner(monkeypatch):
    from operator_ai import agent
    monkeypatch.setattr(agent, "client", lambda: True)
    p = agent.advice_route({"action": "reply", "reply": "Check lead volume."}, "Which metric should I check every Monday?")
    assert p["action"] == "tools" and p["calls"][0]["tool"] == "coach"
    assert agent.advice_route({"action": "reply", "reply": "hi"}, "thanks!")["action"] == "reply"
    monkeypatch.setattr(agent, "client", lambda: False)
    assert agent.advice_route({"action": "reply"}, "Which metric should I check every Monday?")["action"] == "reply"

# ---------------- fix4 hunt ----------------
def test_ad_check_verdicts_use_the_same_ceiling():
    from operator_ai import advice_math as A
    assert A.topic("My ad spent £40 and got 1 booking. Is it working?") == "ad_check"
    assert A.topic("What's a good cost per lead for my Facebook ads?") == "ad_check"
    p = A.plan("My ad spent £40 and got 1 booking. Is it working?", dict(F))
    assert p["short"] == "keep it, don't scale it yet" and "£28" in p["verdict"]
    assert A.plan("I spent £70 on ads and got no bookings", dict(F))["short"] == "cut it"
    assert A.plan("Spent £20 on facebook ads, 3 bookings", dict(F))["short"] == "keep it and scale slowly"
    c = A.plan("What's a good cost per lead for my Facebook ads?", dict(F))
    assert c["verdict"] is None and c["cpl"] == 8
    p["figs"] = F
    fixed = A.ensure("Yes, your ad is working. That's solid.", p)
    assert fixed.startswith("**My call: keep it, don't scale it yet.**") and "your ad is working" not in fixed

def test_member_numbers_block(ws):
    A, MM, store = ws
    b = A.numbers_block("u1")
    assert "MEMBER NUMBERS" in b and "40 consults in 90 days" in b and "about 4 a week" in b
    assert "Never restate the goal over a different timeframe" in b and "Don't invent show" in b
    A.block("u1", "How much should I spend on Facebook ads to start?")
    assert "£13 a day" in A.numbers_block("u1")

def test_build_context_uses_business_settings(monkeypatch):
    from operator_ai import mbang, settings, workers
    monkeypatch.setattr(workers, "get_profile", lambda s: {"data": {}})
    monkeypatch.setattr(settings, "get", lambda k, d=None: {"business": {"name": "Smile Dent (DEMO)", "offer": "Calm first visit", "icp": "nervous adults in Leeds", "price": "£95"}}.get(k, d))
    c = mbang._context("u1")
    assert "offer: Calm first visit" in c and "ideal client: nervous adults in Leeds" in c and "never placeholders" in c

def test_send_advice_is_not_a_send():
    from operator_ai import agent
    for q in ("What do I send them?", "What should I text a lead who went quiet?", "How do I follow up after a no-show?"):
        assert agent.SEND_ADVICE.search(q)
    assert not agent.SEND_ADVICE.search("Send it to all my leads now")

def test_template_request_is_not_a_schedule():
    from operator_ai import agent_schedules as S
    assert S.parse("Give me a weekly report template I can fill in each Friday") is None
    assert S.parse("Every Friday at 5pm send me my numbers summary") is not None

def test_accountability_route_saves_commitments_not_ads(monkeypatch):
    from operator_ai import agent_plus as P, tenancy
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    t = "Hold me accountable: this week I'll post 3 times, send 20 DMs and launch one ad."
    plan, _ = P.fast_plan(t, 1, {"username": "u1", "role": "student"})
    assert plan["calls"][0]["tool"] == "accountability"
    assert P.commitments(t) == ["post 3 times", "send 20 DMs", "launch one ad"]

def test_claim_question_may_mention_guarantee_but_fake_proof_is_bad():
    from operator_ai.agents import coach as C
    assert C.CLAIM_Q.search("Can I say 'pain-free dentistry guaranteed' in my ads?")
    for bad in ("We've helped dozens of nervous patients.", "Most of my patients felt the same.", "Post this: \"I avoided the dentist for 8 years because of panic attacks.\""):
        assert C._FAKE_PROOF.search(bad)
    assert not C._FAKE_PROOF.search("Ask a real patient for a consented story: [PROOF: a real, consented story]")
    assert "NO INVENTED PROOF" in C.CLIENT_BP_PROMPT

def test_member_build_shows_inline(monkeypatch):
    from operator_ai import agent, mbang, tenancy
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    monkeypatch.setattr(mbang, "deliverable", lambda i: {"id": i, "title": "Email sequence: no-show follow-up", "markdown": "# Email sequence\n\n**Email 1**\nSubject: Still keen?\n\nHi [First Name], we kept your slot warm."})
    s = agent.build_inline([{"id": 7, "title": "Email sequence: no-show follow-up"}], {}, True)
    assert s.startswith("Here it is: **Email sequence: no-show follow-up**") and "Still keen?" in s and "#/deliverables?id=7" in s
    assert agent.build_inline([{"id": 7, "title": "x"}], {"site": {"url": "u"}}, True) is None
    monkeypatch.setattr(tenancy, "is_client", lambda: False)
    assert agent.build_inline([{"id": 7, "title": "x"}], {}, True) is None

def test_plain_line_hooks_are_bulleted_and_niche_shortened():
    from operator_ai.roles import copywriter as CW
    md = CW.norm_hooks("# Hooks\n\nHere are your hooks.\n\nStill avoiding the dentist after all these years?\nWhat if your next check-up was calm?\nNervous? We go at your pace.")
    assert md.count("\n- ") == 3 and "- Here are" not in md
    assert CW.short_niche("Adults in Leeds who have avoided the dentist. Not for people wanting cosmetic deals.") == "adults in Leeds"

def test_claim_question_opens_with_no():
    from operator_ai.agents import coach as C
    a = C.claim_verdict("Can I say \"pain-free dentistry guaranteed\" in my ads?", "Reframe around the experience instead.")
    assert a.startswith("**No, not as written.**") and "CAP Code" in a
    assert C.claim_verdict("Can I say 'gentle dentist' in my ads?", "Yes.") == "Yes."
    assert C.claim_verdict("Can I say pain-free?", "No. Here's why.") == "No. Here's why."

def test_hunt3_guards():
    from operator_ai import agent
    from operator_ai.agents import coach as C
    from operator_ai.roles import core
    assert C._FAKE_PROOF.search("Open with a 2-minute story of a patient who hadn't been in 12 years.")
    assert C._FAKE_PROOF.search("Thousands of adults in Leeds have avoided the dentist.")
    md = "# No-show text\n\n_Copywriting · built by Operator, an AI assistant_\n\nHi [First Name], no worries.\n\n---\n_AI-generated draft by Operator_"
    out = core.inline(md, 3, "no-show text")
    assert out.startswith("Hi [First Name]") and "[Open the saved no-show text]" in out and "built by" not in out and "AI-generated" not in out
    agent_client = agent.client
    try:
        agent.client = lambda: True
        assert agent.advice_route({"action": "reply", "reply": "Want me to pull it up?"}, "Someone filled in my form and didn't book. What do I send them?")["calls"][0]["tool"] == "coach"
    finally:
        agent.client = agent_client

def test_claim_question_goes_to_coach():
    from operator_ai.agents import coach as C
    q = 'Can I say "pain-free dentistry guaranteed" in my ads?'
    assert C.CLAIM_Q.search(q) and C.RISKY_CLAIM.search(q)

def test_claim_verdict_survives_chat_scrub(monkeypatch):
    from operator_ai import agent
    from operator_ai.agents import coach as C
    monkeypatch.setattr(agent, "client", lambda: True)
    out = agent.safe(C.claim_verdict('Can I say "pain-free dentistry guaranteed" in my ads?', "Reframe it."))
    assert out.startswith("**No, not as written.**") and "CAP Code" in out

def test_shown_build_gets_fixed_closing(monkeypatch):
    from operator_ai import agent, llm
    monkeypatch.setattr(llm, "available", lambda: True)
    class T:
        text = ""; user = {"username": "x"}; user_text = "write a reminder text"
        def say(self, s): self.text += s
        def stream(self, *a, **k): raise AssertionError("no AI wrap-up after inline content")
    t = T()
    agent._wrap(t, [{"tool": "build", "deliverables": [{"id": 1, "title": "Reminder"}], "ai": True, "inline": "Here it is: **Reminder**\n\nHi [First Name]"}])
    assert t.text.startswith("Here it is: **Reminder**") and "[brackets]" in t.text and t.text.count("Here it is") == 1

def test_no_invented_track_record():
    from operator_ai.agents import coach as C
    out = C.no_num_proof('Add: "After helping 47 nervous patients this year alone at Smile Dental, we use our calm protocol"')
    assert "47" not in out and "add proof here" in out
    assert C.no_num_proof("Book 4 consults a week") == "Book 4 consults a week"

def test_proof_placeholder_survives_chat(monkeypatch):
    from operator_ai import agent
    monkeypatch.setattr(agent, "client", lambda: True)
    assert agent.safe("Then add [PROOF: a real, consented story].") == "Then add (add proof here: a real, consented story)."
