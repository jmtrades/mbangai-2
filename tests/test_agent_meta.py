"""Chat tools that run Meta ads: routing, launch proposal (no calls before approval), approve -> live in the practice account,
results, pause losers, scale winner (approval), daily check + schedule, auto cap, and 'make me ads and run them'.
Practice Graph only; the network transport is a MockTransport that fails anything else."""
import json, os, time, uuid, pytest, httpx
from pathlib import Path
from operator_ai import tenancy, db, meta_ads, meta_graph, agent, agent_meta as AM, agent_plus as AP, creative_jobs, creatives
from operator_ai.meta_graph import PracticeGraph
from operator_ai.live import net

OWNER = {"role": "owner", "username": "boss"}
COACH = {"role": "coach", "username": "coachy"}
STUDENT = {"role": "student", "username": "stu"}

class T:
    def __init__(self, text, tid=1):
        self.user_text, self.tid, self.events, self.said = text, tid, [], []
    def step(self, sid, **kw): self.events.append({"t": "step", "id": sid, **kw})
    def emit(self, ev, save=True): self.events.append(ev); return {**ev, "at": 0}
    def say(self, text, pace=True): self.said.append(text)
    def question(self, text, options): self.said.append(text)
    def cards(self, kind): return [e for e in self.events if e.get("t") == "card" and e.get("kind") == kind]

@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    net.set_sleep(lambda s: None); meta_ads.SYNC = True
    fake = PracticeGraph(); meta_graph._PRACTICE = fake
    clock = {"t": time.time()}; monkeypatch.setattr(meta_graph, "CLOCK", lambda: clock["t"])
    net.set_transport(httpx.MockTransport(lambda r: httpx.Response(599)))
    imgs = []
    for i in range(2):
        p = tmp_path / f"ad{i}.png"; p.write_bytes(b"\x89PNG " + os.urandom(32)); imgs.append(str(p))
    yield {"fake": fake, "clock": clock, "imgs": imgs}
    net.set_sleep(None); net.set_transport(None); meta_graph._PRACTICE = None; meta_ads.SYNC = False

def tenant():
    t = f"am{uuid.uuid4().hex[:8]}"; tenancy.provision(t, "Ads Co", "client", owner_username="boss", owner_password="correct-horse-battery-1"); return t

def route(t, u=OWNER):
    r = AP.fast_plan(t, 1, u); return r[0]["calls"][0]["tool"] if r else None

def test_routes():
    assert route("Launch these ads") == "meta_launch"
    assert route("run this campaign at £50/day") == "meta_launch"
    assert route("Run them on Instagram") == "meta_launch"
    assert route("How are my ads doing?") == "meta_perf"
    assert route("pause the losers") == "meta_pause"
    assert route("Pause all my ads") == "meta_pause"
    assert route("scale the winner") == "meta_scale"
    assert route("make me ads and run them") == "meta_make_run"
    assert route("Make me 2 image ads for my coaching offer and launch them at £30/day") == "meta_make_run"
    assert route("Run my daily Meta ads check") == "meta_daily"
    assert route("Check my ads every day at 8am") == "meta_schedule"
    assert route("Connect Meta") == "meta_connect"
    assert route("connect my facebook ad account") == "meta_connect"
    assert route("set my auto-optimise cap to £100/day") == "meta_cap"
    # not ads-running requests
    for q in ("How do I run Facebook ads?", "make me a video ad", "run an email campaign to my list", "Write me 5 ad hooks"):
        assert not str(route(q)).startswith("meta_"), q
    assert AM.fast("Launch these ads", 1, STUDENT) is None

def _launch_inputs(env, n=2):
    return [{"kind": "image", "path": env["imgs"][i], "thumb": None, "headline": f"Hook {i}", "text": "Book a free call", "cta": "BOOK_NOW",
             "preview_url": f"/api/assistant/creatives/ad{i}.png", "job": f"j{i}"} for i in range(n)]

