"""The video A/B hook test on a LIVE workspace: targets the workspace's own selected ad account (never the practice one), nothing is sent
before the owner's tap, every object is created PAUSED and switched on only after the whole structure exists. Network is a MockTransport
(PracticeGraph posing as graph.facebook.com); no real Meta, no real token. Practice remains the default."""
import pytest
from operator_ai import tenancy, meta_ads, meta_graph, settings
from tests.test_meta_run_ads import env, tenant, go_live, posts, OWNER   # noqa: F401  (autouse fixture + helpers)

def video_creatives(env, n=3):
    return [{"kind": "video", "path": env["vid"], "thumb": env["img"], "headline": f"Hook {i}", "text": "See the free training.", "cta": "LEARN_MORE",
             "job": f"va:h{i}", "hook": i + 1, "hook_text": f"Hook {i}"} for i in range(n)]

def hook_test(env, n=3):
    spec = meta_ads.build_spec(OWNER, "run a hook test at £15/day for 7 days to https://acme.test/apply", video_creatives(env, n), {"business_name": "Acme"})
    return meta_ads.propose("launch", spec, meta_ads.summary(spec), OWNER)

def test_live_hook_test_targets_own_account_paused_until_approved(env):
    t = tenant(); go_live(t)
    with tenancy.use(t):
        a = hook_test(env)
        assert a["mode"] == "live" and a["status"] == "awaiting"
        assert posts(env["real"]) == [] and posts(env["fake"]) == []          # proposing sends nothing anywhere
        assert meta_ads.decide(a["id"], "approved", OWNER)["status"] == "done"
    ps = posts(env["real"])
    assert ps and all("act_111" in r["path"] or not r["path"].startswith("act_") for r in ps) and env["fake"].requests == []
    assert len(posts(env["real"], "act_111/advideos$")) >= 1
    creates = [r for r in ps if r["path"].endswith(("/campaigns", "/adsets", "/ads"))]
    assert creates and all((r.get("args") or {}).get("status") == "PAUSED" for r in creates)
    first_on = next(i for i, r in enumerate(ps) if (r.get("args") or {}).get("status") == "ACTIVE")
    assert all(i < first_on for i, r in enumerate(ps) if r in creates)        # switched on only after everything exists

def test_practice_is_default_and_never_touches_the_real_graph(env):
    with tenancy.use(tenant()):
        a = hook_test(env); assert a["mode"] == "practice"
        meta_ads.decide(a["id"], "approved", OWNER)
    assert env["real"].requests == [] and posts(env["fake"], "advideos")

def test_live_video_still_processing_stops_before_creating_anything(env, monkeypatch):
    t = tenant(); go_live(t)
    monkeypatch.setattr(meta_graph.Graph, "upload_video", lambda self, path, idem, wait=180: {"id": "v_slow", "ready": False})
    with tenancy.use(t):
        r = meta_ads.decide(hook_test(env)["id"], "approved", OWNER)
    assert r["status"] == "failed" and r["error"]["kind"] == "upload"
    assert not [x for x in posts(env["real"]) if x["path"].endswith(("/campaigns", "/adsets", "/ads"))]

def test_rejecting_sends_nothing(env):
    t = tenant(); go_live(t)
    with tenancy.use(t):
        assert meta_ads.decide(hook_test(env)["id"], "rejected", OWNER)["status"] == "rejected"
    assert posts(env["real"]) == []
