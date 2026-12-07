"""t988u live (19:40 UK): review progress steps in member copy, reviews use only the reviewed work + profile, call reviews treat the member as the rep."""
import re


def test_review_steps_are_member_copy():
    from operator_ai import runtime
    steps = ["Identify asset type", "Load the course rubric for that type", "Run rule checks (length, hook, CTA, AI words, compliance)",
             "Retrieve the course passage behind each rule", "Score each criterion with exact fixes + citations", "Verify citations and compute the score",
             "Read the ad account (adapter: meta)", "Pull the course passages behind each rule (+ labelled external best practice)",
             "Retrieve course webinar playbook (run-of-show, reminders, chat, offer, replay)", "Check claims and citations"]
    out = [runtime.member_step(s) for s in steps]
    assert "Checking it against what works" in out and "Pulling the right guidance" in out
    for s in out: assert not re.search(r"(?i)rubric|course passage|citation|adapter|retrieve", s), s


def test_reviewer_plan_has_no_jargon(monkeypatch):
    from operator_ai.runtime import Run
    seen = {}
    monkeypatch.setattr(Run, "_save", lambda self: seen.__setitem__("plan", [p["step"] for p in self.trace.get("plan", [])]), raising=False)
    import operator_ai.agents.reviewer as R
    src = open(R.__file__).read()
    assert "Load the course rubric" in src   # the agent still names its real steps; the runtime shows members the plain version
    from operator_ai import runtime
    assert runtime.member_step("Load the course rubric for that type") == "Checking it against what works"


def test_review_context_is_profile_only():
    from operator_ai.agents import reviewer
    ctx = ("business name: Walkthrough Test Co; offer: 12 week coaching programme; also remember (told to the assistant): "
           "their call: Our programme is 12 weeks, it's $3,000; their worked funnel maths (use these exact figures): 3k/client")
    out = reviewer.review_ctx(ctx)
    assert "Walkthrough Test Co" in out and "$3,000" not in out and "also remember" not in out
    assert reviewer.review_ctx("business name: X; their worked funnel maths (use these): 300; tone: blunt") == "business name: X; tone: blunt"


def test_work_review_never_attributes_background_to_the_asset():
    from operator_ai import deep_review
    b = deep_review._ctx_block("offer: 12 week programme, price: 3000")
    assert "must appear in the ASSET" in b and "background only" in b


def test_call_review_prompt_treats_member_as_rep_and_no_gender(monkeypatch):
    from operator_ai import deep_review, llm
    got = {}
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(deep_review, "_ground", lambda q, k=10: [])
    def fake(sys_, body, **kw): got["sys"] = sys_; return ({}, None)
    monkeypatch.setattr(llm, "chat", fake)
    deep_review.call("Rep: Hi Sam\nSam: Hi, I need 20 more members\nRep: It's $2,000", {"stages": [], "objections": []})
    assert "never 'he/him'" in got["sys"] and "your closer" in got["sys"]


def test_member_is_rep_guard():
    from operator_ai import review_guard as g
    assert g.member_is_rep("Rewrite your closer's script. Your closer jumped to price.", "review my sales call") == "Rewrite your script. You jumped to price."
    assert "closer's" in g.member_is_rep("Rewrite your closer's script.", "review my closer's call from today")
    assert "closer's" in g.member_is_rep("Rewrite your closer's script.", "my closer Dan ran this one, review it")


def test_pasted_call_or_email_is_never_saved_as_member_facts(monkeypatch):
    from operator_ai import member_memory as mm
    saved = []
    monkeypatch.setattr(mm, "save", lambda *a, **k: saved.append(a))
    class T: pass
    for txt, tools in [("hiya where did i lose him? mate\n\nRep: Hey Mike, thanks for jumping on.\nMike: We're stuck at 180 members.\nRep: Our programme is 12 weeks, it's $3,000.\nMike: I need to think.", {"review_call"}),
                       ("here's my email\nSubject: hi\nHi Tom, our 12 week programme is $3k and adds 20 members. Worth a chat?", {"review_work"})]:
        t = T(); t.user = {"username": "t988u"}; t.tid = 7; t.user_text = txt; t.text = "ok"
        t.events = [{"t": "step", "tool": x} for x in tools]
        mm.after_turn(t)
    assert not [a for a in saved if a[1] not in ("coaching",) and ("3,000" in str(a) or "$3k" in str(a) or "12 week" in str(a))], saved


def test_review_reply_never_pivots_to_a_webinar_the_member_did_not_mention():
    from operator_ai import review_guard as g
    t = ("Your page scored 40. It is a funnel page that drives straight to a sales call instead of selling attendance at a webinar. "
         "The top fix is the headline. Rewrite it to name who it is for.")
    out = g.no_pivot(t, "critique this landing page copy\n\nHeadline: Get More Clients")
    assert "webinar" not in out.lower() and out.startswith("Your page scored 40.") and "headline" in out
    assert "webinar" in g.no_pivot("Your webinar page scored 40. Fix the headline.", "review my webinar registration page")
    assert "VSL" in g.no_pivot("Your VSL hook is weak. Fix the first line.", "review my video sales letter script")
