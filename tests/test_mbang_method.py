"""t223u: the MBang method layer: data integrity, verified citations, no copying, buyer neutrality, wiring into prompts."""
import json, os, re
import pytest
from operator_ai import config, mbang_method as mm, tenancy

COURSE, SOPS = str(config.COURSE_DIR), str(config.SOPS_DIR)
NAMES = re.compile(r"m\s?-?bang|haynes|fladlien|devin|hormozi|brunson|belfort|hammer them|cuban link|thunder ?dome|venus fly|follow-up friday|\bmgo\b", re.I)

def _path(f):
    if f.startswith("transcripts/"): return os.path.join(COURSE, f)
    if f.startswith("course/"): return os.path.join(COURSE, f[7:])
    return os.path.join(SOPS, f[5:])

def test_data_shape():
    d = mm.load(); s = mm.stats()
    assert s["frameworks"] >= 25 and s["decision_steps"] == 7 and s["rules"] >= 200 and s["cites"] >= 90
    for fw in d["frameworks"]:
        for k in ("id", "name", "neutral", "origin", "summary", "first_move", "sequence", "decision_rules", "diagnostic_questions", "applies_to", "cites"):
            assert fw.get(k), (fw["id"], k)
        assert fw["origin"] in ("programme", "library", "book")
        assert any(c["kind"] == "lesson" for c in fw["cites"]) or fw["origin"] == "library", fw["id"]
        assert not NAMES.search(fw["neutral"]), fw["id"]
    assert len({fw["id"] for fw in d["frameworks"]}) == len(d["frameworks"])

@pytest.mark.skipif(not os.path.isdir(COURSE + "/transcripts"), reason="course files not on this box")
def test_every_cite_is_on_its_line():
    d = mm.load()
    allc = [c for fw in d["frameworks"] for c in fw["cites"]] + [c for x in d["decision_order"] for c in x["cites"]]
    for c in allc:
        ln = open(_path(c["file"]), errors="replace").read().splitlines()[c["line"] - 1]
        assert re.search(c["anchor"], ln, re.I), c
    titles = {m["wistia_id"]: m["title"] for m in json.load(open(COURSE + "/media_ids.json"))}
    for c in allc:
        if c["kind"] == "lesson": assert c["title"] == titles[c["id"]]
    for r in d["rules"]:
        for s in r["sources"]: assert s["id"] in titles

@pytest.mark.skipif(not os.path.isdir(COURSE + "/transcripts"), reason="course files not on this box")
def test_no_verbatim_copying_from_transcripts():
    """Paraphrase only: no 9-word run of the method's authored text appears in any transcript."""
    w = lambda s: re.findall(r"[a-z0-9']+", s.lower())
    txt = []
    for fw in mm.frameworks():
        txt += [fw["summary"], fw["first_move"]] + fw["sequence"] + fw["decision_rules"] + fw["diagnostic_questions"]
    grams = {" ".join(x[i:i + 9]) for s in txt for x in [w(s)] for i in range(len(x) - 8)}
    tdir = COURSE + "/transcripts"
    for fn in os.listdir(tdir):
        x = w(open(os.path.join(tdir, fn), errors="replace").read())
        assert not grams & {" ".join(x[i:i + 9]) for i in range(len(x) - 8)}, fn

def test_no_income_claims_or_fake_proof_in_method():
    from operator_ai import guardrails
    blob = json.dumps([{k: v for k, v in f.items() if k != "_rx"} for f in mm.frameworks()])
    assert not re.search(r"\b(?:guarantee[ds]?|made \$|\$\d+k (?:a|per) month|millionaire)\b", blob, re.I)
    for fw in mm.frameworks():
        for s in [fw["summary"]] + fw["sequence"] + fw["decision_rules"]:
            assert not [f for f in guardrails.scan(s) if f["group"] == "claims"], (fw["id"], s)

