"""Google Ads executor: real v26 REST shapes against a fake network (no Google sandbox exists for serving ads)."""
import json
from operator_ai import tenancy, exec_hub as hub, db
from tests.exec_fakes import net, tenant, OWNER, COACH, Resp  # noqa: F401

CONN = {"developer_token": "devtok", "client_id": "cid.apps", "client_secret": "csec", "refresh_token": "rtok", "customer_id": "123-456-7890", "login_customer_id": "999-000-1111"}
LAUNCH = {"name": "AI Launch · Acme · 2026-10-31", "daily_budget": 25, "days": 7, "final_url": "https://acme.example/offer", "countries": ["GB"],
          "keywords": ["coaching program", "business coach"], "headlines": ["Grow With A Coach", "Book A Free Call", "Results-Led Coaching"],
          "descriptions": ["A clear plan for your next quarter.", "Talk to us about your goals this week."]}

ACCOUNT_OK = [{"results": [{"customer": {"id": "1234567890", "manager": False, "testAccount": False, "descriptiveName": "Client"}}]}]

def _wire(net):
    n = {"i": 0}
    def mut(svc):
        n["i"] += 1; return {"results": [{"resourceName": f"customers/1234567890/{svc}/{n['i']}"}]}
    net.on("POST", "oauth2.googleapis.com/token", {"access_token": "ya29.x", "expires_in": 3599})
    for svc in ("campaignBudgets", "campaigns", "campaignCriteria", "adGroups", "adGroupCriteria", "adGroupAds"):
        net.on("POST", f"/{svc}:mutate", *[mut(svc) for _ in range(3)])
    # sandbox run S10: the customer is checked (client, not manager) before the first mutate
    net.on("POST", "googleAds:searchStream", [{"results": [{"customer": {"id": "1234567890", "manager": False, "testAccount": False, "descriptiveName": "Client"}}]}])
    return net

def test_practice_by_default_needs_approval_and_sends_nothing(net):
    t = tenant()
    with tenancy.use(t):
        a = hub.propose("google_ads", "launch", LAUNCH, OWNER)
        assert a["status"] == "awaiting" and a["mode"] == "practice" and "PRACTICE" in a["summary"]["mode_label"]
        assert "most it could spend once switched on: £175.00" in a["summary"]["text"] and "PAUSED" in a["summary"]["text"]
        q = db.q("SELECT * FROM queue WHERE kind='ex-google_ads'", one=True); assert q and q["status"] == "pending"
        done = hub.decide(a["id"], "approved", OWNER)
        assert done["status"] == "done" and done["result"]["status"] == "PAUSED"     # sandbox run S10: created paused, never switched on by the launch
        assert [c["url"].rsplit("/", 1)[1] for c in done["calls"]][-1] == "adGroupAds:mutate"
    assert net.calls == []                       # practice never touches the network

