"""P9 #15: "Build it for my client". The same member builds a creative brief for client A and client B: different, client-specific output,
no cross-mention, no member facts; a removed client is never used; another member can't use the client; the chat's "For:" picker makes
every profile read in that turn the client's. Offline, no AI."""
import re
import pytest
from operator_ai import tenancy, workers, member_context as MC, client_memory as CM, ops_features as OF, agent
from tests.exec_fakes import tenant, OWNER

OTHER = {"role": "owner", "username": "someone-else"}


@pytest.fixture
def ws():
    CM.SEARCH = lambda q: []; CM.FETCH = lambda u: None
    t = tenant()
    with tenancy.use(t):
        workers.init()
        workers.put_profile(OWNER["username"], {"business_name": "Spark Ads Studio", "offer": "Done-for-you Meta ads for local businesses",
                                                "avatar": "local service owners", "currency": "GBP", "proof": "Cut a gym's cost per lead in half"}, "test", demo=True)
        a, _ = CM.add(OWNER["username"], "Harbour Dental", research=False)
        CM.set_field(OWNER["username"], a["id"], "offer", "Invisible aligners for adults who hide their smile")
        CM.set_field(OWNER["username"], a["id"], "audience", "self-conscious adults in Bristol aged 25 to 45")
        b, _ = CM.add(OWNER["username"], "Peak Roofing", research=False)
        CM.set_field(OWNER["username"], b["id"], "offer", "Same-week flat roof repairs with a ten-year warranty")
        CM.set_field(OWNER["username"], b["id"], "audience", "homeowners in Leeds with a leaking flat roof")
        yield {"a": a["id"], "b": b["id"]}


def test_two_clients_get_different_client_specific_briefs_with_no_cross_mention(ws):
    ra = OF.cb_brief(OWNER, {"client_id": ws["a"]}); rb = OF.cb_brief(OWNER, {"client_id": ws["b"]})
    ma, mb = ra["markdown"].lower(), rb["markdown"].lower()
    has = lambda m, *ws: any(re.search(r"\b" + w, m) for w in ws)
    assert has(ma, "aligner", "smile", "bristol") and has(mb, "roof", "leeds")
    assert not has(ma, "roof", "leeds") and not has(mb, "aligner", "smile", "bristol")                 # no cross-mention
    for m in (ma, mb): assert not has(m, "spark ads", "gym", "local service owners")                    # the member's own facts stay out
    assert ra["built_from"].startswith("Built for Harbour Dental from:") and ra["client"]["id"] == ws["a"]
    assert ra["markdown"] != rb["markdown"]


def test_a_removed_client_is_never_used(ws):
    CM.remove(OWNER["username"], ws["a"])
    with pytest.raises(LookupError): MC.get(OWNER, "ad", client_id=ws["a"])
    with pytest.raises(LookupError): OF.cb_brief(OWNER, {"client_id": ws["a"]})
    with pytest.raises(ValueError): agent.set_for(55, OWNER, ws["a"])
    agent._FOR[agent._bk(56)] = ws["a"]; assert agent.for_client(56, OWNER) is None and agent._bk(56) not in agent._FOR   # removed since it was picked: back to "me"


def test_another_member_cannot_build_for_my_client(ws):
    with pytest.raises(LookupError): MC.get(OTHER, "ad", client_id=ws["a"])
    with pytest.raises(ValueError): agent.set_for(57, OTHER, ws["a"])
    other = tenant()
    with tenancy.use(other):   # and never across workspaces
        workers.init()
        with pytest.raises(LookupError): MC.get(OWNER, "ad", client_id=ws["a"])


def test_the_chat_picker_makes_every_profile_read_the_clients(ws):
    assert agent.set_for(58, OWNER, ws["b"])["name"] == "Peak Roofing"
    tok = MC.FOR_CLIENT.set(agent.for_client(58, OWNER))
    try:
        p = MC.profile(OWNER)
        assert p["offer"].startswith("Same-week flat roof") and p["avatar"].startswith("homeowners in Leeds") and p["business_name"] == "Peak Roofing"
        assert p["currency"] == "GBP" and "proof" not in p                                   # provider facts only from the member
        from operator_ai import mbang
        ctx = mbang._context(OWNER["username"])
        assert "Peak Roofing" in ctx and "Spark Ads" not in ctx and "gym" not in ctx
    finally:
        MC.FOR_CLIENT.reset(tok)
    assert MC.profile(OWNER)["business_name"] == "Spark Ads Studio"                          # picker off: the member's own again
    agent.set_for(58, OWNER, None); assert 58 not in agent._FOR


def test_a_saved_asset_records_which_client_it_was_built_for(ws, monkeypatch):
    from operator_ai import mbang
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    tok = MC.FOR_CLIENT.set(ws["a"])
    try: did = mbang.save(OWNER["username"], "ads", "Ad pack", "make ads", "Hook one.", [], {}, None, False)
    finally: MC.FOR_CLIENT.reset(tok)
    d = mbang.deliverable(did)
    assert d["meta"]["built_for_client"] == ws["a"] and "_Built for Harbour Dental from:" in d["markdown"]
