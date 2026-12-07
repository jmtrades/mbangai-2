"""Sweep t981u, Connections page and OAuth. Offline. Each test fails on the code before the sweep.
- Figma, ClickFunnels and Square are Coming soon for members until the owner names them ready, whatever the live checks recorded.
- By default the Google platform client can only be asked for drive.file and gmail.send (plus sign-in identity).
- A sign-in that could not be renewed shows "Reconnect", not a stale "Connected"; Test refreshes the token first.
- The member-named domain checks never follow a redirect to a private address."""
import pathlib

import pytest

from operator_ai import connections, connector_states as CS, oauth_connect as oc

ROOT = pathlib.Path(__file__).resolve().parents[1]
THREE = ("figma", "clickfunnels", "square")


@pytest.fixture
def defaults(monkeypatch):
    monkeypatch.delenv("OPERATOR_PROVIDERS_READY", raising=False)
    monkeypatch.delenv("OPERATOR_GOOGLE_AREAS", raising=False)


@pytest.mark.parametrize("p", THREE)
@pytest.mark.parametrize("row", [None, {"state": "ok"}, {"state": "probe_ok"}])
def test_three_rejected_providers_are_gated_whatever_the_live_check_says(defaults, monkeypatch, p, row):
    monkeypatch.setattr(CS, "_row", lambda q: row)
    assert CS.start_blocked(p) is True
    monkeypatch.setenv("OPERATOR_PROVIDERS_READY", p)          # the owner confirms it: open again
    assert CS.start_blocked(p) is False


@pytest.mark.parametrize("p", THREE)
def test_member_card_says_coming_soon_and_owner_card_says_setup(defaults, monkeypatch, p):
    monkeypatch.setattr(CS, "_row", lambda q: {"state": "ok"})
    for n in oc._envn(p): monkeypatch.setenv(n, "TEST-" + n)
    from operator_ai import exec_hub as hub
    hub.load_areas()                                           # area cards register on first load
    cid = next(c for c in list(connections.CONN) if (connections._wiring(c) or (None, None))[0] == p)
    aid = connections._wiring(cid)[1]
    monkeypatch.setattr(connections, "has", lambda c: False)
    member = connections.connect_info(cid, (p, aid), member=True)
    assert member["available"] is False and member["status_text"] == CS.COMING_SOON
    assert "OPERATOR_" not in str(member)                      # no env names for a member
    owner = connections.connect_info(cid, (p, aid), member=False)
    assert owner["available"] is False and owner["status_text"].startswith("Setup needed")


@pytest.mark.parametrize("p", THREE)
def test_member_start_is_refused_not_sent_to_the_provider(defaults, monkeypatch, p):
    from fastapi import HTTPException
    from operator_ai import api_oauth as AO, exec_hub as hub
    for n in oc._envn(p): monkeypatch.setenv(n, "TEST-" + n)
    monkeypatch.setattr(CS, "_row", lambda q: {"state": "ok"})
    monkeypatch.setattr(AO, "_owner", lambda u: None)
    monkeypatch.setattr(hub, "_is_member", lambda: True)
    monkeypatch.setattr(AO, "_start_inner", lambda *a, **k: pytest.fail("a member reached the provider start"))
    with pytest.raises(HTTPException) as e: AO._start(p, "", None, {"username": "m"})
    assert e.value.status_code == 404 and e.value.detail["kind"] == "not_offered"


def test_chat_card_agrees_with_the_connections_page(defaults, monkeypatch):
    monkeypatch.setattr(CS, "_row", lambda q: {"state": "ok"})
    for p in THREE:
        for n in oc._envn(p): monkeypatch.setenv(n, "TEST-" + n)
    from operator_ai import exec_hub as hub
    hub.load_areas()
    cids = [cid for cid in list(connections.CONN) if (connections._wiring(cid) or (None, None))[0] in THREE]
    assert len(cids) >= 3
    for cid in cids:
        mv = CS.member_view(cid, v={})
        assert mv["status"] == "coming_soon" and mv["label"] == CS.COMING_SOON, (cid, mv)


G = "https://www.googleapis.com/auth/"


def test_google_default_only_drive_file_and_gmail_send_can_be_requested(defaults, monkeypatch):
    monkeypatch.setenv(oc.GOOGLE_SENSITIVE_ENV, "1")           # even with the sensitive switch on
    startable = [aid for aid in oc.GOOGLE_SCOPES if not oc.google_rolling_out(aid)]
    assert sorted(startable) == ["email_send", "sheets"]
    asked = {s for aid in startable for s in oc.requested_scopes(aid)}
    assert asked == {G + "drive.file", G + "gmail.send", "openid", "email"}
    for aid in ("booking", "google_ads"):
        with pytest.raises(oc.OAuthError) as e: oc.start("google", aid, "boss")
        assert e.value.kind == "rolling_out"
        info = connections.connect_info(oc.AREA_CONN.get(aid, aid), ("google", aid), member=True)
        assert info["available"] is False and info.get("rolling_out") is True


