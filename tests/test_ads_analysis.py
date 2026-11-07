"""W2 ads analysis: pull -> normalise -> bottlenecks -> one-tap gated fixes. DEMO practice accounts in real API shapes + a fake network for live."""
import datetime as dt, json
import pytest
from operator_ai import tenancy, agent_plus as AP, exec_hub as hub, db, llm, ads_analysis as AA
from operator_ai.areas import ads_fix as AF
from operator_ai import agent_exec as AX
from tests.exec_fakes import net, tenant, OWNER, COACH, Resp  # noqa: F401
STUDENT = {"role": "student", "username": "stu"}
GCONN = {"developer_token": "devtok", "client_id": "cid.apps", "client_secret": "csec", "refresh_token": "rtok", "customer_id": "123-456-7890"}
TCONN = {"access_token": "ttok-secret", "advertiser_id": "7001", "identity_name": "Acme"}

class T:
    def __init__(self, text, tid=1): self.user_text, self.tid, self.events, self.said = text, tid, [], []
    def step(self, sid, **kw): self.events.append({"t": "step", "id": sid, **kw})
    def emit(self, ev, save=True): self.events.append(ev); return ev
    def say(self, text, pace=True): self.said.append(text)
    def cards(self, kind): return [e for e in self.events if e.get("t") == "card" and e.get("kind") == kind]

@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: False); slept = []
    monkeypatch.setattr(AA, "SLEEP", slept.append); return slept

def run_tool(tt, user):
    AX._load_area_chat(); return AX.TOOLS["ads_analyse"](tt, 1, {}, user)

def route(t, u=OWNER):
    r = AP.fast_plan(t, 1, u); return r[0]["calls"][0]["tool"] if r else None

def kinds(res): return {f["type"] for f in res["findings"]}

# ---------------------------------------------------------------- routing / parsing
def test_routes():
    for s in ("analyse my ads", "Analyze my ads", "audit my facebook ads for the last 30 days", "what's wrong with my ads?",
              "why aren't my ads converting", "find the bottlenecks in my google and tiktok ads", "diagnose my campaigns this month"):
        assert route(s) == "ads_analyse", s
    assert route("how do I analyse ads?") != "ads_analyse"
    assert route("make me ads and run them") == "meta_make_run"
    assert route("how are my google ads doing?") == "gads_perf"
    assert route("analyse my ads", STUDENT) != "ads_analyse"
    assert route("analyse my ads", COACH) == "ads_analyse"

def test_parse_range_and_platforms():
    d = dt.date(2026, 10, 31)
    assert AA.parse_range("last 7 days", d)[:2] == (dt.date(2026, 10, 24), dt.date(2026, 10, 30))
    assert AA.parse_range("last 30 days", d)[0] == dt.date(2026, 10, 1)
    s, u, _ = AA.parse_range("this month", d); assert (s, u) == (dt.date(2026, 10, 1), dt.date(2026, 10, 30))   # today is incomplete
    s, u, _ = AA.parse_range("last month", d); assert (s, u) == (dt.date(2026, 9, 1), dt.date(2026, 9, 30))
    s, u, _ = AA.parse_range("", d); assert (u - s).days + 1 == 14
    assert AA.parse_platforms("audit my google and tiktok ads") == ["google", "tiktok"]
    assert AA.parse_platforms("fb ads") == ["meta"] and AA.parse_platforms("my ads") == []

