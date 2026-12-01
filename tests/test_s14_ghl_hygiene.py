"""S14 [LOW] (sandbox wiring run, 1 Dec 2026): GoHighLevel API hygiene.

At 596beae5: LiveGHL.contacts used the deprecated GET /contacts/; tags were compared case-sensitively although GoHighLevel stores
them lowercased; the free-slots parser walked every key (including the non-date "traceId"); a booking sent startTime as "...Z" and
endTime as "...+00:00"; a contact was looked for by search straight after a write (search is eventually consistent)."""
import pytest
from operator_ai import db
from tests import sbx_kit as K
from tests.standins import ghl as SG


@pytest.fixture
def env(monkeypatch, standins):
    K.sandbox_env(monkeypatch); K.real_owner(); K.connect_ghl()
    yield standins


def _live():
    from operator_ai.adapters import ghl
    a = ghl.adapter(); assert a.mode == "live"; return a


def test_ghl_contacts_search_v2(env):
    g = env.ghl
    for i in range(130): g.add_contact(f"MBANG-TEST Bulk{i:03d}", "Paged", f"test+9{i:03d}@example.invalid")
    with db.use(db.DB):
        a = _live(); rows = a.contacts(limit=500)
        assert len(rows) == len(g.contacts) == 138                                           # every page was read
        hit = a.find_contact(email="test+9007@example.invalid"); assert hit and hit["firstName"] == "MBANG-TEST Bulk007"
        assert a.find_contact(email="nobody@example.invalid") is None
    posts = g.sent("POST", "/contacts/search")
    assert len(posts) >= 2 and all(p["json"]["locationId"] == K.SANDBOX_LOC and p["json"]["pageLimit"] == 100 for p in posts[:2])
    assert [p["json"]["page"] for p in posts[:2]] == [1, 2]
    assert [r for r in g.requests if r["method"] == "GET" and r["path"].rstrip("/") == "/contacts"] == []      # the deprecated list is never called


def test_ghl_tag_compare_case_insensitive(env):
    from operator_ai.adapters import ghl
    g = env.ghl
    assert ghl.tags_equal(["MBANG-TEST", "VIP"], ["vip", "mbang-test"]) and not ghl.tags_equal(["MBANG-TEST"], ["mbang"])
    assert ghl.has_tag(["mbang-test"], "MBANG-TEST") and not ghl.has_tag([], "MBANG-TEST")
    with db.use(db.DB):
        a = _live()
        c = a.create_contact("MBANG-TEST Tag", "Case", "test+60@example.invalid", tags=["MBANG-TEST"])
        back = a.get_contact(c["id"])                                                        # read back BY ID after the write, never by search
        assert back["tags"] == ["mbang-test"] and ghl.has_tag(back["tags"], "MBANG-TEST")
    assert g.sent("GET", f"/contacts/{c['id']}")


def test_free_slots_parse(env):
    g = env.ghl
    with db.use(db.DB):
        a = _live(); slots = a.free_slots(n=50, calendar_id=SG.CAL, days=7, lead_hours=0)
    want = [s for day in g.free_slot_starts().values() for s in day]
    assert [s["start"] for s in slots] == want                                               # "traceId" is not a day
    assert all(s["calendarId"] == SG.CAL and s["tz"] == "Europe/London" for s in slots)
    raw = g.get_free_slots({}, {}, SG.CAL)[1]; assert "traceId" in raw                      # the stand-in really sends the non-date key


def test_booking_times_use_one_iso_form(env):
    g = env.ghl
    with db.use(db.DB):
        a = _live()
        a.book(SG.CAL, g.jane, "2026-12-09T10:00:00Z", "2026-12-09T10:30:00+00:00", "MBANG-TEST iso", notify=False)
    b = g.bodies("POST", "/calendars/events/appointments")[-1]
    assert b["startTime"] == "2026-12-09T10:00:00+00:00" and b["endTime"] == "2026-12-09T10:30:00+00:00" and b["toNotify"] is False
