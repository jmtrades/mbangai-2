"""S5 [HIGH] (sandbox wiring run, 1 Dec 2026): follow-ups read GoHighLevel contacts and opportunities.

At 596beae5, with GoHighLevel live and 8 contacts in it, the follow-up goal ended "incomplete" with no drafts and chat said
"no open leads on record ... connect your CRM": lead_followups.open_leads() / sweep() only read the in-app leads table."""
import datetime as dt
import pytest
from operator_ai import db
from tests import sbx_kit as K


@pytest.fixture
def env(monkeypatch, standins):
    K.sandbox_env(monkeypatch); K.real_owner(); K.connect_ghl()
    g = standins.ghl
    with db.use(db.DB): db.x("DELETE FROM queue WHERE meta LIKE '%crm_contact_id%'")   # each test starts with no follow-up waiting (the stand-in reuses its ids)
    g.contacts.clear(); g.opps.clear(); g.appts.clear(); g.conversations.clear()
    g.el = [g.add_contact(f"MBANG-TEST El{i}", "Igible", f"test+1{i}@example.invalid", tags=["MBANG-TEST"], added_days_ago=20) for i in range(3)]
    g.dnd = [g.add_contact(f"MBANG-TEST Dn{i}", "Disturb", f"test+2{i}@example.invalid", dnd=True, added_days_ago=20) for i in range(2)]
    g.booked = g.add_contact("MBANG-TEST Bo", "Oked", "test+30@example.invalid", added_days_ago=20)
    g.add_appt(g.booked, dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=2))
    g.add_opp(g.el[0], K.SG.STG_NEW); g.add_opp(g.booked, K.SG.STG_BOOKED)
    yield standins


def test_followups_read_crm_contacts(env):
    from operator_ai import lead_followups as LF
    g = env.ghl
    with db.use(db.DB):
        assert len(LF.open_leads()) == 6                                   # the CRM's contacts, not the (empty) in-app leads table
        r = LF.sweep(owner="sbx-owner")
        assert r["source"] == "GoHighLevel (MBang AI Sandbox)"
        assert r["checked"] == 6 and r["drafted"] == 3, r
        assert r["skipped"] == {"do_not_disturb": 2, "booked": 1}, r["skipped"]
        assert sorted(x["name"] for x in r["skipped_list"] if x["code"] == "do_not_disturb") == ["MBANG-TEST Dn0 Disturb", "MBANG-TEST Dn1 Disturb"]
        rows = db.q("SELECT * FROM queue WHERE id IN (%s) ORDER BY id" % ",".join("?" * len(r["queue_ids"])), r["queue_ids"])
        assert sorted(q["recipient"] for q in rows) == [f"MBANG-TEST El{i} Igible <test+1{i}@example.invalid>" for i in range(3)]   # the real contact, never a placeholder
        assert all(q["status"] in ("pending", "blocked_guardrail") for q in rows)
        assert all("[" not in q["recipient"] and "{" not in q["recipient"] for q in rows)
        again = LF.sweep(owner="sbx-owner")
        assert again["drafted"] == 0 and again["skipped"].get("followup_waiting") == 3      # a second sweep never doubles up
    # reads only: nothing was sent, enrolled, tagged or booked
    assert g.sent("POST", "/conversations/messages") == [] and g.enrolments == [] and g.sent("POST", "/tags") == []
    assert g.sent("POST", "/calendars/events/appointments") == []
    assert g.sent("POST", "/contacts/search") and g.sent("GET", "/opportunities/search") and g.sent("GET", "/calendars/events")


def test_last_contact_is_the_last_outbound_message_not_date_added(env):
    from operator_ai import lead_followups as LF
    g = env.ghl
    now = dt.datetime.now(dt.timezone.utc)
    g.conversations[g.el[0]] = [{"direction": "outbound", "dateAdded": (now - dt.timedelta(hours=5)).isoformat(timespec="seconds")}]        # we wrote 5 hours ago
    g.conversations[g.el[1]] = [{"direction": "outbound", "dateAdded": (now - dt.timedelta(days=15)).isoformat(timespec="seconds")},
                                {"direction": "inbound", "dateAdded": (now - dt.timedelta(hours=2)).isoformat(timespec="seconds")}]         # THEY wrote 2 hours ago; our last was 15 days ago
    fresh = g.add_contact("MBANG-TEST Fr", "Esh", "test+40@example.invalid", added_days_ago=0)                                              # added today, nothing sent yet
    with db.use(db.DB):
        r = LF.sweep(owner="sbx-owner")
    by = {x["name"]: x["code"] for x in r["skipped_list"]}
    assert by.get("MBANG-TEST El0 Igible") == "recent_contact"
    assert by.get("MBANG-TEST Fr Esh") == "never_contacted" and fresh
    assert "MBANG-TEST El1 Igible" not in by and r["drafted"] == 2                         # El1 and El2 are drafted


def test_example_contacts_are_skipped_unless_the_owner_opts_in(env):
    from operator_ai import lead_followups as LF, settings
    g = env.ghl
    g.add_contact("Ava", "Brooks (Example)", "ava@example-real-looking.test", example=True, added_days_ago=40)
    with db.use(db.DB):
        r = LF.sweep(owner="sbx-owner")
        assert r["skipped"].get("example_contact") == 1 and r["drafted"] == 3
        assert not db.q("SELECT 1 FROM queue WHERE recipient LIKE '%ava@example-real-looking.test%'")
        settings.put("followups_include_examples", True, "sbx-owner")
        r2 = LF.sweep(owner="sbx-owner")
        assert r2["drafted"] == 1 and db.q("SELECT 1 FROM queue WHERE recipient LIKE '%ava@example-real-looking.test%'")
        settings.put("followups_include_examples", False, "sbx-owner")
