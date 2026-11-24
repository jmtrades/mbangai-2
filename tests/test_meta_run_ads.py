"""Running ads in Meta: connect, plan, approval, launch, monitor, pause, scale, auto-optimise.
Everything runs against a fake Graph API at the network boundary (meta_graph.PracticeGraph behind httpx.MockTransport).
No test can reach the real Meta: net._TRANSPORT is always a MockTransport here, and no real token exists."""
import json, os, time, uuid, pytest, httpx
from operator_ai import tenancy, settings, connections, db, meta_ads, meta_graph
from operator_ai.meta_graph import Graph, MetaError, PracticeGraph, map_error
from operator_ai.live import net
from operator_ai import spend_guard as SG
from tests.sg_helpers import ticket

OWNER = {"role": "owner", "username": "boss"}
COACH = {"role": "coach", "username": "coachy"}
TOKEN = "EAA" + "x" * 40
SECRET = "appsec-test"

@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    sleeps = []
    net.set_sleep(lambda s: sleeps.append(s))
    meta_ads.SYNC = True
    fake = PracticeGraph(); meta_graph._PRACTICE = fake
    clock = {"t": time.time()}; monkeypatch.setattr(meta_graph, "CLOCK", lambda: clock["t"])
    real = PracticeGraph(token=TOKEN, account="act_111", secret=SECRET)
    net.set_transport(httpx.MockTransport(lambda r: real.handle(r) if "graph.facebook.com" in str(r.url) else httpx.Response(599)))
    for k in ("OPERATOR_META_APP_ID", "OPERATOR_META_APP_SECRET", "OPERATOR_META_LOGIN_CONFIG_ID"): monkeypatch.delenv(k, raising=False)
    img = tmp_path / "ad.png"; img.write_bytes(b"\x89PNG fake image " + os.urandom(16))
    img2 = tmp_path / "ad2.png"; img2.write_bytes(b"\x89PNG other " + os.urandom(16))
    vid = tmp_path / "ad.mp4"; vid.write_bytes(b"fake mp4 " + os.urandom(64))
    yield {"fake": fake, "real": real, "sleeps": sleeps, "clock": clock, "img": str(img), "img2": str(img2), "vid": str(vid)}
    net.set_sleep(None); net.set_transport(None); meta_graph._PRACTICE = None; meta_ads.SYNC = False

def tenant():
    t = f"ma{uuid.uuid4().hex[:8]}"; tenancy.provision(t, "Ads Co", "client", owner_username="boss", owner_password="correct-horse-battery-1"); return t

def creatives(env, n=2):
    paths = [env["img"], env["img2"]]
    return [{"kind": "image", "path": paths[i % 2], "headline": f"Headline {i}", "text": "Book a free call", "cta": "BOOK_NOW", "job": f"j{i}"} for i in range(n)]

def launch(env, text="run these at £50/day for 7 days to https://acme.test/apply", n=2, q=None):
    spec = meta_ads.build_spec(OWNER, text, creatives(env, n), {"business_name": "Acme"})
    if q is not None: spec["_practice_q"] = q
    a = meta_ads.propose("launch", spec, meta_ads.summary(spec), OWNER)
    return spec, a

def posts(fake, rx=""):
    import re
    return [r for r in fake.requests if r["method"] == "POST" and re.search(rx, r["path"])]

def go_live(t):
    with tenancy.use(t):
        connections.save("meta_ads", {"access_token": TOKEN, "app_secret": SECRET, "ad_account_id": "act_111", "page_id": "pg_1", "pixel_id": "px_1"}, "test")
        settings.put("meta_allowlist", ["act_111"], "test"); settings.put("live_meta_enabled", True, "test"); settings.put("meta_read_only", False, "test")

