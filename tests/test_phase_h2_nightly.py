"""Phase H, part 2 (15 Dec 2026, evening): the nightly connector check.

Once a night, per workspace, every connected connector gets ONE read-only call. One that is not working is flagged: the workspace
owner gets one notice when it turns bad (never one a night), the platform owner gets one alert (cleared when it works again), and the
result is kept, names and states only, for the owner's health page. A provider that is merely busy is flagged only on the second
night running. Recorded provider answers; no network."""
import datetime as dt
import json
from zoneinfo import ZoneInfo

import pytest

from operator_ai import tenancy, connections, connector_health as ch, exec_hub as hub, ops_alerts
from tests.exec_fakes import net, tenant, Resp  # noqa: F401

DAY = 86400
OK = {"user": {"id": 7, "email": "demo@example.com", "username": "DEMO user"}}
GONE = Resp(401, {"err": "Token invalid", "ECODE": "OAUTH_025"})
BUSY = Resp(500, {"err": "Internal error"})


def _at(hour, day=15): return dt.datetime(2026, 12, day, hour, 30, tzinfo=ZoneInfo("Europe/London")).timestamp()
def _clickup(): return tenant("clickup", {"token": "cu_tok_demo_secret_value"}, live=True, area="clickup")


@pytest.fixture
def alerts(monkeypatch):
    sent, cleared = [], []
    monkeypatch.setattr(ops_alerts, "alert", lambda key, text, now=None: sent.append((key, text)) or {"sent": ["test"], "skipped": None})
    monkeypatch.setattr(ops_alerts, "clear", lambda key, now=None: cleared.append(key) or True)
    monkeypatch.delenv(ch.FLAG, raising=False)
    return sent, cleared


def test_it_never_runs_by_itself_off_the_hosted_server(net, alerts):  # noqa: F811
    with tenancy.use(_clickup()):
        assert ch.nightly(_at(3)) == 0 and not net.calls and ch.last_nightly()["day"] is None


def test_a_healthy_connection_is_checked_once_with_a_read_and_not_flagged(net, alerts):  # noqa: F811
    net.on("GET", "api.clickup.com/api/v2/user", OK)
    with tenancy.use(_clickup()):
        assert ch.nightly(_at(3), force=True) == 1
        r = ch.last_nightly()
        assert r["day"] == "2026-12-15" and r["checked"] == 1 and r["flagged"] == []
        assert ch.health("clickup")["state"] == "working"
    assert [c["method"] for c in net.calls] == ["GET"]
    assert alerts == ([], [])


def test_an_expired_login_is_flagged_once_and_cleared_when_it_works_again(net, alerts):  # noqa: F811
    sent, cleared = alerts
    net.on("GET", "api.clickup.com/api/v2/user", GONE)
    with tenancy.use(_clickup()):
        ch.nightly(_at(3), force=True)
        r = ch.last_nightly()
        assert [(f["id"], f["state"], f["fix"]) for f in r["flagged"]] == [("clickup", "needs_reconnect", "Reconnect")]
        n1 = [n for n in connections.notices("clickup") if n["by"] == "nightly-check"]
        assert len(n1) == 1 and "needs reconnecting" in n1[0]["text"].lower()
        assert len(sent) == 1 and sent[0][0].endswith(":clickup") and "ClickUp" in sent[0][1] and "Needs reconnecting" in sent[0][1]

        ch.nightly(_at(3, 16), force=True)   # the next night, still broken: no second notice to the member
        assert len([n for n in connections.notices("clickup") if n["by"] == "nightly-check"]) == 1
        assert ch.last_nightly()["day"] == "2026-12-16" and len(ch.last_nightly()["flagged"]) == 1

        net.routes.clear(); net.on("GET", "api.clickup.com/api/v2/user", OK)
        ch.nightly(_at(3, 17), force=True)
        assert ch.last_nightly()["flagged"] == [] and cleared and cleared[-1].endswith(":clickup")
    assert all(c["method"] == "GET" for c in net.calls)
    dump = json.dumps([sent, cleared]) + json.dumps(ch.last_nightly())
    assert "cu_tok_demo_secret_value" not in dump and "OAUTH_025" not in dump


def test_a_busy_provider_is_flagged_only_on_the_second_night(net, alerts):  # noqa: F811
    sent, _ = alerts
    net.on("GET", "api.clickup.com/api/v2/user", BUSY)
    with tenancy.use(_clickup()):
        ch.nightly(_at(3), force=True)
        assert ch.last_nightly()["flagged"] == [] and not sent
        assert not [n for n in connections.notices("clickup") if n["by"] == "nightly-check"]
        ch.nightly(_at(3, 16), force=True)
        assert [(f["id"], f["state"]) for f in ch.last_nightly()["flagged"]] == [("clickup", "provider_problem")] and len(sent) == 1
        assert ch.health("clickup")["state"] == "provider_problem"   # and never "needs reconnecting" for a provider that is only busy


def test_on_the_hosted_server_it_runs_once_a_night_in_the_night_window(net, alerts, monkeypatch):  # noqa: F811
    net.on("GET", "api.clickup.com/api/v2/user", OK)
    monkeypatch.setenv("RENDER", "1"); monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    with tenancy.use(_clickup()):
        assert ch.nightly(_at(12)) == 0 and not net.calls            # daytime: nothing
        assert ch.nightly(_at(3)) == 1                              # first tick in the window
        assert ch.nightly(_at(4)) == 0 and len(net.calls) == 1      # same night: not again
        assert ch.nightly(_at(3, 16)) == 1                          # the next night
        assert ch.nightly(_at(5, 17)) == 0                          # 05:30 is after the window


def test_the_switch_turns_it_off(net, alerts, monkeypatch):  # noqa: F811
    monkeypatch.setenv(ch.FLAG, "0")
    with tenancy.use(_clickup()):
        assert ch.nightly(_at(3), force=True) == 0 and not net.calls


def test_the_scheduler_tick_includes_the_nightly_check_and_a_member_sees_only_their_own(net, alerts):  # noqa: F811
    assert hub._health_nightly in hub.TICKS
    net.on("GET", "api.clickup.com/api/v2/user", GONE)
    a, b = _clickup(), _clickup()
    with tenancy.use(a): ch.nightly(_at(3), force=True)
    with tenancy.use(b):
        rows = ch.nightly_overview()
        assert len(rows) == 1 and rows[0]["flagged"] == [] and rows[0]["day"] is None
    with tenancy.use(a):
        rows = ch.nightly_overview()
        assert len(rows) == 1 and [f["id"] for f in rows[0]["flagged"]] == ["clickup"]