@pytest.mark.parametrize("q,want", [
    ("my show rate is 40%, what do I do?", "show_rate"), ("I want £30k a month, how many calls do I need?", "money_math"),
    ("cost per lead went up after I scaled", "creative_testing"), ("a client wants a rev share deal", "rev_share"),
    ("leads keep saying they need to think about it", "real_objection"), ("how should I follow up with leads who ghosted?", "value_follow_up"),
    ("my funnel isn't working, where's the bottleneck?", "bottleneck"), ("how do I structure my closing call?", "closing_call"),
    ("what should my webinar registration page say?", "webinar"), ("I'm overwhelmed, what should I focus on?", "rda_time"),
    ("how do I keep clients from churning?", "retention_star"), ("my closer isn't performing, should I fire him?", "sales_team"),
    ("I just signed a new client, how do I onboard them?", "onboarding_launch"), ("how do I stand out from competitors with a mechanism?", "unique_mechanism"),
])
def test_match(q, want):
    assert want in [f["id"] for f in mm.match(q, None, 2)]

def test_programme_block_has_order_frameworks_and_lesson_refs(monkeypatch):
    monkeypatch.setattr(tenancy, "is_neutral", lambda: False)
    b = mm.block("my show rate is 40%", None)
    assert "Decision order" in b and "easiest to double" in b and "Pre-call nurture" in b and "Grounded in lessons" in b
    assert "never quote him" in b and len(b) < 5000

def test_buyer_block_is_neutral(monkeypatch):
    monkeypatch.setattr(tenancy, "is_neutral", lambda: True)
    for q in ["my show rate is 40%", "set up hammer them retargeting", "warm intros cuban link", "follow up with leads", "review my ad", "", "rev share"]:
        for mode in ("coach", "copy"):
            b = mm.block(q, "ads", mode=mode)
            assert not NAMES.search(b), (q, mode, NAMES.search(b))
            assert "Grounded in lessons" not in b and "lesson" not in b.lower()
        c = mm.method_card(q or "funnel bottleneck")
        assert not NAMES.search(c) and "From the lessons" not in c
    assert mm.cites_for("show rate") == []

def test_persona_carries_topic_and_core(monkeypatch):
    from operator_ai import tools
    monkeypatch.setattr(tenancy, "is_neutral", lambda: False)
    assert "Decision order" in tools.persona()
    with mm.topic("my show rate dropped to 35%"):
        p = tools.persona()
        assert "Pre-call nurture" in p
    assert "Pre-call nurture" not in tools.persona()
    with mm.topic("write me a facebook ad", "ads"):
        pc = tools.persona(mode="copy")
        assert "METHOD FOR THIS ASSET" in pc and "MBANG METHOD" not in pc

def test_decorator_sets_topic_for_entrypoints(monkeypatch):
    seen = {}
    @mm.applies(kind="review", text=0, kind_arg="kind")
    def f(text, kind="auto"):
        seen["t"] = mm.current_topic(); return 1
    f("check my VSL script", kind="vsl")
    assert seen["t"] == {"text": "check my VSL script", "kind": "vsl"} and mm.current_topic() is None
    with mm.topic("outer question"):
        f("inner"); assert seen["t"]["text"] == "outer question"

def test_entrypoints_are_wired():
    from operator_ai.agents import coach, reviewer
    from operator_ai import mbang, capmap, full_build, agent, deep_review, call_review, diagnostic, workspace
    from operator_ai.agentpc import runner
    for fn in (coach.run, reviewer.run, mbang.run, mbang.ask, capmap.run, full_build.build, agent.run_turn, deep_review.work, deep_review.call,
               call_review.review, diagnostic.diagnose, workspace.run, runner.run):
        assert getattr(fn, "__wrapped__", None), fn

def test_diagnose_rule():
    r = mm.diagnose({"ctr": 0.8, "optin": 20, "show": 40, "close": 20}, {"ctr": 1, "optin": 25, "show": 60, "close": 20})
    assert r["stage"] == "show" and r["framework"] == "show_rate"
    r = mm.diagnose({"ctr": 0.5, "show": 30}, {"ctr": 1, "show": 60})   # tie: earlier stage wins (compounding)
    assert r["stage"] == "ctr"
    assert mm.diagnose({"cpm": 50}, {"cpm": 10})["stage"] is None   # CPM alone is never the pick
    assert "booking" in mm.diagnose({})["missing"]