# ---------------------------------------------------------------- plan + approval
def test_default_is_practice_and_plan_makes_no_calls(env):
    with tenancy.use(tenant()):
        assert meta_ads.mode() == "practice"
        spec = meta_ads.build_spec(OWNER, "run them at £50/day for 10 days in the US ages 30-55 instagram only to https://x.test", creatives(env, 2), {})
    assert env["fake"].requests == [] and env["real"].requests == []
    assert spec["daily_total"] == 50 and spec["per_adset"] == 25 and spec["days"] == 10 and spec["countries"] == ["US"] and spec["age"] == [30, 55]
    assert spec["placements"] == ["instagram"] and spec["objective"] == "OUTCOME_LEADS" and spec["event"] == "LEAD" and spec["problems"] == []

def test_summary_has_daily_max_total_and_end_date(env):
    with tenancy.use(tenant()):
        spec, a = launch(env)
    s = a["summary"]
    assert s["daily_txt"] == "£50/day" and s["max_total"] == 350 and s["max_total_txt"] == "£350" and s["days"] == 7 and s["end_date"]
    assert a["status"] == "awaiting" and env["fake"].requests == []           # nothing sent before approval

def test_tiny_budget_uses_fewer_adsets_and_missing_link_is_flagged(env):
    with tenancy.use(tenant()):
        connections.save("meta_ads", {"access_token": TOKEN}, "t")
        spec = meta_ads.build_spec(OWNER, "run at £8/day", creatives(env, 3), {})
        assert spec["mode"] == "practice" and len(spec["creatives"]) == 1 and spec["per_adset"] == 8
        settings.put("live_meta_enabled", True, "t"); connections.save("meta_ads", {"app_secret": SECRET, "ad_account_id": "act_111", "page_id": "pg"}, "t")
        settings.put("meta_allowlist", ["act_111"], "t"); settings.put("meta_read_only", False, "t")
        spec = meta_ads.build_spec(OWNER, "run at £8/day", creatives(env, 1), {})
        assert spec["mode"] == "live" and any("landing page" in p for p in spec["problems"])

def test_only_owner_can_approve_and_reject_creates_nothing(env):
    with tenancy.use(tenant()):
        _, a = launch(env)
        with pytest.raises(PermissionError): meta_ads.decide(a["id"], "approved", COACH)
        r = meta_ads.decide(a["id"], "rejected", OWNER)
        assert r["status"] == "rejected"
        assert meta_ads.decide(a["id"], "approved", OWNER)["status"] == "rejected"   # a decided card can't be re-approved
    assert posts(env["fake"]) == []

def test_expired_approval_cannot_run(env):
    with tenancy.use(tenant()):
        _, a = launch(env)
        db.x("UPDATE meta_actions SET created=? WHERE id=?", (time.time() - 49 * 3600, a["id"]))
        assert meta_ads.decide(a["id"], "approved", OWNER)["status"] == "expired"
    assert posts(env["fake"]) == []

