"""CLAUDE_WIRING_TEST_ACCOUNTS_2026-11-23 sections 3, 5 and 6: the sandbox test accounts are read from exactly the env names on the
service; a missing name is a plain BLOCKED state (no exception, no fallback to a production account); Ramsey Ads and any GoHighLevel
location other than the sandbox one are never written or queued for a write; approval gates call the provider exactly once.
The ids below are FAKE (the real ones live only in the service env); the protected Ramsey Ads id is the one ad_policy already names.
No network: provider calls go to fakes."""
import json, urllib.parse
import pytest, httpx
from operator_ai import tenancy, connections, settings, db, exec_hub as hub, test_accounts as TA, ad_policy
from tests.exec_fakes import tenant, OWNER, net  # noqa: F401  (net is a fixture)

RAMSEY = "act_2947906705578457"
SANDBOX_ACT, PAGE, APP, MCC, LOC, GHL_APP = "act_1000000000000001", "2000000000000002", "3000000000000003", "4445556667", "sandboxLoc0001", "gapp0001"
ENV = {TA.META_AD_ACCOUNT: SANDBOX_ACT, TA.META_PAGE: PAGE, TA.META_APP: APP, TA.GADS_LOGIN: "444-555-6667", TA.GHL_LOCATION: LOC, TA.GHL_APP: GHL_APP}


@pytest.fixture
def sandbox_env(monkeypatch):
    for k, v in ENV.items(): monkeypatch.setenv(k, v)
    monkeypatch.delenv("META_APP_ID", raising=False)
    yield ENV


def _scoped():
    """A client workspace the box marked as a test workspace (use_test_accounts, box-only)."""
    settings.put(TA.SCOPE_FLAG, True, "box")


# ---------------------------------------------------------------- the env names
def test_code_reads_exactly_the_six_env_names():
    assert TA.NAMES == ("OPERATOR_TEST_META_AD_ACCOUNT", "OPERATOR_TEST_META_PAGE_ID", "OPERATOR_META_APP_ID",
                        "OPERATOR_TEST_GOOGLE_ADS_LOGIN_CUSTOMER_ID", "OPERATOR_TEST_GHL_LOCATION_ID", "OPERATOR_TEST_GHL_APP_ID")
    from operator_ai import oauth_connect
    assert oauth_connect.ENV_ALIAS["OPERATOR_META_APP_ID"] == ("META_APP_ID",)          # the alias, not a second name for the same fact
    for n in ("OPERATOR_GHL_CLIENT_ID", "OPERATOR_GHL_CLIENT_SECRET", "OPERATOR_META_ALLOWLIST"): assert n not in TA.NAMES


def test_all_set_is_ready_and_values_are_normalised(sandbox_env):
    c = TA.config()
    assert c["status"] == "ready" and c["missing"] == [] and set(c["present"]) == set(TA.NAMES)
    assert TA.meta_ad_account() == SANDBOX_ACT and TA.google_login_customer_id() == MCC and TA.ghl_location() == LOC and TA.ghl_app_id() == GHL_APP
    assert SANDBOX_ACT not in json.dumps(c) and LOC not in json.dumps(c)                   # names only in the status payload


def test_missing_names_are_a_plain_blocked_state_never_an_exception(monkeypatch):
    for k in TA.NAMES + ("META_APP_ID",): monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(TA, "_env", lambda n: "")
    c = TA.config()
    assert c["status"] == "BLOCKED" and set(c["missing"]) == set(TA.NAMES) and "OPERATOR_TEST_GHL_LOCATION_ID" in c["reason"]
    assert TA.meta_ad_account() == "" and TA.allowlist_extra() == [] and TA.google_ads_login(None) == ""
    assert "isn't set" in TA.ghl_location_reason("anyLoc")                                 # owner scope: fail closed, no fallback location
    from operator_ai import launch_readiness
    it = [i for i in launch_readiness.report()["items"] if i["key"] == "sandbox_test_accounts"][0]
    assert not it["ok"] and it["detail"].startswith("BLOCKED") and not it["blocking"]


def test_the_sandbox_can_never_be_ramsey_ads_even_if_the_env_says_so(monkeypatch):
    monkeypatch.setenv(TA.META_AD_ACCOUNT, RAMSEY)
    assert TA.meta_ad_account() == "" and TA.config()["invalid"] == [TA.META_AD_ACCOUNT] and TA.allowlist_extra() == []


# ---------------------------------------------------------------- Meta
def test_effective_allowlist_adds_the_sandbox_in_scope_only_and_never_ramsey(sandbox_env, monkeypatch):
    from operator_ai.live import meta as LM
    from operator_ai.adapters import ads as ads_mod
    monkeypatch.setattr(ads_mod, "ALLOWLIST", {RAMSEY, "act_555"})                       # even if OPERATOR_META_ALLOWLIST listed it
    assert SANDBOX_ACT in LM.allowlist() and RAMSEY not in LM.allowlist() and "act_555" in LM.allowlist()   # owner workspace
    with tenancy.use(tenant()):
        assert SANDBOX_ACT not in LM.allowlist()                                          # a member's workspace: not added
        _scoped(); assert SANDBOX_ACT in LM.allowlist() and RAMSEY not in LM.allowlist()