# ---------------------------------------------------------------- practice analysis (no connection -> DEMO)
def test_demo_analysis_finds_every_planted_bottleneck(net):
    with tenancy.use(tenant()):
        r = AA.analyse(user=OWNER); assert AA.get_run(r["id"])["id"] == r["id"]
    assert r["demo"] and r["demo_tag"] and all(p["mode"] == "practice" and p["status"] == "ok" for p in r["platforms"])
    assert {"creative_fatigue", "audience_saturation", "landing_page_dropoff", "weak_hook", "learning_limited",
            "budget_limited", "rank_limited", "budget_misallocation", "platform_mix"} <= kinds(r)
    for p in r["platforms"]:
        assert "DEMO" in p["account"]["name"] and all(a["name"].startswith("DEMO |") for a in p["ads"])
    fat = next(f for f in r["findings"] if f["type"] == "creative_fatigue")
    # Package 23 policy: the fatigued DEMO ad still converts under the account's average CPA, so it is diagnosed but PROTECTED (never a pause).
    assert fat["fix"] and fat["evidence"] and fat["protected"]["reason"] == "profitable" and fat["protected"]["cpa"] <= fat["protected"]["target_cpa"]
    assert not any(a["op"] == "pause" for a in fat["actions"]) and fat["fix"].startswith("Keep it running")
    assert any(a["op"] == "pause" for f in r["findings"] if f["type"] == "weak_hook" for a in f["actions"])   # an unprofitable ad still gets its pause proposal
    keys = [a["key"] for f in r["findings"] for a in f["actions"]]; assert len(keys) == len(set(keys)) and keys
    assert {a["op"] for f in r["findings"] for a in f["actions"]} == {"pause", "scale", "duplicate"}
    assert net.calls == []                                       # practice never touches the network

@pytest.mark.parametrize("scen,status", [("empty", "empty"), ("partial", "partial"), ("rate_limited", "ok"),
                                         ("hard_rate_limited", "rate_limited"), ("auth", "reconnect")])
def test_scenarios(net, quick, scen, status):
    with tenancy.use(tenant()):
        r = AA.analyse(user=OWNER, scenario=scen)
    assert {p["status"] for p in r["platforms"]} == {status}, [(p["platform"], p["status"], p.get("message")) for p in r["platforms"]]
    if scen == "partial": assert all(p["missing"] for p in r["platforms"]) and r["findings"]
    if scen == "rate_limited": assert quick and all("rate limit" in p.get("note", "") for p in r["platforms"])
    if scen in ("hard_rate_limited", "auth"): assert not r["findings"] and r["headline"].startswith("I couldn't read")
    if scen == "empty": assert "nothing to diagnose" in r["headline"]

def test_disabled_meta_account(net):
    with tenancy.use(tenant()):
        r = AA.analyse(["meta"], user=OWNER, scenario="disabled")
    assert r["platforms"][0]["status"] == "account_issue" and r["platforms"][0]["fix"]

# ---------------------------------------------------------------- chat: never asks for numbers
def test_chat_analyse_pulls_itself(net):
    with tenancy.use(tenant()):
        tt = T("analyse my ads for the last 30 days"); res = run_tool(tt, OWNER)
    card = tt.cards("ads_analysis")[0]["run"]
    assert card["range"]["days"] == 30 and card["demo"] and card["findings"]
    said = " ".join(tt.said)
    assert said.startswith("DEMO") and "?" not in said.split(".")[0]
    for ask in ("send me", "what's your spend", "paste", "share your numbers", "how much did you spend"): assert ask not in said.lower()
    assert res["findings"] == len(card["findings"])
    assert any(e.get("t") == "step" for e in tt.events)

def test_student_cannot_run(net):
    with tenancy.use(tenant()):
        tt = T("analyse my ads"); run_tool(tt, STUDENT)
    assert not tt.cards("ads_analysis")

# ---------------------------------------------------------------- one-tap fixes: gated, then applied to the practice account
def _act(r, op, platform=None):
    return next(a for f in r["findings"] for a in f["actions"] if a["op"] == op and (platform is None or a["platform"] == platform))

def test_pause_is_gated_then_applied_and_not_recommended_again(net):
    with tenancy.use(tenant()):
        r = AA.analyse(["meta"], user=OWNER); a = _act(r, "pause", "meta")
        x = AA.propose_fix(r, a["key"], OWNER)
        assert x["status"] == "awaiting" and x["mode"] == "practice"
        assert AA.practice_state("meta").get(a["id"], {}).get("status") is None       # nothing before the tap
        assert not hub.can_approve(COACH)
        d = hub.decide(x["id"], "approved", OWNER)
        assert d["status"] == "done", d.get("error")
        assert AA.practice_state("meta")[a["id"]]["status"] == "PAUSED"
        r2 = AA.analyse(["meta"], user=OWNER)
        assert not any(b["id"] == a["id"] and b["op"] == "pause" for f in r2["findings"] for b in f["actions"])
    assert net.calls == []