# ---------------------------------------------------------------- launch
def test_full_launch_creates_paused_then_activates(env):
    with tenancy.use(tenant()):
        _, a = launch(env)
        r = meta_ads.decide(a["id"], "approved", OWNER)
        assert r["status"] == "done", r
        ps = posts(env["fake"])
        order = [p["path"].split("/")[-1] if "/" in p["path"] else "update" for p in ps]
        assert order[:2] == ["adimages", "adimages"] and order[2] == "campaigns"
        camp = [p for p in ps if p["path"].endswith("campaigns")][0]["args"]
        assert camp["status"] == "PAUSED" and camp["objective"] == "OUTCOME_LEADS" and json.loads(camp["special_ad_categories"]) == [] and camp["is_adset_budget_sharing_enabled"] == "false"
        sets = [p["args"] for p in ps if p["path"].endswith("adsets")]
        assert len(sets) == 2 and all(s["daily_budget"] == "2500" and s["status"] == "PAUSED" and s["optimization_goal"] == "OFFSITE_CONVERSIONS" for s in sets)
        t = json.loads(sets[0]["targeting"]); assert t["targeting_automation"]["advantage_audience"] == 1 and "publisher_platforms" not in t
        assert json.loads(sets[0]["promoted_object"]) == {"pixel_id": "px_PRACTICE", "custom_event_type": "LEAD"} and sets[0]["end_time"]
        cr = json.loads([p for p in ps if p["path"].endswith("adcreatives")][0]["args"]["object_story_spec"])
        assert cr["link_data"]["link"] == "https://acme.test/apply" and cr["link_data"]["call_to_action"]["type"] == "BOOK_NOW"
        ads = [p["args"] for p in ps if p["path"].endswith("/ads")]; assert all(x["status"] == "PAUSED" for x in ads)
        acts = [p for p in ps if p["args"].get("status") == "ACTIVE"]
        assert len(acts) == 5 and ps.index(acts[0]) > max(ps.index(p) for p in ps if p["path"].endswith("/ads"))   # activation only after everything exists
        c = meta_ads.campaigns()[0]; assert c["status"] == "ACTIVE" and len(json.loads(c["objects"])) == 2
        assert any("ACTIVE" in s["label"] for s in r["progress"])
        q = db.q("SELECT status FROM queue WHERE kind='meta-launch'", one=True); assert q["status"] == "approved"

def test_double_approve_runs_once_and_replay_is_idempotent(env):
    with tenancy.use(tenant()):
        _, a = launch(env)
        meta_ads.decide(a["id"], "approved", OWNER); meta_ads.decide(a["id"], "approved", OWNER)
        n = len(posts(env["fake"], r"campaigns$"))
        spec = json.loads(db.q("SELECT spec FROM meta_actions WHERE id=?", (a["id"],), one=True)["spec"])
        with pytest.raises(SG.Blocked): meta_ads.execute_launch(a["id"], spec, "practice")   # hardening2: a rerun with no fresh approval is refused outright
        with ticket(): meta_ads.execute_launch(a["id"], spec, "practice")                  # a crash-and-rerun of the same action
        assert n == 1 and len(posts(env["fake"], r"campaigns$")) == 1 and len(posts(env["fake"], r"adsets$")) == 2
        assert len(posts(env["fake"], r"adimages$")) == 2                    # image hashes replayed too
        assert db.q("SELECT COUNT(*) n FROM meta_calls WHERE error='idempotent replay'", one=True)["n"] >= 7

def test_ambiguous_5xx_on_create_is_looked_up_not_duplicated(env):
    with tenancy.use(tenant()):
        _, a = launch(env, n=1)
        fake = env["fake"]; orig = fake.handle
        def flaky(req):       # Meta creates the campaign but the answer is lost (500)
            r = orig(req)
            if req.method == "POST" and req.url.path.endswith("/campaigns") and not getattr(flaky, "done", False):
                flaky.done = True; return httpx.Response(500, json={"error": {"message": "Service temporarily unavailable", "code": 2}})
            return r
        meta_graph._PRACTICE = type("P", (), {"handle": staticmethod(flaky)})()
        r = meta_ads.decide(a["id"], "approved", OWNER)
        meta_graph._PRACTICE = fake
        assert r["status"] == "done"
        camps = db.q("SELECT COUNT(*) n FROM meta_practice WHERE kind='campaign'", one=True)["n"]
        assert camps == 1 and len(posts(fake, r"campaigns$")) == 1           # recovered by name, no second campaign

def test_rate_limit_backs_off_then_succeeds(env):
    with tenancy.use(tenant()):
        _, a = launch(env, n=1)
        hdr = {"x-business-use-case-usage": json.dumps({"1": [{"call_count": 100, "estimated_time_to_regain_access": 2}]})}
        env["fake"].fail_next = [(r"POST .*campaigns$", 400, {"error": {"message": "User request limit reached", "code": 17}}, hdr),
                                 (r"POST .*adsets$", 429, {"error": {"message": "Too many calls", "code": 80004}}, None)]
        r = meta_ads.decide(a["id"], "approved", OWNER)
        assert r["status"] == "done"
        assert 120 in env["sleeps"] and any(s in (1, 2) for s in env["sleeps"])        # honoured estimated_time_to_regain_access (minutes)
        assert db.q("SELECT COUNT(*) n FROM meta_calls WHERE code IN (17,80004)", one=True)["n"] == 2

