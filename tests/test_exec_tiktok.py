"""TikTok Ads executor: Marketing API v1.3 shapes against a fake network (code!=0 errors on HTTP 200, sandbox switch)."""
import json, pytest
from operator_ai import tenancy, exec_hub as hub, db
from tests.exec_fakes import net, tenant, OWNER, COACH, Resp  # noqa: F401

CONN = {"access_token": "ttok-secret", "advertiser_id": "7001", "identity_name": "Acme"}
LAUNCH = {"name": "AI Launch · Acme · 31 Oct 2026 · TikTok", "daily_budget": 30, "days": 5, "countries": ["GB", "IE"], "landing_url": "https://acme.example/offer",
          "video_url": "https://cdn.example/ad.mp4", "cover_url": "https://cdn.example/cover.jpg", "ad_text": "Acme coaching. See how it works."}
ok = lambda d: {"code": 0, "message": "OK", "data": d}

def _wire(net):
    net.on("POST", "campaign/create/", ok({"campaign_id": "C1"})); net.on("POST", "adgroup/create/", ok({"adgroup_id": "G1"}))
    net.on("POST", "file/video/ad/upload/", ok([{"video_id": "V1"}])); net.on("POST", "file/image/ad/upload/", ok({"image_id": "I1"}))
    net.on("POST", "ad/create/", ok({"ad_ids": ["A1"]})); net.on("POST", "status/update/", ok({}))
    net.on("GET", "campaign/get/", ok({"list": [{"campaign_id": "C1", "operation_status": "ENABLE"}]}))   # Phase H: read back before "done"
    return net

def test_practice_default_gated_and_offline(net):
    t = tenant()
    with tenancy.use(t):
        a = hub.propose("tiktok_ads", "launch", LAUNCH, OWNER)
        assert a["status"] == "awaiting" and a["mode"] == "practice" and "most it can spend: 150" in a["summary"]["text"]
        assert db.q("SELECT * FROM queue WHERE kind='ex-tiktok_ads'", one=True)
        d = hub.decide(a["id"], "approved", OWNER); assert d["status"] == "done" and d["result"]["status"] == "ENABLE"
    assert net.calls == []

