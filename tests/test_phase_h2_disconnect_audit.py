"""Phase H, part 2 (15 Dec 2026, evening): audit of stored sign-ins: disconnect. Recorded provider answers; no network.

  - disconnect: nothing of the sign-in is left behind (values, refresh token, identity, test result, nightly flag), and "revoked at the
    provider" is only said when the provider answered yes.
Storage and refresh are in tests/test_phase_h2_storage_refresh.py."""
import json
import time

import pytest

from operator_ai import tenancy, connections, connector_health as ch, exec_hub as hub, oauth_connect as oc
from tests.exec_fakes import net, tenant, Resp  # noqa: F401
from tests.test_oauth_connect import ENV

TOK, RT = "tok_DEMO_plain_0123456789", "rt_DEMO_plain_0123456789"
hub.load_areas()   # the connection table is filled in by the area files


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setattr(oc, "_secret_file", lambda: {})
    for k, v in ENV.items(): monkeypatch.setenv(k, v)


def _conn(p):
    """(connection id, token field) for a provider, or None when its sign-in feeds several connections (covered by its own tests)."""
    cid, field = oc.TOKEN_FIELD[p]
    cid = cid or p
    return (cid, field) if cid in connections.CONN else None


def _signed_in(p, expires_in=3600):
    cid, field = _conn(p)
    t = tenant()
    with tenancy.use(t):
        connections.save(cid, {field: TOK}, "test")
        oc._meta(cid, provider=p, refresh_token=RT, expires_at=time.time() + expires_in, account="DEMO account")
    return t, cid, field


REFRESHING = sorted(p for p in oc.TOKEN_FIELD if _conn(p))
REVOKING = ["pipedrive", "kit", "airtable", "notion", "calendly", "discord", "asana", "klaviyo", "whop", "canva", "dropbox"]


# ------------------------------------------------------------------ disconnect
def test_disconnect_leaves_nothing_of_the_sign_in_behind(net):  # noqa: F811
    t, cid, field = _signed_in("pipedrive")
    with tenancy.use(t):
        connections.save(cid, {"api_domain": "https://demo.pipedrive.com"}, "test", bump=False)
        connections.set_identity(cid, "pipedrive", "DEMO account", True, by="test")
        v = connections._load(); v.setdefault("_tests", {})[cid] = {"ok": False, "ts": time.time(), "gen": connections.generation(cid), "health": "needs_reconnect", "message": "x"}
        v[ch.NIGHT_KEY] = {"day": "2026-12-15", "at": time.time(), "checked": 1, "flags": {cid: "needs_reconnect"}}; connections._save(v)
        assert [f["id"] for f in ch.last_nightly()["flagged"]] == [cid]
        gen = connections.generation(cid)

        connections.clear(cid, "boss")

        assert not connections.has(cid) and not connections.get(cid)
        assert oc.oauth_meta(cid) == {} and connections.identity(cid) == {} and connections.last_test(cid) is None
        assert connections._flag(cid) == "revoked" and connections.generation(cid) == gen + 1   # work approved before it stops, not runs
        left = json.dumps(connections._load())
        assert TOK not in left and RT not in left and "demo.pipedrive.com" not in left
        assert ch.last_nightly()["flagged"] == []                                               # a removed connection is not still flagged
        with pytest.raises(oc.OAuthError): oc.check_generation(cid, gen)


@pytest.mark.parametrize("p", REVOKING)
def test_revoked_is_only_said_when_the_provider_said_yes(net, p):  # noqa: F811
    t, cid, _ = _signed_in(p)
    lab = oc.PROV[p]["label"]
    with tenancy.use(t):
        net.on("POST", "", Resp(200, {}))
        assert oc.revoke(cid) == f"revoked at {lab}" and len(net.calls) == 1
        net.routes.clear(); del net.calls[:]
        net.on("POST", "", Resp(400, {"error": "invalid_request"}))
        said = oc.revoke(cid)
        assert "didn't confirm" in said and lab in said and "revoked at" not in said
        assert TOK not in said and RT not in said


def test_the_four_added_revokes_send_the_token_to_the_providers_own_address(net):  # noqa: F811
    want = {"pipedrive": "https://oauth.pipedrive.com/oauth/revoke", "kit": "https://api.kit.com/v4/oauth/revoke",
            "airtable": "https://airtable.com/oauth2/v1/revoke", "notion": "https://api.notion.com/v1/oauth/revoke"}
    for p, url in want.items():
        t, cid, _ = _signed_in(p); del net.calls[:]; net.routes.clear(); net.on("POST", url, Resp(200, {}))
        with tenancy.use(t): assert oc.revoke(cid).startswith("revoked at ")
        c = net.calls[-1]; sent = json.dumps([c["json"], c["data"]])
        assert c["url"] == url and (RT in sent or TOK in sent)


def test_every_provider_gives_a_plain_answer_on_disconnect(net):  # noqa: F811
    net.on("POST", "", Resp(200, {})); net.on("DELETE", "", Resp(204, None))
    for p in REFRESHING:
        t, cid, _ = _signed_in(p)
        with tenancy.use(t):
            said = oc.revoke(cid)
            assert isinstance(said, str) and said and TOK not in said and RT not in said
            assert said.startswith(("revoked at ", "kept ", "cleared here")) or "remove the app" in said, (p, said)


def test_a_provider_that_cannot_be_reached_is_not_called_revoked(net, monkeypatch):  # noqa: F811
    import requests
    t, cid, _ = _signed_in("pipedrive")
    def boom(*a, **k): raise requests.ConnectionError("no route")
    monkeypatch.setattr(requests, "request", boom)
    with tenancy.use(t):
        said = oc.revoke(cid)
        assert said.startswith("revoke failed") and "remove the app" in said