def test_rate_limit_that_never_clears_fails_cleanly(env):
    with tenancy.use(tenant()):
        _, a = launch(env, n=1)
        env["fake"].fail_next = [(r"POST .*campaigns$", 400, {"error": {"message": "limit", "code": 4}}, None)] * 5
        r = meta_ads.decide(a["id"], "approved", OWNER)
        assert r["status"] == "failed" and r["error"]["kind"] == "throttle"
        assert db.q("SELECT COUNT(*) n FROM meta_practice WHERE kind='campaign'", one=True)["n"] == 0

@pytest.mark.parametrize("step,code,sub,kind", [
    (r"POST .*adsets$", 100, 1885272, "budget"), (r"POST .*adsets$", 190, None, "auth"), (r"POST .*/ads$", 200, None, "permission"),
    (r"POST .*adcreatives$", 368, None, "policy"), (r"POST .*adsets$", 100, 1359188, "billing"), (r"POST .*campaigns$", 294, None, "permission"),
    (r"POST .*adimages$", 100, None, "invalid"), (r"POST as_[0-9a-f]+$", 2635, None, "version")])
def test_failure_mid_launch_rolls_back_and_explains(env, step, code, sub, kind):
    with tenancy.use(tenant()):
        _, a = launch(env, n=2)
        err = {"message": "x", "code": code, "fbtrace_id": "TRACE1"}
        if sub: err["error_subcode"] = sub
        env["fake"].fail_next = [(step, 400, {"error": err}, None)]
        r = meta_ads.decide(a["id"], "approved", OWNER)
        assert r["status"] == "failed" and r["error"]["kind"] == kind and r["error"]["fix"] and r["error"]["fbtrace"] == "TRACE1"
        live = db.q("SELECT data FROM meta_practice WHERE kind IN ('campaign','adset','ad')")
        assert all(json.loads(x["data"])["status"] in ("DELETED", "PAUSED") for x in live)                  # nothing left running
        assert not any(json.loads(x["data"])["status"] == "ACTIVE" for x in live)
        assert meta_ads.campaigns() == []

def test_error_map_covers_every_class():
    M = lambda st, **e: map_error(st, {"error": e})
    assert M(400, code=190).kind == "auth" and M(400, code=102).kind == "auth"
    assert M(400, code=10).kind == "permission" and M(403, code=273).kind == "permission" and M(400, code=294).kind == "permission"
    for c in (4, 17, 32, 613, 80000, 80004, 80014): assert M(400, code=c).retryable and M(400, code=c).kind == "throttle"
    assert M(429).kind == "throttle" and M(500, code=2).retryable and M(502).kind == "transient"
    assert M(400, code=368).kind == "policy" and M(400, code=2635).kind == "version"
    assert M(400, code=100, error_subcode=1885272).kind == "budget" and M(400, code=100, error_user_msg="Your budget is too low for this").kind == "budget"
    assert M(400, code=100, error_subcode=1359188).kind == "billing" and M(400, code=100, error_user_msg="No valid funding source").kind == "billing"
    assert M(400, code=100, error_user_msg="This ad account has been disabled").kind == "account"
    e = M(400, code=100, error_user_msg="Age max must be 65 or less"); assert e.kind == "invalid" and "Age max" in str(e)
    assert M(400, code=999, message="weird").kind == "error"
    assert "EAA" not in str(M(400, code=999, message="bad token EAAabcdefghijklmnop123"))