def test_launch_proposes_then_runs_after_approval(env, monkeypatch):
    monkeypatch.setattr(AM, "creative_inputs", lambda tid, user, job_ids=None, limit=4: _launch_inputs(env))
    with tenancy.use(tenant()):
        t = T("Run these ads at £50/day for 5 days")
        r = AM.t_meta_launch(t, "s1", {}, OWNER)
        assert r["status"] == "awaiting_approval" and env["fake"].requests == []      # nothing created or spent before the tap
        card = t.cards("meta_preview")[0]; a = card["action"]
        assert card["can_approve"] and a["summary"]["daily_txt"] == "£50/day" and a["summary"]["max_total_txt"] == "£250" and a["summary"]["end_txt"]
        assert all("path" not in c for c in a["spec"]["creatives"])
        assert "PRACTICE" in " ".join(t.said) and "Nothing has been created or spent" in " ".join(t.said)
        done = meta_ads.decide(a["id"], "approved", OWNER)
        assert done["status"] == "done" and done["result"]["campaign_id"]
        # coach can prepare but not approve
        t2 = T("launch these ads"); AM.t_meta_launch(t2, "s2", {}, COACH)
        assert t2.cards("meta_preview")[0]["can_approve"] is False
        with pytest.raises(PermissionError): meta_ads.decide(t2.cards("meta_preview")[0]["action"]["id"], "approved", COACH)

def test_launch_without_creatives_or_link_is_a_fix_card(env, monkeypatch):
    monkeypatch.setattr(AM, "creative_inputs", lambda tid, user, job_ids=None, limit=4: [])
    with tenancy.use(tenant()):
        t = T("launch these ads"); r = AM.t_meta_launch(t, "s", {}, OWNER)
    assert r["status"] == "needs_fix" and t.cards("meta_preview")[0]["action"]["id"] is None and env["fake"].requests == []
    assert any("Make me ads and run them" in i for e in t.events if e.get("t") == "suggest" for i in e["items"])

def test_student_blocked(env):
    with tenancy.use(tenant()):
        t = T("launch these ads"); r = AM.t_meta_launch(t, "s", {}, STUDENT)
    assert r["status"] == "not_allowed"

def _live_campaign(env, monkeypatch, q=(0.95, 0.05)):
    monkeypatch.setattr(AM, "creative_inputs", lambda tid, user, job_ids=None, limit=4: _launch_inputs(env))
    real_build = meta_ads.build_spec
    def build(*a, **k):
        s = real_build(*a, **k); s["_practice_q"] = list(q); return s
    monkeypatch.setattr(meta_ads, "build_spec", build)
    t = T("Run these ads at £50/day for 10 days"); AM.t_meta_launch(t, "s", {}, OWNER)
    a = t.cards("meta_preview")[0]["action"]; meta_ads.decide(a["id"], "approved", OWNER)
    env["clock"]["t"] += meta_graph.SIM_SECS_PER_DAY * 4
    return a

def test_perf_pause_scale_daily(env, monkeypatch):
    with tenancy.use(tenant()):
        _live_campaign(env, monkeypatch)
        t = T("how are my ads doing"); r = AM.t_meta_perf(t, "p", {}, OWNER)
        p = t.cards("meta_perf")[0]["perf"]
        assert r["rows"] == 2 and {x["verdict"] for x in p["rows"]} >= {"winner", "loser"}, [x["verdict"] for x in p["rows"]]
        t = T("pause the losers"); r = AM.t_meta_pause(t, "x", {}, OWNER)
        assert r["paused"] == 1 and "Nothing has changed in Meta yet" in t.said[0]
        pa = t.cards("meta_preview")[0]["action"]; assert pa["kind"] == "pause" and pa["status"] == "awaiting"
        meta_ads.decide(pa["id"], "approved", OWNER)
        n0 = len(env["fake"].requests)
        t = T("scale the winner by 50%"); r = AM.t_meta_scale(t, "y", {}, OWNER)
        assert r["status"] == "awaiting_approval" and "caps it at 20%" in t.said[0]
        assert not [q for q in env["fake"].requests[n0:] if q["method"] == "POST"]   # no budget write before approval
        a = t.cards("meta_preview")[0]["action"]; assert a["kind"] == "scale"
        meta_ads.decide(a["id"], "approved", OWNER)
        t = T("scale the winner"); r = AM.t_meta_scale(t, "z", {}, OWNER)
        assert r["status"] == "nothing" and "20%" in t.said[0]                      # once per 24h
        t = T("Run my daily Meta ads check"); r = AM.t_meta_daily(t, "d", {}, OWNER)
        assert r["rows"] == 2 and t.said[0].startswith("Daily check")

def test_pause_everything(env, monkeypatch):
    with tenancy.use(tenant()):
        _live_campaign(env, monkeypatch, q=(0.95, 0.95))
        t = T("pause all my ads"); r = AM.t_meta_pause(t, "x", {}, OWNER)
        assert r["paused"] == 2

