"""P6 step 6: the engine wired into sites.build behind OPERATOR_FUNNEL_ENGINE=1 (acceptance #8, #14, #15)."""
import json
import pytest
from tests.test_parity_v3 import client
from operator_ai import sites

OWNER = {"username": "owner", "role": "owner"}


@pytest.fixture
def engine(monkeypatch):
    monkeypatch.setenv("OPERATOR_FUNNEL_ENGINE", "1")
    monkeypatch.delenv("OPERATOR_META_AD_LIBRARY_TOKEN", raising=False)


def test_engine_off_by_default(monkeypatch):
    monkeypatch.delenv("OPERATOR_FUNNEL_ENGINE", raising=False)
    s = sites.build("webinar", OWNER, "# Webinar\n- one\n", "Classic", ask="build me a webinar funnel for Thursday 7pm")
    assert "engine" not in sites._meta(s["slug"])


def test_engine_build_serve_register_and_publish_rules(engine):
    client("owner")
    s = sites.build("webinar", OWNER, "# Webinar\n- agency owners\n", "Engine funnel", ask="build me a webinar funnel for Thursday 7pm")
    m = sites._meta(s["slug"])
    assert m["engine"]["ref_id"] == "R-001" and m["pages"] == ["register", "confirm"]
    assert "house" in m["engine"]["sources"]["used"] and m["engine"]["todos"]
    pub = client(None)
    r = pub.get(f"/s/{s['slug']}/register")
    assert r.status_code == 200 and "data-register" in r.text and "script-src" in r.headers["content-security-policy"]
    assert "facebook.com/ads/library" not in r.text
    conf = pub.get(f"/s/{s['slug']}/confirm").text
    assert "CompleteRegistration" not in conf and "'Lead'" not in conf
    # server-side registration: bad email / no consent refused, good one accepted and recorded
    bad = pub.post(f"/s/{s['slug']}/engine-register", content=json.dumps({"email": "nope", "consent": "1"}))
    assert bad.status_code == 400 and not bad.json()["ok"]
    nocon = pub.post(f"/s/{s['slug']}/engine-register", content=json.dumps({"email": "a@example.com"}))
    assert nocon.status_code == 400
    ok = pub.post(f"/s/{s['slug']}/engine-register", content=json.dumps({"first_name": "A", "email": "a@example.com", "consent": "1"}))
    assert ok.status_code == 200 and ok.json() == {"ok": True, "next": f"/s/{s['slug']}/confirm"}
    assert sites._count(s["slug"]) == 1
    # publishing: only through the owner's own call (the approval card path), and blocked while the gate hasn't passed
    m = sites._meta(s["slug"])
    m["engine"]["publishable"] = False; m["engine"]["gate"]["failed"] = ["truth"]
    (sites._dir(s["slug"]) / "site.json").write_text(json.dumps(m))
    with pytest.raises(sites.NeedsTap): sites.publish_hosted(s["slug"], OWNER, "https://example.test")   # audit 596 item 1: never outside the approved card
    with pytest.raises(ValueError, match="quality check"): sites.pre_publish_check(s["slug"], OWNER)      # so no card is even made for it
    with sites.gate_open(s["slug"]):                                                                       # and the approved card itself is refused too
        with pytest.raises(ValueError, match="quality check"): sites.publish_hosted(s["slug"], OWNER, "https://example.test")
    assert not sites._meta(s["slug"]).get("published")


def test_engine_demo_cannot_publish(engine, monkeypatch):
    s = sites.build("webinar", OWNER, "# Webinar\n", "Demo engine", ask="build me a webinar funnel for Thursday 7pm")
    m = sites._meta(s["slug"]); m["engine"]["demo"] = True
    (sites._dir(s["slug"]) / "site.json").write_text(json.dumps(m))
    with pytest.raises(ValueError, match="demo"): sites.pre_publish_check(s["slug"], OWNER)               # audit 596 item 1: refused before a card is made
    with sites.gate_open(s["slug"]):                                                                       # and inside the approved card
        with pytest.raises(ValueError, match="demo"): sites.publish_hosted(s["slug"], OWNER, "https://example.test")
    assert not sites._meta(s["slug"]).get("published")


def test_engine_failure_falls_back_to_classic(engine, monkeypatch):
    from operator_ai.funnel_engine import engine as EN
    monkeypatch.setattr(EN, "build", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    s = sites.build("webinar", OWNER, "# Webinar\n", "Fallback", ask="build me a webinar funnel for Thursday 7pm")
    m = sites._meta(s["slug"])
    assert "engine" not in m and m["pages"][0] == "register"


def test_engine_site_and_assets_are_tenant_isolated(engine, tmp_path):
    """P8 isolation: a client workspace can't read, publish or register against the owner's engine site metadata,
    and funnel_refs / AI assets resolve to different folders per workspace."""
    import uuid
    from fastapi import HTTPException
    from operator_ai import tenancy
    from operator_ai.agent_memory import scope_dir
    s = sites.build("webinar", OWNER, "# Webinar\n", "Owner engine", ask="build me a webinar funnel for Thursday 7pm")
    own_refs, own_assets = scope_dir("funnel_refs"), scope_dir("assets")
    t = f"fe{uuid.uuid4().hex[:8]}"; tenancy.provision(t, "Client Co", "client", owner_username="boss", owner_password="correct-horse-battery-1")
    with tenancy.use(t):
        with pytest.raises(HTTPException) as e: sites._own(s["slug"], {"username": "boss", "role": "owner"})
        assert e.value.status_code == 404
        with pytest.raises(HTTPException): sites.publish_hosted(s["slug"], {"username": "boss", "role": "owner"}, "https://x.test")
        assert scope_dir("funnel_refs") != own_refs and scope_dir("assets") != own_assets
        assert s["slug"] not in [x["slug"] for x in sites.mine({"username": "boss", "role": "owner"})]