def test_every_meta_write_path_refuses_ramsey_ads(sandbox_env):
    from operator_ai.live import meta as LM
    from operator_ai import meta_graph, meta_ads
    with pytest.raises(LM.MetaDisabled, match="read-only"):
        LM.MetaClient("EAA" + "x" * 30).post(f"{RAMSEY}/campaigns", name="x")
    with pytest.raises(LM.MetaDisabled, match="read-only"):
        LM.MetaClient("EAA" + "x" * 30).create_paused(RAMSEY, "campaigns", name="x")
    g = meta_graph.Graph("EAA" + "x" * 30, "sec", account=RAMSEY, mode="practice")
    with pytest.raises(meta_graph.MetaError) as e: g.request("POST", f"{RAMSEY}/campaigns", op="create_campaign", data={"name": "x"})
    assert e.value.kind == "protected"
    assert ad_policy.classify("update_budget", {"account": RAMSEY, "daily_budget": 10}, account=RAMSEY)["class"] == "protected"
    with tenancy.use(tenant()):
        meta_ads.select(RAMSEY, "", "", "boss")                                           # reading it is fine; it is never allowlisted
        assert RAMSEY not in (settings.get("meta_allowlist", []) or [])
        meta_ads.select("act_777", "", "", "boss"); assert "act_777" in settings.get("meta_allowlist")


def test_a_write_aimed_at_ramsey_ads_is_refused_before_it_is_queued(sandbox_env, net):
    with tenancy.use(tenant("google_ads", {"client_id": "c", "client_secret": "s", "refresh_token": "r", "customer_id": "111-222-3333"}, live=True)):
        r = hub.propose("google_ads", "budget", {"account": RAMSEY, "campaign_id": "1", "budget_id": "1", "daily_budget": 10, "was": 8}, OWNER)
        assert r["status"] == "failed" and "Ramsey Ads" in json.dumps(r) and net.calls == []
        assert not db.q("SELECT 1 FROM ex_actions WHERE status='awaiting'")
        assert db.q("SELECT 1 FROM audit WHERE action='ex_refused_protected'")


def test_meta_oauth_callback_lands_on_the_test_page_and_sandbox_account_never_logs_the_token(sandbox_env, monkeypatch):
    from operator_ai import meta_ads, api_meta
    from operator_ai.meta_graph import PracticeGraph
    from operator_ai.live import net as N
    TOKEN = "EAA" + "t" * 40
    monkeypatch.setenv("OPERATOR_META_APP_SECRET", "appsec-test")
    real = PracticeGraph(token=TOKEN, account="act_111", secret="appsec-test")
    pages = [{"id": "9990001", "name": "Other Page", "access_token": "EAApage1" + "p" * 20},
             {"id": PAGE, "name": "MBang AI Test Page", "access_token": "EAApage2" + "q" * 20}]
    def t(req):
        if req.url.path.endswith("oauth/access_token"):
            a = dict(urllib.parse.parse_qsl(req.url.query.decode()))
            return httpx.Response(200, json={"access_token": TOKEN if a.get("grant_type") == "fb_exchange_token" else "EAAshort" + "y" * 30})
        if req.url.path.endswith("me/accounts"): return httpx.Response(200, json={"data": pages})
        return real.handle(req) if "graph.facebook.com" in str(req.url) else httpx.Response(599)
    N.set_transport(httpx.MockTransport(t)); N.set_sleep(lambda s: None)
    try:
        with tenancy.use(tenant()):
            _scoped()
            url = meta_ads.oauth_start("https://app.example.test" + api_meta.CALLBACK, "boss")
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
            assert q["redirect_uri"].endswith("/api/assistant/meta/oauth/callback") and q["client_id"] == APP
            meta_ads.oauth_callback("c1", q["state"], "boss")
            assert connections.get("meta_ads", "ad_account_id") == SANDBOX_ACT                 # the sandbox ad account, not Ramsey Ads
            assert connections.get("social_meta", "page_id") == PAGE                           # the test Page, not the first Page listed
            logs = json.dumps(db.q("SELECT * FROM audit ORDER BY id DESC LIMIT 50"), default=str)
            assert TOKEN not in logs and "EAApage2" not in logs
    finally:
        N.set_transport(None); N.set_sleep(None)


