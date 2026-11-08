"""Package 23: cross-platform ad analytics as evidence. One schema with explicit attribution semantics; disconnected / empty / partial / real
labelled on every result; tenant + account identity on every row; recommendations that honour the profitable-ad exception and minimum sample
sizes; fixes that are PROPOSALS bound to the exact account and campaign. Everything here runs offline: the practice simulator and a fake
network stand in for the providers (live-mode tests are labelled FAKE LIVE)."""
import datetime as dt, json
import pytest
from operator_ai import tenancy, exec_hub as hub, llm, ads_analysis as AA
from operator_ai.areas import ads_fix as AF
from tests.exec_fakes import net, tenant, OWNER, COACH, Resp  # noqa: F401

SINCE, UNTIL = dt.date(2026, 10, 17), dt.date(2026, 10, 30)

@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: False); slept = []
    monkeypatch.setattr(AA, "SLEEP", slept.append); return slept

def _walk(x):
    """Every dict in a nested result."""
    if isinstance(x, dict):
        yield x
        for v in x.values(): yield from _walk(v)
    elif isinstance(x, list):
        for v in x: yield from _walk(v)

# ---------------------------------------------------------------- one schema, explicit attribution semantics
def test_schema_and_attribution_semantics_per_source(net):
    with tenancy.use(tenant()):
        r = AA.analyse(user=OWNER, since=SINCE, until=UNTIL)
    assert [p["platform"] for p in r["platforms"]] == ["meta", "google", "tiktok"]
    for p in r["platforms"]:
        att = p["attribution"]
        assert {"window", "counted", "conversion_time", "conversions_from", "ctr_basis", "currency", "currency_known", "note"} <= set(att)
        assert att["currency"] == "GBP" and att["currency_known"] is True       # the DEMO account states its currency
        assert isinstance(p["missing"], list) and "data_state" in p and p["data_state"] in AA.DATA_STATES
        for a in p["ads"]:   # the normalised row model is the same on every platform
            assert {"spend", "impressions", "clicks", "link_clicks", "conversions", "ctr", "cpc", "cpm", "cpa", "cvr"} <= set(a["m"])
    by = {p["platform"]: p["attribution"] for p in r["platforms"]}
    assert by["meta"]["counted"] == "click_and_view" and by["google"]["counted"] == "click_only"          # not like-for-like, and it says so
    assert by["google"]["conversion_time"] == "click_time" and by["meta"]["conversion_time"] == "impression_time"
    assert by["meta"]["video_view_basis"] != by["tiktok"]["video_view_basis"]
    assert AA.ATTRIBUTION["meta"]["window"] == "7d_click_1d_view"

def test_fake_live_google_unknown_currency_is_a_note_not_a_gap(net):
    """FAKE LIVE: the GAQL stream is answered by the fake network in real API shapes. Google does not return the account currency in this pull:
    that is labelled, not guessed as GBP, and it does not make a complete pull 'partial'."""
    GCONN = {"developer_token": "devtok", "client_id": "cid.apps", "client_secret": "csec", "refresh_token": "rtok", "customer_id": "123-456-7890"}
    net.on("POST", "oauth2.googleapis.com/token", *[{"access_token": "ya29.x", "expires_in": 3599}] * 5)
    pr = AA.Practice("google")
    net.on("POST", "googleAds:searchStream", pr.gaql("1234567890", AA.GAQL_CAMPAIGN.format(s=SINCE, u=UNTIL)), pr.gaql("1234567890", AA.GAQL_ADS.format(s=SINCE, u=UNTIL)))
    with tenancy.use(tenant("google_ads", GCONN, live=True)):
        r = AA.analyse(user=OWNER, since=SINCE, until=UNTIL, as_of=UNTIL + dt.timedelta(days=AA.REPORTING_LAG_DAYS["google"]))   # past the lag: settled
    p = r["platforms"][0]
    assert p["mode"] == "live" and p["status"] == "ok" and p["data_state"] == "real" and p["complete"] is True
    assert p["attribution"]["currency_known"] is False and p["attribution"]["currency"] is None
    assert any("currency" in n for n in p["notes"]) and p["account_id"] == "1234567890"