def test_network_failure_on_read_retries_and_on_write_is_not_blindly_reposted(env):
    calls = {"n": 0}
    def t(req):
        calls["n"] += 1
        if calls["n"] < 3: raise httpx.ConnectError("down")
        return httpx.Response(200, json={"id": "u1", "name": "me"})
    with tenancy.use(tenant()):
        meta_ads.init()
        g = Graph(TOKEN, SECRET, account="act_111", transport=httpx.MockTransport(t))
        assert g.me()["id"] == "u1" and calls["n"] == 3
        def slow(req): raise httpx.ReadTimeout("slow")
        g2 = Graph(TOKEN, SECRET, account="act_111", transport=httpx.MockTransport(slow))
        with ticket(), pytest.raises(MetaError): g2.request("POST", "act_111/x_edge", op="t", data={"a": 1})   # unknown outcome, no lookup: stop, never re-POST
        assert db.q("SELECT COUNT(*) n FROM meta_calls WHERE path LIKE '%x_edge'", one=True)["n"] == 1

def test_video_ad_uploads_video_and_thumbnail(env):
    with tenancy.use(tenant()):
        cr = [{"kind": "video", "path": env["vid"], "thumb": env["img"], "headline": "Watch", "text": "t", "cta": "LEARN_MORE"}]
        spec = meta_ads.build_spec(OWNER, "run at £20/day to https://acme.test", cr, {})
        a = meta_ads.propose("launch", spec, meta_ads.summary(spec), OWNER)
        assert meta_ads.decide(a["id"], "approved", OWNER)["status"] == "done"
        assert posts(env["fake"], "advideos$") and posts(env["fake"], "adimages$")
        story = json.loads(posts(env["fake"], "adcreatives$")[0]["args"]["object_story_spec"])
        assert story["video_data"]["video_id"].startswith("vid_") and story["video_data"]["image_hash"]

def test_video_processing_error_is_explained(env):
    with tenancy.use(tenant()):
        meta_ads.init(); settings.put("meta_read_only", False, "t"); settings.put("meta_allowlist", ["act_111"], "t")
        def t(req):
            if req.method == "POST": return httpx.Response(200, json={"id": "v9"})
            return httpx.Response(200, json={"id": "v9", "status": {"video_status": "error"}})
        g = Graph(TOKEN, SECRET, account="act_111", transport=httpx.MockTransport(t))
        with ticket(), pytest.raises(MetaError) as e: g.upload_video(env["vid"], "i")
        assert e.value.kind == "upload"

def test_paging_follows_cursors(env):
    pages = {None: {"data": [{"id": "1"}], "paging": {"next": "x", "cursors": {"after": "c1"}}}, "c1": {"data": [{"id": "2"}], "paging": {}}}
    def t(req):
        import urllib.parse
        a = dict(urllib.parse.parse_qsl(req.url.query.decode())); return httpx.Response(200, json=pages[a.get("after")])
    with tenancy.use(tenant()):
        meta_ads.init()
        assert [x["id"] for x in Graph(TOKEN, None, transport=httpx.MockTransport(t)).paged("me/adaccounts")] == ["1", "2"]

# ---------------------------------------------------------------- monitor + optimise
def _run_days(env, days): env["clock"]["t"] += days * meta_graph.SIM_SECS_PER_DAY

def test_performance_verdicts_follow_the_kb(env):
    with tenancy.use(tenant()):
        _, a = launch(env, q=[0.95, 0.05]); meta_ads.decide(a["id"], "approved", OWNER)
        p = meta_ads.performance(); assert all(r["verdict"] == "learning" for r in p["rows"])     # no spend yet: never judged early
        _run_days(env, 4); p = meta_ads.performance()
        v = {r["name"]: r for r in p["rows"]}
        assert v["Headline 0"]["verdict"] == "winner" and v["Headline 1"]["verdict"] == "loser"
        assert "thunderdome" in v["Headline 1"]["kb"] and p["totals"]["spend"] == 200

