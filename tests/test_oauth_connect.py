"""One-click OAuth connect for every executor area, as a fresh buyer workspace owner. Fake network only: each provider's
authorize URL is checked against its documented parameters, the token exchange against its documented request, and the vault fields
against what the areas use. State is single-use, user-bound and expires; refresh and revoke work; missing app credentials -> setup card."""
import json, time, urllib.parse
import pytest
from operator_ai import tenancy, connections, oauth_connect as oc
from tests.exec_fakes import net  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401

BASE = "https://pub.example.test"
ENV = {"OPERATOR_GOOGLE_CLIENT_ID": "gid", "OPERATOR_GOOGLE_CLIENT_SECRET": "gsec", "OPERATOR_TIKTOK_APP_ID": "tid", "OPERATOR_TIKTOK_APP_SECRET": "tsec",
       "OPERATOR_STRIPE_CONNECT_CLIENT_ID": "ca_1", "OPERATOR_STRIPE_PLATFORM_SECRET_KEY": "sk_plat", "OPERATOR_NETLIFY_CLIENT_ID": "nid",
       "OPERATOR_NETLIFY_CLIENT_SECRET": "nsec", "OPERATOR_CALENDLY_CLIENT_ID": "cid", "OPERATOR_CALENDLY_CLIENT_SECRET": "csec",
       "OPERATOR_GHL_CLIENT_ID": "hid", "OPERATOR_GHL_CLIENT_SECRET": "hsec", "OPERATOR_SLACK_CLIENT_ID": "sid", "OPERATOR_SLACK_CLIENT_SECRET": "ssec",
       "OPERATOR_MICROSOFT_CLIENT_ID": "mid", "OPERATOR_MICROSOFT_CLIENT_SECRET": "msec",
       "OPERATOR_NOTION_CLIENT_ID": "nocid", "OPERATOR_NOTION_CLIENT_SECRET": "nosec",
       "OPERATOR_AIRTABLE_CLIENT_ID": "atid", "OPERATOR_AIRTABLE_CLIENT_SECRET": "atsec",
       "OPERATOR_CLICKUP_CLIENT_ID": "cuid", "OPERATOR_CLICKUP_CLIENT_SECRET": "cusec",
       "OPERATOR_ASANA_CLIENT_ID": "asid", "OPERATOR_ASANA_CLIENT_SECRET": "assec",
       "OPERATOR_DROPBOX_APP_KEY": "dbid", "OPERATOR_DROPBOX_APP_SECRET": "dbsec",
       "OPERATOR_MONDAY_CLIENT_ID": "moid", "OPERATOR_MONDAY_CLIENT_SECRET": "mosec",
       "OPERATOR_MAILCHIMP_CLIENT_ID": "mcid", "OPERATOR_MAILCHIMP_CLIENT_SECRET": "mcsec",
       "OPERATOR_KLAVIYO_CLIENT_ID": "klid", "OPERATOR_KLAVIYO_CLIENT_SECRET": "klsec",
       "OPERATOR_TYPEFORM_CLIENT_ID": "tfid", "OPERATOR_TYPEFORM_CLIENT_SECRET": "tfsec",
       "OPERATOR_KIT_CLIENT_ID": "kitid", "OPERATOR_KIT_CLIENT_SECRET": "kitsec",
       "OPERATOR_CLOSE_CLIENT_ID": "clid", "OPERATOR_CLOSE_CLIENT_SECRET": "clsec",
       "OPERATOR_SALESFORCE_CONSUMER_KEY": "sfkey", "OPERATOR_SALESFORCE_CONSUMER_SECRET": "sfsec",
       "OPERATOR_PIPEDRIVE_CLIENT_ID": "pdid", "OPERATOR_PIPEDRIVE_CLIENT_SECRET": "pdsec",
       "OPERATOR_KEAP_CLIENT_ID": "kpid", "OPERATOR_KEAP_CLIENT_SECRET": "kpsec",
       "OPERATOR_CLICKFUNNELS_CLIENT_ID": "cfid", "OPERATOR_CLICKFUNNELS_CLIENT_SECRET": "cfsec",
       "OPERATOR_DISCORD_CLIENT_ID": "dcid", "OPERATOR_DISCORD_CLIENT_SECRET": "dcsec", "OPERATOR_DISCORD_BOT_TOKEN": "dcbot",   # Phase H: Discord is only offered with its bot token
       "OPERATOR_PINTEREST_APP_ID": "pnid", "OPERATOR_PINTEREST_APP_SECRET": "pnsec",
       "OPERATOR_LINKEDIN_CLIENT_ID": "liid", "OPERATOR_LINKEDIN_CLIENT_SECRET": "lisec",
       "OPERATOR_PAYPAL_CLIENT_ID": "ppid", "OPERATOR_PAYPAL_CLIENT_SECRET": "ppsec",
       "OPERATOR_SQUARE_SANDBOX_APP_ID": "sqsbid", "OPERATOR_SQUARE_SANDBOX_SECRET": "sqsbsec", "OPERATOR_SQUARE_PROD_APP_ID": "sqprid", "OPERATOR_SQUARE_PROD_SECRET": "sqprsec",
       "OPERATOR_WHOP_CLIENT_ID": "app_whopid", "OPERATOR_WHOP_CLIENT_SECRET": "whsec",
       "OPERATOR_QUICKBOOKS_CLIENT_ID": "qbid", "OPERATOR_QUICKBOOKS_CLIENT_SECRET": "qbsec",
       "OPERATOR_XERO_CLIENT_ID": "xeid", "OPERATOR_XERO_CLIENT_SECRET": "xesec",
       "OPERATOR_CANVA_CLIENT_ID": "cvid", "OPERATOR_CANVA_CLIENT_SECRET": "cvsec",
       "OPERATOR_VIMEO_CLIENT_ID": "vmid", "OPERATOR_VIMEO_CLIENT_SECRET": "vmsec",
       "OPERATOR_TIKTOK_SANDBOX_CLIENT_KEY": "ttsbkey", "OPERATOR_TIKTOK_SANDBOX_CLIENT_SECRET": "ttsbsec", "OPERATOR_TIKTOK_CONTENT_CLIENT_KEY": "ttprkey", "OPERATOR_TIKTOK_CONTENT_CLIENT_SECRET": "ttprsec",
       "OPERATOR_FIGMA_CLIENT_ID": "fgid", "OPERATOR_FIGMA_CLIENT_SECRET": "fgsec"}

@pytest.fixture(autouse=True)
def _platform_view(monkeypatch):
    """These tests check the platform's setup reporting (env names, redirect URIs). Phase 4 hides those from members' workspaces;
    that member view ("Coming soon") is tested in tests/test_phase4_connectors.py."""
    from operator_ai import exec_hub
    monkeypatch.setattr(exec_hub, "_is_member", lambda: False)

@pytest.fixture
def creds(monkeypatch):
    monkeypatch.setattr(oc, "_secret_file", lambda: {})
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", BASE)
    for k, v in ENV.items(): monkeypatch.setenv(k, v)

def _go(c, provider, area):
    r = c.post(f"/api/oauth/{provider}/start", json={"area": area}); assert r.status_code == 200, r.text
    url = r.json()["url"]
    if provider == "google":   # t943u: Google goes through MBang AI's own pre-consent notice first; its Continue button is Google's URL
        n = urllib.parse.urlsplit(url); assert n.path == "/api/oauth/google/notice", url
        page = c.get(n.path + "?" + n.query); assert page.status_code == 200 and "Continue to Google" in page.text, page.text[:200]
        url = dict(urllib.parse.parse_qsl(n.query))["go"]
    u = urllib.parse.urlsplit(url); q = dict(urllib.parse.parse_qsl(u.query))
    want = f"{BASE}/api/oauth/callback/{provider}" if provider in oc.LEGACY else oc.redirect_uri(provider)   # new providers: pretty URI
    assert q["redirect_uri"] == want and len(q["state"]) > 30
    return u, q

def _cb(c, provider, q, **extra):
    r = c.get(f"/api/oauth/callback/{provider}", params={"code": "CODE1", "state": q["state"], **extra}, follow_redirects=False)
    assert r.status_code == 303; return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(r.headers["location"]).query))

def test_google_all_four_areas(app, net, creds):
    c, tid = owner(app)
    net.on("POST", "oauth2.googleapis.com/token", {"access_token": "ya29", "refresh_token": "1//rt", "expires_in": 3599, "scope": "openid https://www.googleapis.com/auth/userinfo.email"})   # granted within the request (a wider grant is refused: test_connection_lifecycle)
    net.on("GET", "openidconnect.googleapis.com/v1/userinfo", {"email": "boss@example.com", "name": "Boss"})
    want = {"google_ads": ("google_ads", "adwords"), "booking": ("google_calendar", "calendar.events"), "sheets": ("sheets", "drive.file"), "email_send": ("email_send", "gmail.send")}
    for area, (conn, scope) in want.items():
        u, q = _go(c, "google", area)
        assert u.netloc == "accounts.google.com" and u.path == "/o/oauth2/v2/auth" and q["client_id"] == "gid" and q["response_type"] == "code"
        assert q["access_type"] == "offline" and q["prompt"] == "consent" and q["code_challenge_method"] == "S256" and scope in q["scope"]
        back = _cb(c, "google", q); assert back["connected"] == area
        ex = [x for x in net.calls if "oauth2.googleapis.com/token" in x["url"] and x["data"].get("grant_type") == "authorization_code"][-1]["data"]
        assert ex["grant_type"] == "authorization_code" and ex["code"] == "CODE1" and ex["redirect_uri"] == q["redirect_uri"] and len(ex["code_verifier"]) > 43
        with tenancy.use(tid):
            v = connections.get(conn); assert v["refresh_token"] == "1//rt" and v["client_id"] == "gid"
    with tenancy.use(tid):
        assert connections.get("email_send")["provider"] == "gmail" and connections.get("email_send")["from_email"] == "boss@example.com"
        assert connections.get("google_calendar")["calendar_id"] == "primary"
    st = c.get("/api/mbang/exec/areas/sheets").json(); assert st["oauth"]["provider"] == "google" and st["oauth"]["account"] == "boss@example.com"
    assert "1//rt" not in json.dumps(st) and "gsec" not in json.dumps(st)

def test_state_single_use_user_bound_and_expiry(app, net, creds):
    c, tid = owner(app)
    net.on("POST", "api.netlify.com/oauth/token", {"access_token": "nf_tok"})
    _, q = _go(c, "netlify", "publish_site")
    assert _cb(c, "netlify", {"state": "forged"})["oauth_error"] == "auth"
    assert _cb(c, "netlify", q)["connected"] == "publish_site"
    assert _cb(c, "netlify", q)["oauth_error"] == "auth"                    # replay
    _, q2 = _go(c, "netlify", "publish_site")
    with tenancy.use(tid):
        from operator_ai import db; db.x("UPDATE oauth_states SET created=? WHERE state=?", (time.time() - 1000, q2["state"]))
    assert _cb(c, "netlify", q2)["oauth_error"] == "auth"                   # expired
    _, q3 = _go(c, "netlify", "publish_site")
    with tenancy.use(tid):
        from operator_ai import db; db.x("UPDATE oauth_states SET by='someone-else' WHERE state=?", (q3["state"],))
    assert _cb(c, "netlify", q3)["oauth_error"] == "csrf"
    _, q4 = _go(c, "netlify", "publish_site")
    assert _cb(c, "netlify", q4, error="access_denied")["oauth_error"] == "cancelled"
    other, _ = owner(app)                                                    # another workspace can't use this workspace's state
    _, q5 = _go(c, "netlify", "publish_site")
    assert _cb(other, "netlify", q5)["oauth_error"] == "auth"
    with tenancy.use(tid): assert connections.get("netlify")["token"] == "nf_tok"