# ---------------------------------------------------------------- disconnected / empty / partial / real are distinct and labelled
class RangeRateLimited(AA.Practice):
    """Daily insights succeed; the range-level insights pass (no time_increment) is rate-limited every time."""
    def meta(self, path, **p):
        if path.endswith("/insights") and not p.get("time_increment"):
            self.calls.append({"method": "GET", "url": path}); raise AA.SourceError("Rate limited by the platform.", "rate_limit", 80004)
        return super().meta(path, **p)

def test_partially_fetched_pull_is_partial_not_success(net, quick):
    with tenancy.use(tenant()):
        r = AA.analyse(["meta"], user=OWNER, since=SINCE, until=UNTIL, sources={"meta": RangeRateLimited("meta")})
    p = r["platforms"][0]
    assert p["status"] == "partial" and p["data_state"] == "partial" and p["complete"] is False
    assert any("range-level" in m["what"] for m in p["missing"]) and quick             # it waited and retried before giving up on that pass
    assert p["totals"]["spend"] > 0 and r["findings"]                                   # what was read is still diagnosed
    assert "part of the pull is missing" in p.get("note", "")
    assert r["data_states"]["meta"] == "partial"

def test_hard_rate_limit_is_partial_never_zero_cost_success(net, quick):
    with tenancy.use(tenant()):
        r = AA.analyse(user=OWNER, scenario="hard_rate_limited", since=SINCE, until=UNTIL)
    for p in r["platforms"]:
        assert p["status"] == "rate_limited" and p["data_state"] == "partial" and p["complete"] is False
        assert p["totals"] is None and p["status"] not in ("ok", "empty")              # spend unknown, never reported as zero
    assert "nothing to diagnose" not in r["headline"] and r["headline"].startswith("I couldn't read")
    assert r["findings"] == [] and r["auto_executed"] is False

def test_disconnected_vs_empty_are_distinct(net):
    with tenancy.use(tenant()):
        empty = AA.analyse(user=OWNER, scenario="empty", since=SINCE, until=UNTIL)
        auth = AA.analyse(user=OWNER, scenario="auth", since=SINCE, until=UNTIL)
        disabled = AA.analyse(["meta"], user=OWNER, scenario="disabled", since=SINCE, until=UNTIL)
    for p in empty["platforms"]:
        assert p["status"] == "empty" and p["data_state"] == "empty" and p["complete"] is True
        assert "not profit" in p["message"] and p["totals"]["spend"] == 0 and p["totals"]["cpa"] is None and p["totals"]["roas"] is None
    assert empty["findings"] == [] and "nothing to diagnose" in empty["headline"]
    for p in auth["platforms"]:
        assert p["status"] == "reconnect" and p["data_state"] == "disconnected" and p["complete"] is False and p["totals"] is None
    assert disabled["platforms"][0]["data_state"] == "disconnected"
    assert {empty["data_states"]["meta"], auth["data_states"]["meta"]} == {"empty", "disconnected"}

def test_real_workspace_not_opted_in_is_disconnected_and_reads_nothing(net):
    """A real workspace that has not opted into practice reads nothing and shows no DEMO numbers."""
    with tenancy.use(tenant(practice=False)):
        r = AA.analyse(["meta"], user=OWNER, since=SINCE, until=UNTIL)
    p = r["platforms"][0]
    assert p["mode"] == "setup" and p["status"] == "disconnected" and p["data_state"] == "disconnected" and p["complete"] is False
    assert p["totals"] is None and p["ads"] == [] and p["calls"] == 0 and "Nothing was read" in p["message"]
    assert net.calls == []

def test_demo_complete_pull_is_labelled_demo_not_real(net):
    with tenancy.use(tenant()):
        r = AA.analyse(["tiktok"], user=OWNER, since=SINCE, until=UNTIL)
    p = r["platforms"][0]
    assert p["status"] == "ok" and p["data_state"] == "demo" and p["complete"] is True and r["demo"] and r["demo_tag"]