def test_diagnostic_engine_gets_method_view(monkeypatch):
    from operator_ai import diagnostic
    monkeypatch.setattr(tenancy, "is_neutral", lambda: False)
    a = diagnostic.diagnose({"outbound": {"booked": 50, "showed": 20, "closed": 5}}, retrieve=False)
    assert a["bottleneck"]["key"] == "show_rate" and a["method_view"]["framework"].startswith("Pre-call")
    assert a["method_view"]["cites"] and all("title" in c for c in a["method_view"]["cites"])
    monkeypatch.setattr(tenancy, "is_neutral", lambda: True)
    v = diagnostic.diagnose({"outbound": {"booked": 50, "showed": 20, "closed": 5}}, retrieve=False)["method_view"]
    assert "cites" not in v and not NAMES.search(json.dumps(v))

def test_offline_method_card_uses_method(monkeypatch):
    from operator_ai.agents import coach
    monkeypatch.setattr(tenancy, "is_neutral", lambda: True)
    t, steps = coach._method_card("how do I lift my show rate?")
    assert "show-rate" in t.lower() and len(steps) >= 5 and not NAMES.search(" ".join(steps) + t)

def test_semantic_routing_generalises_on_held_out_questions(monkeypatch):
    """The original holdout set is now a regression suite for top-two method selection."""
    from operator_ai import embeddings as E
    if not any((E.EMB_DIR / "models").glob("*bge-small*")): pytest.skip("local embedding model not on this box")
    qs = json.load(open(os.path.join(os.path.dirname(__file__), "method_eval_holdout.json")))["questions"]
    hit = sum(1 for q in qs if any(f["id"] in q["expect"] for f in mm.match(q["q"], None, 2)))
    assert hit / len(qs) >= 0.8, hit


def test_source_docs_programme_only(monkeypatch):
    from operator_ai import mbang_method as mm
    monkeypatch.setattr(mm, "audience", lambda: "programme")
    ids = mm.source_docs("my cost per purchase doubled after I raised the budget, should I kill the ads?")
    assert ids and all(i.startswith(("kajabi:", "sop:")) for i in ids)
    assert mm.source_docs("") == set()
    monkeypatch.setenv("OPERATOR_METHOD_RECALL", "0")
    assert mm.source_docs("my cost per purchase doubled after I raised the budget") == set()
    monkeypatch.delenv("OPERATOR_METHOD_RECALL")
    monkeypatch.setattr(mm, "audience", lambda: "buyer")
    assert mm.source_docs("my cost per purchase doubled after I raised the budget") == set()


def test_screening_a_pool_is_distinct_from_one_price_objection():
    for question in ("Most applicants are underfunded", "How should we screen leads for budget?",
                     "Prospects say they can’t afford our course"):
        assert any(f["id"] == "qualification" for f in mm.match(question, k=2, _w=0))
    assert mm.match("My prospect said it's too expensive", k=1, _w=0)[0]["id"] == "real_objection"
    assert not any(f["id"] == "qualification" for f in mm.match("Ad budget to generate leads", _w=0))


@pytest.mark.parametrize("request_text,expected", [
    ("A customer is frustrated with how long delivery takes", "retention_star"),
    ("How should I respond to an upset client who wants to stop?", "retention_star"),
    ("I still publish on LinkedIn regularly but get barely any bookings", "content_brand"),
    ("We ran the same creative for six days and conversions dropped by half", "creative_testing"),
    ("ROAS has been falling on our paid media", "creative_testing"),
    ("Nearly all our applicants say they can't afford the fee", "qualification"),
    ("Who should my ads target for a language school?", "icp_messaging"),
    ("My buyer says she can't afford the fee on the closing call", "real_objection"),
])
def test_problem_takes_priority_over_generic_context(request_text, expected):
    assert mm.match(request_text, k=1, _w=0)[0]["id"] == expected
    assert mm.match(request_text, k=1)[0]["id"] == expected


def test_unrelated_topics_do_not_combine_into_a_diagnosis():
    assert not mm._problem_cues("How should I welcome new clients? I'm frustrated with my own ads.")
    assert not mm._problem_cues("I publish content on YouTube. How do I handle a client call?")
    assert not mm._problem_cues("The ads are doing well. Sales dropped when the shop closed.")
