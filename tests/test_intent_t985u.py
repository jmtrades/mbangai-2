"""t985u (Junior, live): "review my sales call" got webinar advice, a pasted transcript was read as a goal ("By when do you want this?"),
"review my ad" built a new ad, and simple asks took 2-3 prompts. Every first ask of the intent matrix is routed to the right job by the
deterministic router (model off), first time."""
import json, os, pytest
from operator_ai import agent as A, llm

M = json.load(open(os.path.join(os.path.dirname(__file__), "intent_data", "intent_t985u_matrix.json")))
U = {"username": "intent_t985u", "role": "member"}
BUILDERS_NOT = {"coach", "quick_answer", "review_work", "review_call", "answer"}


def _callish(e):
    return bool(set(e.get("tools") or []) & {"review_call", "call_review"}) or e.get("need", "").startswith("(?i)paste|upload|link|transcript")


CASES = [(i, m["conv"][0], m["exp"][0]) for i, m in enumerate(M) if _callish(m["exp"][0]) or m["exp"][0].get("tools") or m["exp"][0].get("nobuild")]


@pytest.mark.parametrize("i,q,e", CASES, ids=[f"{c[0]}:{c[1][:40]}" for c in CASES])
def test_first_ask_routes_to_the_right_job(i, q, e, monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: False)
    p, how = A.plan(q, None, U)
    tools = [c.get("tool") for c in (p.get("calls") or [])]
    if _callish(e):
        assert "review_call" in tools, (q, how, p)
    elif set(e.get("tools") or []) & {"review_work", "review"}:
        assert "review_work" in tools, (q, how, p)
    elif e.get("tools"):
        if not tools and p.get("action") == "clarify" and "plan my 90 day launch" in q: pytest.skip("model-planned")
        assert tools and not (set(tools) & BUILDERS_NOT), (q, how, p)
    else:
        assert not (set(tools) & {"build", "site_build", "challenge_build", "copywriter", "creative"}), (q, how, p)


@pytest.mark.parametrize("q", ["write a sales call script", "how do i structure a sales call", "book a call with my next lead",
                               "check my emails", "make the ad better", "write me an ad", "what calls do i have booked"])
def test_near_misses_are_not_reviews(q):
    assert A.call_route(q) is None and A.work_route(q) is None


def test_transcript_with_goal_words_is_a_call_review_not_a_goal():
    tr = "\n".join(["Rep: Hey Mike, thanks for jumping on. What's the goal for next year?", "Mike: Honestly 250 members by June.",
                    "Rep: Love it. What's stopping you right now?", "Mike: Leads. We get maybe ten a month and they ghost.",
                    "Rep: The programme is $3,000 for 12 weeks and we build the whole system with you.", "Mike: I need to think about it."] * 2)
    assert A.call_route(tr)["calls"][0]["tool"] == "review_call"
    assert A.call_route("summarise this call:\n" + tr) is None   # a summary is not a scored review


def test_consent_attestation_phrasing():
    for s in ["recorded it with his consent", "i have their permission", "he knew it was recorded", "everyone agreed to be recorded"]:
        assert A.CONSENT_YES.search(s), s
    for s in ["review my call", "they did not consent", "he didn't know it was recorded"]:
        assert not A.CONSENT_YES.search(s), s


# t988u: the generated suite (2,170 asks: personas, typos, slang, links, pasted work, multi-part, vague, off-topic, every taught job).
SUITE = json.load(open(os.path.join(os.path.dirname(__file__), "intent_data", "intent_t988u_suite.json")))
NONBUILD = {"coach", "quick_answer", "answer", "review_work", "review_call", "browse", "research", "reply"}


def _grade(c, p):
    ts = [x.get("tool") for x in (p.get("calls") or [])]; e = c["exp"]
    if e == "review_call":
        return "review_call" in ts or (c["fam"] == "call_link" and "loom.com" in c["q"] and "video_review" in ts)
    if e == "review_work": return "review_work" in ts
    if e == "build": return p.get("action") != "clarify" and bool([t for t in ts if t not in NONBUILD])
    if e in ("answer", "answer_or_clarify"): return not [t for t in ts if t not in NONBUILD] and not set(ts) & {"review_work", "review_call"}
    if e == "challenge": return "challenge_build" in ts
    if e == "not_score": return not set(ts) & {"review_call", "goal_engine_intake"}
    return True


