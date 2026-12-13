"""t943u: Google OAuth verification. The Privacy Policy's Google user data section (scopes read from the code, Limited Use affirmation,
no AI training, deletion and revocation), the pre-consent notice every Google connect passes through (and that it can't be used as an open
redirect), and connect-time checks that work with the narrow scopes (freeBusy instead of calendars.get, userinfo instead of Gmail getProfile)."""
import os
import urllib.parse

import pytest
from fastapi.testclient import TestClient

from operator_ai import api_oauth as AO
from operator_ai import app as A
from operator_ai import db, legal
from operator_ai import oauth_connect as oc
from tests.exec_fakes import net  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401

LIMITED_USE = ("MBang AI's use and transfer to any other app of information received from Google APIs will adhere to the")


@pytest.fixture
def c(monkeypatch):
    monkeypatch.setattr(legal, "_env", lambda k, d="": os.environ.get(k, d))
    with db.use(db.DB): db.init()
    return TestClient(A.app)


def test_privacy_has_google_user_data_section_matching_the_code(c):
    t = c.get("/privacy").text
    assert "id='google-user-data'" in t and LIMITED_USE in t and "including the Limited Use requirements" in t
    assert "https://developers.google.com/terms/api-services-user-data-policy" in t and "myaccount.google.com/connections" in t
    assert "never used to create, train or improve any general AI or machine-learning model" in t
    for aid, sc in oc.GOOGLE_SCOPES.items():   # every scope the code requests is disclosed, by its short name
        for x in sc: assert x.rsplit("/", 1)[-1] in t, (aid, x)
    assert "<a href='#google-user-data'>" in t


def test_narrow_claims_only_when_the_narrow_scope_is_in_use(monkeypatch):
    G = oc.G
    monkeypatch.setitem(oc.GOOGLE_SCOPES, "email_send", [G + "gmail.send"]); monkeypatch.setitem(oc.GOOGLE_SCOPES, "sheets", [G + "drive.file"])
    rows = {r[0]: r for r in legal.google_areas()}
    assert "cannot read, search, label or delete" in rows["email_send"][3] and "only open files it created" in rows["sheets"][3]
    monkeypatch.setitem(oc.GOOGLE_SCOPES, "email_send", [G + "gmail.send", G + "gmail.metadata"]); monkeypatch.setitem(oc.GOOGLE_SCOPES, "sheets", [G + "spreadsheets"])
    rows = {r[0]: r for r in legal.google_areas()}
    assert "cannot read" not in rows["email_send"][3] and "only open files it created" not in rows["sheets"][3]


def test_terms_and_deletion_point_to_google_section(c):
    assert "/privacy#google-user-data" in c.get("/terms").text
    d = c.get("/data-deletion").text
    assert "Remove MBang AI from your Google account" in d and "myaccount.google.com/connections" in d


def test_google_connect_goes_through_the_notice_first(app, net, monkeypatch):
    monkeypatch.setenv(oc.GOOGLE_SENSITIVE_ENV, "1")
    for k, v in {"OPERATOR_GOOGLE_CLIENT_ID": "gid", "OPERATOR_GOOGLE_CLIENT_SECRET": "gsec", "OPERATOR_PUBLIC_URL": "https://pub.example.test"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(oc, "_secret_file", dict)
    from operator_ai import exec_hub
    monkeypatch.setattr(exec_hub, "_is_member", lambda: False)
    cl, _ = owner(app)
    r = cl.post("/api/oauth/google/start", json={"area": "booking"}); assert r.status_code == 200, r.text
    n = urllib.parse.urlsplit(r.json()["url"]); assert n.path == AO.NOTICE_PATH
    go = dict(urllib.parse.parse_qsl(n.query))["go"]; assert go.startswith(AO.GOOGLE_AUTH_PREFIX)
    p = cl.get(n.path + "?" + n.query); assert p.status_code == 200
    assert "Continue to Google" in p.text and "Limited Use" in p.text and "never used to train AI models" in p.text
    assert "calendar.freebusy" in p.text and "/privacy#google-user-data" in p.text and p.headers["cache-control"] == "no-store"
    # never an open redirect: another app's client id, an unknown state, or a non-Google URL are refused
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(go).query))
    bad_client = AO.GOOGLE_AUTH_PREFIX + urllib.parse.urlencode({**q, "client_id": "evil"})
    bad_state = AO.GOOGLE_AUTH_PREFIX + urllib.parse.urlencode({**q, "state": "nope"})
    for g in (bad_client, bad_state, "https://evil.example/o/oauth2/v2/auth?x=1"):
        assert cl.get(AO.NOTICE_PATH, params={"area": "booking", "go": g}).status_code == 400, g
    assert cl.get(AO.NOTICE_PATH, params={"area": "signin", "go": go}).status_code == 404


