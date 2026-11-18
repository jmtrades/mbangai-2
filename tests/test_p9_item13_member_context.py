"""P9 #13: one member-context contract every generator uses (member_context.get / .profile).
Static routing check, `used` / `missing`, the plain "Built for you from" line (names, never values), private fields kept off public
pages, a removed client never used, and studio no longer showing the agency's own outreach brief to members. Offline, no AI."""
import re
from pathlib import Path
import pytest
from operator_ai import tenancy, workers, member_memory, member_context as MC, client_memory as CM
from tests.exec_fakes import tenant, OWNER
from tests.test_webinarrun_personal import _preconfirmed, _offline   # noqa: F401  (autouse: offline, no cost card)

ROOT = Path(__file__).resolve().parents[1] / "operator_ai"

# Every generator module: it reads the member through member_context, or it is a pure builder fed by one that does.
GENERATORS = ["mbang.py", "agent.py", "agents/coach.py", "agents/sales.py", "webinarrun.py", "vslfunnel.py", "outreach_loop.py", "ad_design.py",
              "member_journey.py", "ops_features.py", "growth_systems.py", "positioning.py", "studio.py", "lead_followups.py", "fallback.py",
              "sites.py", "areas/webinar.py", "footage_ads.py", "office_chat.py", "goals.py", "creative_jobs.py", "roles/core.py", "agent_plus.py",
              "agent_video.py", "agent_research_ads.py", "agent_ops.py", "agent_meta.py", "agent_exec.py", "api_agent.py"]
EXEMPT = {   # module -> why it doesn't call member_context itself
    "creative_brief.py": "pure builder: takes the member dict ops_features.cb_brief builds with member_context.get / as_member",
    "hook_lab.py": "pure builder: takes the brief dict its caller built from member_context.profile",
    "cold_pitch.py": "pure builder: takes the member dict from ops_features (member_context.profile)",
    "ad_strategies.py": "pure manifests: take the member dict from their caller",
    "inhouse_ad.py": "pure copy/render helpers: offer and niche come from agent.py (member_context.profile)",
    "funnel_engine/engine.py": "pure engine: intake comes from sites.engine_build (member_context.profile)",
    "webinar_system.py": "takes prof from its caller (areas/webinar.py, agent.py: member_context.profile)",
    "reporting.py": "pure number formatting with provenance; no member facts",
    "call_review.py": "deep-review context is mbang._context, which reads member_context",
    "agents/reviewer.py": "review context is mbang._context, which reads member_context",
    "agents/onboarding.py": "the owner's student intake (students table), not a member workspace profile",
    "agents/accountability.py": "the owner's students; members use member_journey (routed)",
    "agents/fulfilment.py": "money_model maths on numbers its caller passes (member_journey: routed)",
    "member_lead.py": "scores a lead against the biz dict its caller passes",
}
# reads that legitimately use the raw profile (editors, the profile API itself)
RAW_OK = {"workers.py", "member_context.py", "buyer.py", "api_v3.py", "mcp_server.py", "member_onboard.py", "referrals.py", "mbang.py", "channels.py"}


def test_every_generator_routes_through_member_context_or_is_exempt_with_a_reason():
    for m in GENERATORS:
        assert "member_context" in (ROOT / m).read_text(encoding="utf-8"), f"{m} must read the member via member_context"
    for m, why in EXEMPT.items():
        assert (ROOT / m).exists() and len(why) > 20, m
    raw = [str(p.relative_to(ROOT)).replace("\\", "/") for p in ROOT.rglob("*.py")
           if re.search(r"workers\.get_profile\([^\n]*\)\[\"data\"\]", p.read_text(encoding="utf-8")) and p.name not in RAW_OK]
    assert raw == [], f"direct profile reads outside member_context: {raw}"


@pytest.fixture
def ws():
    t = tenant()
    with tenancy.use(t):
        workers.init(); yield t


def _put(**kw): workers.put_profile(OWNER["username"], kw, "test", demo=True)


def test_missing_avatar_gives_one_question_and_used_lists_names(ws):
    _put(offer="6-week back pain programme", tone="warm", currency="GBP", price=450, monthly_revenue=98765, bottleneck="SECRETSTUCK")
    cx = MC.get(OWNER, "ad")
    assert cx["missing"] == ["avatar"] and cx["question"]["field"] == "avatar" and cx["question"]["question"] == "Who exactly is this for?"
    assert {"offer", "tone", "price", "monthly_revenue"} <= set(cx["used"])
    assert cx["built_from"].startswith("Built for you from: offer") and "tone" in cx["built_from"]
    assert "98765" not in cx["built_from"] and "SECRETSTUCK" not in cx["built_from"] and "back pain" not in cx["built_from"]   # names, never values
    assert "monthly_revenue" not in MC.public(cx) and "bottleneck" not in MC.public(cx)
    assert "PRIVATE" in cx["block"] and "98765" in cx["block"].split("PRIVATE", 1)[1]                                          # prompts only, labelled
    _put(avatar="desk workers in Leeds")
    cx = MC.get(OWNER, "ad"); assert cx["missing"] == [] and cx["question"] is None and "audience" in cx["built_from"]


