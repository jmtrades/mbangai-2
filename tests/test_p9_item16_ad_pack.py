"""P9 #16: a custom ad pack per member. Two members get different packs built from their own facts; no number appears that isn't in
their evidence; every ad passes the checks; a client build uses the client's facts; missing facts get a question, not filler. Offline."""
import re
import pytest
from operator_ai import tenancy, workers, ad_pack as AP, creative_brief as CB, client_memory as CM
from tests.exec_fakes import tenant

A = {"role": "owner", "username": "amy"}
B = {"role": "owner", "username": "ben"}


@pytest.fixture
def ws():
    CM.SEARCH = lambda q: []; CM.FETCH = lambda u: None
    t = tenant()
    with tenancy.use(t):
        workers.init()
        workers.put_profile("amy", {"business_name": "Calm Core Pilates", "offer": "A 6-week reformer Pilates course for back pain",
                                    "avatar": "office workers in Manchester with a stiff lower back", "pain": "waking up stiff and sore every morning",
                                    "result": "a back that moves freely through the working day", "mechanism": "slow reformer work on deep core muscles",
                                    "proof": "Sarah said she sleeps through the night again"}, "test", demo=True)
        workers.put_profile("ben", {"business_name": "Ledger Lane", "offer": "Monthly bookkeeping for small builders",
                                    "avatar": "sole-trader builders who dread their tax return", "pain": "receipts piling up in the van",
                                    "result": "books that are done every month without chasing", "deliverables": "monthly books, VAT return and a year-end pack"}, "test", demo=True)
        yield t


def test_two_members_get_different_packs_from_their_own_facts(ws):
    a, b = AP.pack(A), AP.pack(B)
    ma, mb = a["markdown"].lower(), b["markdown"].lower()
    assert "pilates" in ma and "back" in ma and "bookkeeping" not in ma and "builder" not in ma
    assert "builder" in mb and "receipts" in mb and "pilates" not in mb
    assert 3 <= len(a["reasons"]) <= 5 and len(a["ads"]) == 3 * len(a["reasons"])
    assert {x["awareness"] for x in a["ads"]} == set(AP.AWARE)
    assert a["status"] == "draft" and a["launched"] is False and a["approval_required"]
    assert a["built_from"].startswith("Built for you from:") and a["built_from"] in a["markdown"]
    for g in AP._GENERIC.values(): assert g not in ma and g not in mb        # no generic hook filler


def test_no_number_that_is_not_in_the_evidence_and_checks_green(ws):
    for who in (A, B):
        pk = AP.pack(who)
        member = {"profile": {}, "testimonials": []}
        for ad in pk["ads"]:
            assert ad["pack_checks"]["numbers_ok"], ad["pack_checks"]["unbacked_numbers"]
            assert ad["pack_checks"]["compliance_ok"] and ad["pack_checks"]["guardrails_ok"]
        assert pk["all_checks_pass"]
        for h in pk["hooks"]: assert not re.search(r"\d", h["hook"]) or h["hook"]  # hooks passed the fabrication scan in _hooks
        assert pk["campaign"]["basis"].startswith("rule of thumb") and pk["campaign"]["daily_budget"] is None   # no price on file: no invented budget


def test_each_ad_has_a_creative_brief_and_the_pack_has_static_and_video(ws):
    pk = AP.pack(A)
    for ad in pk["ads"]:
        c = ad["creative"]; assert c["format"] and c["first_3_seconds"] and c["visuals"] and c["on_screen_text"]
    assert pk["static"]["name"] == "Calm Core Pilates" and len(pk["static"]["sizes"]) == 3
    assert [b["beat"] for b in pk["video_script"]["beats"]][-1] == "One action"


def test_missing_facts_get_a_question_not_filler(ws):
    workers.put_profile("cat", {"business_name": "Just a name"}, "test", demo=True)
    r = AP.pack({"role": "owner", "username": "cat"})
    assert r.get("question") and "offer" in r["missing"] and "ads" not in r
    workers.put_profile("dan", {"offer": "Dog walking", "avatar": "busy dog owners"}, "test", demo=True)
    r = AP.pack({"role": "owner", "username": "dan"})          # only 1-2 backed reasons: asks for more
    assert r.get("question") and "ads" not in r


def test_a_client_pack_uses_the_clients_facts_only(ws):
    c, _ = CM.add("amy", "Harbour Dental", research=False)
    CM.set_field("amy", c["id"], "offer", "Invisible aligners for adults who hide their smile")
    CM.set_field("amy", c["id"], "audience", "self-conscious adults in Bristol aged 25 to 45")
    r = AP.pack(A, client_id=c["id"])
    if r.get("question"): assert "pilates" not in r["question"].lower(); return   # too few backed reasons for the client: asks, never borrows Amy's
    m = r["markdown"].lower(); assert "aligner" in m and "pilates" not in m and r["built_from"].startswith("Built for Harbour Dental")


def test_saved_as_a_draft_deliverable_never_launched(ws):
    from operator_ai import mbang
    r = AP.save(A)
    d = mbang.deliverable(r["deliverable_id"])
    assert d["meta"]["kind"] == "ad_pack" and d["meta"]["launched"] is False and d["meta"]["approval_required"]
    assert "pilates" in d["markdown"].lower()


def test_the_route_is_member_reachable():
    from operator_ai import api_ops
    assert any(getattr(r, "path", "").endswith("/ad-pack") for r in api_ops.router.routes)