@pytest.mark.parametrize("platform", ["meta", "google", "tiktok"])
def test_scale_is_spend_gated_capped_and_applied(net, platform):
    with tenancy.use(tenant()):
        r = AA.analyse([platform], user=OWNER); a = _act(r, "scale", platform)
        assert a["daily_budget"] == pytest.approx(round(a["was"] * 1.2, 2), abs=0.01)
        x = AA.propose_fix(r, a["key"], OWNER); assert x["status"] == "awaiting"
        d = hub.decide(x["id"], "approved", OWNER); assert d["status"] == "done", d.get("error")
        st = AA.practice_state(platform); assert any(v.get("budget") == pytest.approx(a["daily_budget"]) for v in st.values()), st
        with pytest.raises(hub.ExError):           # more than +20% in one step is refused
            AF._cap({**AA.action_payload(r, a), "daily_budget": a["was"] * 3})
    assert net.calls == []

def test_duplicate_meta_makes_paused_copy(net):
    with tenancy.use(tenant()):
        r = AA.analyse(["meta"], user=OWNER); a = _act(r, "duplicate", "meta")
        d = hub.decide(AA.propose_fix(r, a["key"], OWNER)["id"], "approved", OWNER); assert d["status"] == "done", d.get("error")
        copies = [v for v in AA.practice_state("meta").values() if (v.get("extra") or {}).get("copy_of") == a["id"]]
        assert copies and copies[0]["status"] == "PAUSED"

def test_unknown_key_and_stale_mode(net):
    with tenancy.use(tenant()):
        r = AA.analyse(["google"], user=OWNER)
        with pytest.raises(KeyError): AA.propose_fix(r, "f99#9", OWNER)
    with tenancy.use(tenant("google_ads", GCONN, live=True)):
        with pytest.raises(hub.ExError): AA.propose_fix(r, _act(r, "pause")["key"], OWNER)   # a DEMO run can never write live

# ---------------------------------------------------------------- live (fake network, real API shapes)
def _google_live(net):
    net.on("POST", "oauth2.googleapis.com/token", *[{"access_token": "ya29.x", "expires_in": 3599}] * 5)
    camp = AA.Practice("google").gaql("1234567890", AA.GAQL_CAMPAIGN.format(s="2026-10-17", u="2026-10-30"))
    ads = AA.Practice("google").gaql("1234567890", AA.GAQL_ADS.format(s="2026-10-17", u="2026-10-30"))
    net.on("POST", "googleAds:searchStream", camp, ads)

def test_google_live_reads_then_pause_only_after_tap(net):
    _google_live(net)
    with tenancy.use(tenant("google_ads", GCONN, live=True)):
        r = AA.analyse(user=OWNER, since=dt.date(2026, 10, 17), until=dt.date(2026, 10, 30))
        assert [p["platform"] for p in r["platforms"]] == ["google"] and r["platforms"][0]["mode"] == "live" and not r["demo"]
        streams = [c for c in net.calls if c["url"].endswith("googleAds:searchStream")]
        assert streams and all(c["url"].startswith("https://googleads.googleapis.com/v26/customers/1234567890/") for c in streams)
        assert "segments.date BETWEEN '2026-10-17' AND '2026-10-30'" in streams[0]["json"]["query"]
        assert "budget_limited" in kinds(r)
        n = len(net.calls); a = _act(r, "pause", "google")
        net.on("POST", "campaigns:mutate", {"results": [{"resourceName": f"customers/1234567890/campaigns/{a['id']}"}]})
        x = AA.propose_fix(r, a["key"], OWNER); assert x["status"] == "awaiting" and x["mode"] == "live"
        assert len(net.calls) == n                                   # nothing sent before the tap
        d = hub.decide(x["id"], "approved", OWNER); assert d["status"] == "done", d.get("error")
    mut = [c for c in net.calls if c["url"].endswith("campaigns:mutate")][-1]
    assert mut["json"]["operations"][0]["update"] == {"resourceName": f"customers/1234567890/campaigns/{a['id']}", "status": "PAUSED"}