# ---------------------------------------------------------------- tenant / account identity on every row
def test_tenant_and_account_identity_persist_across_normalisation(net):
    t = tenant()
    with tenancy.use(t):
        r = AA.analyse(user=OWNER, since=SINCE, until=UNTIL)
    assert r["tenant"] == t and r["accounts"] == {p: AA.PRACTICE_ACCT[p] for p in AA.PLATFORMS}
    for p in r["platforms"]:
        assert p["tenant"] == t and p["account_id"] == AA.PRACTICE_ACCT[p["platform"]] == p["account"]["id"]
        for row in p["ads"] + p["groups"]:
            assert row["tenant"] == t and row["account_id"] == AA.PRACTICE_ACCT[p["platform"]] and row["platform"] == p["platform"]
        for a in p["ads"]: assert a["campaign_id"]
    for f in r["findings"]:
        if f["platform"] == "all": continue
        assert f["tenant"] == t and f["account_id"] == AA.PRACTICE_ACCT[f["platform"]]
        for a in f["actions"]:
            assert a["tenant"] == t and a["account_id"] == AA.PRACTICE_ACCT[a["platform"]] and a["campaign_id"]
            pay = AA.action_payload(r, a)
            assert pay["account"] == a["account_id"] and pay["campaign_id"] == a["campaign_id"] and pay["tenant"] == t and pay["run"] == r["id"]
    # the stored run carries the same identity; another tenant cannot see it
    with tenancy.use(t): assert AA.get_run(r["id"])["tenant"] == t
    with tenancy.use(tenant()): assert AA.get_run(r["id"]) is None

# ---------------------------------------------------------------- recommendations: profitable-ad exception and sample sizes
def _data(platform, ads, groups, tcpa=None):
    """A normalised platform result from synthetic series (14 days) -> findings + suppressed."""
    days = [SINCE + dt.timedelta(days=i) for i in range(14)]
    A, G = {}, {}
    for g in groups: G[g["id"]] = {"id": g["id"], "name": g["name"], "campaign_id": g.get("campaign_id", "c1"), "campaign": "C", "budget": g.get("budget", 50.0), "status": None, "learning": None}
    for a in ads:
        series = {}
        for i, d in enumerate(days):
            k = a.get("scale", lambda i: 1.0)(i)
            series[d.isoformat()] = {"spend": a["spend"] / 14, "impressions": a["imp"] / 14, "clicks": a["clicks"] / 14 * k, "link_clicks": a["clicks"] / 14 * k,
                                     "conversions": a.get("conv", 0) / 14, "value": a.get("value", 0) / 14, "v3": a.get("v3", 0) / 14, "video": bool(a.get("v3")),
                                     "freq": a.get("freq", lambda i: 1.2)(i)}
        A[a["id"]] = {"id": a["id"], "name": a["name"], "group_id": a["group"], "campaign_id": "c1", "status": None, "creative": None, "series": series, "freq": a.get("rfreq", 2.0)}
    data = AA._assemble(platform, {"id": "act_1", "name": "T", "currency": "GBP"}, A, G, [], [])
    fs = AA.detect(platform, data, tcpa)
    return fs, data["suppressed"]

def test_profitable_low_ctr_ad_is_diagnosed_but_never_killed():
    # Ad X: CTR falls 60% while frequency doubles (textbook fatigue) but it converts at £5 against a £20 target: protected.
    # Ad Y: same pattern, CPA £60: the pause is proposed.
    fall = lambda i: 1.6 if i < 5 else (0.4 if i >= 9 else 1.0)
    climb = lambda i: 1.0 + i * 0.15
    ads = [dict(id="X", name="X", group="g1", spend=1000, imp=200000, clicks=2000, conv=200, scale=fall, freq=climb, rfreq=3.5),
           dict(id="Y", name="Y", group="g1", spend=1200, imp=200000, clicks=2000, conv=20, scale=fall, freq=climb, rfreq=3.5)]
    fs, sup = _data("meta", ads, [dict(id="g1", name="G1")], tcpa=20.0)
    fat = {f["object"]["id"]: f for f in fs if f["type"] == "creative_fatigue"}
    assert set(fat) == {"X", "Y"}, [f["type"] for f in fs]
    assert fat["X"]["protected"]["reason"] == "profitable" and fat["X"]["protected"]["cpa"] == 5.0 and fat["X"]["protected"]["target_cpa"] == 20.0
    assert not any(a["op"] == "pause" for a in fat["X"]["actions"]) and fat["X"]["fix"].startswith("Keep it running")
    assert any(a["op"] == "pause" and a["id"] == "Y" for a in fat["Y"]["actions"]) and "protected" not in fat["Y"]
    assert not any(a["op"] == "pause" and a["id"] == "X" for f in fs for a in f["actions"])   # no finding of any type pauses the profitable ad

