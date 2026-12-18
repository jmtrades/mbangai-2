"""Phase H, part 2 (15 Dec 2026, evening): audit of stored sign-ins: storage and refresh. Recorded provider answers; no network.

  - storage: a saved token is never on disk in the clear, and a changed vault file is refused, not read;
  - refresh: for every provider with a refresh token, an expiring token is swapped for the new one without the member doing anything,
    and a sign-in the provider no longer accepts is marked once (one notice, no retry loop).
Disconnect is in tests/test_phase_h2_disconnect_audit.py."""
import json
import time

import pytest

from operator_ai import tenancy, connections, exec_hub as hub, oauth_connect as oc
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
        values = {field: TOK}
        if p == "leadconnector":
            values["location_id"] = "CUSTOMER_LOCATION"
        connections.save(cid, values, "test")
        oc._meta(cid, provider=p, refresh_token=RT, expires_at=time.time() + expires_in,
                 account=values.get("location_id", "DEMO account"))
    return t, cid, field


REFRESHING = sorted(p for p in oc.TOKEN_FIELD if _conn(p))


def test_the_audit_covers_the_providers_that_refresh():
    assert len(REFRESHING) >= 18 and {"calendly", "kit", "keap", "pipedrive", "salesforce", "whop", "discord"} <= set(REFRESHING)


# ------------------------------------------------------------------ storage
def test_a_saved_token_is_not_on_disk_in_the_clear_and_a_changed_file_is_refused(net):  # noqa: F811
    t, cid, _ = _signed_in("pipedrive")
    with tenancy.use(t):
        p = connections._path(); raw = p.read_bytes()
        assert raw.startswith(b"v2:") and TOK.encode() not in raw and RT.encode() not in raw and b"refresh_token" not in raw
        assert not any(TOK.encode() in f.read_bytes() or RT.encode() in f.read_bytes() for f in p.parent.iterdir() if f.is_file())
        p.write_bytes(raw[:-6] + (b"AAAAAA" if raw[-6:] != b"AAAAAA" else b"BBBBBB"))
        with pytest.raises(connections.VaultError): connections._load()
        p.write_bytes(raw); assert connections.get(cid)


# ------------------------------------------------------------------ refresh
@pytest.mark.parametrize("p", REFRESHING)
def test_an_expiring_token_is_swapped_for_the_new_one(net, p):  # noqa: F811
    t, cid, field = _signed_in(p, expires_in=60)
    net.on("POST", "", {"access_token": "tok_DEMO_new", "refresh_token": "rt_DEMO_new", "expires_in": 3600})
    with tenancy.use(t):
        gen = connections.generation(cid)
        out = oc.fresh(cid, connections.get(cid))
        assert out[field] == "tok_DEMO_new" and connections.get(cid, field) == "tok_DEMO_new"
        assert oc.oauth_meta(cid)["refresh_token"] == "rt_DEMO_new" and oc.oauth_meta(cid)["expires_at"] > time.time() + 3000
        assert connections.generation(cid) == gen            # the same sign-in: work already approved is not cancelled
        n = len(net.calls)
        assert oc.fresh(cid, connections.get(cid))[field] == "tok_DEMO_new" and len(net.calls) == n   # not refreshed again while it is good
    assert all(c["method"] == "POST" for c in net.calls) and len(net.calls) == 1


@pytest.mark.parametrize("p", REFRESHING)
def test_a_sign_in_the_provider_no_longer_accepts_is_marked_once(net, p):  # noqa: F811
    t, cid, field = _signed_in(p, expires_in=60)
    net.on("POST", "", Resp(400, {"error": "invalid_grant", "error_description": "Token has been expired or revoked."}))
    with tenancy.use(t):
        assert oc.fresh(cid, connections.get(cid))[field] == TOK      # never raises; the old value is handed back
        assert connections._flag(cid) == "revoked" and not connections.has(cid)   # nothing more runs on it until the member signs in again
        ns = connections.notices(cid)
        assert len(ns) == 1 and "again" in ns[0]["text"] and TOK not in json.dumps(ns) and RT not in json.dumps(ns)
        n = len(net.calls)
        for _ in range(3): oc.fresh(cid, connections.get(cid))
        assert len(net.calls) == n and len(connections.notices(cid)) == 1   # no retry loop, no second notice


def test_a_refresh_that_fails_for_another_reason_backs_off_instead_of_hammering(net):  # noqa: F811
    t, cid, field = _signed_in("pipedrive", expires_in=60)
    net.on("POST", "", Resp(503, {"error": "temporarily_unavailable"}))
    with tenancy.use(t):
        for _ in range(oc.REFRESH_MAX_ATTEMPTS + 4): oc.fresh(cid, connections.get(cid))
        assert len(net.calls) == oc.REFRESH_MAX_ATTEMPTS and connections._flag(cid) == "refresh_failed"
        net.routes.clear(); net.on("POST", "", {"access_token": "tok_DEMO_new", "expires_in": 3600})
        oc._meta(cid, refresh_block_until=time.time() - 1)             # the back-off has passed
        assert oc.fresh(cid, connections.get(cid))[field] == "tok_DEMO_new" and connections._flag(cid) is None


@pytest.mark.parametrize("location", [None, "UNEXPECTED_LOCATION"])
def test_crm_refresh_fails_closed_before_exchange_on_missing_or_mismatched_location(net, location):
    t, cid, field = _signed_in("leadconnector", expires_in=60)
    with tenancy.use(t):
        with connections.writing():
            v = connections._load()
            if location is None:
                del v[cid]["location_id"]
            else:
                v[cid]["location_id"] = location
            connections._save(v)
        oc.fresh(cid, connections.get(cid))
        assert not net.calls
        assert connections.get(cid, field) == TOK
        assert connections._flag(cid) == "revoked" and not connections.has(cid)