def test_proof_voice_limits_and_feedback_come_from_this_member_only(ws):
    _put(offer="Tutoring", avatar="adult learners", proof="Ana passed B2 in 5 months (permission given)\n[PROOF: a real story]",
         voice_samples="Hola! Short lessons win.\n\nNo grammar drills, promise.")
    member_memory.save(OWNER["username"], "fact", "I don't do cold calls.", source="test")
    member_memory.save(OWNER["username"], "preference", "Prefers shorter hooks", source="feedback")
    cx = MC.get(OWNER, "outreach")
    assert [p["claim"] for p in cx["proof"]] == ["Ana passed B2 in 5 months (permission given)"]          # template slot never counts as proof
    assert len(cx["voice"]["samples"]) == 2 and "your proof (1 item)" in cx["built_from"] and "2 voice samples" in cx["built_from"]
    assert any("cold calls" in l for l in cx["limits"]) and any("shorter hooks" in f["text"] for f in cx["feedback"])
    other = tenant()
    with tenancy.use(other):
        workers.init(); cy = MC.get(OWNER, "outreach")
        assert cy["proof"] == [] and cy["limits"] == [] and "Tutoring" not in cy["block"] and cy["missing"] == ["offer", "avatar"]


def test_client_context_uses_the_clients_facts_and_a_removed_client_is_never_used(ws):
    _put(offer="Done-for-you ads", avatar="local gyms", currency="USD", proof="My own agency result")
    CM.SEARCH = lambda q: []; CM.FETCH = lambda u: None
    c = CM.add(OWNER["username"], "Harbour Dental", research=False)
    cid = c["id"] if isinstance(c, dict) and "id" in c else CM.list_clients(OWNER["username"])[0]["id"]
    CM.set_field(OWNER["username"], cid, "offer", "Invisible aligners for adults")
    CM.set_field(OWNER["username"], cid, "audience", "adults in Bristol who hide their smile")
    cx = MC.get(OWNER, "ad", client_id=cid)
    assert cx["profile"]["offer"] == "Invisible aligners for adults" and cx["profile"]["currency"] == "USD" and cx["proof"] == []   # the member's own proof isn't the client's
    assert "Done-for-you ads" not in cx["block"] and cx["built_from"].startswith("Built for Harbour Dental from:")
    CM.remove(OWNER["username"], cid)
    with pytest.raises(LookupError): MC.get(OWNER, "ad", client_id=cid)


def test_private_fields_never_reach_published_pages():
    from tests import test_webinarrun_personal as WP
    prof = {**WP.A, "monthly_revenue": 98765, "bottleneck": "SECRETSTUCKWORD", "goal_90d": "SECRETGOALWORD"}
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    t, w, m, mails = WP._member(prof, [], 9131)
    page = TestClient(app).get(f"/s/{m['slug']}/register").text
    pub = page + "\n".join(x["say"] for x in m["slides"]) + "\n".join(a["primary"] + a["headline"] for a in m["ads"]) + "\n".join(mails)
    assert not re.search(r"98765|98,765|SECRETSTUCKWORD|SECRETGOALWORD", pub)


def test_studio_in_a_member_workspace_is_about_their_business(monkeypatch, ws):
    from operator_ai import studio
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    _put(business_name="Northside Physio", offer="Back pain programme", avatar="desk workers", result="walk pain-free")
    studio.init(); c = studio.catalogue_for(OWNER["username"])
    out = next(d for d in c["domains"] if d["id"] == "outreach")
    assert "high-ticket" not in out["what"] and "$50k" not in " ".join(out["rules"]) and "Business profile" in out["what"]
    assert c["defaults"]["business"] == "Northside Physio" and c["defaults"]["audience"] == "desk workers" and c["built_from"]


def test_sales_fallback_objection_is_theirs_or_not_known():
    from operator_ai.agents import sales
    assert sales.likely_objection({"concern": "my partner decides"}, {}).startswith('in their words: "my partner decides"')
    assert '"too expensive right now"' in sales.likely_objection({}, {"objections": "too expensive right now; need to think"})
    assert sales.likely_objection({}, {}).startswith("not known yet")
    assert "tried this before" not in sales.likely_objection({}, {})


def test_saved_member_asset_carries_the_built_from_line(monkeypatch, ws):
    from operator_ai import mbang
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    _put(offer="Back pain programme", avatar="desk workers", tone="warm")
    did = mbang.save(OWNER["username"], "ads", "Ad pack", "make ads", "Hook one.", [], {}, None, False)
    d = mbang.deliverable(did)
    assert "_Built for you from: offer, audience, tone" in d["markdown"] and d["meta"]["built_from"].startswith("Built for you from")