def test_pause_waits_for_the_owners_tap(env):
    with tenancy.use(tenant()):
        _, a = launch(env, q=[0.95, 0.05]); meta_ads.decide(a["id"], "approved", OWNER); _run_days(env, 4)
        n = len(posts(env["fake"]))
        r = meta_ads.pause_losers(OWNER)
        assert r["paused"] == [] and [x["name"] for x in r["proposed"]] == ["Headline 1"] and r["action"]["status"] == "awaiting"
        assert len(posts(env["fake"])) == n                                                              # nothing changed in Meta yet
        assert {x["name"]: x["status"] for x in meta_ads.performance()["rows"]} == {"Headline 0": "ACTIVE", "Headline 1": "ACTIVE"}
        import pytest
        with pytest.raises(PermissionError): meta_ads.decide(r["action"]["id"], "approved", {"role": "coach", "username": "c"})
        assert meta_ads.decide(r["action"]["id"], "approved", OWNER)["status"] == "done"
        assert {x["name"]: x["status"] for x in meta_ads.performance()["rows"]} == {"Headline 0": "ACTIVE", "Headline 1": "PAUSED"}

def test_never_pauses_profitable_low_ctr(env):
    r = {"status": "ACTIVE", "spend": 200, "results": 10, "cpr": 20, "ctr": 1.2, "currency": "GBP", "result_label": "leads"}
    assert meta_ads.verdict(r, 30)["verdict"] == "keep"

def test_scale_needs_approval_and_is_capped_at_20_percent_a_day(env):
    with tenancy.use(tenant()):
        _, a = launch(env, q=[0.95, 0.05]); meta_ads.decide(a["id"], "approved", OWNER); _run_days(env, 4)
        r = meta_ads.scale_winners(OWNER, pct=0.5)                # asks for 50%: clamped to 20%
        assert r["status"] == "approval" and r["action"]["status"] == "awaiting"
        it = r["plan"]["go"][0]; assert it["old"] == 25 and it["new"] == 30
        assert r["action"]["summary"]["daily_txt"] == "£55/day" and r["action"]["summary"]["max_total_txt"]
        n = len(posts(env["fake"]))
        assert meta_ads.decide(r["action"]["id"], "approved", OWNER)["status"] == "done"
        assert [p["args"]["daily_budget"] for p in posts(env["fake"])[n:]] == ["3000"]
        again = meta_ads.scale_plan()
        assert again["go"] == [] and "20%" in again["items"][0]["skip"]                      # second raise within 24h refused
        env["clock"]["t"] += 1; db.x("UPDATE meta_budget_log SET ts=ts-90000")
        assert meta_ads.scale_plan()["go"][0]["new"] == 36

def test_scale_skips_if_budget_changed_since_proposal(env):
    with tenancy.use(tenant()):
        _, a = launch(env, q=[0.95, 0.95]); meta_ads.decide(a["id"], "approved", OWNER); _run_days(env, 4)
        r = meta_ads.scale_winners(OWNER)
        sid = r["plan"]["go"][0]["adset_id"]
        with ticket(): meta_graph.practice_graph().update(sid, "manual", daily_budget=4000)   # someone changed it in Ads Manager
        meta_ads.decide(r["action"]["id"], "approved", OWNER)
        assert "changed since" in json.dumps(meta_ads.public(r["action"]["id"])["progress"])

def test_auto_cap_off_by_default_daily_check_only_proposes(env):
    with tenancy.use(tenant()):
        _, a = launch(env, q=[0.95, 0.05]); meta_ads.decide(a["id"], "approved", OWNER); _run_days(env, 4)
        assert meta_ads.status()["auto_cap"] == 0
        n = len(posts(env["fake"]))
        out = meta_ads.daily_check(OWNER)
        assert out["paused"] == [] and out["scale"]["status"] == "approval" and len(posts(env["fake"])) == n     # nothing changed in Meta

