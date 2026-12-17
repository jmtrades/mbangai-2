"""P9 #21: personalisation everywhere, 3 contrasting DEMO members (tests/fixtures/members3.json). For each asset type, the shared checks
(evals/personal/checks.py, the same ones the paid live eval scores) assert: outputs differ materially (Jaccard < 0.5, no shared run of
more than 8 words outside fixed legal lines), each references 2+ of its own facts, none mentions another member's facts or proof, the
currency is the member's, proof only for B and C (their own), no generic filler, guards pass.

Deterministic builders are run as they are. The AI-written assets (call script, objection answers, offer doc, 30/60/90 plan) are checked
on the member context the model receives (mbang._context + member_context.block): offline, that's what personalisation controls; the
live eval scores the real model output. The webinar uses a mocked model that only rewrites what it is given. Offline, no spend."""
import json, re
from pathlib import Path
import pytest
from operator_ai import tenancy, workers, llm, member_context as MC, client_memory as CM
from tests.exec_fakes import tenant
from evals.personal import checks as K

FIX = json.loads((Path(__file__).parent / "fixtures" / "members3.json").read_text(encoding="utf-8"))["members"]
PROSPECT = "DEMO Prospect Co"
MONEY = ("ad_pack", "landing_copy", "weekly_targets", "plan_30_60_90")


def _strip(html): return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html or "")))
def _flat(v):
    if isinstance(v, str): return v
    if isinstance(v, dict): return "\n".join(_flat(x) for k, x in v.items() if not str(k).startswith("_"))
    if isinstance(v, (list, tuple)): return "\n".join(_flat(x) for x in v)
    return ""


def _mock_reply(inp):
    who, mech, pain, res = inp["who"], inp.get("mechanism", ""), inp.get("pain", ""), inp["result"]
    return {"title": f"Free training for {who}: {res}", "headline": f"How {who} can {res}", "sub": f"A free session on {mech}.",
            "learn": [f"Why {pain} keeps happening", f"How {mech} works", f"Your first week with {mech}"],
            "pillars": [{"t": f"Why {pain} happens", "b": [f"The cause of {pain}", "What people try first", "Why it stalls"]},
                        {"t": f"How {mech} works", "b": [f"Step one of {mech}", "Step two", "How it fits your week"]},
                        {"t": f"Starting {mech}", "b": ["Day one", "Week one", "What to track"]}]}


def _build(key, monkeypatch):
    m = FIX[key]; u = {"role": "owner", "username": m["username"]}; un = m["username"]; out = {}
    t = tenant()
    with tenancy.use(t):
        workers.init(); workers.put_profile(un, dict(m["profile"]), "test", demo=True)
        from operator_ai import ad_pack as AP, ops_features as OF, webinarrun as W, vslfunnel as V, outreach_loop as OL, mbang, member_journey as MJ
        from operator_ai.agents import sales
        from operator_ai.funnel_engine import engine as EN
        prof = MC.profile(u)
        pk = AP.pack(u); assert not pk.get("question"), pk
        out["ad_pack"] = pk["markdown"]
        out["hooks"] = "\n".join(h["hook"] for h in pk["hooks"]) or "\n".join(a["hook"] for a in pk["ads"])
        out["creative_brief"] = OF.cb_brief(u, {})["markdown"]
        out["vsl_script"] = "\n".join(b["line"] for b in pk["video_script"]["beats"])
        monkeypatch.setattr(llm, "budget_zero", lambda: False); monkeypatch.setattr(llm, "available", lambda: True)
        monkeypatch.setattr(llm, "chat", lambda system, user, **k: (_mock_reply(json.loads(user)), {}))
        wb = W.build(u, {"when": "2030-01-10T19:00"})
        w = wb["copy"]["web"]
        out["webinar_plan_and_deck"] = "\n".join([w["title"], w["headline"], w["sub"]] + w["learn"] + [p["t"] for p in w["pillars"]]
                                                 + [s["title"] + " " + s["say"] for s in wb["slides"]])
        monkeypatch.setattr(llm, "budget_zero", lambda: True)
        r = EN.build({"niche": prof.get("niche"), "offer": prof.get("offer"), "audience": prof.get("avatar"), "outcome": prof.get("result"),
                      "mechanism": prof.get("mechanism"), "brand": prof.get("business_name"), "funnel_type": "webinar", "demo": True}, t, use_llm=False)
        out["funnel_blueprint"] = _strip(r["pages"]["register"])
        out["landing_copy"] = _flat(V.rules_copy({"offer": prof["offer"], "who": prof["avatar"], "result": prof["result"], "price": f"{K.CURRENCY[prof['currency']]}{int(prof['price']):,}",
                                                  "mechanism": prof["mechanism"], "pain": prof["pain"]}, prof["business_name"]))
        out["opener"] = OL.draft_opener(PROSPECT, profile=prof)["body"]
        out["follow_up"] = OL.draft_followup(PROSPECT, day=3, profile=prof)["body"]
        out["booking_ask"] = OL.draft_booking(PROSPECT, slots=["Tue 10am", "Wed 2pm"], profile=prof)["body"]
        out["call_script"] = mbang._context(un) + "\n" + MC.block(MC.get(u, "call_script"))
        out["objection_answers"] = sales.likely_objection({}, prof) + "\n" + MC.block(MC.get(u, "objections"))
        out["offer_doc"] = MC.block(MC.get(u, "offer_doc"))
        out["plan_30_60_90"] = MC.block(MC.get(u, "plan"))
        out["weekly_targets"] = _flat(MJ.targets(un))
        out["checkin_nudge"] = _flat(MJ.nudge(un) or {})
        if m.get("client"):   # C builds for its own client: the client's facts, never C's
            c, _ = CM.add(un, m["client"]["name"], research=False)
            CM.set_field(un, c["id"], "offer", m["client"]["offer"]); CM.set_field(un, c["id"], "audience", m["client"]["audience"])
            out["_client_brief"] = OF.cb_brief(u, {"client_id": c["id"]})["markdown"]
    return out