def test_tiktok_stripe_slack_exchanges(app, net, creds):
    c, tid = owner(app)
    net.on("POST", "oauth2/access_token", {"code": 0, "message": "OK", "data": {"access_token": "tt_tok", "advertiser_ids": ["7001", "7002"], "scope": [4]}})
    net.on("POST", "connect.stripe.com/oauth/token", {"token_type": "bearer", "scope": "read_write", "livemode": False, "stripe_user_id": "acct_9"})
    net.on("POST", "slack.com/api/oauth.v2.access", {"ok": True, "access_token": "xoxb-1", "team": {"name": "Team"}, "incoming_webhook": {"channel_id": "C42", "channel": "#ops"}})
    u, q = _go(c, "tiktok", "tiktok_ads")
    assert u.netloc == "business-api.tiktok.com" and u.path == "/portal/auth" and q["app_id"] == "tid" and "client_id" not in q
    r = c.get("/api/oauth/callback/tiktok", params={"auth_code": "AC1", "code": "AC1", "state": q["state"]}, follow_redirects=False); assert "connected=tiktok_ads" in r.headers["location"]
    assert [x for x in net.calls if "oauth2/access_token" in x["url"]][0]["json"] == {"app_id": "tid", "secret": "tsec", "auth_code": "AC1"}
    u, q = _go(c, "stripe", "stripe_pay")
    assert u.netloc == "connect.stripe.com" and q["scope"] == "read_write" and q["client_id"] == "ca_1"
    _cb(c, "stripe", q)
    sx = [x for x in net.calls if "connect.stripe.com/oauth/token" in x["url"]][0]
    assert sx["data"] == {"grant_type": "authorization_code", "code": "CODE1"} and sx["auth"] == ("sk_plat", "")
    u, q = _go(c, "slack", "notify")
    assert u.netloc == "slack.com" and q["scope"] == "chat:write,incoming-webhook"
    _cb(c, "slack", q)
    assert [x for x in net.calls if "oauth.v2.access" in x["url"]][0]["auth"] == ("sid", "ssec")
    with tenancy.use(tid):
        assert connections.get("tiktok_ads") == {"access_token": "tt_tok", "advertiser_id": "7001"}
        assert connections.get("stripe_pay") == {"secret_key": "sk_plat", "account_id": "acct_9"} and oc.oauth_meta("stripe_pay")["account"] == "acct_9"
        from operator_ai.areas import stripe_pay as SP
        from operator_ai import exec_hub as hub
        assert SP._hd(connections.get("stripe_pay"), hub.Http("stripe_pay", "live"))["Stripe-Account"] == "acct_9"
        assert connections.get("notify") == {"channel": "slack", "token": "xoxb-1", "target": "C42"} and connections.get("slack")["bot_token"] == "xoxb-1"

def test_calendly_ghl_refresh_and_revoke(app, net, creds):
    c, tid = owner(app)
    net.on("POST", "auth.calendly.com/oauth/token", {"access_token": "cal_a1", "refresh_token": "cal_r1", "expires_in": 7200, "owner": "https://api.calendly.com/users/U1"},
           {"access_token": "cal_a2", "refresh_token": "cal_r2", "expires_in": 7200})
    net.on("POST", "services.leadconnectorhq.com/oauth/token", {"access_token": "ghl_a1", "refresh_token": "ghl_r1", "expires_in": 86399, "locationId": "LOC1", "userType": "Location"})
    net.on("GET", "/locations/LOC1", {"location": {"id": "LOC1"}})
    u, q = _go(c, "calendly", "calendly"); assert u.netloc == "auth.calendly.com" and q["code_challenge_method"] == "S256"
    _cb(c, "calendly", q)
    cx = [x for x in net.calls if "auth.calendly.com/oauth/token" in x["url"]][0]
    assert cx["auth"] == ("cid", "csec") and "client_secret" not in cx["data"] and cx["data"]["code_verifier"]
    u, q = _go(c, "leadconnector", "ghl_full"); assert u.path == "/v2/oauth/chooselocation" and "ghl" not in q["redirect_uri"].lower() and "highlevel" not in q["redirect_uri"].lower() and u.netloc == "marketplace.gohighlevel.com" and "contacts.write" in q["scope"] and "leadconnector" not in q["redirect_uri"].split("/callback/")[0]
    _cb(c, "leadconnector", q)
    gx = [x for x in net.calls if "leadconnectorhq.com/oauth/token" in x["url"]][0]["data"]
    assert gx["user_type"] == "Location" and gx["grant_type"] == "authorization_code" and gx["client_secret"] == "hsec"
    with tenancy.use(tid):
        assert connections.get("ghl_full") == {"private_token": "ghl_a1", "token": "ghl_a1", "location_id": "LOC1"}   # sandbox run S9: one GoHighLevel card, read under either name
        from operator_ai import exec_hub as hub
        assert hub._live_conn("calendly")["token"] == "cal_a1"                   # not near expiry: no refresh call
        oc._meta("calendly", expires_at=time.time() + 60)
        assert hub._live_conn("calendly")["token"] == "cal_a2" and connections.get("calendly")["token"] == "cal_a2" and oc.oauth_meta("calendly")["refresh_token"] == "cal_r2"
        rx = [x for x in net.calls if "auth.calendly.com/oauth/token" in x["url"]][-1]["data"]; assert rx["grant_type"] == "refresh_token" and rx["refresh_token"] == "cal_r1"
    r = c.post("/api/oauth/calendly/disconnect", json={"area": "calendly"}); assert r.status_code == 200 and r.json()["connected"] is False
    assert any("auth.calendly.com/oauth/revoke" in x["url"] for x in net.calls)
    with tenancy.use(tid): assert connections.get("calendly") == {} and oc.oauth_meta("calendly") == {}

def test_missing_app_credentials_card_and_roles(app, net, monkeypatch):
    monkeypatch.setattr(oc, "_secret_file", lambda: {}); monkeypatch.setenv("OPERATOR_PUBLIC_URL", BASE)
    for k in ENV: monkeypatch.delenv(k, raising=False)
    c, _ = owner(app)
    r = c.post("/api/oauth/tiktok/start", json={"area": "tiktok_ads"}); d = r.json()["detail"]
    assert r.status_code == 409 and d["kind"] == "setup" and oc.missing("tiktok") == ["OPERATOR_TIKTOK_APP_ID", "OPERATOR_TIKTOK_APP_SECRET"] and "OPERATOR_" not in r.text   # L-07: env names stay owner-side, never in a member body
    assert d["redirect_uri"] == BASE + "/api/oauth/callback/tiktok" and "CONNECT_SETUP" in d["docs"]
    st = c.get("/api/mbang/exec/areas/tiktok_ads").json()["oauth"]; assert st["ready"] is False and st["missing"]
    assert c.post("/api/oauth/google/start", json={"area": "tiktok_ads"}).status_code in (400, 409)
    assert c.post("/api/oauth/nope/start", json={"area": "x"}).status_code in (400, 404)


# ------------------------------------------------------------------ shared plumbing for the providers added after 10 Nov (build prompt section 14.1)
def test_collected_env_names_are_a_fallback_and_missing_reports_canonical_names(app, net, creds, monkeypatch):
    c, _ = owner(app)
    for k in ("OPERATOR_GHL_CLIENT_ID", "OPERATOR_GHL_CLIENT_SECRET"): monkeypatch.delenv(k, raising=False)
    r = c.post("/api/oauth/leadconnector/start", json={"area": "ghl_full"})
    assert r.status_code == 409 and oc.missing("leadconnector") == ["OPERATOR_GHL_CLIENT_ID", "OPERATOR_GHL_CLIENT_SECRET"] and "OPERATOR_" not in r.text   # L-07: env names stay owner-side, never in a member body
    monkeypatch.setenv("GHL_OAUTH_CLIENT_ID", "alias-id"); monkeypatch.setenv("GHL_OAUTH_CLIENT_SECRET", "alias-sec")
    _, q = _go(c, "leadconnector", "ghl_full")
    assert q["client_id"] == "alias-id"
    monkeypatch.setenv("OPERATOR_GHL_CLIENT_ID", "canon-id")                      # canonical wins when both are set
    assert _go(c, "leadconnector", "ghl_full")[1]["client_id"] == "canon-id"
    assert "alias-sec" not in json.dumps(c.get("/api/oauth/inventory").json())
    assert oc.ENV_ALIAS["OPERATOR_MICROSOFT_CLIENT_SECRET"][0] == "MICROSOFT_CLIENT_SECRET_VALUE_TEXT"
    assert "MICROSOFT_CLIENT_SECRET_ID" not in json.dumps(oc.ENV_ALIAS)


def test_redirect_split_existing_eight_unchanged_new_providers_pretty(creds):
    for p in ("google", "tiktok", "stripe", "netlify", "calendly", "slack"):
        assert oc.redirect_uri(p) == f"{BASE}/api/oauth/callback/{p}"
    assert oc.redirect_uri("leadconnector") == f"{BASE}/oauth/crm/callback"   # JI-08: the URI registered on the HighLevel app
    assert oc.redirect_uri("notion") == f"{BASE}/oauth/notion/callback"
    assert oc.redirect_uri("tiktok_content") == f"{BASE}/oauth/tiktok/callback"
    assert oc.provider_for_slug("tiktok") == "tiktok_content" and oc.provider_for_slug("crm") == "leadconnector"
    assert oc.provider_for_slug("leadconnector") is None and oc.provider_for_slug("tiktok_content") is None
    assert oc.redirect_allowed(f"{BASE}/oauth/crm/callback", "leadconnector")
    assert oc.redirect_allowed(f"{BASE}/oauth/notion/callback", "notion")
    assert not oc.redirect_allowed(f"{BASE}/oauth/tiktok/callback", "tiktok")      # the pretty TikTok path is Content Posting's
    assert not oc.redirect_allowed(f"{BASE}/oauth/notion/callback?x=1", "notion")
    assert not oc.redirect_allowed("https://evil.example/oauth/notion/callback", "notion")
    assert "ghl" not in oc.pretty_path("leadconnector") and "highlevel" not in oc.pretty_path("leadconnector")


