"""Webinar registration is the one conversion a webinar page may report (CompleteRegistration, registration objective), through the same
consent / publication / bound-pixel / once-per-event gate as the funnel pixel. DEMO data; nothing contacts Meta (tags are read, never loaded)."""
import re, pytest
from fastapi.testclient import TestClient
from operator_ai import tenancy, sites, journey as J, webinarrun as W, vslfunnel as V, llm
from tests.exec_fakes import tenant, OWNER
from tests.test_webinarrun import _build, _offline   # noqa: F401  (autouse offline fixture)

@pytest.fixture(autouse=True)
def _preconfirmed(monkeypatch):   # these tests are about the built pages; the cost card / Go ahead step has its own tests (test_phase2_pause_resume)
    from operator_ai import paused_builds
    monkeypatch.setattr(paused_builds, "needs_confirm", lambda action: 0.0)


PX = "123456789012345"

@pytest.fixture(scope="module")
def client():
    from operator_ai.app import app
    return TestClient(app)

def _tags(h): return re.findall(r"facebook\.com/tr\?id=\d+&amp;ev=(\w+)", h)

def _live_webinar():
    t = tenant()
    with tenancy.use(t):
        w, _ = _build(971); slug = w["slug"]
        m = W.load(slug); m["copy"]["pixel"] = PX; m["published"] = {"url": "https://example.test/demo"}; W._save(m)
    return t, slug

def test_registered_page_reports_registration_once_only_after_opt_in(client):
    t, slug = _live_webinar()
    r = client.post(f"/s/{slug}/submit", data={"_page": "register", "name": "Demo Registrant", "email": "demo.reg@example.com"}, follow_redirects=False)
    loc = r.headers["location"]; assert "registered" in loc
    assert _tags(client.get(loc).text) == []                                    # no choice yet: nothing fires, nothing is burned
    with tenancy.use(t): assert J.tracked() == []
    client.post(f"/s/{slug}/tracking-consent", data={"choice": "allow", "next": loc}, follow_redirects=False)
    h = client.get(loc).text
    assert _tags(h) == ["PageView", "CompleteRegistration"] and "&amp;eid=" in h
    assert re.search(r"[?&]r=([^&]+)", loc).group(1) not in "".join(re.findall(r'src="(https://www\.facebook\.com[^"]+)"', h))   # the registrant's token stays private
    with tenancy.use(t):
        ev = J.tracked(); assert [x["event"] for x in ev] == ["CompleteRegistration"] and ev[0]["objective"] == "registration" and ev[0]["subject"].startswith("webr:")
    assert _tags(client.get(loc).text) == ["PageView"]                           # refresh: once per registration
    assert _tags(client.get(f"/s/{slug}/register").text) == ["PageView"]         # the registration page itself is not a conversion
    client.post(f"/s/{slug}/tracking-consent", data={"choice": "decline"}, follow_redirects=False)
    assert _tags(client.get(loc).text) == []                                     # revoked: every tag off

def test_registration_never_fires_on_a_call_objective_or_an_unpublished_event(client):
    t, slug = _live_webinar()
    with tenancy.use(t):
        m = W.load(slug)
        assert V.tracked_events(m, {"tracking_consent": True, "reg": {"token": "demo-tok"}}, ["Lead", "Schedule"]) == ([], {})   # a registrant is not a qualified lead
        m["published"] = None
        assert V.tracked_events(m, {"tracking_consent": True, "reg": {"token": "demo-tok"}}, ["PageView", "CompleteRegistration"]) == ([], {})