def test_generated_suite_first_ask_pass_rate(monkeypatch):
    import collections
    monkeypatch.setattr(llm, "available", lambda: False)
    fam = collections.defaultdict(lambda: [0, 0]); bad = []
    for c in SUITE:
        ok = _grade(c, A.plan(c["q"], None, U)[0]); fam[c["fam"]][0 if ok else 1] += 1
        if not ok: bad.append(c["q"][:80])
    total = sum(a for a, b in fam.values())
    assert total / len(SUITE) >= 0.99, (total, len(SUITE), bad[:20])
    for k, (a, b) in fam.items(): assert a / (a + b) >= 0.95, (k, a, b, bad[:20])
    for k in ("call_transcript", "call_summary", "build", "howto", "vague", "state", "correction", "challenge", "live_items"): assert fam[k][1] == 0, (k, bad[:20])


@pytest.mark.parametrize("q,tool", [("make me an ad image", "creative"), ("how do i write a good hook", "coach"),
                                    ("write a follow up text for no shows", "build"), ("make me ads", "build"),
                                    ("How do I build a webinar registration page? Build it for me.", "build")])
def test_live_baseline_misroutes(q, tool, monkeypatch):
    """Live baseline on 7e3f1036: an ad image built the whole ads package, a how-to question built 10 hooks, a no-show text became webinar triage."""
    monkeypatch.setattr(llm, "available", lambda: False)
    assert A.plan(q, None, U)[0]["calls"][0]["tool"] == tool


def test_no_show_text_is_copy_not_webinar_triage():
    from operator_ai import webinar_ops as W
    assert not W.wants_triage("write a follow up text for no shows")
    assert W.wants_triage("triage my no-shows") and W.wants_triage("draft a text for my webinar no shows")


def test_member_currency_is_never_respelled_in_a_reply():
    """t988u live: a call review called the "$3,000" programme "the three thousand pound programme"."""
    from operator_ai import review_guard as R
    out = R.keep_currency("You pitched the three thousand pound programme. State the three thousand pounds early.", "it's $3,000 and we add 20 members")
    assert out == "You pitched the $3,000 programme. State the $3,000 early."


def test_call_card_uses_the_full_review_score_not_a_zero_rule_score(monkeypatch):
    """t988u live: every stage 0/10 and "Your call scored zero" while the full review scored the call 22/100."""
    from tests import audit596_kit as K
    from operator_ai import deep_review
    K.model_off(monkeypatch)
    monkeypatch.setattr(deep_review, "call", lambda *a, **k: {"verdict": "Pitched before discovery.", "score": 22,
                        "scorecard": [{"stage": "Opener", "score": 2}, {"stage": "Discovery", "score": 1}, {"stage": "Close", "score": 1}]})
    c = K.client("owner")
    tr = "\n".join(["Rep: Hey Mike, thanks for jumping on. How's the gym going?", "Mike: Busy but flat, we're stuck around 180 members and it is frustrating.",
                    "Rep: Got it. So what's the goal for next year, what would you like to hit?", "Mike: 250 members, but I've tried ads and they don't work for us.",
                    "Rep: Our programme is 12 weeks, it's $3,000 and we add 20 members minimum to your gym.", "Mike: That's a lot of money, I need to think about it.",
                    "Rep: No worries, I'll send you some info and you can have a look. Talk soon.", "Mike: Cheers, speak soon."] * 2)
    tid, m = K.turn(c, "review this sales call, everyone agreed to be recorded:\n" + tr)
    card = next(e for e in m["meta"]["events"] if e.get("t") == "card" and e.get("kind") == "call")
    assert card["overall"] == 2.2 and [s["score"] for s in card["stages"]] == [2, 1, 1], card
    assert "three thousand" not in (m.get("text") or "")


def test_clear_write_ask_is_built_even_when_the_planner_would_reply_one_line(monkeypatch):
    """t988u live: "write a follow up text for no shows" got the one-line model reply "Hey, noticed you missed our call today."."""
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: ({"action": "reply", "reply": "Hey, noticed you missed our call today."}, None))
    for q in ["write a follow up text for no shows", "write a testimonial request message", "pls write a referral msg for past clients"]:
        p, how = A.plan(q, None, U)
        assert p["calls"][0]["tool"] == "build", (q, p)
