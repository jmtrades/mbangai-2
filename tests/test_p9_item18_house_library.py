"""P9 #18: the house library has 8+ structural references (structure and tokens only, no copy or brand marks), discovery prefers the
member's saved competitors and pasted links, two members in different niches with no token get different references, and the
cross-workspace distinctness gate compares structure only."""
import json, re
import pytest
from operator_ai.funnel_engine.providers import house
from operator_ai.funnel_engine import discovery, blueprint as B, gate as Q, engine as EN

NOW = 1_800_000_000


@pytest.fixture(autouse=True)
def _no_token(monkeypatch):
    monkeypatch.delenv("OPERATOR_META_AD_LIBRARY_TOKEN", raising=False); monkeypatch.delenv("OPERATOR_FOREPLAY_API_KEY", raising=False)


def test_library_has_eight_kinds_and_no_copy():
    kinds = {r["kind"] for r in house.LIBRARY.values()}
    assert len(house.LIBRARY) >= 8 and kinds >= {"webinar", "vsl", "application", "challenge", "lead_magnet", "low_ticket", "local_service", "b2b"}
    for r in house.LIBRARY.values():
        assert r["niches"] and set(r) <= {"id", "kind", "niches", "advertiser", "registration", "thank_you", "days_active", "ads", "active"}
        reg = r["registration"]; assert set(reg) <= {"sequence", "hero_parts", "hero_elements", "cta_total", "form", "style", "tokens"}
    blob = json.dumps(house.LIBRARY).lower()
    assert "mbang" not in blob and "http" not in blob and "<" not in blob
    seqs = {tuple(r["registration"]["sequence"]) for r in house.LIBRARY.values()}; assert len(seqs) == len(house.LIBRARY)   # distinct shapes


def test_two_niches_without_a_token_get_different_references():
    a = discovery.discover("fitness for busy mums", ftype="webinar", now=NOW)
    b = discovery.discover("b2b saas onboarding", ftype="webinar", now=NOW)
    c = discovery.discover("business coaching", ftype="webinar", now=NOW)
    ra, rb, rc = (B.select(EN.candidates(d), "webinar")[0]["teardown"]["ref_id"] for d in (a, b, c))
    assert len({ra, rb, rc}) == 3 and rc == "R-001"
    v = discovery.discover("online course creators", ftype="vsl", now=NOW)
    assert B.infer_type(B.select(EN.candidates(v), "vsl")[0]["teardown"]) == "vsl"


def test_a_local_niche_webinar_still_gets_a_webinar_shape():
    d = discovery.discover("dental clinic", ftype="webinar", now=NOW)
    p, _ = B.select(EN.candidates(d), "webinar"); assert B.infer_type(p["teardown"]) == "webinar"


def test_member_links_come_first():
    d = discovery.discover("fitness", ftype="webinar", links_text="https://rival-gym.example.com/free-class", now=NOW)
    assert d["providers_used"][0] == "member_links"


def test_every_reference_builds_offline():
    for rid in house.LIBRARY:
        td = B.from_house(rid); ftype = B.infer_type(td)
        r = EN.build({"niche": "test niche", "offer": "an offer", "audience": "people", "outcome": "a result", "funnel_type": ftype, "demo": True},
                     "t1", disc={"funnels": [{"host": f"house://{rid}", "score": 1.0, "days_active": 100, "ads": 5}]}, use_llm=False, ftype=ftype)
        assert r["blueprint"]["ref_id"] == rid and r["pages"]["register"].startswith("<!doctype html>")


def test_cross_workspace_distinctness_uses_structure_only():
    a = {"variants": [1, 2, 3], "identity": ["#111", "#000", "Inter", "Inter", "x", "y"], "copy": {"knee": 3, "pain": 2}, "ref_id": "R-001"}
    other = {k: a[k] for k in ("variants", "identity", "ref_id")}            # what another workspace contributes: no words
    assert Q.similarity(a, other) == 1.0                                     # same structure is still caught
    assert Q.distinctness(a, [other])["ok"] is False


def test_engine_others_strips_copy_from_other_workspaces(tmp_path, monkeypatch):
    from operator_ai import sites
    for slug, tid in (("aa", "mine"), ("bb", "theirs")):
        (tmp_path / slug).mkdir()
        (tmp_path / slug / "site.json").write_text(json.dumps({"tenant": tid, "engine": {"fingerprint": {"variants": [1], "identity": ["a"], "copy": {"secret": 1}, "ref_id": "R-001"}}}))
    monkeypatch.setattr(sites, "root", lambda: tmp_path); monkeypatch.setattr(sites, "_tid", lambda: "mine")
    out = sites._engine_others()
    assert sorted("copy" in o for o in out) == [False, True]
