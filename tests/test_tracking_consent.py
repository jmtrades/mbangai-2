"""Ad pixel gate (journey.tracking_decision on the real sender) and the lead inbox's honest status for a time the owner set.
DEMO data only; nothing here contacts Meta: the tests read the rendered <img> tags, they never load them."""
import re
import pytest
from fastapi.testclient import TestClient
from operator_ai import tenancy, sites, db, journey as J, vslfunnel as V
from tests.exec_fakes import tenant, OWNER
from tests.test_vslfunnel import _offline, _build   # noqa: F401  (autouse: offline, no AI, fixed public base)

@pytest.fixture(autouse=True)
def _preconfirmed(monkeypatch):   # these tests are about the built pages; the cost card / Go ahead step has its own tests (test_phase2_pause_resume)
    from operator_ai import paused_builds
    monkeypatch.setattr(paused_builds, "needs_confirm", lambda action: 0.0)


PX = "123456789012345"


def _live(n, publish=True):
    t = tenant()
    with tenancy.use(t):
        f, _ = _build(n); slug = f["slug"]
        V.settings_(slug, OWNER, {"pixel": PX, "booking_url": ""})
        if publish:
            m = sites._meta(slug); m["published"] = {"url": "https://example.test/demo"}; V._save(m)
    return t, slug

def _qualified(client, t, slug):
    """Walk the public application to a qualified lead; returns the lead's private token."""
    with tenancy.use(t): c = sites._meta(slug)["copy"]; qa = V._questions(c); ws = V.windows(c)[:1]
    r = client.post(f"/s/{slug}/submit", data={"_page": "apply", "name": "Demo Lead", "email": "demo.lead@example.com", "phone": ""}, follow_redirects=False)
    tok = re.search(r"[?&]t=([^&]+)", r.headers["location"]).group(1)
    for i, q in enumerate(qa[1:]):
        client.post(f"/s/{slug}/submit", data={"_page": "apply", "_step": str(i + 2), "t": tok, "a": q["opts"][0] if q.get("opts") else "I keep restarting diets"}, follow_redirects=False)
    client.post(f"/s/{slug}/submit", data={"_page": "book", "t": tok, "w": ws}, follow_redirects=False)
    return tok

def _lead(t, slug, tok):
    with tenancy.use(t): return V._lead(sites._meta(slug), tok)

def _tags(html): return re.findall(r"facebook\.com/tr\?id=\d+&amp;ev=(\w+)", html)