def test_cap_and_schedule(env, monkeypatch):
    with tenancy.use(tenant()):
        t = T("set my auto-optimise cap to £100/day"); r = AM.t_meta_cap(t, "c", {}, OWNER)
        assert r.get("locked") and meta_ads.status()["auto_cap"] == 0 and "locked" in t.said[0]
        t = T("set my auto-optimise cap to £100/day"); AM.t_meta_cap(t, "c", {}, COACH)
        assert "Only the workspace owner" in t.said[0]
        t = T("turn auto-optimise off"); AM.t_meta_cap(t, "c", {}, OWNER)
        assert not meta_ads.status()["auto_cap"]
        t = T("Check my ads every day at 8am"); AM.t_meta_schedule(t, "s", {}, OWNER)
        from operator_ai import agent_schedules as AS
        sc = AS.get("boss", t.cards("schedule")[0]["schedule"]["id"]); assert sc["freq"] == "daily" and sc["prompt"] == "Run my daily Meta ads check" and sc["hour"] == 8
        assert route(sc["prompt"]) == "meta_daily"
        t = T("Check my ads every day"); AM.t_meta_schedule(t, "s", {}, OWNER)       # no duplicate
        from operator_ai import agent_schedules as AS
        assert len([s for s in AS.items("boss") if s.get("prompt") == "Run my daily Meta ads check"]) == 1

def test_connect_card_shows_setup_when_env_missing(env, monkeypatch):
    for k in ("OPERATOR_META_APP_ID", "OPERATOR_META_APP_SECRET"): monkeypatch.delenv(k, raising=False)
    with tenancy.use(tenant()):
        t = T("connect meta"); AM.t_meta_connect(t, "c", {}, OWNER)
    s = t.cards("meta_connect")[0]["status"]
    # L-07 corrected: a member workspace card says it in plain words, never an env name; the platform owner still gets the names
    assert not s["oauth_ready"] and s["setup_needed"] == ["Meta sign-in isn't set up on this platform yet."] and "OPERATOR_" not in json.dumps(s)
    assert "access_token" not in json.dumps(s)
    assert "OPERATOR_META_APP_ID" in meta_ads.status()["setup_needed"]

def test_creative_inputs_from_thread(env, monkeypatch):
    from operator_ai import threads
    with tenancy.use(tenant()):
        threads.init()
        root = Path(creatives.FILES); root.mkdir(parents=True, exist_ok=True)
        (root / "hfT1.png").write_bytes(b"\x89PNG " + os.urandom(16))
        job = {"id": "hfT1", "kind": "image", "status": "done", "file": "hfT1.png", "copy": {"headline": "Get booked out", "sub": "Free 20-min call", "cta": "Book a call"}}
        monkeypatch.setattr(creative_jobs, "get", lambda jid: job if jid == "hfT1" else None)
        db.x("INSERT INTO messages(thread_id, role, text, meta, created) VALUES(?,?,?,?,?)",
             (77, "assistant", "", json.dumps({"events": [{"t": "card", "kind": "creative", "job": {"id": "hfT1"}, "headline": "x"}]}), time.time()))
        out = AM.creative_inputs(77, OWNER)
    assert len(out) == 1 and out[0]["headline"] == "Get booked out" and out[0]["cta"] == "BOOK_NOW" and out[0]["path"].endswith("hfT1.png")

def test_make_and_run_chains_creative_then_launch(env, monkeypatch):
    made = []
    def fake_creative(turn, sid, c, user): made.append(c); return {"tool": "creative", "status": "done"}
    monkeypatch.setattr(agent, "t_creative", fake_creative)
    monkeypatch.setattr(AM, "creative_inputs", lambda tid, user, job_ids=None, limit=4: _launch_inputs(env, limit))
    with tenancy.use(tenant()):
        t = T("make me ads for my coaching offer and run them at £40/day"); r = AM.t_meta_make_run(t, "m", {}, OWNER)
    assert len(made) == 2 and "run them" not in made[0]["prompt"]
    assert r["status"] == "awaiting_approval" and t.cards("meta_preview")[0]["action"]["summary"]["daily_txt"] == "£40/day"
    assert env["fake"].requests == []

def test_copy_helpers_plural_and_rule_text():
    from operator_ai import meta_ads
    assert AM._res(1, "leads") == "1 lead" and AM._res(3, "leads") == "3 leads" and AM._res(0, "") == "0 results"
    assert meta_ads.kb_text(meta_ads.KB["judge"]).startswith("let an ad set spend") and "sop:" not in meta_ads.kb_text(meta_ads.KB["scale"])
