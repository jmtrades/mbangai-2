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
# 16 Dec 2026: "airtable" left this list and "close" joined it. Checked against the providers' own pages (links in
# docs/connectors/PHASE_H.md): Airtable has no revoke endpoint at all (the address written from memory on 15 Dec does not
# exist), and Close does have one. Airtable is asserted on its own below.
REVOKING = ["pipedrive", "kit", "close", "notion", "calendly", "discord", "asana", "klaviyo", "whop", "canva", "dropbox"]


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
    # 16 Dec 2026: was pipedrive, kit, airtable, notion. Airtable's address did not exist (see REVOKING); Close's documented one is here.
    want = {"pipedrive": "https://oauth.pipedrive.com/oauth/revoke", "kit": "https://api.kit.com/v4/oauth/revoke",
            "close": "https://api.close.com/oauth2/revoke/", "notion": "https://api.notion.com/v1/oauth/revoke"}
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


# ------------------------------------------------------------------ 16 Dec 2026: revoke calls checked against the providers' documents
def test_airtable_is_never_called_and_never_said_to_be_revoked(net):  # noqa: F811
    t, cid, _ = _signed_in("airtable"); del net.calls[:]; net.routes.clear(); net.on("POST", "", Resp(200, {}))
    with tenancy.use(t): said = oc.revoke(cid)
    assert net.calls == [] and "no revoke API" in said and "remove the app" in said and "revoked at" not in said


def test_kit_revoke_is_a_form_with_the_client_secret(net):  # noqa: F811
    t, cid, _ = _signed_in("kit"); del net.calls[:]; net.routes.clear(); net.on("POST", "https://api.kit.com/v4/oauth/revoke", Resp(200, {}))
    with tenancy.use(t): assert oc.revoke(cid) == "revoked at " + oc.PROV["kit"]["label"]
    c = net.calls[-1]
    assert not c["json"] and c["data"]["token"] == RT and c["data"]["token_type_hint"] == "refresh_token"
    assert c["data"]["client_id"] == ENV[oc.PROV["kit"]["env"][0]] and c["data"]["client_secret"] == ENV[oc.PROV["kit"]["env"][1]]


def test_close_revoke_is_a_form_with_the_refresh_token(net):  # noqa: F811
    t, cid, _ = _signed_in("close"); del net.calls[:]; net.routes.clear(); net.on("POST", "https://api.close.com/oauth2/revoke/", Resp(200, {}))
    with tenancy.use(t): assert oc.revoke(cid) == "revoked at " + oc.PROV["close"]["label"]
    c = net.calls[-1]
    assert not c["json"] and c["data"]["token"] == RT and c["data"]["client_secret"] == ENV[oc.PROV["close"]["env"][1]]


def test_notion_revoke_carries_the_version_header(net, monkeypatch):  # noqa: F811
    t, cid, _ = _signed_in("notion"); del net.calls[:]; net.routes.clear(); net.on("POST", "https://api.notion.com/v1/oauth/revoke", Resp(200, {}))
    with tenancy.use(t): assert oc.revoke(cid).startswith("revoked at ")
    assert (net.calls[-1]["headers"] or {}).get("Notion-Version") == oc.NOTION_VERSION_DEFAULT
    monkeypatch.setenv("OPERATOR_NOTION_VERSION", "2026-12-01"); del net.calls[:]
    with tenancy.use(t): oc.revoke(cid)
    assert net.calls[-1]["headers"]["Notion-Version"] == "2026-12-01"


@pytest.mark.parametrize("p,yes,no", [
    ("slack", {"ok": True, "revoked": True}, {"ok": False, "error": "invalid_auth"}),
    ("slack", {"ok": True, "revoked": True}, {"ok": True, "revoked": False}),
    ("tiktok", {"code": 0, "message": "OK"}, {"code": 40105, "message": "Access token is incorrect or has been revoked."}),
])
def test_a_200_whose_body_says_no_is_not_called_revoked(net, p, yes, no):  # noqa: F811
    """Slack and TikTok for Business answer HTTP 200 whether or not the revoke happened; the body decides."""
    cid, field = {"slack": ("notify", "token"), "tiktok": ("tiktok_ads", "access_token")}[p]   # where each sign-in keeps its token
    t = tenant(); lab = oc.PROV[p]["label"]
    with tenancy.use(t):
        connections.save(cid, {field: TOK}, "test"); oc._meta(cid, provider=p, account="DEMO account")
        net.routes.clear(); net.on("POST", "", Resp(200, yes))
        assert oc.revoke(cid) == f"revoked at {lab}"
        sent = net.calls[-1]["headers"]
        assert sent.get("Authorization") == f"Bearer {TOK}" if p == "slack" else sent.get("Access-Token") == TOK
        net.routes.clear(); net.on("POST", "", Resp(200, no))
        said = oc.revoke(cid)
        assert "didn't confirm" in said and "revoked at" not in said
        net.routes.clear(); net.on("POST", "", Resp(200, None))
        assert "didn't confirm" in oc.revoke(cid)


def test_airtable_disconnect_wipes_vault_and_records_provider_limit(net):
    from operator_ai import db
    t, cid, field = _signed_in("airtable")
    with tenancy.use(t):
        assert connections.get(cid, field) and oc.oauth_meta(cid).get("refresh_token")
        assert "no revoke API" in oc.revoke(cid)
        connections.clear(cid, "DEMO")
        assert not connections.has(cid) and not connections.get(cid) and not oc.oauth_meta(cid)
        assert not connections.identity(cid) and connections.last_test(cid) is None
        assert connections.connection_state(cid) == "revoked"
        row = db.q("SELECT detail FROM audit WHERE action='oauth_local_disconnect' AND target='connection:airtable'", one=True)
        assert "revoke not supported by provider" in row["detail"]
        assert "https://airtable.com/developers/web/api/oauth-reference" in row["detail"]
        assert not net.calls and TOK not in row["detail"] and RT not in row["detail"]
