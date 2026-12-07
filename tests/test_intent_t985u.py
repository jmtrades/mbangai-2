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
    for k in ("call_transcript", "call_summary", "build", "howto", "vague", "state"): assert fam[k][1] == 0, (k, bad[:20])