def test_auto_cap_is_locked_so_nothing_runs_by_itself(env):
    import pytest
    with tenancy.use(tenant()):
        _, a = launch(env, q=[0.95, 0.05]); meta_ads.decide(a["id"], "approved", OWNER); _run_days(env, 4)
        with pytest.raises(PermissionError): meta_ads.set_auto_cap(40, "boss")
        meta_ads.settings.put("meta_auto_cap", 40, "boss")                             # even a stale stored cap is ignored
        assert meta_ads.status()["auto_cap"] == 0 and meta_ads.status()["auto_locked"]
        n = len(posts(env["fake"])); out = meta_ads.daily_check(OWNER)
        assert out["paused"] == [] and out["scale"]["status"] == "approval" and len(posts(env["fake"])) == n

def test_approving_in_the_queue_runs_the_action(env):
    with tenancy.use(tenant()):
        _, a = launch(env, n=1)
        q = db.q("SELECT * FROM queue WHERE kind='meta-launch'", one=True)
        assert q and q["status"] == "pending" and "£" in q["body"]
        db.decide(q["id"], "approved", by="boss")
        assert meta_ads.public(a["id"])["status"] == "done"

# ---------------------------------------------------------------- live gates + connect
def test_live_mode_needs_every_gate_and_signs_calls(env):
    t = tenant(); go_live(t)
    with tenancy.use(t):
        assert meta_ads.mode() == "live"
        _, a = launch(env, n=1)
        assert a["mode"] == "live"
        assert meta_ads.decide(a["id"], "approved", OWNER)["status"] == "done"
        assert posts(env["real"], "act_111/campaigns$") and env["fake"].requests == []
        rows = db.q("SELECT * FROM meta_calls"); blob = json.dumps(rows) + json.dumps(db.q("SELECT * FROM audit"))
        assert TOKEN not in blob and SECRET not in blob and all(r["mode"] == "live" for r in rows)
        settings.put("live_meta_enabled", False, "t"); assert meta_ads.mode() == "practice"

def test_live_switched_off_after_proposal_sends_nothing(env):
    t = tenant(); go_live(t)
    with tenancy.use(t):
        _, a = launch(env, n=1); settings.put("live_meta_enabled", False, "boss")
        r = meta_ads.decide(a["id"], "approved", OWNER)
        assert r["status"] == "failed" and r["error"]["kind"] == "gate"
    assert posts(env["real"]) == [] and posts(env["fake"]) == []

def test_wrong_app_secret_is_rejected_by_meta(env):
    t = tenant(); go_live(t)
    with tenancy.use(t):
        connections.save("meta_ads", {"app_secret": "wrong"}, "t")
        with pytest.raises(MetaError) as e: meta_ads.graph().me()
        assert e.value.code == 100

def test_oauth_without_app_shows_setup(env):
    with tenancy.use(tenant()):
        s = meta_ads.status(); assert not s["oauth_ready"] and s["setup_needed"] == ["Meta sign-in isn't set up on this platform yet."]   # L-07: member = plain words
        assert "OPERATOR_" not in json.dumps(s)
        with pytest.raises(meta_ads.SetupNeeded): meta_ads.oauth_start("https://app.test/cb", "boss")
    assert "OPERATOR_META_APP_ID" in meta_ads.status()["setup_needed"]   # the platform owner still sees what to set