def test_meta_callback_route_returns_to_chat_with_connected_or_oauth_error(monkeypatch):
    from fastapi.testclient import TestClient
    from operator_ai import app as A, meta_ads
    from operator_ai.meta_ads import MetaError
    c = TestClient(A.app)
    from tests.test_v2 import client
    c = client("owner")
    monkeypatch.setattr(meta_ads, "oauth_callback", lambda code, state, by: {"ok": True})
    r = c.get("/api/assistant/meta/oauth/callback", params={"code": "c", "state": "s"}, follow_redirects=False)
    assert r.status_code == 303 and "connected=meta" in r.headers["location"] and "meta=connected" in r.headers["location"]
    def boom(*a): raise MetaError("expired", fix="again", kind="auth")
    monkeypatch.setattr(meta_ads, "oauth_callback", boom)
    r = c.get("/api/assistant/meta/oauth/callback", params={"code": "c", "state": "s"}, follow_redirects=False)
    assert "oauth_error=auth" in r.headers["location"]
    r = c.get("/api/assistant/meta/oauth/callback", params={"error": "access_denied"}, follow_redirects=False)
    assert "oauth_error=cancelled" in r.headers["location"]


# ---------------------------------------------------------------- Google Ads
class _H:
    mode = "live"
    def __init__(self): self.calls = []
    def req(self, method, url, **k): self.calls.append((method, url, k)); return {"access_token": "ya29.fake"}


def test_google_ads_sends_the_sandbox_manager_as_digits_when_the_card_has_none(sandbox_env):
    from operator_ai.areas import google_ads as GA
    hd = GA.headers(_H(), {"client_id": "c", "client_secret": "s", "refresh_token": "r"})
    assert hd["login-customer-id"] == MCC                                                   # owner workspace, env set
    assert GA.headers(_H(), {"login_customer_id": "123-456-7890"})["login-customer-id"] == "1234567890"   # the card's own wins
    with tenancy.use(tenant()):
        assert "login-customer-id" not in GA.headers(_H(), {})                               # a member's workspace: never defaulted


# ---------------------------------------------------------------- GoHighLevel
def test_ghl_is_scoped_to_the_sandbox_location(sandbox_env, net):
    from operator_ai.adapters import ghl as G
    assert TA.ghl_location_reason(LOC) is None and "blocked" in TA.ghl_location_reason("alderstoneLoc")
    with pytest.raises(G.GHLDisabled): G.LiveGHL({"private_token": "pit", "location_id": "alderstoneLoc"})
    assert G.LiveGHL({"private_token": "pit", "location_id": LOC}).loc == LOC
    with tenancy.use(tenant("ghl_full", {"token": "pit", "location_id": "alderstoneLoc"}, live=True)):
        _scoped()
        r = hub.propose("ghl_full", "pipeline", {}, OWNER)                                   # even a read is refused (never list or sync it)
        assert r["status"] == "failed" and net.calls == []
        r = hub.propose("ghl_full", "message", {"contact_id": "c1", "type": "SMS", "message": "hi"}, OWNER)
        assert r["status"] == "failed" and net.calls == [] and not db.q("SELECT 1 FROM ex_actions WHERE status='awaiting'")


def test_ghl_oauth_refuses_a_non_sandbox_location_and_saves_nothing(sandbox_env, monkeypatch):
    from operator_ai import oauth_connect as oc
    monkeypatch.setattr(oc, "_post", lambda *a, **k: {"access_token": "tok-x", "locationId": "alderstoneLoc", "refresh_token": "rt"})
    monkeypatch.setattr(oc, "_get", lambda *a, **k: pytest.fail("no read of a blocked location"))
    with pytest.raises(oc.OAuthError, match="sandbox"):
        oc._ghl("code", "cid", "sec", "https://x/oauth/crm/callback", {}, "aid", "boss")
    assert not connections.get("ghl_full", "location_id") or connections.get("ghl_full", "location_id") != "alderstoneLoc"


def test_a_member_workspace_keeps_its_own_ghl_location(sandbox_env):
    with tenancy.use(tenant()):
        assert TA.ghl_location_reason("membersOwnLoc") is None


# ---------------------------------------------------------------- approval gates (section 5)
def test_pending_and_rejected_cards_never_hit_the_provider_and_an_approved_one_does_exactly_once(sandbox_env, net):
    net.on("POST", "/conversations/messages", {"messageId": "m1"})
    net.on("GET", "/contacts/c", {"contact": {"id": "c1", "firstName": "Test", "email": "test+1@example.invalid"}})   # sandbox run S12: the contact is read before a card is made
    with tenancy.use(tenant("ghl_full", {"token": "pit", "location_id": LOC}, live=True)):
        _scoped()
        a = hub.propose("ghl_full", "message", {"contact_id": "c1", "type": "SMS", "message": "Hi from the sandbox"}, OWNER)
        assert a["status"] == "awaiting" and net.urls("POST") == []                          # pending: nothing sent (the contact was only read)
        b = hub.propose("ghl_full", "message", {"contact_id": "c2", "type": "SMS", "message": "Second"}, OWNER)
        hub.decide(b["id"], "rejected", OWNER); assert net.urls("POST") == []                # rejected: nothing sent
        d = hub.decide(a["id"], "approved", OWNER)
        assert d["status"] == "done" and len(net.urls("POST")) == 1
        hub.decide(a["id"], "approved", OWNER); assert len(net.urls("POST")) == 1           # a second tap sends nothing more
