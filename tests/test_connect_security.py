"""Connect / OAuth security pass (W6, docs/SECURITY_CONNECT.md): platform secrets never land in a workspace vault, a workspace can't
forge a platform reference or repoint a platform-keyed Stripe grant, redirect URIs can't be built on a spoofed host, minimal scopes,
state/PKCE, revoke + wipe on disconnect, and tokens are encrypted at rest (no plaintext on disk)."""
import json
import pytest
from operator_ai import tenancy, connections, oauth_connect as oc
from tests.exec_fakes import net  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_oauth_connect import ENV, BASE, creds, _go, _cb  # noqa: F401


@pytest.fixture(autouse=True)
def _connectors_switched_visible(monkeypatch):
    """L-08: Google, Calendly, HighLevel and TikTok are hidden from members at launch (member_features connect.*). This file tests the
    OAuth plumbing they will use once unhidden, so it runs with them switched visible; hidden = 404 is covered by test_L08_*."""
    from operator_ai import member_features as MF
    for k in [k for k in MF.FEATURES if k.startswith("connect.")]: monkeypatch.setitem(MF.FEATURES, k, {**MF.FEATURES[k], "visible": True})
    import os; monkeypatch.setenv("OPERATOR_PROVIDERS_READY", ",".join(x for x in (os.environ.get("OPERATOR_PROVIDERS_READY", ""), "stripe") if x))   # launch-push: Stripe Connect is gated until MBang's own Connect app is confirmed

def _vault_plain(tid):
    with tenancy.use(tid): return json.dumps(connections._load())

def test_platform_secrets_stay_out_of_workspace_vault(app, net, creds):
    c, tid = owner(app)
    net.on("POST", "oauth2.googleapis.com/token", {"access_token": "ya29", "refresh_token": "1//rt", "expires_in": 3599})
    net.on("GET", "openidconnect.googleapis.com/v1/userinfo", {"email": "boss@example.com"})
    net.on("POST", "connect.stripe.com/oauth/token", {"stripe_user_id": "acct_9", "livemode": False})
    _cb(c, "google", _go(c, "google", "sheets")[1]); _cb(c, "stripe", _go(c, "stripe", "stripe_pay")[1])
    raw = _vault_plain(tid)
    assert "gsec" not in raw and "sk_plat" not in raw and "@platform:OPERATOR_STRIPE_PLATFORM_SECRET_KEY" in raw
    with tenancy.use(tid):   # resolved at use time, so the areas work unchanged
        assert connections.get("sheets")["client_secret"] == "gsec" and connections.get("stripe_pay", "secret_key") == "sk_plat"

def test_workspace_cannot_forge_reference_or_repoint_stripe(app, net, creds):
    c, tid = owner(app)
    net.on("POST", "connect.stripe.com/oauth/token", {"stripe_user_id": "acct_9"})
    _cb(c, "stripe", _go(c, "stripe", "stripe_pay")[1])
    r = c.post("/api/mbang/exec/areas/stripe_pay/connect", json={"values": {"account_id": "acct_OTHER"}, "test": False})
    assert r.status_code == 400
    r = c.post("/api/mbang/exec/areas/publish_site/connect", json={"values": {"token": "@platform:OPERATOR_STRIPE_PLATFORM_SECRET_KEY"}, "test": False})
    assert r.status_code == 400
    with tenancy.use(tid):
        assert connections.get("stripe_pay", "account_id") == "acct_9" and connections.get("netlify", "token") in (None, "")
        with pytest.raises(ValueError): connections.save("netlify", {"token": " @platform:OPERATOR_GOOGLE_CLIENT_SECRET"}, "t")
    # own key typed by hand replaces the platform reference entirely (then the account id is theirs to set)
    r = c.post("/api/mbang/exec/areas/stripe_pay/connect", json={"values": {"secret_key": "rk_test_own", "account_id": "acct_OWN"}, "test": False})
    assert r.status_code == 400   # still pinned in the same save: disconnect first

def test_unknown_reference_resolves_to_nothing():
    assert connections._resolve("@platform:OPERATOR_ADMIN_PASSWORD") == "" and connections._resolve("x") == "x"

@pytest.mark.parametrize("host,ok", [("127.0.0.1:8881", True), ("localhost", True), ("evil.example", False), ("a.test@evil.example", False),
                                     ("evil.example/x", False), ("", False)])
def test_redirect_host_allowlist(monkeypatch, host, ok):
    monkeypatch.setattr(oc, "_secret_file", lambda: {}); monkeypatch.delenv("OPERATOR_PUBLIC_URL", raising=False)
    monkeypatch.delenv("OPERATOR_ALLOWED_HOSTS", raising=False)
    monkeypatch.setattr(oc.config, "DATA_DIR", oc.config.DATA_DIR / "no-tunnel-here")
    class Req:
        headers = {"host": host, "x-forwarded-host": "evil.example", "x-forwarded-proto": "https"}
        class url: scheme = "http"; netloc = host
    b = oc.public_base(Req())
    assert (b == f"http://{host}") == ok
    if not ok: assert b.startswith("http://127.0.0.1:")
    assert "evil" not in b

def test_forwarded_host_only_with_trusted_proxy(monkeypatch):
    monkeypatch.setattr(oc, "_secret_file", lambda: {}); monkeypatch.delenv("OPERATOR_PUBLIC_URL", raising=False)
    monkeypatch.setattr(oc.config, "DATA_DIR", oc.config.DATA_DIR / "no-tunnel-here")
    monkeypatch.setenv("OPERATOR_TRUST_PROXY", "1"); monkeypatch.setenv("OPERATOR_ALLOWED_HOSTS", "app.example.com")
    class Req:
        headers = {"host": "127.0.0.1", "x-forwarded-host": "app.example.com", "x-forwarded-proto": "https"}
        class url: scheme = "http"; netloc = "127.0.0.1"
    assert oc.public_base(Req()) == "https://app.example.com"
    Req.headers = {**Req.headers, "x-forwarded-host": "evil.example"}
    assert "evil" not in oc.public_base(Req())

def test_google_scopes_minimal(app, net, creds):
    c, tid = owner(app)
    for area in ("google_ads", "booking", "sheets", "email_send"):
        q = _go(c, "google", area)[1]; sc = set(q["scope"].split(" "))
        assert "profile" not in sc and {"openid", "email"} <= sc
        assert sc - {"openid", "email"} == {oc.G + s.split("/")[-1] for s in oc.GOOGLE_SCOPES[area]}
        assert not any(s.endswith(("gmail.readonly", "gmail.modify", "mail.google.com/", "drive")) for s in sc)

def test_tokens_encrypted_at_rest(app, net, creds):
    c, tid = owner(app)
    net.on("POST", "api.netlify.com/oauth/token", {"access_token": "nf_secret_token_value"})
    _cb(c, "netlify", _go(c, "netlify", "publish_site")[1])
    blob = (tenancy.tenant_dir(tid) / "secrets" / "vault.bin").read_bytes()
    assert b"nf_secret_token_value" not in blob and b"netlify" not in blob
    st = c.get("/api/mbang/exec/areas/publish_site").text
    assert "nf_secret_token_value" not in st
