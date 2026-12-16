"""Video pipeline -> TikTok A/B hook test: one ad group per hook, always behind the owner's tap, practice by default; live needs public signed links."""
import time
import pytest
from operator_ai import tenancy, exec_hub as hub, video_ads as VA, oauth_connect
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401
from tests.test_exec_tiktok import CONN, _wire

ADS = [{"hook": i, "file": f"v{i}_9x16.mp4", "thumb": f"v{i}_9x16.jpg", "duration": 24.0, "ad_text": f"Demo hook {i}. See how it works.", "headline": "Book a call"} for i in (1, 2, 3)]
P = {"name": "Hook test · DEMO Coaching · 1 Nov 2026 · TikTok", "user": "owner", "pkg": "pk1", "ads": ADS, "per_adgroup": 20, "days": 7, "countries": ["GB"],
     "landing_url": "https://demo.example/offer", "display_name": "DEMO"}

def test_practice_waits_then_builds_one_adgroup_per_hook(net, monkeypatch):
    from operator_ai.areas import tiktok_ads as TT
    t = tenant()
    with tenancy.use(t):
        a = hub.propose("tiktok_ads", "hook_test", P, OWNER)
        assert a["status"] == "awaiting" and a["mode"] == "practice" and "3 ad groups" in a["summary"]["text"] and "most it can spend: 420" in a["summary"]["text"]
        d = hub.decide(a["id"], "approved", OWNER)
        assert d["status"] == "done" and len(d["result"]["adgroups"]) == 3, d
    assert net.calls == []
    v, c = TT._media_urls(type("H", (), {"mode": "practice"})(), P, ADS[0])   # labelled placeholders, never fetched
    assert v == "https://practice.invalid/pk1/v1_9x16.mp4" and c.endswith("v1_9x16.jpg")

def test_standing_permission_never_skips_the_tap(net):
    t = tenant()
    with tenancy.use(t):
        with pytest.raises(PermissionError): hub.set_standing("tiktok_ads", True, OWNER, daily_cap=10000)
        assert hub.propose("tiktok_ads", "hook_test", P, OWNER)["status"] == "awaiting"

def test_live_signed_links_disabled_until_all_exist(net, monkeypatch):
    _wire(net); monkeypatch.setattr(oauth_connect, "public_base", lambda r=None: "https://ops.demo.example")
    monkeypatch.setattr(VA, "file", lambda u, p, n: "/tmp/x")
    t = tenant("tiktok_ads", CONN, live=True)
    with tenancy.use(t):
        a = hub.propose("tiktok_ads", "hook_test", P, OWNER); assert a["status"] == "awaiting" and net.calls == []
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"]["confirmed"] is True, d
    paths = [c["url"].split("/v1.3/")[1] for c in net.calls]
    assert paths[-1] == "campaign/get/" and net.calls[-1]["method"] == "GET" and all(c["method"] == "POST" for c in net.calls[:-1])   # Phase H: one read-back (from _wire) after the writes
    paths = paths[:-1]
    assert paths[0] == "campaign/create/" and paths.count("adgroup/create/") == 3 and paths.count("ad/create/") == 3 and paths[-2:] == ["adgroup/status/update/", "campaign/status/update/"]
    creates = [c["json"] for c in net.calls if c["url"].endswith(("campaign/create/", "adgroup/create/"))]
    assert all(j["operation_status"] == "DISABLE" for j in creates)
    urls = [c["json"]["video_url"] for c in net.calls if c["url"].endswith("file/video/ad/upload/")]
    assert all(u.startswith("https://ops.demo.example/api/assistant/agent/video_ads/pub/") for u in urls)
    tok, name = urls[0].split("/pub/")[1].split("/")
    d = VA.check_link(tok); assert d and d["n"] == name == "v1_9x16.mp4" and d["p"] == "pk1"

def test_live_without_public_address_creates_nothing(net, monkeypatch):
    _wire(net); monkeypatch.setattr(oauth_connect, "public_base", lambda r=None: "http://127.0.0.1:8879")
    t = tenant("tiktok_ads", CONN, live=True)
    with tenancy.use(t):
        d = hub.decide(hub.propose("tiktok_ads", "hook_test", P, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "failed" and d["error"]["kind"] == "setup" and "public https link" in d["error"]["message"] and net.calls == []

def test_link_tamper_and_expiry(monkeypatch):
    monkeypatch.setattr(oauth_connect, "public_base", lambda r=None: "https://ops.demo.example")
    monkeypatch.setattr(VA, "file", lambda u, p, n: "/tmp/x")
    u = VA.sign_link("owner", "pk1", "v1_9x16.mp4"); tok = u.split("/pub/")[1].split("/")[0]
    assert VA.check_link(tok)
    assert VA.check_link(tok[:-1] + ("0" if tok[-1] != "0" else "1")) is None
    assert VA.check_link(tok, now=time.time() + VA.LINK_TTL + 5) is None

def test_validation():
    from operator_ai.areas import tiktok_ads as TT
    assert len(TT.validate_hook_test({**P, "ads": ADS[:1], "per_adgroup": 5, "landing_url": "http://x"})) == 3
    assert TT.validate_hook_test({**P, "ads": [{**ADS[0], "duration": 75}, ADS[1]]})