def test_google_areas_env_is_an_allow_list_of_known_areas(defaults, monkeypatch):
    monkeypatch.setenv(oc.GOOGLE_SENSITIVE_ENV, "1")
    monkeypatch.setenv(oc.GOOGLE_AREAS_ENV, "sheets, booking, not-an-area")
    assert oc.google_areas_on() == {"sheets", "booking"}
    assert not oc.google_rolling_out("booking") and oc.google_rolling_out("email_send") and oc.google_rolling_out("google_ads")
    monkeypatch.delenv(oc.GOOGLE_SENSITIVE_ENV)                # switch off: nothing starts, as before
    assert all(oc.google_rolling_out(a) for a in oc.GOOGLE_SCOPES)


def test_google_never_asks_for_previously_granted_scopes_or_a_restricted_one():
    assert "include_granted_scopes" not in oc.PROV["google"]["extra"]
    restricted = ("gmail.readonly", "gmail.modify", "gmail.compose", "gmail.metadata", "mail.google.com", "drive.readonly", "auth/drive\"")
    flat = str(oc.GOOGLE_SCOPES)
    assert not any(r in flat for r in restricted)
    assert "OPERATOR_GOOGLE_AREAS" in (ROOT / "docs/ENV_VARS.md").read_text(encoding="utf-8")


def test_expired_sign_in_shows_reconnect(monkeypatch):
    monkeypatch.setattr(connections, "has", lambda cid: True)
    monkeypatch.setattr(connections, "_flag", lambda cid, v=None: "refresh_failed")
    b = connections.badge("calendly", have={"token": "x"}, tested={"ok": True, "ts": 1})
    assert b["state"] == "reconnect" and "reconnect" in b["text"].lower() and b["tone"] == "warn"
    monkeypatch.setattr(connections, "_flag", lambda cid, v=None: None)
    assert connections.badge("calendly", have={"token": "x"}, tested={"ok": True, "ts": 1})["state"] == "connected"
    src = (ROOT / "web/src/components/connections.tsx").read_text(encoding="utf-8")
    assert 'b.state === "reconnect"' in src and "conn-reconnect-" in src


def test_connection_test_refreshes_the_token_first(monkeypatch):
    seen = {}
    monkeypatch.setattr(connections, "has", lambda cid: True)
    monkeypatch.setattr(connections, "get", lambda cid: {"token": "old"})
    monkeypatch.setattr(oc, "fresh", lambda cid, vals: {"token": "new"})
    monkeypatch.setitem(connections.CONN["calendly"], "test", lambda vals: (seen.update(vals), (True, "ok"))[1])
    monkeypatch.setattr(connections, "_load", lambda: {}); monkeypatch.setattr(connections, "_save", lambda v: None)
    monkeypatch.setattr(connections.db, "audit", lambda *a, **k: None, raising=False)
    try: connections.test("calendly", "boss")
    except Exception: pass                                     # the bookkeeping after the call is not what this test is about
    assert seen == {"token": "new"}


class _R:
    def __init__(self, status, loc=None): self.status_code, self.headers = status, ({"location": loc} if loc else {})


def test_domain_https_check_rechecks_every_redirect_hop(monkeypatch):
    from operator_ai import custom_domains as CD, browser_service as BS
    guarded, fetched = [], []

    def guard(url, resolve=True):
        guarded.append(url)
        if "127.0.0.1" in url or "169.254." in url: raise BS.BrowseError("private")
    monkeypatch.setattr(BS, "guard_url", guard)
    import httpx
    hops = {"https://shop.example/": _R(302, "http://169.254.169.254/latest/meta-data/"), "http://169.254.169.254/latest/meta-data/": _R(200)}
    monkeypatch.setattr(httpx, "get", lambda url, **k: (fetched.append(url), hops[url])[1])
    assert CD._https_ok("shop.example") is False
    assert fetched == ["https://shop.example/"]               # the internal address was never requested
    assert guarded == ["https://shop.example/", "http://169.254.169.254/latest/meta-data/"]
    hops = {"https://shop.example/": _R(301, "https://www.shop.example/"), "https://www.shop.example/": _R(200)}
    fetched.clear()
    assert CD._https_ok("shop.example") is True and fetched == ["https://shop.example/", "https://www.shop.example/"]


def test_forward_domain_check_is_guarded(monkeypatch):
    src = (ROOT / "operator_ai/domains.py").read_text(encoding="utf-8")
    i = src.index('browser_service.guard_url(f"http://{d}/")'); j = src.index('(client or httpx).get(f"http://{d}/"')
    assert 0 < i < j