def test_pretty_callback_and_start_aliases_use_the_one_handler(app, net, creds):
    c, _ = owner(app)
    net.on("POST", "api.netlify.com/oauth/token", {"access_token": "nf_tok"})
    _, q = _go(c, "netlify", "publish_site")
    r = c.get("/oauth/netlify/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert r.status_code == 303 and "connected=publish_site" in r.headers["location"]
    r = c.get("/oauth/crm/callback", params={"code": "CODE1", "state": "forged"}, follow_redirects=False)
    loc = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(r.headers["location"]).query))
    assert r.status_code == 303 and loc["oauth_error"] == "auth" and loc["provider"] == "leadconnector"
    r = c.get("/oauth/tiktok/callback", params={"code": "C", "state": "s"}, follow_redirects=False)   # Content Posting, never TikTok Ads
    assert r.status_code == 303 and dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(r.headers["location"]).query))["provider"] == "tiktok_content"
    r = c.get("/oauth/meta/callback", params={"error": "access_denied"}, follow_redirects=False)
    assert r.status_code == 303 and "meta=cancelled" in r.headers["location"]
    r = c.get("/oauth/netlify/start", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("https://app.netlify.com/authorize?")


# ------------------------------------------------------------------ Microsoft 365 (one app, four areas)
MS_AREAS = {"microsoft_mail": "Mail.Send", "microsoft_calendar": "Calendars.ReadWrite", "microsoft_files": "Files.ReadWrite.All", "microsoft_teams": "ChannelMessage.Send"}


def test_microsoft_all_four_areas(app, net, creds):
    from operator_ai import exec_hub as hub
    c, tid = owner(app)
    for area, scope in MS_AREAS.items():
        req = oc.requested_scopes(area)
        echoed = " ".join(x if x in ("openid", "profile", "email", "offline_access") else "https://graph.microsoft.com/" + x for x in req)
        net.routes.clear()
        net.on("POST", "login.microsoftonline.com/common/oauth2/v2.0/token", {"access_token": f"ms_at_{area}", "refresh_token": "ms_rt1", "expires_in": 3599, "scope": echoed},
               {"access_token": "ms_at2", "refresh_token": "ms_rt2", "expires_in": 3599})
        net.on("GET", "graph.microsoft.com/v1.0/me", {"id": "U1", "mail": "boss@contoso.example", "userPrincipalName": "boss@contoso.example"})
        u, q = _go(c, "microsoft", area)
        assert u.netloc == "login.microsoftonline.com" and u.path == "/common/oauth2/v2.0/authorize" and q["client_id"] == "mid" and q["response_type"] == "code"
        assert q["redirect_uri"] == f"{BASE}/oauth/microsoft/callback" and q["code_challenge_method"] == "S256" and q["prompt"] == "consent"
        sc = q["scope"].split(" "); assert scope in sc and {"offline_access", "openid", "User.Read"} <= set(sc)
        r = c.get("/oauth/microsoft/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
        back = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(r.headers["location"]).query)); assert back["connected"] == area, back
        ex = [x for x in net.calls if x["url"].endswith("/oauth2/v2.0/token")][-1]["data"]
        assert ex["grant_type"] == "authorization_code" and ex["code"] == "CODE1" and ex["client_secret"] == "msec" and ex["redirect_uri"] == q["redirect_uri"] and len(ex["code_verifier"]) > 43
        with tenancy.use(tid):
            assert connections.get(area)["token"] == f"ms_at_{area}" and oc.oauth_meta(area)["refresh_token"] == "ms_rt1"
            oc._meta(area, expires_at=time.time() + 60)                                    # near expiry: refreshed before use, rotated token kept
            assert hub._live_conn(area)["token"] == "ms_at2" and oc.oauth_meta(area)["refresh_token"] == "ms_rt2"
            rx = [x for x in net.calls if x["url"].endswith("/oauth2/v2.0/token")][-1]["data"]
            assert rx["grant_type"] == "refresh_token" and rx["refresh_token"] == "ms_rt1" and rx["client_secret"] == "msec"
        st = c.get(f"/api/mbang/exec/areas/{area}").json(); assert st["oauth"]["provider"] == "microsoft" and st["oauth"]["account"] == "boss@contoso.example"
        assert not any(x in json.dumps(st) for x in ("ms_at", "ms_rt", "msec"))
    n = len(net.calls)
    r = c.post("/api/oauth/microsoft/disconnect", json={"area": "microsoft_files"}); assert r.status_code == 200 and r.json()["connected"] is False
    assert len(net.calls) == n and "myapps.microsoft.com" in r.json()["revoke"]          # no sign-out-everywhere call
    with tenancy.use(tid): assert not connections.has("microsoft_files") and connections.has("microsoft_mail")


