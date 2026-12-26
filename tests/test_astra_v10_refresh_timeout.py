"""A network failure on refresh says nothing about the validity of the grant."""
import secrets
import socket
import threading
import time

import pytest
import requests

from operator_ai import connections as conn, connector_health as health, oauth_connect as oc, tenancy
from tests.exec_fakes import net, Resp  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_oauth_connect import creds  # noqa: F401
from tests.test_connection_lifecycle import _connect_calendly, _route, _connectors_switched_visible  # noqa: F401

CID = "calendly"
ENDPOINT = "auth.calendly.com/oauth/token"


@pytest.fixture
def linked(app, net, creds):
    client, tid = owner(app)
    _connect_calendly(client, net)
    with tenancy.use(tid):
        assert conn.test(CID, "DEMO")["ok"]
        assert health.health(CID)["state"] == "working"
        yield net


def fail_on(monkeypatch, net, method, error):
    def request(verb, url, **options):
        if verb == method and "calendly.com/" in url:
            raise error("DEMO temporary failure")
        return net(verb, url, **options)
    monkeypatch.setattr(requests, "request", request)


@pytest.mark.parametrize("error", [requests.ReadTimeout, requests.ConnectTimeout,
                                   requests.ConnectionError, socket.gaierror])
def test_refresh_network(linked, monkeypatch, error):
    oc._meta(CID, expires_at=time.time() + 60)
    fail_on(monkeypatch, linked, "POST", error)
    conn.test(CID, "DEMO")
    status = health.health(CID)
    assert status["state"] == "provider_problem"
    assert status["fix"]["action"] == "test"
    assert conn.badge(CID)["state"] == "error"
    assert "reconnect" not in (status["text"] + conn.badge(CID)["text"]).lower()
    from operator_ai import exec_hub as hub
    monkeypatch.setitem(hub.AREAS, "DEMO-calendar", {"conn": CID, "label": "DEMO calendar"})
    assert health.on()
    assert health.preflight("DEMO-calendar") is None
    from operator_ai import turn_honesty
    assert turn_honesty._state(CID) == "unknown"
    assert conn.has(CID)
    monkeypatch.setattr(requests, "request", linked)
    _route(linked, "POST", ENDPOINT, {"access_token": secrets.token_urlsafe(18), "expires_in": 3600})
    health.sweep(now=time.time() + health.RETRY_S + 10, force=True)
    assert health.health(CID)["label"] == "Connected and working"
    assert conn.badge(CID)["state"] == "connected"


@pytest.mark.parametrize("code,expected", [(400, "revoked"), (500, "refresh_failed"), (503, "refresh_failed")])
def test_definitive_failure(linked, code, expected):
    _route(linked, "POST", ENDPOINT, Resp(code, {"error": "invalid_grant" if code == 400 else "server_error"}))
    oc._meta(CID, expires_at=time.time() + 60)
    conn.test(CID, "DEMO")
    assert conn._flag(CID) == expected
    if code == 400:
        assert any("connect" in n["text"].lower() for n in conn.notices(CID))
    else:
        assert conn.badge(CID)["state"] == "reconnect"


def test_read_timeout(linked, monkeypatch):
    fail_on(monkeypatch, linked, "GET", requests.ReadTimeout)
    conn.test(CID, "DEMO")
    assert health.health(CID)["state"] == "provider_problem"


def test_check_deadline(linked, monkeypatch):
    release = threading.Event()
    monkeypatch.setattr(conn, "TEST_DEADLINE_S", 0.05)
    monkeypatch.setitem(conn.CONN[CID], "test", lambda _: (release.wait(2), "DEMO"))
    try:
        conn.test(CID, "DEMO")
        assert health.health(CID)["state"] == "provider_problem"
    finally:
        release.set()