def test_live_launch_builds_everything_paused_with_real_shapes_and_switch_on_is_its_own_card(net):
    _wire(net); t = tenant("google_ads", CONN, live=True)
    with tenancy.use(t):
        a = hub.propose("google_ads", "launch", LAUNCH, OWNER); assert a["mode"] == "live" and a["status"] == "awaiting"
        assert net.calls == []                   # nothing before the tap
        done = hub.decide(a["id"], "approved", OWNER); assert done["status"] == "done", done["error"]
    muts = [c for c in net.calls if c["url"].endswith(":mutate")]
    assert [c["url"].split("/")[-1] for c in muts] == ["campaignBudgets:mutate", "campaigns:mutate", "campaignCriteria:mutate", "adGroups:mutate",
                                                     "adGroupCriteria:mutate", "adGroupAds:mutate"]
    assert "ENABLED" not in json.dumps([c["json"] for c in muts]) and done["result"]["status"] == "PAUSED"
    assert all(c["url"].startswith("https://googleads.googleapis.com/v26/customers/1234567890/") for c in muts)
    h = muts[0]["headers"]; assert h["developer-token"] == "devtok" and h["login-customer-id"] == "9990001111" and h["Authorization"] == "Bearer ya29.x"
    assert muts[0]["json"]["operations"][0]["create"]["amountMicros"] == "25000000"
    camp = muts[1]["json"]["operations"][0]["create"]
    assert camp["status"] == "PAUSED" and camp["advertisingChannelType"] == "SEARCH" and camp["containsEuPoliticalAdvertising"] == "DOES_NOT_CONTAIN_EU_POLITICAL_ADVERTISING"
    assert camp["startDateTime"].endswith("00:00:00") and camp["endDateTime"].endswith("23:59:59")
    assert muts[2]["json"]["operations"][0]["create"]["location"]["geoTargetConstant"] == "geoTargetConstants/2826"
    rsa = muts[5]["json"]["operations"][0]["create"]["ad"]["responsiveSearchAd"]; assert len(rsa["headlines"]) == 3 and len(rsa["descriptions"]) == 2
    with tenancy.use(t):   # switching on is a separate spend card; only its approval enables anything
        b = hub.propose("google_ads", "switch_on", done["result"]["switch_on"], OWNER); assert b["status"] == "awaiting"
        assert len([c for c in net.calls if c["url"].endswith(":mutate")]) == 6
        on = hub.decide(b["id"], "approved", OWNER); assert on["status"] == "done", on["error"]
    last = [c for c in net.calls if c["url"].endswith(":mutate")][-1]
    assert last["json"]["operations"][0] == {"update": {"resourceName": done["result"]["campaign"], "status": "ENABLED"}, "updateMask": "status"}
    tok = net.calls[0]; assert tok["data"]["grant_type"] == "refresh_token" and tok["data"]["refresh_token"] == "rtok"

def test_bad_copy_fails_before_any_call(net):
    t = tenant("google_ads", CONN, live=True)
    with tenancy.use(t):
        a = hub.propose("google_ads", "launch", {**LAUNCH, "headlines": ["x" * 31, "b"]}, OWNER); r = hub.decide(a["id"], "approved", OWNER)
        assert r["status"] == "failed" and "3 headlines" in r["error"]["message"] and "30 characters" in r["error"]["message"]
    assert net.calls == []

def test_errors_map_and_retry_with_backoff(net):
    net.on("POST", "oauth2.googleapis.com/token", {"access_token": "ya29.x"})
    net.on("POST", "campaignBudgets:mutate", Resp(429, {}, {"Retry-After": "1"}), Resp(429, {}), Resp(403, {"error": {"message": "USER_PERMISSION_DENIED"}}))
    net.on("POST", "googleAds:searchStream", ACCOUNT_OK)   # sandbox run S10: the client-account check that runs before the first mutate
    t = tenant("google_ads", CONN, live=True)
    with tenancy.use(t):
        r = hub.decide(hub.propose("google_ads", "launch", LAUNCH, OWNER)["id"], "approved", OWNER)
    assert r["status"] == "failed" and r["error"]["kind"] == "permission" and "USER_PERMISSION_DENIED" in r["error"]["message"]
    assert len([c for c in net.calls if "campaignBudgets" in c["url"]]) == 3 and "ya29" not in str(r)

def test_a_5xx_on_a_mutate_is_held_and_not_repeated(net):
    net.on("POST", "oauth2.googleapis.com/token", {"access_token": "ya29.x"})
    net.on("POST", "campaignBudgets:mutate", Resp(503, {}), {"results": [{"resourceName": "customers/1/campaignBudgets/2"}]})
    net.on("POST", "googleAds:searchStream", ACCOUNT_OK)   # sandbox run S10: the client-account check that runs before the first mutate
    t = tenant("google_ads", CONN, live=True)
    with tenancy.use(t):
        r = hub.decide(hub.propose("google_ads", "launch", LAUNCH, OWNER)["id"], "approved", OWNER)
    assert r["status"] == "unknown" and r["error"]["code"] == 503 and len([c for c in net.calls if "campaignBudgets" in c["url"]]) == 1

def test_401_says_reconnect(net):
    net.on("POST", "oauth2.googleapis.com/token", {"access_token": "ya29.x"}); net.on("POST", "googleAds:searchStream", Resp(401, {"error": {"message": "x"}}))
    t = tenant("google_ads", CONN, live=True)
    with tenancy.use(t): r = hub.propose("google_ads", "perf", {}, OWNER)
    assert r["status"] == "failed" and r["error"]["kind"] == "auth" and "Reconnect" in r["error"]["fix"]