def test_live_real_shapes_order_and_header(net):
    _wire(net); t = tenant("tiktok_ads", CONN, live=True)
    with tenancy.use(t):
        d = hub.decide(hub.propose("tiktok_ads", "launch", LAUNCH, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"]["confirmed"] is True, d
    paths = [c["url"].split("/v1.3/")[1] for c in net.calls]
    assert paths == ["campaign/create/", "adgroup/create/", "file/video/ad/upload/", "file/image/ad/upload/", "ad/create/", "adgroup/status/update/", "campaign/status/update/",
                     "campaign/get/"]   # Phase H: the writes, in order, then one read-back
    assert [c["method"] for c in net.calls] == ["POST"] * 7 + ["GET"]
    rb = net.calls[-1]["params"]; assert rb["advertiser_id"] == "7001" and json.loads(rb["filtering"]) == {"campaign_ids": ["C1"]}
    assert all(c["url"].startswith("https://business-api.tiktok.com/open_api/v1.3/") and c["headers"]["Access-Token"] == "ttok-secret" for c in net.calls)
    camp, ag, ad = net.calls[0]["json"], net.calls[1]["json"], net.calls[4]["json"]
    assert camp["operation_status"] == "DISABLE" and camp["objective_type"] == "TRAFFIC" and camp["advertiser_id"] == "7001"
    assert ag["operation_status"] == "DISABLE" and ag["budget_mode"] == "BUDGET_MODE_DAY" and ag["budget"] == 30 and ag["location_ids"] == ["2635167", "2963597"]
    assert ag["campaign_id"] == "C1" and ag["schedule_type"] == "SCHEDULE_START_END"
    cr = ad["creatives"][0]; assert ad["adgroup_id"] == "G1" and cr["video_id"] == "V1" and cr["image_ids"] == ["I1"] and cr["landing_page_url"] == LAUNCH["landing_url"]
    assert net.calls[-2]["json"] == {"advertiser_id": "7001", "campaign_ids": ["C1"], "operation_status": "ENABLE"}   # the last write (the read-back follows it)

def test_sandbox_switch(net):
    _wire(net); t = tenant("tiktok_ads", {**CONN, "sandbox": "yes"}, live=True)
    with tenancy.use(t): hub.decide(hub.propose("tiktok_ads", "launch", LAUNCH, OWNER)["id"], "approved", OWNER)
    assert net.calls and all(c["url"].startswith("https://sandbox-ads.tiktok.com/open_api/v1.3/") for c in net.calls)

def test_validation():
    from operator_ai.areas import tiktok_ads as TT
    errs = TT.validate({**LAUNCH, "ad_text": "#win {x}", "daily_budget": 5, "video_url": "http://x"})
    assert len(errs) == 3

def test_code_errors_rate_retry_then_auth(net):
    net.on("POST", "campaign/create/", {"code": 40100, "message": "Too many requests"}, {"code": 40105, "message": "Access token is invalid"})
    t = tenant("tiktok_ads", CONN, live=True)
    with tenancy.use(t):
        d = hub.decide(hub.propose("tiktok_ads", "launch", LAUNCH, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "failed" and d["error"]["kind"] == "auth" and "fresh token" in d["error"]["fix"]
    assert len(net.calls) == 2 and "ttok-secret" not in json.dumps(d)

def test_http_429_retried_then_provider_error(net):
    net.on("POST", "campaign/create/", Resp(429, {}), {"code": 40002, "message": "x"})
    net.calls.clear(); t = tenant("tiktok_ads", CONN, live=True)
    net.routes[0][2] = [Resp(429, {}), {"code": 40700, "message": "Budget too low"}]
    with tenancy.use(t):
        d = hub.decide(hub.propose("tiktok_ads", "launch", LAUNCH, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "failed" and d["error"]["kind"] == "provider" and "Budget too low" in d["error"]["message"] and len(net.calls) == 2

def test_http_5xx_on_a_create_is_held_and_not_repeated(net):
    net.on("POST", "campaign/create/", Resp(503, {}), {"code": 0, "data": {"campaign_id": "C1"}})
    net.calls.clear(); t = tenant("tiktok_ads", CONN, live=True)
    with tenancy.use(t):
        d = hub.decide(hub.propose("tiktok_ads", "launch", LAUNCH, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "unknown" and d["error"]["code"] == 503 and len(net.calls) == 1

def test_perf_report_params_and_verdicts(net):
    rep = ok({"list": [{"dimensions": {"campaign_id": "C1"}, "metrics": {"campaign_name": "A", "spend": "100", "clicks": "80", "conversion": "5", "ctr": "1.2", "impressions": "9000"}},
                       {"dimensions": {"campaign_id": "C2"}, "metrics": {"campaign_name": "B", "spend": "95", "clicks": "70", "conversion": "0", "ctr": "0.9", "impressions": "8000"}}]})
    net.on("GET", "report/integrated/get/", rep); t = tenant("tiktok_ads", CONN, live=True)
    with tenancy.use(t): a = hub.propose("tiktok_ads", "perf", {"target_cpa": 40}, OWNER)
    pr = net.calls[0]["params"]; assert pr["data_level"] == "AUCTION_CAMPAIGN" and json.loads(pr["dimensions"]) == ["campaign_id"] and pr["advertiser_id"] == "7001"
    assert [r["verdict"] for r in a["result"]["rows"]] == ["winner", "loser"]

def test_pause_ungated_and_budget_cap(net):
    net.on("POST", "campaign/status/update/", ok({})); t = tenant("tiktok_ads", CONN, live=True)
    net.on("GET", "campaign/get/", ok({"list": [{"campaign_id": "C2", "operation_status": "DISABLE"}]}))   # Phase H: read back before "done"
    with tenancy.use(t):
        p = hub.propose("tiktok_ads", "pause", {"campaigns": ["C2"]}, OWNER); assert p["status"] == "awaiting" and not net.calls
        d = hub.decide(p["id"], "approved", OWNER)
        assert d["status"] == "done" and d["result"]["confirmed"] is True
        assert [c["method"] for c in net.calls] == ["POST", "GET"] and net.calls[0]["json"]["operation_status"] == "DISABLE"
        assert json.loads(net.calls[-1]["params"]["filtering"]) == {"campaign_ids": ["C2"]}
        b = hub.decide(hub.propose("tiktok_ads", "budget", {"adgroup_id": "G1", "was": 30, "daily_budget": 50}, OWNER)["id"], "approved", OWNER)
        assert b["status"] == "failed" and "+20%" in b["error"]["message"]

def test_coach_cannot_approve_and_standing_cap(net):
    t = tenant()
    with tenancy.use(t):
        a = hub.propose("tiktok_ads", "launch", LAUNCH, COACH)
        with pytest.raises(PermissionError): hub.decide(a["id"], "approved", COACH)
        with pytest.raises(PermissionError): hub.set_standing("tiktok_ads", True, OWNER, daily_cap=40)
        assert hub.propose("tiktok_ads", "launch", {**LAUNCH, "name": "n2"}, OWNER)["status"] == "awaiting"
        assert hub.propose("tiktok_ads", "launch", {**LAUNCH, "name": "n3", "daily_budget": 90}, OWNER)["status"] == "awaiting"

def test_chat_routes_and_card():
    from operator_ai import agent_exec as X
    owner = {"role": "owner", "username": "boss"}
    assert X.fast("pause the tiktok losers", 1, owner)[0]["calls"][0]["tool"] == "tt_pause"
    assert X.fast("how are my tiktok ads doing?", 1, owner)[0]["calls"][0]["tool"] == "tt_perf"
    assert X.fast("make me a tiktok ad and run it at £30/day", 1, owner)[0]["calls"][0]["tool"] == "tt_run"
    assert X.fast("connect tiktok", 1, owner)[0]["calls"][0] == {"tool": "ex_connect", "area": "tiktok_ads"}

def test_chat_run_perf_pause_practice(net, monkeypatch):
    from operator_ai import agent_exec as X, agent_plus as AP, llm
    from tests.test_agent_exec import T
    monkeypatch.setattr(llm, "available", lambda: False)
    assert AP.fast_plan("pause the tiktok losers", 1, OWNER)[0]["calls"][0]["tool"] == "tt_pause"
    t = tenant()
    with tenancy.use(t):
        tt = T("make me a tiktok ad and run it at £30/day for 5 days"); X.TOOLS["tt_run"](tt, 1, {}, OWNER)
        a = tt.cards("ex_action")[0]["action"]; assert a["status"] == "awaiting" and a["payload"]["daily_budget"] == 30 and a["payload"]["name"].startswith("AI Launch · ")
        assert "Nothing has been sent or spent" in tt.said[-1] and "PRACTICE" in tt.said[-1]
        tp = T("how are my tiktok ads doing"); X.TOOLS["tt_perf"](tp, 1, {}, OWNER)
        assert [r["verdict"] for r in tp.cards("ex_table")[0]["rows"]] == ["winner", "loser"]
        tz = T("pause the tiktok losers"); X.TOOLS["tt_pause"](tz, 1, {}, OWNER)
        assert tz.cards("ex_action")[0]["action"]["status"] == "awaiting" and "Nothing has been sent or spent" in tz.said[-1]
    assert net.calls == []