def test_connect_checks_work_with_narrow_scopes(monkeypatch):
    from operator_ai.areas import booking, email_send
    calls = []
    class H:
        mode = "live"
        def __init__(self, *a): pass
        def req(self, method, url, **kw):
            calls.append((method, url))
            if "token" in url: return {"access_token": "at"}
            if url.endswith("/freeBusy"): return {"calendars": {"primary": {"busy": []}}}
            if "userinfo" in url: return {"email": "Coach@Example.com"}
            raise AssertionError(url)
    monkeypatch.setattr(booking.hub, "Http", H); monkeypatch.setattr(email_send.hub, "Http", H)
    ok, msg = booking._t({"refresh_token": "r", "client_id": "c", "client_secret": "s"}); assert ok and "availability" in msg
    ok, msg = email_send._t_email({"provider": "gmail", "from_email": "coach@example.com", "refresh_token": "r"}); assert ok, msg
    assert not any("/calendars/primary" == u[-18:] or "users/me/profile" in u for _, u in calls)


def test_send_only_gmail_skips_the_reply_scan(monkeypatch):
    from operator_ai.areas import email_send
    monkeypatch.setattr(email_send.connections, "identity", lambda aid: {"scopes_granted": [oc.G + "gmail.send", "openid", "email"]})
    assert email_send._gmail_can_read() is False
    monkeypatch.setattr(email_send.connections, "identity", lambda aid: {"scopes_granted": [oc.G + "gmail.send", oc.G + "gmail.metadata"]})
    assert email_send._gmail_can_read() is True
    monkeypatch.setattr(email_send.connections, "identity", lambda aid: {})   # pasted refresh token: scan as before
    assert email_send._gmail_can_read() is True


def test_booking_asks_for_owned_events_only():
    assert oc.GOOGLE_SCOPES["booking"] == [oc.G + "calendar.events.owned", oc.G + "calendar.freebusy"]
    allg = {x.rsplit("/", 1)[-1] for v in oc.GOOGLE_SCOPES.values() for x in v}
    assert allg == {"adwords", "calendar.events.owned", "calendar.freebusy", "drive.file", "gmail.send"}


def test_gmail_send_carries_https_one_click_unsubscribe(monkeypatch):
    import base64, email
    from operator_ai.areas import email_send
    from operator_ai import member_sender as MS
    monkeypatch.setattr(MS, "unsub_url", lambda to: "https://mbangai.com/api/public/unsubscribe?t=TOKEN1234567890abcd")
    c = {"provider": "gmail", "from_email": "coach@example.com", "from_name": "Coach", "postal_address": "1 St"}
    f = email_send.footer(c, {}, "lead@example.com")
    assert "Unsubscribe: https://mbangai.com/api/public/unsubscribe?t=" in f and "Reply 'unsubscribe'" not in f
    sent = {}
    class H:
        calls = []
        def req(self, method, url, **kw):
            if "token" in url: return {"access_token": "at"}
            sent["raw"] = kw["json_body"]["raw"]; return {"id": "g1"}
    monkeypatch.setattr(email_send, "_gmail_headers", lambda h, c: {})
    assert email_send.send_one(H(), c, "live", "lead@example.com", "Hi", "Body" + f) == "g1"
    m = email.message_from_bytes(base64.urlsafe_b64decode(sent["raw"]))
    unsub = " ".join(m["List-Unsubscribe"].split())   # the mail library folds a long header onto the next line
    assert unsub.startswith("<https://mbangai.com/api/public/unsubscribe?t=") and m["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    assert "Reply 'unsubscribe'" in email_send.footer({**c, "provider": "smtp"}, {}, "lead@example.com")   # SMTP/SendGrid unchanged


def test_unsubscribe_link_adds_to_the_workspace_do_not_email_list(monkeypatch):
    from operator_ai import member_sender as MS
    from operator_ai.areas import email_send
    with db.use(db.DB):
        db.init(); tok = MS.unsub_token("lead@example.com")
        assert MS.apply_unsubscribe(tok)
        assert "lead@example.com" in email_send.suppressed()


def test_sheets_has_no_existing_spreadsheet_field():
    from operator_ai import connections
    from operator_ai.areas import sheets  # noqa: F401
    assert "spreadsheet_id" not in [f["id"] for f in connections.CONN["sheets"]["fields"]]


def test_owner_only_switch_never_opens_google_for_members(monkeypatch):
    from operator_ai import exec_hub
    monkeypatch.setenv(oc.GOOGLE_SENSITIVE_ENV, "owner")
    monkeypatch.setattr(exec_hub, "_is_member", lambda: False)
    assert oc.google_sensitive_on() and not oc.google_rolling_out("booking")
    monkeypatch.setattr(exec_hub, "_is_member", lambda: True)
    assert not oc.google_sensitive_on() and oc.google_rolling_out("booking")
    monkeypatch.setenv(oc.GOOGLE_SENSITIVE_ENV, "")
    monkeypatch.setattr(exec_hub, "_is_member", lambda: False)
    assert not oc.google_sensitive_on()