def test_no_tag_until_the_visitor_allows_it_and_both_answers_are_offered():
    client = TestClient(__import__("operator_ai.app", fromlist=["app"]).app)
    t, slug = _live(941)
    h = client.get(f"/s/{slug}/watch").text
    assert _tags(h) == [] and "It stays off unless you allow it" in h
    assert 'value="allow"' in h and 'value="decline"' in h
    r = client.post(f"/s/{slug}/tracking-consent", data={"choice": "allow", "next": f"/s/{slug}/watch"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/s/{slug}/watch" and "httponly" in r.headers["set-cookie"].lower()
    h = client.get(f"/s/{slug}/watch").text
    assert _tags(h) == ["PageView"] and "It stays off unless you allow it" not in h and "Turn off ad tracking" in h


def test_declining_or_revoking_keeps_every_tag_off():
    client = TestClient(__import__("operator_ai.app", fromlist=["app"]).app)
    t, slug = _live(942)
    client.post(f"/s/{slug}/tracking-consent", data={"choice": "decline"}, follow_redirects=False)
    h = client.get(f"/s/{slug}/watch").text
    assert _tags(h) == [] and "Allow ad tracking" in h and "It stays off unless you allow it" not in h
    client.post(f"/s/{slug}/tracking-consent", data={"choice": "allow"}, follow_redirects=False)
    assert _tags(client.get(f"/s/{slug}/watch").text) == ["PageView"]
    client.post(f"/s/{slug}/tracking-consent", data={"choice": "decline"}, follow_redirects=False)   # revoked
    assert _tags(client.get(f"/s/{slug}/watch").text) == []


def test_a_conversion_fires_once_and_only_after_opt_in():
    client = TestClient(__import__("operator_ai.app", fromlist=["app"]).app)
    t, slug = _live(943); tok = _qualified(client, t, slug)
    assert _tags(client.get(f"/s/{slug}/confirm?t={tok}").text) == []
    assert not _lead(t, slug, tok)["px"].get("lead")   # declining first must not burn the once-only event
    with tenancy.use(t): assert J.tracked() == []
    client.post(f"/s/{slug}/tracking-consent", data={"choice": "allow"}, follow_redirects=False)
    h = client.get(f"/s/{slug}/confirm?t={tok}").text
    assert _tags(h) == ["PageView", "Lead"]
    assert tok not in re.findall(r'src="(https://www\.facebook\.com[^"]+)"', h)[1]   # the private page token never goes to the ad platform
    assert "&amp;eid=" in h and _lead(t, slug, tok)["px"].get("lead")
    assert _tags(client.get(f"/s/{slug}/confirm?t={tok}").text) == ["PageView"]   # refresh
    with tenancy.use(t): assert [x["event"] for x in J.tracked()] == ["Lead"]


def test_replayed_event_with_lost_page_flag_is_refused_by_the_ledger():
    client = TestClient(__import__("operator_ai.app", fromlist=["app"]).app)
    t, slug = _live(944); client.post(f"/s/{slug}/tracking-consent", data={"choice": "allow"}, follow_redirects=False)
    tok = _qualified(client, t, slug)
    assert "Lead" in _tags(client.get(f"/s/{slug}/confirm?t={tok}").text)
    with tenancy.use(t): V._upd(tok, px={})   # the page flag is gone; the decision ledger still remembers this event id
    assert _tags(client.get(f"/s/{slug}/confirm?t={tok}").text) == ["PageView"]


def test_preview_download_and_wrong_account_send_nothing(monkeypatch):
    client = TestClient(__import__("operator_ai.app", fromlist=["app"]).app)
    t, slug = _live(945, publish=False)
    client.post(f"/s/{slug}/tracking-consent", data={"choice": "allow"}, follow_redirects=False)
    h = client.get(f"/s/{slug}/watch").text
    assert _tags(h) == [] and "It stays off unless you allow it" not in h   # a preview says nothing is sent to anyone
    with tenancy.use(t):
        m = {**sites._meta(slug), "published": {"url": "https://example.test/demo"}}
        assert V.tracked_events(m, {"download": True, "tracking_consent": True}, ["PageView"]) == ([], {})
        assert V.tracked_events(m, {"tracking_consent": True}, ["PageView"]) == (["PageView"], {})
        assert V.tracked_events(m, {"tracking_consent": None}, ["PageView"]) == ([], {})
        assert V.tracked_events(m, {"tracking_consent": "1"}, ["PageView"]) == ([], {})   # only a real True is consent
        from operator_ai import meta_ads
        monkeypatch.setattr(meta_ads, "_conn", lambda: {"pixel_id": "999999999999999"})
        assert V.tracked_events(m, {"tracking_consent": True}, ["PageView"]) == ([], {})   # the connected account's pixel differs: nothing fires


def test_unqualified_lead_never_reports_a_lead_even_if_asked():
    t, slug = _live(946)
    with tenancy.use(t):
        m = sites._meta(slug)
        for route in ("S", "H", ""):
            ctx = {"tracking_consent": True, "lead": {"token": "demo-token-" + route, "route": route}}
            assert V.tracked_events(m, ctx, ["Lead", "Schedule"]) == ([], {})


def test_consent_route_refuses_bad_input_and_open_redirects():
    client = TestClient(__import__("operator_ai.app", fromlist=["app"]).app)
    t, slug = _live(947)
    assert client.post(f"/s/{slug}/tracking-consent", data={"choice": "maybe"}, follow_redirects=False).status_code == 400
    for bad in ("https://evil.example/", "//evil.example/x", f"/s/{slug}//evil.example", "/api/auth/logout"):
        r = client.post(f"/s/{slug}/tracking-consent", data={"choice": "decline", "next": bad}, follow_redirects=False)
        assert r.headers["location"] == f"/s/{slug}/", bad


def test_owner_set_time_reads_time_arranged_never_booked():
    client = TestClient(__import__("operator_ai.app", fromlist=["app"]).app)
    t, slug = _live(948); tok = _qualified(client, t, slug)
    with tenancy.use(t):
        V.set_lead(slug, tok, OWNER, {"booked_at": "2031-03-04T15:00"})
        row = next(x for x in V.leads(slug, OWNER) if x["token"] == tok)
        assert row["status"] == V.OWNER_TIME_STATUS and row["booking"]["state"] == "owner_reported" and row["booking"]["booked"] is False
        # the dropdown cannot claim a calendar confirmation either
        V.set_lead(slug, tok, OWNER, {"status": "Booked"})
        assert next(x for x in V.leads(slug, OWNER) if x["token"] == tok)["status"] == V.OWNER_TIME_STATUS
        assert db.q("SELECT status FROM leads WHERE id=?", (V._lead(sites._meta(slug), tok)["lead_id"],), one=True)["status"] == V.OWNER_TIME_STATUS.lower()
        # an older row stored as Booked is SHOWN truthfully and is not rewritten
        V._upd(tok, status="Booked")
        assert next(x for x in V.leads(slug, OWNER) if x["token"] == tok)["status"] == V.OWNER_TIME_STATUS
        assert db.q("SELECT status FROM vsl_leads WHERE token=?", (tok,), one=True)["status"] == "Booked"
