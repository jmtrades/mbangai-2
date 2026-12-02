"""connectors-live (t867u, 2 Dec): what loading every live authorize URL in a real browser found.
 - Google's redirect_uri_mismatch hides in a base64 authError on a 302 to /signin/oauth/error: now caught.
 - PayPal's 200 "We're sorry ... (invalid scope)" page: now caught (an error title + an OAuth code).
 - Square sandbox only fails one redirect later ("first launch the seller test account"): redirects are followed (max 2, never to us).
 - A Cloudflare challenge (Canva) is inconclusive, not a rejection, and clears an earlier probe's false rejection.
 - The Instagram + Facebook Page card is one-click Connect with Meta (Page posting + inbox scopes, no ad spend), not a token form."""
import base64, urllib.parse
import pytest
from operator_ai import connector_states as CS, oauth_connect as oc, connections, meta_ads
from tests.test_launch_final_a4_connectors import _R


class _H(_R):
    def __init__(self, status=200, text="", loc="", headers=None):
        super().__init__(status, text, loc); self.headers = {**self.headers, **(headers or {})}


@pytest.fixture
def creds(monkeypatch):
    for p in ("google", "paypal", "square", "canva", "notion", "whop"):
        for n in oc._envn(p): monkeypatch.setenv(n, "TEST-" + n)
        assert not oc.missing(p), p
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://mbangai.com")
    puts = {}
    monkeypatch.setattr(CS, "_put", lambda p, st, why: puts.__setitem__(p, (st, why)))
    monkeypatch.setattr(CS, "_row", lambda p: ({"state": puts[p][0], "reason": puts[p][1]} if p in puts else None))
    return puts


def _google_err(code):
    blob = base64.urlsafe_b64encode(b"\n\x15" + code.encode() + b"\x12\x10some localized text").decode().rstrip("=")
    return "https://accounts.google.com/signin/oauth/error?" + urllib.parse.urlencode({"authError": blob, "client_id": "x", "flowName": "GeneralOAuthFlow"})


def test_google_redirect_mismatch_inside_auth_error_is_caught(creds):
    out = CS.probe("google", get=lambda u: _H(302, loc=_google_err("redirect_uri_mismatch")))
    assert out and out[0] == "redirect_not_registered" and "redirect_uri_mismatch" in out[1]
    assert CS.start_blocked("google")


def test_google_other_oauth_error_is_a_rejection(creds):
    out = CS.probe("google", get=lambda u: _H(302, loc=_google_err("invalid_client")))
    assert out and out[0] == "provider_rejected"


def test_paypal_sorry_page_with_invalid_scope_is_caught(creds):
    page = "<html><head><title>We're sorry</title></head><body>This action isn't supported. (invalid scope)</body></html>"
    out = CS.probe("paypal", get=lambda u: _H(200, page))
    assert out and out[0] == "provider_rejected" and "invalid_scope" in out[1]


def test_normal_login_page_mentioning_error_codes_in_js_is_fine(creds):
    page = '<html><head><title>Log in to Notion</title></head><script>var E={"invalid_scope":"x","invalid_client":"y"}</script></html>'
    assert CS.probe("notion", get=lambda u: _H(200, page)) is None and not CS.start_blocked("notion")


def test_square_sandbox_error_after_one_redirect_is_caught(creds):
    seen = []
    def get(u):
        seen.append(u)
        if len(seen) == 1: return _H(302, loc="https://squareupsandbox.com/oauth2/authorize?client_id=x")
        return _H(400, '{"error":"To start the OAuth flow for a sandbox account, first launch the seller test account from the Developer Console."}')
    out = CS.probe("square", get=get)
    assert len(seen) == 2 and seen[1].startswith("https://squareupsandbox.com/")
    assert out and out[0] == "provider_rejected" and "OPERATOR_SQUARE_MODE=live" in out[1]


def test_redirects_are_bounded_and_never_followed_back_to_us(creds):
    seen = []
    assert CS.probe("notion", get=lambda u: seen.append(u) or _H(302, loc="https://mbangai.com/oauth/notion/callback?code=x")) is None
    assert len(seen) == 1
    seen.clear(); n = iter(range(100))
    assert CS.probe("notion", get=lambda u: seen.append(u) or _H(302, loc=f"https://login.example.invalid/{next(n)}")) is None
    assert len(seen) == CS.PROBE_MAX_HOPS + 1


