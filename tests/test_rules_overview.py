"""The rules overview may batch reads. Execution must still use current permissions."""
import pytest
from operator_ai import autonomy, connections, db, exec_hub as hub, office, settings, tenancy
from tests.test_api_exec import app, owner  # noqa: F401


def test_overview_matches_actual_modes_and_does_not_cross_workspaces(app, monkeypatch):
    _, first = owner(app)
    _, second = owner(app)
    aid = "stripe_pay"
    with tenancy.use(first):
        settings.put("ex_practice_" + aid, True)
        settings.put(autonomy.KEY, {**autonomy.DEFAULT, "standing": True, "channels": [aid]})
    for tid in [first, second, first]:
        with tenancy.use(tid):
            view = {r["id"]: r for r in office.rules_view()["rules"]}
            assert len(view) == len(hub.AREAS) > 10
            for key, row in view.items():
                assert row["mode"] == hub.mode(key)
                assert row["standing"] == hub.standing(key)["on"]
            assert view[aid]["standing"] is (tid == first)
            assert getattr(connections._CARD_READ, "ready", None) is None
    with tenancy.use(first):
        settings.put("ex_practice_" + aid, False)
        assert hub.mode(aid) != "practice"
        assert not hub.standing(aid)["on"]


def test_read_counts_and_missing_configuration_fail_closed(app, monkeypatch):
    _, tid = owner(app)
    with tenancy.use(tid):
        hub.load_areas()
        before = office.rules_view()
        calls, sql = [], []
        load, query = connections._load, db.q

        def count():
            calls.append(True)
            return load()

        def count_query(*a, **kw):
            sql.append(True)
            return query(*a, **kw)

        monkeypatch.setattr(connections, "_load", count)
        monkeypatch.setattr(db, "q", count_query)
        assert office.rules_view() == before
        assert len(calls) == 1
        assert len(sql) < len(before["rules"])

        def unavailable():
            raise ValueError("DEMO unavailable")

        monkeypatch.setattr(connections, "_load", unavailable)
        failed = office.rules_view()
        assert len(failed["rules"]) == len(before["rules"])
        assert all(x["mode"] == "setup" and not x["standing"] for x in failed["rules"])


@pytest.mark.parametrize("state", [True, False])
def test_reading_one_workspace_restores_the_surrounding_card_scope(app, state):
    _, first = owner(app)
    _, second = owner(app)
    with tenancy.use(first), connections.card_read():
        before = connections._CARD_READ.ready
        assert before[0] == first
        with tenancy.use(second):
            settings.put("ex_practice_stripe_pay", state)
            with connections.card_read():
                assert connections._CARD_READ.ready[0] == second
            assert hub.display_modes()["stripe_pay"] == hub.mode("stripe_pay")
        assert connections._CARD_READ.ready is before
    assert getattr(connections._CARD_READ, "ready", None) is None


def test_connections_batch_keeps_scope_and_reads_current_switches(app, monkeypatch):
    _, first = owner(app)
    _, second = owner(app)
    hub.load_areas()
    aid = "stripe_pay"
    cid = hub.AREAS[aid]["conn"]
    with tenancy.use(first):
        settings.put("ex_practice_" + aid, True)
        settings.put("ex_live_" + aid, False)
    calls = []
    query = db.q

    def track(*args, **kwargs):
        calls.append(True)
        return query(*args, **kwargs)

    monkeypatch.setattr(db, "q", track)
    for tid in (first, second, first):
        with tenancy.use(tid):
            calls.clear()
            cards = connections.status()
            assert len(calls) < 15
            assert getattr(connections._CARD_READ, "ready", None) is None
            areas = {row["id"]: row for card in cards for row in card["areas"]}
            assert len(areas) > 20
            assert areas[aid]["practice_on"] is (tid == first)
            assert areas[aid]["live_on"] is (tid == second)
            for key, row in areas.items():
                assert row["mode"] == hub.mode(key)
                assert row["live_on"] == hub.live_on(key)
                assert row["practice_on"] == hub.practice_on(key)
            single = connections.status(cid)
            assert len(single) == 1
            assert single[0]["areas"] == next(c["areas"] for c in cards if c["id"] == cid)
    with tenancy.use(first):
        settings.put("ex_practice_" + aid, False)
        assert not next(a for a in connections.status(cid)[0]["areas"] if a["id"] == aid)["practice_on"]