def test_perf_reads_gaql_and_gives_verdicts(net):
    t = tenant()
    with tenancy.use(t): r = hub.propose("google_ads", "perf", {"target_cpa": 40}, OWNER)
    assert r["status"] == "done" and len(r["result"]["rows"]) == 2
    assert {x["verdict"] for x in r["result"]["rows"]} <= {"winner", "loser", "keep", "learning"}
    net.on("POST", "oauth2", {"access_token": "a"}); net.on("POST", "googleAds:searchStream", [{"results": []}])
    t2 = tenant("google_ads", CONN, live=True)
    with tenancy.use(t2): hub.propose("google_ads", "perf", {}, OWNER)
    q = net.calls[-1]["json"]["query"]; assert "FROM campaign" in q and "metrics.cost_micros" in q

def test_pause_never_waits_and_budget_capped_at_20pct(net):
    t = tenant()
    with tenancy.use(t):
        p = hub.propose("google_ads", "pause", {"campaigns": ["customers/1/campaigns/5"]}, COACH); assert p["status"] == "awaiting"
        assert hub.decide(p["id"], "approved", OWNER)["status"] == "done"
        b = hub.propose("google_ads", "budget", {"budget": "customers/1/campaignBudgets/3", "was": 50, "daily_budget": 70}, OWNER)
        assert b["status"] == "awaiting"
        r = hub.decide(b["id"], "approved", OWNER); assert r["status"] == "failed" and "+20%" in r["error"]["message"]
        ok = hub.decide(hub.propose("google_ads", "budget", {"budget": "customers/1/campaignBudgets/3", "was": 50, "daily_budget": 60}, OWNER)["id"], "approved", OWNER)
        assert ok["status"] == "done" and ok["result"]["now"] == 60

def test_only_owner_approves_and_idempotent(net):
    import pytest
    t = tenant()
    with tenancy.use(t):
        a = hub.propose("google_ads", "launch", LAUNCH, COACH)
        with pytest.raises(PermissionError): hub.decide(a["id"], "approved", COACH)
        again = hub.propose("google_ads", "launch", LAUNCH, OWNER); assert again["id"] == a["id"] and again["duplicate"]

def test_standing_permission_off_by_default_and_respects_cap(net):
    import pytest
    t = tenant()
    with tenancy.use(t):
        assert hub.standing("google_ads")["on"] is False and hub.standing("google_ads")["locked"]
        with pytest.raises(PermissionError): hub.set_standing("google_ads", True, OWNER, daily_cap=30)   # locked: spend always waits for the tap
        a = hub.propose("google_ads", "launch", LAUNCH, OWNER); assert a["status"] == "awaiting" and not a.get("auto")
        hub.set_standing("google_ads", False, OWNER)
        assert hub.propose("google_ads", "launch", {**LAUNCH, "name": "third"}, OWNER)["status"] == "awaiting"

def test_live_switch_needs_connection_and_switching_off_blocks_pending(net):
    import pytest
    t = tenant()
    with tenancy.use(t):
        with pytest.raises(hub.SetupNeeded): hub.set_live("google_ads", True, OWNER)
    t = tenant("google_ads", CONN, live=True)
    with tenancy.use(t):
        a = hub.propose("google_ads", "launch", LAUNCH, OWNER); hub.set_live("google_ads", False, OWNER)
        r = hub.decide(a["id"], "approved", OWNER); assert r["status"] == "failed" and r["error"]["kind"] == "gate"
    assert net.calls == []

def test_audit_never_holds_secrets(net):
    _wire(net); t = tenant("google_ads", CONN, live=True)
    with tenancy.use(t):
        hub.decide(hub.propose("google_ads", "launch", LAUNCH, OWNER)["id"], "approved", OWNER)
        blob = str(db.q("SELECT * FROM audit")) + str(hub.recent())
    for s in ("devtok", "csec", "rtok", "ya29.x"): assert s not in blob