def test_roas_above_one_counts_as_profitable_and_unknown_economics_do_not():
    assert AA.is_profitable({"spend": 100, "roas": 1.2, "cpa": None, "conversions": 0})
    assert AA.is_profitable({"spend": 100, "roas": None, "cpa": 8.0, "conversions": 12}, tcpa=10.0)
    assert not AA.is_profitable({"spend": 100, "roas": None, "cpa": 8.0, "conversions": 12}, tcpa=None)       # no target: can't call it profitable
    assert not AA.is_profitable({"spend": 100, "roas": None, "cpa": 8.0, "conversions": 2}, tcpa=10.0)        # too few conversions to call it profitable
    assert not AA.is_profitable({"spend": 100, "roas": 0.4, "cpa": 50.0, "conversions": 2}, tcpa=10.0)
    assert not AA.is_profitable({"spend": 0, "roas": None, "cpa": None, "conversions": 0}, tcpa=10.0)          # zero spend / zero results is not profit

def test_small_sample_findings_are_suppressed_not_recommended():
    from operator_ai.diagnostic import MIN_SAMPLE
    assert AA.MIN_SAMPLE == MIN_SAMPLE
    # a weak hook / landing-page / fatigue read on 8 clicks and 150 impressions is noise: no finding, no pause, listed as too few to judge
    fall = lambda i: 1.6 if i < 5 else (0.4 if i >= 9 else 1.0)
    tiny = dict(id="T", name="Tiny", group="g1", spend=300, imp=150, clicks=8, conv=0, v3=10, scale=fall, freq=lambda i: 1 + i * .2, rfreq=4.0)
    big = dict(id="B", name="Big", group="g1", spend=700, imp=50000, clicks=1500, conv=10, v3=2000, rfreq=1.5)
    fs, sup = _data("meta", [tiny, big], [dict(id="g1", name="G1")], tcpa=30.0)
    assert not any((f.get("object") or {}).get("id") == "T" for f in fs), [f["type"] for f in fs]
    assert not any(a["id"] == "T" for f in fs for a in f["actions"])
    kinds = {s["type"] for s in sup if s["object"]["id"] == "T"}
    assert kinds and all(s["suppressed"] == "too_few_to_judge" and s["actions"] == [] and s["sample_minimum"] == MIN_SAMPLE and "too few to judge" in s["why"] for s in sup)
    assert any(s["type"] == "weak_hook" for s in sup if s["object"]["id"] == "T")          # 150 impressions can't judge a hook rate
    assert AA.sample_ok({"link_clicks": MIN_SAMPLE - 1}, "ctr")[0] is False and AA.sample_ok({"link_clicks": MIN_SAMPLE}, "ctr")[0] is True

def test_demo_run_reports_suppressed_separately_and_proposals_only(net):
    with tenancy.use(tenant()):
        r = AA.analyse(user=OWNER, since=SINCE, until=UNTIL)
    assert isinstance(r["suppressed"], list) and r["proposals_only"] and r["auto_executed"] is False
    assert r["findings"] and all(a["execute"] is False and a["approval_required"] is True and a["proposal"] is True for f in r["findings"] for a in f["actions"])
    assert not any(s.get("actions") for s in r["suppressed"])

# ---------------------------------------------------------------- fixes are proposals; executed only after the owner's tap
def test_proposals_are_not_executed_by_the_analysis(net):
    with tenancy.use(tenant()):
        AA.reset_practice()
        r = AA.analyse(["meta"], user=OWNER, since=SINCE, until=UNTIL)
        assert AA.practice_state("meta") == {}                                    # analysing changed nothing
        a = next(a for f in r["findings"] for a in f["actions"] if a["op"] == "pause")
        x = AA.propose_fix(r, a["key"], OWNER)
        assert x["status"] == "awaiting" and AA.practice_state("meta") == {}     # proposing changed nothing either
        assert not hub.can_approve(COACH)
        d = hub.decide(x["id"], "approved", OWNER); assert d["status"] == "done", d.get("error")
        assert AA.practice_state("meta")[a["id"]]["status"] == "PAUSED"          # only the owner's tap changes anything
    assert net.calls == []