def test_oauth_round_trip_stores_long_lived_token(env, monkeypatch):
    monkeypatch.setenv("OPERATOR_META_APP_ID", "123"); monkeypatch.setenv("OPERATOR_META_APP_SECRET", SECRET); monkeypatch.setenv("OPERATOR_META_LOGIN_CONFIG_ID", "cfg9")
    seen = []
    def t(req):
        import urllib.parse
        a = dict(urllib.parse.parse_qsl(req.url.query.decode())); seen.append(a)
        if req.url.path.endswith("oauth/access_token"):
            return httpx.Response(200, json={"access_token": TOKEN if a.get("grant_type") == "fb_exchange_token" else "EAAshort" + "y" * 30})
        return env["real"].handle(req)
    with tenancy.use(tenant()):
        url = meta_ads.oauth_start("https://app.test/cb", "boss")
        assert url.startswith("https://www.facebook.com/v26.0/dialog/oauth?") and "config_id=cfg9" in url and "scope" not in url
        import urllib.parse
        st = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))["state"]
        r = meta_ads.oauth_callback("code1", st, "boss", transport=httpx.MockTransport(t))
        assert r["ok"] and r["source"] == "oauth" and connections.get("meta_ads", "access_token") == TOKEN
        assert seen[0]["code"] == "code1" and seen[1]["grant_type"] == "fb_exchange_token"
        with pytest.raises(MetaError): meta_ads.oauth_callback("code1", st, "boss", transport=httpx.MockTransport(t))   # state is single-use
        with pytest.raises(MetaError): meta_ads.oauth_callback("c", "forged", "boss", transport=httpx.MockTransport(t))

def test_oauth_without_config_id_asks_for_scopes(env, monkeypatch):
    monkeypatch.setenv("OPERATOR_META_APP_ID", "123"); monkeypatch.setenv("OPERATOR_META_APP_SECRET", SECRET)
    with tenancy.use(tenant()):
        url = urllib_unquote(meta_ads.oauth_start("https://app.test/cb", "boss"))   # fix 13 Nov: a first connect is read-only
        assert "ads_read" in url and "config_id" not in url
        for w in ("ads_management", "pages_manage_posts", "pages_messaging", "instagram_content_publish", "instagram_manage_messages"): assert w not in url, w
        url = urllib_unquote(meta_ads.oauth_start("https://app.test/cb", "boss", write=True))   # an approved write action asks again
        assert "ads_management" in url and "pages_manage_posts" in url

def urllib_unquote(u):
    import urllib.parse; return urllib.parse.unquote(u)

def test_manual_token_validated_before_saving(env):
    with tenancy.use(tenant()):
        with pytest.raises(MetaError) as e: meta_ads.save_token("EAA" + "z" * 40, SECRET, "boss")
        assert e.value.kind == "auth" and not connections.get("meta_ads", "access_token")
        with pytest.raises(MetaError): meta_ads.save_token("short", SECRET, "boss")
        with pytest.raises(MetaError): meta_ads.save_token(TOKEN, "", "boss")
        assert meta_ads.save_token(TOKEN, SECRET, "boss")["source"] == "manual"
        st = meta_ads.status(); assert st["connected"] and st["mode"] == "practice" and TOKEN not in json.dumps(st)

def test_assets_and_select_then_live_switch(env):
    with tenancy.use(tenant()):
        meta_ads.save_token(TOKEN, SECRET, "boss")
        a = meta_ads.assets()
        assert a["accounts"][0]["id"] == "act_111" and a["accounts"][0]["usable"] and "act_111" in a["pixels"]
        meta_ads.select("act_111", "pg_1", "px_1", "boss", names={"account": "Test account"}, currency="GBP")
        assert "act_111" in settings.get("meta_allowlist") and meta_ads.mode() == "practice"            # still off until the owner flips it
        assert "owner switch live_meta_enabled is OFF" in meta_ads.status()["live_blockers"]
        meta_ads.set_live(True, "boss"); assert meta_ads.mode() == "live"
        meta_ads.disconnect("boss"); assert meta_ads.mode() == "practice" and not meta_ads.status()["connected"]
        with pytest.raises(ValueError): meta_ads.select("123", "", "", "boss")

def test_assets_without_token_are_practice(env):
    with tenancy.use(tenant()):
        a = meta_ads.assets(); assert a["mode"] == "practice" and "PRACTICE" in a["accounts"][0]["name"]