def test_google_live_auth_error_says_reconnect(net):
    net.on("POST", "oauth2.googleapis.com/token", Resp(400, {"error": "invalid_grant"}))
    with tenancy.use(tenant("google_ads", GCONN, live=True)):
        r = AA.analyse(user=OWNER)
    p = r["platforms"][0]; assert p["status"] in ("reconnect", "error") and p["message"] and not r["findings"]
    assert "rtok" not in json.dumps(r) and "csec" not in json.dumps(r)

def test_tiktok_live_rate_limit_waits_and_retries(net, quick):
    pr = AA.Practice("tiktok")
    def body(dims):
        return pr.tiktok("report/integrated/get/", advertiser_id="7001", dimensions=json.dumps(dims), start_date="2026-10-17", end_date="2026-10-30", page=1)
    net.on("GET", "report/integrated/get/", {"code": 40100, "message": "Too many requests"}, body(["ad_id", "stat_time_day"]), body(["ad_id"]))
    net.on("GET", "adgroup/get/", pr.tiktok("adgroup/get/", advertiser_id="7001"))
    with tenancy.use(tenant("tiktok_ads", TCONN, live=True)):
        r = AA.analyse(user=OWNER, since=dt.date(2026, 10, 17), until=dt.date(2026, 10, 30))
    p = r["platforms"][0]; assert p["platform"] == "tiktok" and p["mode"] == "live" and p["status"] == "ok", p.get("message")
    assert quick and "rate limit" in p.get("note", "") and r["findings"]
    assert all(c["headers"].get("Access-Token") == "ttok-secret" for c in net.calls) and "ttok-secret" not in json.dumps(r)

def test_tiktok_live_permission_is_partial(net):
    pr = AA.Practice("tiktok")
    def body(dims):
        return pr.tiktok("report/integrated/get/", advertiser_id="7001", dimensions=json.dumps(dims), start_date="2026-10-17", end_date="2026-10-30", page=1)
    net.on("GET", "report/integrated/get/", body(["ad_id", "stat_time_day"]), body(["ad_id"]))
    net.on("GET", "adgroup/get/", {"code": 40001, "message": "No permission"})
    with tenancy.use(tenant("tiktok_ads", TCONN, live=True)):
        r = AA.analyse(user=OWNER, since=dt.date(2026, 10, 17), until=dt.date(2026, 10, 30))
    p = r["platforms"][0]; assert p["status"] == "partial" and p["missing"][0]["what"] == "ad group budgets"

def test_live_meta_via_injected_source(net):
    """Meta live goes through the signed MetaClient; here a stub source with the same Graph shapes stands in."""
    class Src(AA.Practice):
        mode = "live"
    with tenancy.use(tenant("meta_ads", {"access_token": "EAAtest", "ad_account_id": AA.PRACTICE_ACCT["meta"].removeprefix("act_")}, area="adsfix_meta")):
        r = AA.analyse(user=OWNER, sources={"meta": Src("meta")})
    p = r["platforms"][0]; assert p["mode"] == "live" and p["status"] == "ok" and not r["demo"], p.get("message") and "creative_fatigue" in kinds(r)

# ---------------------------------------------------------------- tenant isolation
def test_runs_are_tenant_isolated(net):
    a, b = tenant(), tenant()
    with tenancy.use(a): r = AA.analyse(["meta"], user=OWNER)
    with tenancy.use(b):
        assert AA.get_run(r["id"]) is None and AA.recent_runs() == []
        with pytest.raises(KeyError): AA.propose_fix({"platforms": [], "findings": []}, "f1#0", OWNER)
    with tenancy.use(a): assert AA.recent_runs()[0]["id"] == r["id"]