@pytest.fixture(scope="module")
def texts():
    mp = pytest.MonkeyPatch()
    try:
        CM.SEARCH = lambda q: []; CM.FETCH = lambda u: None
        from operator_ai import paused_builds; mp.setattr(paused_builds, "needs_confirm", lambda action: 0.0)
        return {k: _build(k, mp) for k in FIX}
    finally: mp.undo()


ASSETS = ["ad_pack", "hooks", "creative_brief", "webinar_plan_and_deck", "vsl_script", "funnel_blueprint", "landing_copy", "opener",
          "follow_up", "booking_ask", "call_script", "objection_answers", "offer_doc", "plan_30_60_90", "weekly_targets", "checkin_nudge"]


CONTEXT = ("call_script", "objection_answers", "offer_doc", "plan_30_60_90")   # checked on the context the model receives


def _unscaffold(by_member):
    """Drop instruction lines every member's context shares (the prompt template, not member content) before comparing."""
    seg = {k: [x.strip() for x in re.split(r";\s|\n", v) if x.strip()] for k, v in by_member.items()}
    common = set.intersection(*(set(v) for v in seg.values()))
    return {k: "\n".join(x for x in v if x not in common) for k, v in seg.items()}


@pytest.mark.parametrize("asset", ASSETS)
def test_personalised(texts, asset):
    """(b)-(g): own facts, no other member's facts or proof, own currency, no filler, guards."""
    fails = [f for f in _fails(texts, asset) if not _alike(f)]
    assert not fails, "\n".join(fails)


def _fails(texts, asset):
    by = {k: texts[k][asset] for k in texts}
    if asset in CONTEXT: by = _unscaffold(by)
    return K.check(asset, by, FIX, money_assets=MONEY)


def _alike(f): return " too alike " in f or "-word run" in f


# The offline paths must also pass the cross-member similarity checks.
@pytest.mark.parametrize("asset", ASSETS)
def test_materially_different(texts, asset):
    fails = [f for f in _fails(texts, asset) if _alike(f)]
    assert not fails, "\n".join(fails)


def test_proof_only_for_b_and_c_and_only_their_own(texts):
    for k, m in FIX.items():
        blob = "\n".join(texts[k][a] for a in ("ad_pack", "creative_brief", "call_script", "offer_doc")).lower()
        for pr in m["proof"]: assert pr.lower() in blob, (k, pr)
    assert not any(p.lower() in "\n".join(texts["A"].values()).lower() for k in ("B", "C") for p in FIX[k]["proof"])


def test_c_builds_for_its_client_with_the_clients_facts(texts):
    t = texts["C"]["_client_brief"].lower()
    assert "italian" in t and "lisbon" in t and "spanish" not in t and "hola club" not in t


def test_ad_packs_share_no_hook_or_headline(texts):
    """P9 #16 acceptance: the 3-member fixture's ad packs share no hook or headline, and each names its own audience or pain."""
    lines = {}
    for k in texts:
        hs = {x.strip().lower() for x in re.findall(r"^- Hook: (.+)$", texts[k]["ad_pack"], re.M)}
        hs |= {x.strip().lower() for x in re.findall(r"Headline: (.+?)\. Under it", texts[k]["ad_pack"])}
        assert hs and any(f in " ".join(hs) for f in FIX[k]["own"]), k
        lines[k] = hs
    ks = sorted(lines)
    for i, a in enumerate(ks):
        for b in ks[i + 1:]: assert not lines[a] & lines[b], (a, b, lines[a] & lines[b])


def test_same_specialty_uses_each_creators_actual_teaching_sequence():
    from operator_ai.teaching_example import lesson
    from operator_ai import creative_brief as CB
    offer = "A pricing workshop"
    audience = "illustrators preparing their first estimate"
    goal = "choose a fee for a commission"
    methods = ["List the uses → Model a renewal → Price the rights",
               "Review the sketch → Estimate materials → Set a deposit"]
    examples = [lesson(offer, m, audience, goal) for m in methods]
    assert not lesson(offer, "", audience, goal)
    for i, plan in enumerate(examples):
        assert [title for title, _, _ in plan.beats] == methods[i].split(" → ")
        profile = dict(avatar=audience, offer=offer, result=goal, mechanism=methods[i], pain="uncertain estimates")
        ad = CB.brief({"profile": profile})["variants"][0]
        assert plan.beats[0][0] in ad["shot"] and plan.beats[0][0] in ad["body"]
        assert examples[1 - i].beats[0][0] not in str(ad)