def test_cloudflare_challenge_is_inconclusive_and_clears_an_earlier_false_rejection(creds):
    CS._put("canva", "provider_rejected", "The provider's sign-in page answered HTTP 403.")   # what live d2e32bd5 records for Canva
    assert CS.start_blocked("canva")
    wall = _H(403, "<html><title>Just a moment...</title>cloudflare challenge</html>", headers={"Cf-Mitigated": "challenge", "Server": "cloudflare"})
    assert CS.probe("canva", get=lambda u: wall) is None
    assert not CS.start_blocked("canva")


def test_plain_403_and_4xx_errors_still_reject(creds):
    assert CS.probe("whop", get=lambda u: _H(403, "forbidden"))[0] == "provider_rejected"
    assert CS.probe("whop", get=lambda u: _H(403, "<title>Just a moment</title> invalid_client"))[0] == "provider_rejected"   # a real code wins


def test_token_exchange_rejection_is_not_cleared_by_a_bot_wall(creds):
    CS.record_rejected("canva", "invalid_client: bad secret")
    assert CS.probe("canva", get=lambda u: _H(403, "x", headers={"cf-mitigated": "challenge"})) is None
    assert CS.start_blocked("canva")


def test_instagram_facebook_card_is_one_click_meta_connect_not_a_token_form():
    st = {x["id"]: x for x in connections.status(for_member=False)}
    k = st["social_meta"]["connect"]
    assert k["kind"] == "oauth" and k["start"] == "meta" and k["button"] == "Connect with Meta" and k.get("access") == "social"
    assert st["meta_ads"]["connect"]["kind"] == "oauth" and not st["meta_ads"]["connect"].get("access")


def test_social_access_asks_for_posting_and_inbox_but_never_ad_spend(monkeypatch):
    monkeypatch.setattr(meta_ads, "app_config", lambda: {"ready": True, "app_id": "123", "config_id": "", "config_id_read": ""})
    monkeypatch.setattr(meta_ads, "init", lambda: None)
    monkeypatch.setattr(meta_ads.db, "x", lambda *a, **k: None); monkeypatch.setattr(meta_ads.db, "audit", lambda *a, **k: None)
    sc = lambda u: set(urllib.parse.parse_qs(urllib.parse.urlsplit(u).query)["scope"][0].split(","))
    social = sc(meta_ads.oauth_start("https://mbangai.com/api/assistant/meta/oauth/callback", "owner", social=True))
    read = sc(meta_ads.oauth_start("https://mbangai.com/api/assistant/meta/oauth/callback", "owner"))
    assert {"pages_manage_posts", "instagram_content_publish", "pages_messaging", "instagram_manage_messages"} <= social
    assert read <= social and not ({"ads_management", "pages_manage_ads", "business_management"} & social)
    assert "pages_manage_posts" not in read


def test_card_ui_passes_the_access_mode_to_meta_start():
    from pathlib import Path
    ui = (Path(__file__).resolve().parents[1] / "web" / "src" / "components" / "connections.tsx").read_text(encoding="utf-8")
    assert "/oauth/start${k.access ? `?access=${encodeURIComponent(k.access)}` : \"\"}" in ui


def test_hop_after_the_authorize_endpoint_needs_an_explicit_error(creds):
    """Pipedrive / monday login pages answer 401 / 406 to a script but load in a browser: a bare status there is not a rejection."""
    seen = []
    def get(u):
        seen.append(u)
        return _H(302, loc="https://oauth.example.invalid/auth/login") if len(seen) == 1 else _H(406, "Not Acceptable")
    assert CS.probe("notion", get=get) is None and len(seen) == 2 and not CS.start_blocked("notion")
    seen.clear()
    assert CS.probe("notion", get=lambda u: seen.append(u) or _H(401, '{"error":"unauthorized access"}')) [0] == "provider_rejected"   # hop 0 still counts


def test_default_probe_asks_for_html_like_a_browser(creds, monkeypatch):
    import requests
    got = {}
    class _Resp(_H): pass
    def fake_get(u, **kw): got.update(kw.get("headers") or {}); return _Resp(200, "<title>Log in</title>")
    monkeypatch.setattr(requests, "get", fake_get)
    assert CS.probe("notion") is None
    assert got.get("Accept", "").startswith("text/html") and "MBang AI connector check" in got.get("User-Agent", "")