def test_every_ads_fix_op_is_gated():
    hub.load_areas()
    for p in AA.PLATFORMS:
        ops = hub.AREAS[AA.AREA[p]]["ops"]
        assert ops and all(o.get("gate") for o in ops.values()), (p, [k for k, o in ops.items() if not o.get("gate")])
        assert ops["scale"]["gate"] == "spend"

# ---------------------------------------------------------------- binding: exact account id and campaign id
def _practice_ctx(): return {"conn": {}, "mode": "practice", "action": "x"}

def test_account_mismatch_is_refused_before_any_call(net):
    with tenancy.use(tenant()):
        AA.reset_practice()
        r = AA.analyse(["meta"], user=OWNER, since=SINCE, until=UNTIL)
        a = next(a for f in r["findings"] for a in f["actions"] if a["op"] == "pause")
        p = AA.action_payload(r, a); h = hub.Http(AA.AREA["meta"], "practice")
        with pytest.raises(hub.ExError) as e: AF.meta_pause(h, {**p, "account": "act_999999999999999"}, _practice_ctx())
        assert e.value.kind == "stale" and "act_999999999999999" in str(e.value) and h.calls == []
        with pytest.raises(hub.ExError) as e: AF.meta_pause(h, {k: v for k, v in p.items() if k != "account"}, _practice_ctx())
        assert e.value.kind == "invalid" and h.calls == []
        with pytest.raises(hub.ExError): AF.meta_pause(h, {**p, "id": ""}, _practice_ctx())
        for fn in (AF.google_pause, AF.tiktok_pause, AF.google_scale, AF.tiktok_scale):
            with pytest.raises(hub.ExError): fn(hub.Http(AA.AREA["google"], "practice"), {**p, "platform": fn.__name__.split("_")[0], "account": "wrong", "was": 10, "daily_budget": 11}, _practice_ctx())
        assert AA.practice_state("meta") == {}
    assert net.calls == []

def test_campaign_mismatch_is_refused_after_readback(net):
    with tenancy.use(tenant()):
        AA.reset_practice()
        r = AA.analyse(["meta"], user=OWNER, since=SINCE, until=UNTIL)
        a = next(a for f in r["findings"] for a in f["actions"] if a["op"] == "pause")
        p = AA.action_payload(r, a); assert p["campaign_id"]
        hub.load_areas()   # the spend guard only lets ad changes run from an approved card, so the readback happens inside the hub
        x = hub.propose(AA.AREA["meta"], "pause", {**p, "campaign_id": "120200000000000999"}, OWNER)
        d = hub.decide(x["id"], "approved", OWNER)
        assert d["status"] != "done" and "campaign" in json.dumps(d).lower() and "120200000000000999" in json.dumps(d), d
        assert AA.practice_state("meta") == {}                                                  # read back, refused, nothing written
        d = hub.decide(AA.propose_fix(r, a["key"], OWNER)["id"], "approved", OWNER)              # the genuine binding goes through
        assert d["status"] == "done", d.get("error")
        assert AA.practice_state("meta")[a["id"]]["status"] == "PAUSED"
        # the practice simulator answers the readback with the object's campaign and account, so the binding is checked against provider state
        rb = AF.practice_meta("GET", f"https://graph.facebook.com/{AA.META_V}/{a['id']}", {})
        assert rb["campaign_id"] == p["campaign_id"] and rb["account_id"] == AA.PRACTICE_ACCT["meta"].removeprefix("act_")

def test_tampered_proposal_is_refused_at_approval(net):
    with tenancy.use(tenant()):
        AA.reset_practice()
        r = AA.analyse(["meta"], user=OWNER, since=SINCE, until=UNTIL)
        a = next(a for f in r["findings"] for a in f["actions"] if a["op"] == "pause")
        hub.load_areas()
        x = hub.propose(AA.AREA["meta"], "pause", {**AA.action_payload(r, a), "account": "act_424242424242424"}, OWNER)
        assert x["status"] == "awaiting"
        d = hub.decide(x["id"], "approved", OWNER)
        assert d["status"] != "done" and AA.practice_state("meta") == {}, d
        assert "act_424242424242424" in json.dumps(d)
    assert net.calls == []