def test_microsoft_wider_grant_tenant_and_missing_credentials(app, net, creds, monkeypatch):
    c, _ = owner(app)
    net.on("POST", "/oauth2/v2.0/token", {"access_token": "x", "refresh_token": "y", "scope": "Mail.Send Files.ReadWrite.All"})
    _, q = _go(c, "microsoft", "microsoft_mail")
    r = c.get("/oauth/microsoft/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert "oauth_error=scope" in r.headers["location"]                                      # wider than this area asked for: nothing stored
    monkeypatch.setenv("OPERATOR_MICROSOFT_TENANT", "contoso.onmicrosoft.com")
    u, _ = _go(c, "microsoft", "microsoft_mail"); assert u.path == "/contoso.onmicrosoft.com/oauth2/v2.0/authorize"
    for k in ("OPERATOR_MICROSOFT_CLIENT_ID", "OPERATOR_MICROSOFT_CLIENT_SECRET"): monkeypatch.delenv(k)
    r = c.post("/api/oauth/microsoft/start", json={"area": "microsoft_teams"})
    assert r.status_code == 409 and oc.missing("microsoft") == ["OPERATOR_MICROSOFT_CLIENT_ID", "OPERATOR_MICROSOFT_CLIENT_SECRET"] and "OPERATOR_" not in r.text   # L-07: env names stay owner-side, never in a member body
    monkeypatch.setenv("MICROSOFT_CLIENT_ID", "mid2"); monkeypatch.setenv("MICROSOFT_CLIENT_SECRET_ID", "not-the-secret")
    r = c.post("/api/oauth/microsoft/start", json={"area": "microsoft_teams"})
    assert r.status_code == 409 and oc.missing("microsoft") == ["OPERATOR_MICROSOFT_CLIENT_SECRET"] and "OPERATOR_" not in r.text   # L-07: env names stay owner-side, never in a member body


# ------------------------------------------------------------------ Notion
def test_notion_basic_auth_json_exchange_and_disconnect(app, net, creds, monkeypatch):
    import base64
    c, tid = owner(app)
    net.on("POST", "api.notion.com/v1/oauth/token", {"access_token": "ntn_tok", "bot_id": "B1", "workspace_id": "W1", "workspace_name": "Boss HQ",
                                                     "owner": {"type": "user", "user": {"id": "U1", "person": {"email": "boss@example.com"}}}})
    net.on("GET", "api.notion.com/v1/users/me", {"object": "user", "id": "B1", "type": "bot", "bot": {}})
    u, q = _go(c, "notion", "notion")
    assert u.netloc == "api.notion.com" and u.path == "/v1/oauth/authorize" and q["owner"] == "user" and q["client_id"] == "nocid"
    assert q["redirect_uri"] == f"{BASE}/oauth/notion/callback" and "scope" not in q
    r = c.get("/oauth/notion/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert "connected=notion" in r.headers["location"]
    ex = [x for x in net.calls if x["url"].endswith("/v1/oauth/token")][-1]
    assert ex["json"] == {"grant_type": "authorization_code", "code": "CODE1", "redirect_uri": q["redirect_uri"]}
    assert ex["auth"] == ("nocid", "nosec") or ex["headers"].get("Authorization") == "Basic " + base64.b64encode(b"nocid:nosec").decode()
    me = [x for x in net.calls if x["url"].endswith("/v1/users/me")][-1]; assert me["headers"]["Notion-Version"]
    with tenancy.use(tid):
        v = connections.get("notion"); assert v["token"] == "ntn_tok" and v["workspace_id"] == "W1" and v["bot_id"] == "B1"
        assert not oc.oauth_meta("notion").get("refresh_token")                             # none issued: none invented
    st = c.get("/api/mbang/exec/areas/notion").json(); assert st["oauth"]["account"] == "boss@example.com" and "ntn_tok" not in json.dumps(st)
    r = c.post("/api/oauth/notion/disconnect", json={"area": "notion"}); assert r.status_code == 200 and r.json()["connected"] is False
    for k in ("OPERATOR_NOTION_CLIENT_ID", "OPERATOR_NOTION_CLIENT_SECRET"): monkeypatch.delenv(k)
    r = c.post("/api/oauth/notion/start", json={"area": "notion"})
    assert r.status_code == 409 and oc.missing("notion") == ["OPERATOR_NOTION_CLIENT_ID", "OPERATOR_NOTION_CLIENT_SECRET"] and "OPERATOR_" not in r.text   # L-07: env names stay owner-side, never in a member body


# ------------------------------------------------------------------ Airtable
def test_airtable_pkce_basic_exchange_refresh_and_missing(app, net, creds, monkeypatch):
    from operator_ai import exec_hub as hub
    c, tid = owner(app)
    sc = " ".join(oc.PROV["airtable"]["scopes"])
    net.on("POST", "airtable.com/oauth2/v1/token", {"access_token": "at_a1", "refresh_token": "at_r1", "expires_in": 3600, "scope": sc},
           {"access_token": "at_a2", "refresh_token": "at_r2", "expires_in": 3600})
    net.on("GET", "api.airtable.com/v0/meta/whoami", {"id": "usrA", "email": "boss@example.com"})
    u, q = _go(c, "airtable", "airtable")
    assert u.netloc == "airtable.com" and u.path == "/oauth2/v1/authorize" and q["code_challenge_method"] == "S256" and q["client_id"] == "atid"
    assert "data.records:write" in q["scope"].split(" ") and q["redirect_uri"] == f"{BASE}/oauth/airtable/callback"
    r = c.get("/oauth/airtable/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert "connected=airtable" in r.headers["location"], r.headers["location"]
    ex = [x for x in net.calls if x["url"].endswith("/oauth2/v1/token")][-1]
    assert ex["data"]["grant_type"] == "authorization_code" and ex["data"]["code"] == "CODE1" and len(ex["data"]["code_verifier"]) > 43
    assert ex["auth"] == ("atid", "atsec")
    with tenancy.use(tid):
        assert connections.get("airtable")["token"] == "at_a1"
        oc._meta("airtable", expires_at=time.time() + 60)
        assert hub._live_conn("airtable")["token"] == "at_a2" and oc.oauth_meta("airtable")["refresh_token"] == "at_r2"
        rx = [x for x in net.calls if x["url"].endswith("/oauth2/v1/token")][-1]
        assert rx["data"]["grant_type"] == "refresh_token" and rx["data"]["refresh_token"] == "at_r1" and rx["auth"] == ("atid", "atsec")
    st = c.get("/api/mbang/exec/areas/airtable").json(); assert st["oauth"]["account"] == "boss@example.com"
    assert not any(x in json.dumps(st) for x in ("at_a", "at_r", "atsec"))
    for k in ("OPERATOR_AIRTABLE_CLIENT_ID", "OPERATOR_AIRTABLE_CLIENT_SECRET"): monkeypatch.delenv(k)
    r = c.post("/api/oauth/airtable/start", json={"area": "airtable"})
    assert r.status_code == 409 and oc.missing("airtable") == ["OPERATOR_AIRTABLE_CLIENT_ID", "OPERATOR_AIRTABLE_CLIENT_SECRET"] and "OPERATOR_" not in r.text   # L-07: env names stay owner-side, never in a member body


# ------------------------------------------------------------------ ClickUp
def test_clickup_exchange_raw_token_no_refresh_and_disconnect(app, net, creds):
    from operator_ai import exec_hub as hub
    c, tid = owner(app)
    net.on("POST", "api.clickup.com/api/v2/oauth/token", {"access_token": "cu_tok1"})
    net.on("GET", "api.clickup.com/api/v2/user", {"user": {"id": 42, "username": "boss", "email": "boss@example.com"}})
    u, q = _go(c, "clickup", "clickup")
    assert u.netloc == "app.clickup.com" and u.path == "/api" and q["client_id"] == "cuid" and "response_type" not in q and "scope" not in q
    assert q["redirect_uri"] == f"{BASE}/oauth/clickup/callback"
    r = c.get("/oauth/clickup/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert "connected=clickup" in r.headers["location"], r.headers["location"]
    ex = [x for x in net.calls if "/oauth/token" in x["url"]][-1]
    assert ex["json"] == {"client_id": "cuid", "client_secret": "cusec", "code": "CODE1"} and "cusec" not in ex["url"]
    who = [x for x in net.calls if x["url"].endswith("/api/v2/user")][-1]
    assert who["headers"]["Authorization"] == "Bearer cu_tok1"
    with tenancy.use(tid):
        assert connections.get("clickup")["token"] == "cu_tok1"
        n = len(net.calls); assert hub._live_conn("clickup")["token"] == "cu_tok1" and len(net.calls) == n   # never refreshes
    st = c.get("/api/mbang/exec/areas/clickup").json(); assert st["oauth"]["account"] == "boss@example.com"
    assert not any(x in json.dumps(st) for x in ("cu_tok1", "cusec"))
    r = c.post("/api/oauth/clickup/disconnect", json={"area": "clickup"}); assert r.status_code == 200 and r.json()["connected"] is False


# ------------------------------------------------------------------ Asana
def test_asana_pkce_exchange_refresh_keeps_token_and_missing(app, net, creds, monkeypatch):
    from operator_ai import exec_hub as hub
    c, tid = owner(app)
    net.on("POST", "app.asana.com/-/oauth_token", {"access_token": "as_a1", "refresh_token": "as_r1", "expires_in": 3600,
                                                   "data": {"gid": "1", "email": "boss@example.com"}},
           {"access_token": "as_a2", "expires_in": 3600})
    net.on("GET", "app.asana.com/api/1.0/users/me", {"data": {"gid": "1", "name": "Boss", "email": "boss@example.com"}})
    u, q = _go(c, "asana", "asana")
    assert u.netloc == "app.asana.com" and u.path == "/-/oauth_authorize" and q["code_challenge_method"] == "S256" and q["client_id"] == "asid"
    assert "tasks:write" in q["scope"].split(" ") and q["redirect_uri"] == f"{BASE}/oauth/asana/callback"
    r = c.get("/oauth/asana/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert "connected=asana" in r.headers["location"], r.headers["location"]
    ex = [x for x in net.calls if x["url"].endswith("/-/oauth_token")][-1]
    assert ex["data"]["grant_type"] == "authorization_code" and ex["data"]["client_secret"] == "assec" and len(ex["data"]["code_verifier"]) > 43
    with tenancy.use(tid):
        assert connections.get("asana")["token"] == "as_a1"
        oc._meta("asana", expires_at=time.time() + 60)
        assert hub._live_conn("asana")["token"] == "as_a2" and oc.oauth_meta("asana")["refresh_token"] == "as_r1"   # Asana keeps the refresh token
        rx = [x for x in net.calls if x["url"].endswith("/-/oauth_token")][-1]
        assert rx["data"]["grant_type"] == "refresh_token" and rx["data"]["client_secret"] == "assec" and rx["data"]["redirect_uri"].endswith("/oauth/asana/callback")
    st = c.get("/api/mbang/exec/areas/asana").json(); assert st["oauth"]["account"] == "boss@example.com"
    assert not any(x in json.dumps(st) for x in ("as_a", "as_r", "assec"))
    net.on("POST", "app.asana.com/-/oauth_revoke", {})
    r = c.post("/api/oauth/asana/disconnect", json={"area": "asana"}); assert r.status_code == 200 and r.json()["connected"] is False
    rv = [x for x in net.calls if x["url"].endswith("/-/oauth_revoke")][-1]; assert rv["data"] == {"client_id": "asid", "client_secret": "assec", "token": "as_r1"}
    for k in ("OPERATOR_ASANA_CLIENT_ID", "OPERATOR_ASANA_CLIENT_SECRET"): monkeypatch.delenv(k)
    r = c.post("/api/oauth/asana/start", json={"area": "asana"})
    assert r.status_code == 409 and oc.missing("asana") == ["OPERATOR_ASANA_CLIENT_ID", "OPERATOR_ASANA_CLIENT_SECRET"] and "OPERATOR_" not in r.text   # L-07: env names stay owner-side, never in a member body


# ------------------------------------------------------------------ Dropbox
def test_dropbox_offline_pkce_exchange_refresh_and_revoke(app, net, creds):
    from operator_ai import exec_hub as hub
    c, tid = owner(app)
    net.on("POST", "api.dropboxapi.com/oauth2/token", {"access_token": "db_a1", "refresh_token": "db_r1", "expires_in": 14400,
                                                       "scope": " ".join(oc.PROV["dropbox"]["scopes"])},
           {"access_token": "db_a2", "expires_in": 14400})
    net.on("POST", "api.dropboxapi.com/2/users/get_current_account", {"account_id": "dbid:1", "email": "boss@example.com"})
    net.on("POST", "api.dropboxapi.com/2/auth/token/revoke", {})
    u, q = _go(c, "dropbox", "dropbox")
    assert u.netloc == "www.dropbox.com" and q["token_access_type"] == "offline" and q["code_challenge_method"] == "S256"
    assert "files.content.write" in q["scope"].split(" ") and q["redirect_uri"] == f"{BASE}/oauth/dropbox/callback"
    r = c.get("/oauth/dropbox/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert "connected=dropbox" in r.headers["location"], r.headers["location"]
    ex = [x for x in net.calls if x["url"].endswith("/oauth2/token")][-1]
    assert ex["data"]["grant_type"] == "authorization_code" and ex["auth"] == ("dbid", "dbsec") and len(ex["data"]["code_verifier"]) > 43
    with tenancy.use(tid):
        assert connections.get("dropbox")["token"] == "db_a1"
        oc._meta("dropbox", expires_at=time.time() + 60)
        assert hub._live_conn("dropbox")["token"] == "db_a2" and oc.oauth_meta("dropbox")["refresh_token"] == "db_r1"
        rx = [x for x in net.calls if x["url"].endswith("/oauth2/token")][-1]
        assert rx["data"]["grant_type"] == "refresh_token" and rx["auth"] == ("dbid", "dbsec")
    st = c.get("/api/mbang/exec/areas/dropbox").json(); assert st["oauth"]["account"] == "boss@example.com"
    assert not any(x in json.dumps(st) for x in ("db_a", "db_r", "dbsec"))
    r = c.post("/api/oauth/dropbox/disconnect", json={"area": "dropbox"}); assert r.status_code == 200 and r.json()["connected"] is False
    rv = [x for x in net.calls if x["url"].endswith("/auth/token/revoke")][-1]; assert rv["headers"]["Authorization"] == "Bearer db_a2"


# ------------------------------------------------------------------ monday.com
def test_monday_exchange_graphql_whoami_wider_grant_refused(app, net, creds):
    c, tid = owner(app)
    net.on("POST", "auth.monday.com/oauth2/token", {"access_token": "mo_tok1", "scope": "me:read boards:read boards:write updates:write"},
           {"access_token": "mo_tok2", "scope": "me:read boards:read boards:write updates:write account:read"})
    net.on("POST", "api.monday.com/v2", {"data": {"me": {"id": 7, "name": "Boss", "email": "boss@example.com"}}})
    u, q = _go(c, "monday", "monday")
    assert u.netloc == "auth.monday.com" and q["client_id"] == "moid" and q["scope"] == "me:read boards:read boards:write updates:write"
    assert q["redirect_uri"] == f"{BASE}/oauth/monday/callback"
    r = c.get("/oauth/monday/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert "connected=monday" in r.headers["location"], r.headers["location"]
    ex = [x for x in net.calls if x["url"].endswith("/oauth2/token")][-1]
    assert ex["data"] == {"code": "CODE1", "redirect_uri": f"{BASE}/oauth/monday/callback", "client_id": "moid", "client_secret": "mosec"}
    who = [x for x in net.calls if x["url"].endswith("api.monday.com/v2")][0]
    assert who["headers"]["Authorization"] == "mo_tok1" and "me" in json.loads(who["data"])["query"]
    with tenancy.use(tid): assert connections.get("monday")["token"] == "mo_tok1"
    st = c.get("/api/mbang/exec/areas/monday").json(); assert st["oauth"]["account"] == "boss@example.com"
    assert not any(x in json.dumps(st) for x in ("mo_tok", "mosec"))
    u, q = _go(c, "monday", "monday")                                           # second grant is wider than asked: nothing stored
    r = c.get("/oauth/monday/callback", params={"code": "CODE2", "state": q["state"]}, follow_redirects=False)
    assert "connected=monday" not in r.headers["location"]
    with tenancy.use(tid): assert connections.get("monday")["token"] == "mo_tok1"


# ------------------------------------------------------------------ Mailchimp
def test_mailchimp_exchange_stores_dc_and_writes_hit_it(app, net, creds):
    from operator_ai import exec_hub as hub
    from tests.exec_fakes import OWNER
    c, tid = owner(app)
    net.on("POST", "login.mailchimp.com/oauth2/token", {"access_token": "mc_tok1", "expires_in": 0, "scope": None})
    net.on("GET", "login.mailchimp.com/oauth2/metadata", {"dc": "us6", "user_id": 1, "accountname": "Boss Co", "login": {"email": "boss@example.com"}})
    net.on("GET", "us6.api.mailchimp.com/3.0/lists/abc123/members/m1", {"id": "m1", "status": "pending"})   # Phase H: the write's read-back (before the broader account route)
    net.on("GET", "us6.api.mailchimp.com/3.0/", {"account_id": "a1", "account_name": "Boss Co"})
    net.on("PUT", "us6.api.mailchimp.com/3.0/lists/abc123/members/", {"id": "m1", "status": "pending"})
    u, q = _go(c, "mailchimp", "mailchimp")
    assert u.netloc == "login.mailchimp.com" and q["client_id"] == "mcid" and "scope" not in q and q["redirect_uri"] == f"{BASE}/oauth/mailchimp/callback"
    r = c.get("/oauth/mailchimp/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert "connected=mailchimp" in r.headers["location"], r.headers["location"]
    md = [x for x in net.calls if x["url"].endswith("/oauth2/metadata")][0]; assert md["headers"]["Authorization"] == "OAuth mc_tok1"
    with tenancy.use(tid):
        assert connections.get("mailchimp")["dc"] == "us6"
        a = hub.propose("mailchimp", "upsert_member", {"list_id": "abc123", "email": "sam@example.com"}, OWNER)
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and net.calls[-1]["url"].startswith("https://us6.api.mailchimp.com/3.0/lists/abc123/members/")
    assert net.calls[-2]["method"] == "PUT" and net.calls[-2]["url"].startswith("https://us6.api.mailchimp.com/3.0/lists/abc123/members/")   # the write went to the stored data centre
    assert d["result"]["confirmed"] is True and (net.calls[-1]["method"], net.calls[-1]["url"]) == ("GET", "https://us6.api.mailchimp.com/3.0/lists/abc123/members/m1")
    st = c.get("/api/mbang/exec/areas/mailchimp").json(); assert st["oauth"]["account"] == "boss@example.com"
    assert not any(x in json.dumps(st) for x in ("mc_tok1", "mcsec"))


def test_mailchimp_without_dc_stores_nothing(app, net, creds):
    c, tid = owner(app)
    net.on("POST", "login.mailchimp.com/oauth2/token", {"access_token": "mc_tok1"})
    net.on("GET", "login.mailchimp.com/oauth2/metadata", {"dc": "../evil"})
    u, q = _go(c, "mailchimp", "mailchimp")
    r = c.get("/oauth/mailchimp/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert "connected=mailchimp" not in r.headers["location"]
    with tenancy.use(tid): assert not (connections.get("mailchimp") or {}).get("token")


# ------------------------------------------------------------------ Klaviyo
def test_klaviyo_pkce_basic_refresh_revoke(app, net, creds):
    from operator_ai import exec_hub as hub
    c, tid = owner(app)
    net.on("POST", "a.klaviyo.com/oauth/token", {"access_token": "kl_a1", "refresh_token": "kl_r1", "expires_in": 3600, "scope": "accounts:read lists:write"},
           {"access_token": "kl_a2", "refresh_token": "kl_r1", "expires_in": 3600})
    net.on("GET", "a.klaviyo.com/api/accounts/", {"data": [{"id": "ACC1", "attributes": {"contact_information": {"default_sender_email": "boss@example.com"}}}]})
    net.on("POST", "a.klaviyo.com/oauth/revoke", {})
    u, q = _go(c, "klaviyo", "klaviyo")
    assert u.netloc == "www.klaviyo.com" and u.path == "/oauth/authorize" and q["code_challenge_method"] == "S256" and "profiles:write" in q["scope"].split(" ")
    assert q["redirect_uri"] == f"{BASE}/oauth/klaviyo/callback"
    r = c.get("/oauth/klaviyo/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert "connected=klaviyo" in r.headers["location"], r.headers["location"]
    ex = [x for x in net.calls if x["url"].endswith("/oauth/token")][-1]
    assert ex["auth"] == ("klid", "klsec") and len(ex["data"]["code_verifier"]) > 43
    who = [x for x in net.calls if x["url"].endswith("/api/accounts/")][0]; assert who["headers"]["revision"]
    with tenancy.use(tid):
        oc._meta("klaviyo", expires_at=time.time() + 60)
        assert hub._live_conn("klaviyo")["token"] == "kl_a2"
        rx = [x for x in net.calls if x["url"].endswith("/oauth/token")][-1]; assert rx["data"]["grant_type"] == "refresh_token" and rx["auth"] == ("klid", "klsec")
    st = c.get("/api/mbang/exec/areas/klaviyo").json(); assert st["oauth"]["account"] == "boss@example.com"
    assert not any(x in json.dumps(st) for x in ("kl_a", "kl_r", "klsec"))
    r = c.post("/api/oauth/klaviyo/disconnect", json={"area": "klaviyo"}); assert r.status_code == 200 and r.json()["connected"] is False
    rv = [x for x in net.calls if x["url"].endswith("/oauth/revoke")][-1]; assert rv["data"] == {"token_type_hint": "refresh_token", "token": "kl_r1"} and rv["auth"] == ("klid", "klsec")


# ------------------------------------------------------------------ Typeform
def test_typeform_409_until_client_id_then_offline_refresh(app, net, creds, monkeypatch):
    from operator_ai import exec_hub as hub
    c, tid = owner(app)
    monkeypatch.delenv("OPERATOR_TYPEFORM_CLIENT_ID")                              # only the secret is collected so far
    r = c.post("/api/oauth/typeform/start", json={"area": "typeform"})
    assert r.status_code == 409 and oc.missing("typeform") == ["OPERATOR_TYPEFORM_CLIENT_ID"] and "OPERATOR_" not in r.text   # L-07: env names stay owner-side, never in a member body
    monkeypatch.setenv("OPERATOR_TYPEFORM_CLIENT_ID", "tfid")
    net.on("POST", "api.typeform.com/oauth/token", {"access_token": "tf_a1", "refresh_token": "tf_r1", "expires_in": 604800, "scope": "offline forms:write"},
           {"access_token": "tf_a2", "refresh_token": "tf_r2", "expires_in": 604800})
    net.on("GET", "api.typeform.com/me", {"alias": "boss", "email": "boss@example.com"})
    u, q = _go(c, "typeform", "typeform")
    assert u.netloc == "api.typeform.com" and u.path == "/oauth/authorize" and "offline" in q["scope"].split(" ") and "forms:write" in q["scope"].split(" ")
    assert q["redirect_uri"] == f"{BASE}/oauth/typeform/callback"
    r = c.get("/oauth/typeform/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert "connected=typeform" in r.headers["location"], r.headers["location"]
    ex = [x for x in net.calls if x["url"].endswith("/oauth/token")][-1]; assert ex["data"]["client_secret"] == "tfsec" and ex["data"]["client_id"] == "tfid"
    with tenancy.use(tid):
        oc._meta("typeform", expires_at=time.time() + 60)
        assert hub._live_conn("typeform")["token"] == "tf_a2" and oc.oauth_meta("typeform")["refresh_token"] == "tf_r2"
        rx = [x for x in net.calls if x["url"].endswith("/oauth/token")][-1]; assert rx["data"]["grant_type"] == "refresh_token" and rx["data"]["client_secret"] == "tfsec"
    st = c.get("/api/mbang/exec/areas/typeform").json(); assert st["oauth"]["account"] == "boss@example.com"
    assert not any(x in json.dumps(st) for x in ("tf_a", "tf_r", "tfsec"))


# ------------------------------------------------------------------ Kit
def test_kit_public_scope_pretty_start_exchange_refresh(app, net, creds):
    from operator_ai import exec_hub as hub
    c, tid = owner(app)
    net.on("POST", "app.kit.com/oauth/token", {"access_token": "kit_a1", "refresh_token": "kit_r1", "expires_in": 7200, "scope": "public"},
           {"access_token": "kit_a2", "refresh_token": "kit_r2", "expires_in": 7200})
    net.on("GET", "api.kit.com/v4/account", {"account": {"id": 3, "name": "Boss Co"}, "user": {"email": "boss@example.com"}})
    r = c.get("/oauth/kit/start", params={"area": "kit"}, follow_redirects=False)                 # pretty start alias
    assert r.status_code in (302, 303, 307) and r.headers["location"].startswith("https://app.kit.com/oauth/authorize?"), (r.status_code, r.headers.get("location"))
    u, q = _go(c, "kit", "kit")
    assert u.netloc == "app.kit.com" and q["scope"] == "public" and "code_challenge" not in q and q["redirect_uri"] == f"{BASE}/oauth/kit/callback"
    r = c.get("/oauth/kit/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert "connected=kit" in r.headers["location"], r.headers["location"]
    ex = [x for x in net.calls if x["url"].endswith("/oauth/token")][-1]; assert ex["data"]["client_secret"] == "kitsec" and ex["data"]["code"] == "CODE1"
    with tenancy.use(tid):
        oc._meta("kit", expires_at=time.time() + 60)
        assert hub._live_conn("kit")["token"] == "kit_a2" and oc.oauth_meta("kit")["refresh_token"] == "kit_r2"
    st = c.get("/api/mbang/exec/areas/kit").json(); assert st["oauth"]["account"] == "boss@example.com"
    assert not any(x in json.dumps(st) for x in ("kit_a", "kit_r", "kitsec"))


# ------------------------------------------------------------------ Close
def test_close_exchange_refresh_rotates_and_area_status(app, net, creds):
    from operator_ai import exec_hub as hub
    c, tid = owner(app)
    net.on("POST", "api.close.com/oauth2/token/", {"access_token": "cl_a1", "refresh_token": "cl_r1", "expires_in": 3600, "scope": "all.full_access offline_access"},
           {"access_token": "cl_a2", "refresh_token": "cl_r2", "expires_in": 3600})
    net.on("GET", "api.close.com/api/v1/me/", {"id": "user_1", "email": "boss@example.com", "organizations": [{"name": "Boss Co"}]})
    u, q = _go(c, "close", "close")
    assert u.netloc == "app.close.com" and q["client_id"] == "clid" and q["scope"] == "all.full_access offline_access" and q["redirect_uri"] == f"{BASE}/oauth/close/callback"
    r = c.get("/oauth/close/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert "connected=close" in r.headers["location"], r.headers["location"]
    ex = [x for x in net.calls if x["url"].endswith("/oauth2/token/")][-1]; assert ex["data"]["client_secret"] == "clsec" and ex["data"]["code"] == "CODE1"
    with tenancy.use(tid):
        oc._meta("close", expires_at=time.time() + 60)
        assert hub._live_conn("close")["token"] == "cl_a2" and oc.oauth_meta("close")["refresh_token"] == "cl_r2"
        rx = [x for x in net.calls if x["url"].endswith("/oauth2/token/")][-1]; assert rx["data"]["client_secret"] == "clsec" and rx["data"]["refresh_token"] == "cl_r1"
    st = c.get("/api/mbang/exec/areas/close").json(); assert st["oauth"]["account"] == "boss@example.com"
    assert not any(x in json.dumps(st) for x in ("cl_a", "cl_r", "clsec"))


# ------------------------------------------------------------------ Salesforce
def test_salesforce_pkce_four_scopes_instance_url_refresh_and_sandbox(app, net, creds, monkeypatch):
    from operator_ai import exec_hub as hub
    c, tid = owner(app)
    net.on("POST", "login.salesforce.com/services/oauth2/token", {"access_token": "sf_a1", "refresh_token": "sf_r1", "instance_url": "https://acme.my.salesforce.com",
                                                                 "id": "https://login.salesforce.com/id/00Dorg/005usr", "scope": "api refresh_token offline_access id"},
           {"access_token": "sf_a2", "instance_url": "https://acme.my.salesforce.com"})
    net.on("GET", "login.salesforce.com/id/00Dorg/005usr", {"user_id": "005usr", "organization_id": "00Dorg", "username": "boss@acme.example"})
    u, q = _go(c, "salesforce", "salesforce")
    assert u.netloc == "login.salesforce.com" and u.path == "/services/oauth2/authorize" and q["code_challenge_method"] == "S256"
    assert q["scope"].split(" ") == ["api", "refresh_token", "offline_access", "id"] and q["prompt"] == "consent" and q["client_id"] == "sfkey"
    assert q["redirect_uri"] == f"{BASE}/oauth/salesforce/callback"
    r = c.get("/oauth/salesforce/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert "connected=salesforce" in r.headers["location"], r.headers["location"]
    ex = [x for x in net.calls if x["url"].endswith("/oauth2/token")][-1]
    assert ex["data"]["client_secret"] == "sfsec" and len(ex["data"]["code_verifier"]) > 43
    with tenancy.use(tid):
        assert connections.get("salesforce")["instance_url"] == "https://acme.my.salesforce.com"
        oc._meta("salesforce", expires_at=time.time() + 60)
        assert hub._live_conn("salesforce")["token"] == "sf_a2" and oc.oauth_meta("salesforce")["refresh_token"] == "sf_r1"   # Salesforce keeps the refresh token
    st = c.get("/api/mbang/exec/areas/salesforce").json(); assert st["oauth"]["account"] == "boss@acme.example"
    assert not any(x in json.dumps(st) for x in ("sf_a", "sf_r", "sfsec"))
    monkeypatch.setenv("OPERATOR_SALESFORCE_MODE", "sandbox")
    u, q = _go(c, "salesforce", "salesforce"); assert u.netloc == "test.salesforce.com"


def test_salesforce_bad_instance_url_stores_nothing(app, net, creds):
    c, tid = owner(app)
    net.on("POST", "login.salesforce.com/services/oauth2/token", {"access_token": "sf_a1", "instance_url": "https://evil.example.com", "id": ""})
    u, q = _go(c, "salesforce", "salesforce")
    r = c.get("/oauth/salesforce/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert "connected=salesforce" not in r.headers["location"]
    with tenancy.use(tid): assert not (connections.get("salesforce") or {}).get("token")


# ------------------------------------------------------------------ Pipedrive
def test_pipedrive_basic_exchange_stores_api_domain_and_refresh(app, net, creds):
    from operator_ai import exec_hub as hub
    c, tid = owner(app)
    net.on("POST", "oauth.pipedrive.com/oauth/token", {"access_token": "pd_a1", "refresh_token": "pd_r1", "expires_in": 3599, "scope": "base,deals:full", "api_domain": "https://acme.pipedrive.com"},
           {"access_token": "pd_a2", "refresh_token": "pd_r2", "expires_in": 3599, "api_domain": "https://acme.pipedrive.com"})
    net.on("GET", "acme.pipedrive.com/api/v1/users/me", {"data": {"id": 5, "email": "boss@example.com", "company_name": "Acme"}})
    u, q = _go(c, "pipedrive", "pipedrive")
    assert u.netloc == "oauth.pipedrive.com" and q["client_id"] == "pdid" and "scope" not in q and q["redirect_uri"] == f"{BASE}/oauth/pipedrive/callback"
    r = c.get("/oauth/pipedrive/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert "connected=pipedrive" in r.headers["location"], r.headers["location"]
    ex = [x for x in net.calls if x["url"].endswith("/oauth/token")][-1]; assert ex["auth"] == ("pdid", "pdsec") and ex["data"]["code"] == "CODE1"
    with tenancy.use(tid):
        assert connections.get("pipedrive")["api_domain"] == "https://acme.pipedrive.com"
        oc._meta("pipedrive", expires_at=time.time() + 60)
        assert hub._live_conn("pipedrive")["token"] == "pd_a2" and oc.oauth_meta("pipedrive")["refresh_token"] == "pd_r2"
    st = c.get("/api/mbang/exec/areas/pipedrive").json(); assert st["oauth"]["account"] == "boss@example.com"
    assert not any(x in json.dumps(st) for x in ("pd_a", "pd_r", "pdsec"))


def test_pipedrive_bad_api_domain_stores_nothing(app, net, creds):
    c, tid = owner(app)
    net.on("POST", "oauth.pipedrive.com/oauth/token", {"access_token": "pd_a1", "api_domain": "https://evil.example.com"})
    u, q = _go(c, "pipedrive", "pipedrive")
    r = c.get("/oauth/pipedrive/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert "connected=pipedrive" not in r.headers["location"]
    with tenancy.use(tid): assert not (connections.get("pipedrive") or {}).get("token")


# ------------------------------------------------------------------ Keap
def test_keap_full_scope_echo_accepted_refresh_basic(app, net, creds):
    from operator_ai import exec_hub as hub
    c, tid = owner(app)
    net.on("POST", "api.infusionsoft.com/token", {"access_token": "kp_a1", "refresh_token": "kp_r1", "expires_in": 86400, "scope": "full|ab123.infusionsoft.com"},
           {"access_token": "kp_a2", "refresh_token": "kp_r2", "expires_in": 86400})
    net.on("GET", "/crm/rest/v1/oauth/connect/userinfo", {"sub": "9", "email": "boss@example.com"})
    u, q = _go(c, "keap", "keap")
    assert u.netloc == "accounts.infusionsoft.com" and q["scope"] == "full" and q["client_id"] == "kpid" and q["redirect_uri"] == f"{BASE}/oauth/keap/callback"
    r = c.get("/oauth/keap/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert "connected=keap" in r.headers["location"], r.headers["location"]
    ex = [x for x in net.calls if x["url"].endswith("/token")][-1]; assert ex["data"]["client_secret"] == "kpsec"
    with tenancy.use(tid):
        assert oc.oauth_meta("keap")["app"] == "ab123.infusionsoft.com"
        oc._meta("keap", expires_at=time.time() + 60)
        assert hub._live_conn("keap")["token"] == "kp_a2" and oc.oauth_meta("keap")["refresh_token"] == "kp_r2"
        rx = [x for x in net.calls if x["url"].endswith("/token")][-1]; assert rx["data"]["grant_type"] == "refresh_token" and rx["auth"] == ("kpid", "kpsec")
    st = c.get("/api/mbang/exec/areas/keap").json(); assert st["oauth"]["account"] == "boss@example.com"
    assert not any(x in json.dumps(st) for x in ("kp_a", "kp_r", "kpsec"))


# ------------------------------------------------------------------ ClickFunnels
def test_clickfunnels_exchange_and_endpoint_override(app, net, creds, monkeypatch):
    c, tid = owner(app)
    net.on("POST", "accounts.myclickfunnels.com/oauth/token", {"access_token": "cf_a1"})
    u, q = _go(c, "clickfunnels", "clickfunnels")
    assert u.netloc == "accounts.myclickfunnels.com" and u.path == "/oauth/authorize" and q["client_id"] == "cfid" and "scope" not in q
    assert q["redirect_uri"] == f"{BASE}/oauth/clickfunnels/callback"
    assert q["new_installation"] == "true" and q["grant_type"] == "authorization_code"
    r = c.get("/oauth/clickfunnels/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert "connected=clickfunnels" in r.headers["location"], r.headers["location"]
    ex = [x for x in net.calls if x["url"].endswith("/oauth/token")][-1]
    body = ex["json"] or ex["data"]
    assert body["client_secret"] == "cfsec" and body["code"] == "CODE1"
    assert (ex["headers"] or {}).get("User-Agent", "").startswith("MBangAI/")
    with tenancy.use(tid): assert connections.get("clickfunnels")["token"] == "cf_a1"
    st = c.get("/api/mbang/exec/areas/clickfunnels").json(); assert not any(x in json.dumps(st) for x in ("cf_a1", "cfsec"))
    monkeypatch.setenv("OPERATOR_CLICKFUNNELS_AUTHORIZE_URL", "https://login.myclickfunnels.example/oauth/authorize")
    u, q = _go(c, "clickfunnels", "clickfunnels"); assert u.netloc == "login.myclickfunnels.example"


# ------------------------------------------------------------------ Discord
GID = "123456789012345678"


def test_discord_bot_install_guild_refresh_and_revoke(app, net, creds):
    from operator_ai import exec_hub as hub
    c, tid = owner(app)
    net.on("POST", "discord.com/api/oauth2/token/revoke", {})
    net.on("POST", "discord.com/api/oauth2/token", {"access_token": "dc_a1", "refresh_token": "dc_r1", "expires_in": 604800,
           "scope": "identify guilds bot applications.commands", "guild": {"id": GID, "name": "Acme Coaching"}},
           {"access_token": "dc_a2", "refresh_token": "dc_r2", "expires_in": 604800})
    net.on("GET", "discord.com/api/users/@me", {"id": "42", "username": "boss"})
    u, q = _go(c, "discord", "community_discord")
    assert u.netloc == "discord.com" and u.path == "/oauth2/authorize" and q["client_id"] == "dcid"
    assert q["scope"] == "identify guilds bot applications.commands" and q["redirect_uri"] == f"{BASE}/oauth/discord/callback"
    perms = int(q["permissions"])
    for bit in (10, 11, 13, 14, 15, 16, 6, 31): assert perms & (1 << bit)
    assert not perms & (1 << 3) and not perms & (1 << 28)   # never Administrator or Manage Roles
    r = c.get("/oauth/discord/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert "connected=community_discord" in r.headers["location"], r.headers["location"]
    ex = [x for x in net.calls if x["url"].endswith("/oauth2/token")][-1]; assert ex["auth"] == ("dcid", "dcsec") and ex["data"]["code"] == "CODE1"
    with tenancy.use(tid):
        v = connections.get("discord"); assert (v["access_token"], v["guild_id"], v["guild_name"]) == ("dc_a1", GID, "Acme Coaching")
        oc._meta("discord", expires_at=time.time() + 60)
        assert hub._live_conn("community_discord")["access_token"] == "dc_a2" and oc.oauth_meta("discord")["refresh_token"] == "dc_r2"
    st = c.get("/api/mbang/exec/areas/community_discord").json(); assert st["oauth"]["account"] == "Acme Coaching"
    assert not any(x in json.dumps(st) for x in ("dc_a", "dc_r", "dcsec"))
    r = c.post("/api/oauth/discord/disconnect", json={"area": "community_discord"}); assert r.status_code == 200 and r.json()["connected"] is False
    rv = [x for x in net.calls if x["url"].endswith("/token/revoke")]; assert rv and rv[-1]["auth"] == ("dcid", "dcsec")


def test_discord_without_a_guild_is_stored_unverified(app, net, creds):
    c, tid = owner(app)
    net.on("POST", "discord.com/api/oauth2/token", {"access_token": "dc_a1", "scope": "identify guilds"})
    net.on("GET", "discord.com/api/users/@me", {"id": "42", "username": "boss"})
    u, q = _go(c, "discord", "community_discord")
    c.get("/oauth/discord/callback", params={"code": "C", "state": q["state"]}, follow_redirects=False)
    with tenancy.use(tid):
        assert not (connections.get("discord") or {}).get("guild_id")
        assert not (connections.identity("discord") or {}).get("verified")


# ------------------------------------------------------------------ Pinterest
def test_pinterest_two_areas_pkce_basic_refresh_and_wider_grant_refused(app, net, creds):
    from operator_ai import exec_hub as hub
    c, tid = owner(app)
    net.on("POST", "api.pinterest.com/v5/oauth/token",
           {"access_token": "pn_a1", "refresh_token": "pn_r1", "expires_in": 2592000, "scope": "user_accounts:read,boards:read,boards:write,pins:read,pins:write"},
           {"access_token": "pn_a2", "refresh_token": "pn_r2", "expires_in": 2592000},
           {"access_token": "pn_ads", "scope": "user_accounts:read,ads:read,ads:write,pins:write"})
    net.on("GET", "api.pinterest.com/v5/user_account", {"username": "acmecoach"})
    u, q = _go(c, "pinterest", "pinterest")
    assert u.netloc == "www.pinterest.com" and u.path == "/oauth/" and q["client_id"] == "pnid" and q["code_challenge_method"] == "S256"
    assert q["scope"] == "user_accounts:read boards:read boards:write pins:read pins:write" and q["redirect_uri"] == f"{BASE}/oauth/pinterest/callback"
    r = c.get("/oauth/pinterest/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert "connected=pinterest" in r.headers["location"], r.headers["location"]
    ex = [x for x in net.calls if x["url"].endswith("/oauth/token")][-1]; assert ex["auth"] == ("pnid", "pnsec") and ex["data"]["code_verifier"]
    with tenancy.use(tid):
        assert connections.get("pinterest")["token"] == "pn_a1"
        oc._meta("pinterest", expires_at=time.time() + 60)
        assert hub._live_conn("pinterest")["token"] == "pn_a2" and oc.oauth_meta("pinterest")["refresh_token"] == "pn_r2"
    st = c.get("/api/mbang/exec/areas/pinterest").json(); assert st["oauth"]["account"] == "acmecoach"
    assert not any(x in json.dumps(st) for x in ("pn_a", "pn_r", "pnsec"))
    u, q = _go(c, "pinterest", "pinterest_ads"); assert q["scope"] == "user_accounts:read ads:read ads:write"
    r = c.get("/oauth/pinterest/callback", params={"code": "CODE2", "state": q["state"]}, follow_redirects=False)
    assert "error" in r.headers["location"] or "oauth_error" in r.headers["location"], r.headers["location"]   # pins:write was not asked for here
    with tenancy.use(tid): assert not (connections.get("pinterest_ads") or {}).get("token")


# ------------------------------------------------------------------ LinkedIn
def test_linkedin_member_post_area_and_ads_area_scopes(app, net, creds, monkeypatch):
    c, tid = owner(app)
    net.on("POST", "linkedin.com/oauth/v2/accessToken", {"access_token": "li_a1", "expires_in": 5184000, "scope": "email,openid,profile,w_member_social"},
           {"access_token": "li_ads", "expires_in": 5184000, "scope": "email,openid,profile,r_ads,r_ads_reporting,rw_ads"})
    net.on("GET", "api.linkedin.com/v2/userinfo", {"sub": "abC12_x", "name": "Sam Boss", "email": "sam@example.com"})
    u, q = _go(c, "linkedin", "linkedin")
    assert u.netloc == "www.linkedin.com" and u.path == "/oauth/v2/authorization" and q["client_id"] == "liid"
    assert q["scope"] == "openid profile email w_member_social" and q["redirect_uri"] == f"{BASE}/oauth/linkedin/callback"
    r = c.get("/oauth/linkedin/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert "connected=linkedin" in r.headers["location"], r.headers["location"]
    ex = [x for x in net.calls if x["url"].endswith("/accessToken")][-1]; assert ex["data"]["client_secret"] == "lisec"
    with tenancy.use(tid):
        v = connections.get("linkedin"); assert (v["token"], v["person_urn"]) == ("li_a1", "urn:li:person:abC12_x")
        assert not oc.oauth_meta("linkedin").get("refresh_token") and oc.oauth_meta("linkedin")["expires_at"] > time.time()
    st = c.get("/api/mbang/exec/areas/linkedin").json(); assert st["oauth"]["account"] == "Sam Boss" and "li_a1" not in json.dumps(st)
    u, q = _go(c, "linkedin", "linkedin_ads"); assert q["scope"] == "openid profile email r_ads r_ads_reporting rw_ads"
    monkeypatch.setenv("OPERATOR_LINKEDIN_ORG_SCOPES", "1")
    u, q = _go(c, "linkedin", "linkedin"); assert q["scope"].endswith("w_organization_social r_organization_social")


# ------------------------------------------------------------------ PayPal
def test_paypal_sandbox_by_default_merchant_id_and_live_switch(app, net, creds, monkeypatch):
    c, tid = owner(app)
    monkeypatch.delenv("OPERATOR_PAYPAL_MODE", raising=False)
    net.on("POST", "api-m.sandbox.paypal.com/v1/oauth2/token", {"access_token": "pp_a1", "refresh_token": "pp_r1", "expires_in": 28800,
           "scope": "openid profile email https://uri.paypal.com/services/paypalattributes https://uri.paypal.com/services/invoicing"})
    net.on("GET", "api-m.sandbox.paypal.com/v1/identity/oauth2/userinfo", {"payer_id": "ABCDEFGH1234", "emails": [{"value": "shop@example.com", "primary": True}]})
    u, q = _go(c, "paypal", "paypal_pay")
    assert u.netloc == "www.sandbox.paypal.com" and u.path == "/signin/authorize" and q["client_id"] == "ppid"
    assert q["redirect_uri"] == f"{BASE}/oauth/paypal/callback" and "openid" in q["scope"]
    r = c.get("/oauth/paypal/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert "connected=paypal_pay" in r.headers["location"], r.headers["location"]
    ex = [x for x in net.calls if x["url"].endswith("/v1/oauth2/token")][-1]; assert ex["auth"] == ("ppid", "ppsec")
    with tenancy.use(tid):
        v = connections.get("paypal_pay"); assert (v["merchant_id"], v["email"]) == ("ABCDEFGH1234", "shop@example.com")
        assert oc.oauth_meta("paypal_pay")["mode"] == "sandbox"
    st = c.get("/api/mbang/exec/areas/paypal_pay").json(); assert not any(x in json.dumps(st) for x in ("pp_a1", "pp_r1", "ppsec"))
    monkeypatch.setenv("OPERATOR_PAYPAL_MODE", "live")
    u, q = _go(c, "paypal", "paypal_pay"); assert u.netloc == "www.paypal.com" and oc._url("paypal", "token") == "https://api-m.paypal.com/v1/oauth2/token"


# ------------------------------------------------------------------ Square
def test_square_sandbox_default_json_exchange_location_refresh_and_live_keys(app, net, creds, monkeypatch):
    from operator_ai import exec_hub as hub
    c, tid = owner(app)
    monkeypatch.delenv("OPERATOR_SQUARE_MODE", raising=False)
    net.on("POST", "connect.squareupsandbox.com/oauth2/token",
           {"access_token": "sq_a1", "refresh_token": "sq_r1", "expires_at": "2099-01-01T00:00:00Z", "merchant_id": "MLSANDBOX01"},
           {"access_token": "sq_a2", "refresh_token": "sq_r2", "expires_at": "2099-02-01T00:00:00Z", "merchant_id": "MLSANDBOX01"})
    net.on("GET", "connect.squareupsandbox.com/v2/locations", {"locations": [{"id": "LOC123456", "status": "ACTIVE", "merchant_id": "MLSANDBOX01", "business_name": "Shop"},
                                                                             {"id": "LOCOLD0001", "status": "INACTIVE"}]})
    u, q = _go(c, "square", "square_pay")
    assert u.netloc == "connect.squareupsandbox.com" and u.path == "/oauth2/authorize" and q["client_id"] == "sqsbid" and q["session"] == "false"
    assert "PAYMENTS_WRITE" in q["scope"].split(" ") and "INVOICES_WRITE" in q["scope"].split(" ") and "response_type" not in q
    assert q["redirect_uri"] == f"{BASE}/oauth/square/callback"
    r = c.get("/oauth/square/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert "connected=square_pay" in r.headers["location"], r.headers["location"]
    ex = [x for x in net.calls if x["url"].endswith("/oauth2/token")][-1]
    assert ex["json"]["client_id"] == "sqsbid" and ex["json"]["client_secret"] == "sqsbsec" and ex["json"]["code"] == "CODE1"
    with tenancy.use(tid):
        v = connections.get("square_pay"); assert (v["merchant_id"], v["location_id"]) == ("MLSANDBOX01", "LOC123456")
        assert oc.oauth_meta("square_pay")["expires_at"] > time.time() + 86400 * 365
        oc._meta("square_pay", expires_at=time.time() + 60)
        assert hub._live_conn("square_pay")["token"] == "sq_a2" and oc.oauth_meta("square_pay")["refresh_token"] == "sq_r2"
        rf = [x for x in net.calls if x["url"].endswith("/oauth2/token")][-1]; assert rf["json"]["grant_type"] == "refresh_token"
    st = c.get("/api/mbang/exec/areas/square_pay").json(); assert not any(x in json.dumps(st) for x in ("sq_a", "sq_r", "sqsbsec"))
    monkeypatch.setenv("OPERATOR_SQUARE_MODE", "live")
    u, q = _go(c, "square", "square_pay")
    assert u.netloc == "connect.squareup.com" and q["client_id"] == "sqprid" and oc.creds("square") == ("sqprid", "sqprsec")
    monkeypatch.delenv("OPERATOR_SQUARE_PROD_SECRET")
    assert oc.missing("square") == ["OPERATOR_SQUARE_PROD_SECRET"]   # live never falls back to the sandbox keys


def test_square_local_redirect_accepted_when_public_base_is_localhost(app, net, creds, monkeypatch):
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "http://localhost:8850")
    assert oc.redirect_allowed("http://localhost:8850/oauth/square/callback", "square")
    assert not oc.redirect_allowed("http://localhost:8850/oauth/square/callback?x=1", "square")
    assert not oc.redirect_allowed("http://evil.example.com/oauth/square/callback", "square")


# ------------------------------------------------------------------ Whop
def test_whop_pkce_json_exchange_keeps_company_refresh_rotates_and_sandbox(app, net, creds, monkeypatch):
    from operator_ai import exec_hub as hub
    c, tid = owner(app)
    monkeypatch.delenv("OPERATOR_WHOP_MODE", raising=False); monkeypatch.delenv("OPERATOR_WHOP_SCOPES", raising=False)
    net.on("POST", "api.whop.com/oauth/token", {"access_token": "wh_a1", "refresh_token": "wh_r1", "expires_in": 3600},
           {"access_token": "wh_a2", "refresh_token": "wh_r2", "expires_in": 3600})
    net.on("GET", "api.whop.com/oauth/userinfo", {"sub": "user_abc123", "email": "owner@example.com"})
    u, q = _go(c, "whop", "whop")
    assert u.netloc == "api.whop.com" and u.path == "/oauth/authorize" and q["client_id"] == "app_whopid" and q["code_challenge_method"] == "S256"
    assert "checkout_configuration:create" in q["scope"].split(" ") and q["redirect_uri"] == f"{BASE}/oauth/whop/callback"
    with tenancy.use(tid): connections.save("whop", {"company_id": "biz_keepme123"}, "test")
    r = c.get("/oauth/whop/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert "connected=whop" in r.headers["location"], r.headers["location"]
    ex = [x for x in net.calls if x["url"].endswith("/oauth/token")][-1]
    assert ex["json"]["client_id"] == "app_whopid" and ex["json"]["code"] == "CODE1" and len(ex["json"]["code_verifier"]) > 40
    with tenancy.use(tid):
        v = connections.get("whop"); assert v["company_id"] == "biz_keepme123" and v["token"] == "wh_a1"
        oc._meta("whop", expires_at=time.time() + 60)
        assert hub._live_conn("whop")["token"] == "wh_a2" and oc.oauth_meta("whop")["refresh_token"] == "wh_r2"
        rf = [x for x in net.calls if x["url"].endswith("/oauth/token")][-1]["json"]   # t963u: Whop refuses a refresh without the client secret
        assert rf["grant_type"] == "refresh_token" and rf["refresh_token"] == "wh_r1" and rf["client_id"] == "app_whopid" and rf.get("client_secret")
    st = c.get("/api/mbang/exec/areas/whop").json(); assert not any(x in json.dumps(st) for x in ("wh_a", "wh_r", "whsec"))
    monkeypatch.setenv("OPERATOR_WHOP_MODE", "sandbox")
    u, q = _go(c, "whop", "whop"); assert u.netloc == "sandbox-api.whop.com" and oc._url("whop", "token") == "https://sandbox-api.whop.com/oauth/token"
    monkeypatch.setenv("OPERATOR_WHOP_SCOPES", "openid email member:basic:read")
    u, q = _go(c, "whop", "whop"); assert q["scope"] == "openid email member:basic:read"


# ------------------------------------------------------------------ QuickBooks
def test_quickbooks_stores_realm_id_sandbox_host_refresh_and_revoke(app, net, creds, monkeypatch):
    from operator_ai import exec_hub as hub
    c, tid = owner(app)
    monkeypatch.delenv("OPERATOR_QUICKBOOKS_MODE", raising=False)
    net.on("POST", "oauth.platform.intuit.com/oauth2/v1/tokens/bearer", {"access_token": "qb_a1", "refresh_token": "qb_r1", "expires_in": 3600},
           {"access_token": "qb_a2", "refresh_token": "qb_r2", "expires_in": 3600})
    net.on("GET", "sandbox-quickbooks.api.intuit.com/v3/company/9130355/companyinfo/9130355", {"CompanyInfo": {"CompanyName": "Sandbox Co"}})
    net.on("POST", "developer.api.intuit.com/v2/oauth2/tokens/revoke", {})
    u, q = _go(c, "quickbooks", "quickbooks")
    assert u.netloc == "appcenter.intuit.com" and q["scope"] == "com.intuit.quickbooks.accounting" and q["redirect_uri"] == f"{BASE}/oauth/quickbooks/callback"
    r = c.get("/oauth/quickbooks/callback", params={"code": "CODE1", "state": q["state"], "realmId": "9130355"}, follow_redirects=False)
    assert "connected=quickbooks" in r.headers["location"], r.headers["location"]
    ex = [x for x in net.calls if x["url"].endswith("/tokens/bearer")][-1]; assert ex["auth"] == ("qbid", "qbsec") and ex["data"]["code"] == "CODE1"
    with tenancy.use(tid):
        assert connections.get("quickbooks")["realm_id"] == "9130355" and oc.oauth_meta("quickbooks")["account"] == "Sandbox Co"
        oc._meta("quickbooks", expires_at=time.time() + 60)
        assert hub._live_conn("quickbooks")["token"] == "qb_a2" and oc.oauth_meta("quickbooks")["refresh_token"] == "qb_r2"
        assert oc.revoke("quickbooks") == "revoked at QuickBooks"
        rv = [x for x in net.calls if x["url"].endswith("/tokens/revoke")][-1]; assert rv["json"] == {"token": "qb_r2"} and rv["auth"] == ("qbid", "qbsec")
    st = c.get("/api/mbang/exec/areas/quickbooks").json(); assert not any(x in json.dumps(st) for x in ("qb_a", "qb_r", "qbsec"))


def test_quickbooks_callback_without_realm_stores_nothing(app, net, creds):
    c, tid = owner(app)
    net.on("POST", "oauth.platform.intuit.com/oauth2/v1/tokens/bearer", {"access_token": "qb_a1"})
    u, q = _go(c, "quickbooks", "quickbooks")
    r = c.get("/oauth/quickbooks/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert "oauth_error" in r.headers["location"] and not net.calls
    with tenancy.use(tid): assert not (connections.get("quickbooks") or {}).get("token")


# ------------------------------------------------------------------ Xero
XT1, XT2 = "11111111-2222-3333-4444-555555555555", "66666666-7777-8888-9999-000000000000"


def test_xero_pkce_single_org_stores_tenant_and_refresh(app, net, creds, monkeypatch):
    from operator_ai import exec_hub as hub
    c, tid = owner(app)
    monkeypatch.delenv("OPERATOR_XERO_SCOPES", raising=False)
    net.on("POST", "identity.xero.com/connect/token", {"access_token": "xe_a1", "refresh_token": "xe_r1", "expires_in": 1800, "scope": "openid accounting.invoices"},
           {"access_token": "xe_a2", "refresh_token": "xe_r2", "expires_in": 1800})
    net.on("GET", "api.xero.com/connections", [{"tenantId": XT1, "tenantType": "ORGANISATION", "tenantName": "Demo Co"}])
    u, q = _go(c, "xero", "xero")
    assert u.netloc == "login.xero.com" and q["code_challenge_method"] == "S256" and q["client_id"] == "xeid"
    sc = q["scope"].split(" "); assert "accounting.invoices" in sc and "offline_access" in sc and "accounting.transactions" not in sc
    r = c.get("/oauth/xero/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert "connected=xero" in r.headers["location"], r.headers["location"]
    ex = [x for x in net.calls if x["url"].endswith("/connect/token")][-1]; assert ex["auth"] == ("xeid", "xesec") and ex["data"]["code_verifier"]
    with tenancy.use(tid):
        assert connections.get("xero")["tenant_id"] == XT1 and oc.oauth_meta("xero")["account"] == "Demo Co"
        oc._meta("xero", expires_at=time.time() + 60)
        assert hub._live_conn("xero")["token"] == "xe_a2" and oc.oauth_meta("xero")["refresh_token"] == "xe_r2"
    st = c.get("/api/mbang/exec/areas/xero").json(); assert not any(x in json.dumps(st) for x in ("xe_a", "xe_r", "xesec"))


def test_xero_several_orgs_leave_tenant_to_pick(app, net, creds):
    c, tid = owner(app)
    net.on("POST", "identity.xero.com/connect/token", {"access_token": "xe_a1", "refresh_token": "xe_r1", "expires_in": 1800})
    net.on("GET", "api.xero.com/connections", [{"tenantId": XT1, "tenantType": "ORGANISATION", "tenantName": "A"},
                                               {"tenantId": XT2, "tenantType": "ORGANISATION", "tenantName": "B"}])
    u, q = _go(c, "xero", "xero")
    c.get("/oauth/xero/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    with tenancy.use(tid):
        assert not connections.get("xero").get("tenant_id") and [o["name"] for o in oc.oauth_meta("xero")["orgs"]] == ["A", "B"]


# ------------------------------------------------------------------ Canva
def test_canva_pkce_basic_exchange_identity_refresh_and_revoke(app, net, creds):
    from operator_ai import exec_hub as hub
    c, tid = owner(app)
    sc = "design:content:read design:content:write design:meta:read asset:read asset:write profile:read"   # t961u: brand-template scopes are Enterprise-only and opt-in
    net.on("POST", "api.canva.com/rest/v1/oauth/token", {"access_token": "cv_a1", "refresh_token": "cv_r1", "expires_in": 14400, "scope": sc},
           {"access_token": "cv_a2", "refresh_token": "cv_r2", "expires_in": 14400, "scope": sc})
    net.on("GET", "api.canva.com/rest/v1/users/me/profile", {"profile": {"display_name": "Coach Jo"}})
    net.on("GET", "api.canva.com/rest/v1/users/me", {"team_user": {"user_id": "UAbc123", "team_id": "TAbc123"}})
    net.on("POST", "api.canva.com/rest/v1/oauth/revoke", {})
    u, q = _go(c, "canva", "canva")
    assert u.netloc == "www.canva.com" and u.path == "/api/oauth/authorize" and q["code_challenge_method"] == "S256" and len(q["code_challenge"]) > 40
    assert "design:content:write" in q["scope"].split(" ") and q["redirect_uri"] == f"{BASE}/oauth/canva/callback"
    r = c.get("/oauth/canva/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert "connected=canva" in r.headers["location"], r.headers["location"]
    ex = [x for x in net.calls if x["url"].endswith("/oauth/token")][-1]; assert ex["auth"] == ("cvid", "cvsec") and ex["data"]["code_verifier"]
    with tenancy.use(tid):
        assert connections.get("canva")["user_id"] == "UAbc123" and oc.oauth_meta("canva")["account"] == "Coach Jo"
        oc._meta("canva", expires_at=time.time() + 60)
        assert hub._live_conn("canva")["token"] == "cv_a2" and oc.oauth_meta("canva")["refresh_token"] == "cv_r2"
        assert oc.revoke("canva") == "revoked at Canva"
    st = c.get("/api/mbang/exec/areas/canva").json(); assert not any(x in json.dumps(st) for x in ("cv_a", "cv_r", "cvsec"))


def test_canva_local_redirect_is_127_0_0_1(app, net, creds, monkeypatch):
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "http://127.0.0.1:8850")
    assert oc.redirect_uri("canva") == "http://127.0.0.1:8850/oauth/canva/callback" and oc.redirect_allowed(oc.redirect_uri("canva"), "canva")


# ------------------------------------------------------------------ Vimeo
def test_vimeo_basic_exchange_no_refresh_and_revoke(app, net, creds):
    c, tid = owner(app)
    net.on("POST", "api.vimeo.com/oauth/access_token", {"access_token": "vm_a1", "token_type": "bearer", "scope": "public private edit upload delete interact",
           "user": {"uri": "/users/42", "name": "Coach Jo", "link": "https://vimeo.com/user42"}})
    net.on("DELETE", "api.vimeo.com/tokens", {})
    u, q = _go(c, "vimeo", "vimeo")
    assert u.netloc == "api.vimeo.com" and u.path == "/oauth/authorize" and q["scope"] == "public private edit upload delete interact"
    r = c.get("/oauth/vimeo/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert "connected=vimeo" in r.headers["location"], r.headers["location"]
    ex = [x for x in net.calls if x["url"].endswith("/oauth/access_token")][-1]; assert ex["auth"] == ("vmid", "vmsec") and ex["data"]["code"] == "CODE1"
    with tenancy.use(tid):
        assert connections.get("vimeo")["token"] == "vm_a1" and oc.oauth_meta("vimeo")["account"] == "Coach Jo" and not oc.oauth_meta("vimeo").get("refresh_token")
        assert oc.revoke("vimeo") == "revoked at Vimeo"
    st = c.get("/api/mbang/exec/areas/vimeo").json(); assert not any(x in json.dumps(st) for x in ("vm_a1", "vmsec"))


# ------------------------------------------------------------------ TikTok Content Posting
def test_tiktok_content_sandbox_keys_pretty_callback_refresh_and_production_switch(app, net, creds, monkeypatch):
    from operator_ai import exec_hub as hub
    c, tid = owner(app)
    monkeypatch.delenv("OPERATOR_TIKTOK_CONTENT_MODE", raising=False)
    sc = "user.info.basic,user.info.profile,user.info.stats,video.list,video.upload,video.publish"
    net.on("POST", "open.tiktokapis.com/v2/oauth/token/", {"access_token": "tt_a1", "refresh_token": "tt_r1", "expires_in": 86400, "open_id": "oid_123", "scope": sc},
           {"access_token": "tt_a2", "refresh_token": "tt_r2", "expires_in": 86400, "open_id": "oid_123", "scope": sc})
    net.on("GET", "open.tiktokapis.com/v2/user/info/", {"data": {"user": {"open_id": "oid_123", "display_name": "coachjo"}}, "error": {"code": "ok"}})
    r = c.post("/api/oauth/tiktok_content/start", json={"area": "tiktok_content"}); assert r.status_code == 200, r.text
    u = urllib.parse.urlsplit(r.json()["url"]); q = dict(urllib.parse.parse_qsl(u.query))
    assert u.netloc == "www.tiktok.com" and u.path == "/v2/auth/authorize/" and q["client_key"] == "ttsbkey" and "client_id" not in q
    assert q["scope"] == sc and q["redirect_uri"] == f"{BASE}/oauth/tiktok/callback"
    r = c.get("/oauth/tiktok/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert "connected=tiktok_content" in r.headers["location"], r.headers["location"]
    ex = [x for x in net.calls if x["url"].endswith("/oauth/token/")][-1]
    assert ex["data"]["client_key"] == "ttsbkey" and ex["data"]["client_secret"] == "ttsbsec" and ex["data"]["code"] == "CODE1"
    with tenancy.use(tid):
        assert connections.get("tiktok_content")["open_id"] == "oid_123" and oc.oauth_meta("tiktok_content")["mode"] == "sandbox"
        oc._meta("tiktok_content", expires_at=time.time() + 60)
        assert hub._live_conn("tiktok_content")["token"] == "tt_a2" and oc.oauth_meta("tiktok_content")["refresh_token"] == "tt_r2"
        rf = [x for x in net.calls if x["url"].endswith("/oauth/token/")][-1]; assert rf["data"]["grant_type"] == "refresh_token" and rf["data"]["client_key"] == "ttsbkey"
    st = c.get("/api/mbang/exec/areas/tiktok_content").json(); assert not any(x in json.dumps(st) for x in ("tt_a", "tt_r", "ttsbsec"))
    n = len(net.calls)
    monkeypatch.setenv("OPERATOR_TIKTOK_CONTENT_MODE", "production")
    assert oc.creds("tiktok_content") == ("ttprkey", "ttprsec") and len(net.calls) == n
    monkeypatch.delenv("OPERATOR_TIKTOK_CONTENT_CLIENT_SECRET")
    assert oc.missing("tiktok_content") == ["OPERATOR_TIKTOK_CONTENT_CLIENT_SECRET"]   # production never falls back to sandbox keys


def test_tiktok_content_missing_sandbox_keys_is_409(app, net, creds, monkeypatch):
    c, tid = owner(app)
    monkeypatch.delenv("OPERATOR_TIKTOK_CONTENT_MODE", raising=False); monkeypatch.delenv("OPERATOR_TIKTOK_SANDBOX_CLIENT_SECRET")
    r = c.post("/api/oauth/tiktok_content/start", json={"area": "tiktok_content"}); assert r.status_code == 409 and not net.calls


# ------------------------------------------------------------------ Figma
def test_figma_pkce_basic_exchange_and_refresh_keeps_refresh_token(app, net, creds):
    from operator_ai import exec_hub as hub
    c, tid = owner(app)
    net.on("POST", "api.figma.com/v1/oauth/token", {"access_token": "fg_a1", "refresh_token": "fg_r1", "expires_in": 7776000, "user_id_string": "123"})
    net.on("POST", "api.figma.com/v1/oauth/refresh", {"access_token": "fg_a2", "expires_in": 7776000})
    net.on("GET", "api.figma.com/v1/me", {"id": "123", "handle": "coachjo", "email": "jo@example.com"})
    u, q = _go(c, "figma", "figma")
    assert u.netloc == "www.figma.com" and u.path == "/oauth" and q["code_challenge_method"] == "S256"
    sc = q["scope"].split(" "); assert "file_comments:write" in sc and "files:read" not in sc and "file_read" not in sc
    r = c.get("/oauth/figma/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert "connected=figma" in r.headers["location"], r.headers["location"]
    ex = [x for x in net.calls if x["url"].endswith("/oauth/token")][-1]; assert ex["auth"] == ("fgid", "fgsec") and ex["data"]["code_verifier"]
    with tenancy.use(tid):
        assert oc.oauth_meta("figma")["account"] == "coachjo"
        oc._meta("figma", expires_at=time.time() + 60)
        assert hub._live_conn("figma")["token"] == "fg_a2" and oc.oauth_meta("figma")["refresh_token"] == "fg_r1"   # Figma reuses the refresh token
    st = c.get("/api/mbang/exec/areas/figma").json(); assert not any(x in json.dumps(st) for x in ("fg_a", "fg_r", "fgsec"))


def test_bare_connect_starts_oauth_without_an_area(app, net, creds):
    """Master II-8: Settings' Connect (GET or POST .../start with no area) was a 400; it now starts the provider's first area. Start only."""
    c, _ = owner(app)
    for prov in ("google", "calendly"):
        r = c.get(f"/api/oauth/{prov}/start", follow_redirects=False); assert r.status_code == 303, (prov, r.status_code, r.text[:200])
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(r.headers["location"]).query))
        if prov == "google": q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(q["go"]).query))   # t943u: through the pre-consent notice
        assert len(q["state"]) > 30
        r = c.post(f"/api/oauth/{prov}/start", json={}); assert r.status_code == 200 and r.json()["url"].startswith("https://"), r.text
    assert net.calls == [] or all("token" not in x["url"] for x in net.calls)   # nothing was exchanged
