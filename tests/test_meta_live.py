"""Real Meta adapter (operator_ai/live/meta.py + adapters/ads.MetaGraphAdapter) against a fake Graph API at the network boundary."""
import json, uuid, pytest
from operator_ai import tenancy, settings, connections, actions, db
from operator_ai.adapters import ads as ads_mod
from operator_ai.live import meta, net
from tests.fakes import Wire
from tests.sg_helpers import ticket

PW = "correct-horse-battery-1"
@pytest.fixture
def wire():
    w = Wire().install(); yield w; Wire.uninstall()
def mk(wire, live=True, allow=("act_111",), token=None, secret="appsec"):
    t = f"m{uuid.uuid4().hex[:8]}"; tenancy.provision(t, "Meta Co", "client", owner_username="boss", owner_password=PW)
    token = token or f"EAA{uuid.uuid4().hex}"
    wire.meta.add_tenant(token, secret, accounts=["act_111"])
    with tenancy.use(t):
        connections.save("meta_ads", {"access_token": token, "app_secret": secret}, "test")
        settings.put("meta_allowlist", list(allow), "test"); settings.put("live_meta_enabled", live, "test"); settings.put("meta_read_only", False, "test")
    return t, token

def test_default_is_off_and_nothing_is_called(wire):
    t = f"m{uuid.uuid4().hex[:8]}"; tenancy.provision(t, "Off Co")
    with tenancy.use(t):
        g = meta.gates("act_111"); assert not g["ok"]
        assert any("OFF" in r for r in g["reasons"]) and any("allowlist" in r for r in g["reasons"])
        with pytest.raises(ads_mod.RealAdsDisabled): ads_mod.MetaGraphAdapter("act_111")
        from operator_ai import connectors
        with pytest.raises(connectors.NeedsLogin): ads_mod.get_adapter("act_111")     # a client tenant never silently gets the mock
    assert wire.meta.requests == []

def test_each_gate_alone_blocks(wire):
    t, _ = mk(wire, live=False)
    with tenancy.use(t): assert not meta.gates("act_111")["ok"]
    t, _ = mk(wire, allow=())
    with tenancy.use(t): assert "ad-account allowlist is empty" in meta.gates("act_111")["reasons"]
    t, _ = mk(wire)
    with tenancy.use(t): assert not meta.gates("act_999")["ok"]                        # not on the allowlist
    assert wire.meta.requests == []

def test_insights_normalised_with_ctr_and_cpl(wire):
    t, _ = mk(wire)
    with tenancy.use(t):
        a = ads_mod.get_adapter("act_111"); assert a.name == "meta"
        rows = {r["id"]: r for r in a.insights("adset")}
    assert rows["as1"]["ctr"] == 2.5 and rows["as1"]["leads"] == 8 and rows["as1"]["cpl"] == 15.0 and rows["as1"]["spend"] == 120.0
    assert rows["as2"]["ctr"] == 0.0 and rows["as2"]["cpl"] is None
    assert all("access_token" not in r["args"] for r in wire.meta.requests)           # recorded without secrets; proof was checked by fake

def test_wrong_app_secret_fails_appsecret_proof(wire):
    t, tok = mk(wire)
    wire.meta.tokens[tok]["secret"] = "different"
    with tenancy.use(t):
        with pytest.raises(net.LiveError) as e: ads_mod.get_adapter("act_111").account()
    assert "EAA" not in str(e.value)

def test_propose_creates_paused_only_after_approval(wire):
    t, _ = mk(wire)
    with tenancy.use(t):
        act = actions.propose("ads", "create_campaign", {"name": "Test", "objective": "OUTCOME_LEADS"}, "test", account="act_111", demo=False)
        assert act["status"] == "awaiting_approval" and act["needs_approval"]               # live adapter: every write is approval-gated
        assert not [r for r in wire.meta.requests if r["method"] == "POST"]
        db.decide(act["queue_id"], "approved", "boss")
        done = actions.get(act["id"])
    assert done["status"] == "executed", done
    posts = [r for r in wire.meta.requests if r["method"] == "POST"]
    assert len(posts) == 1 and posts[0]["args"]["status"] == "PAUSED"
    assert wire.meta.objects[done["result"]["id"]]["status"] == "PAUSED"

def test_create_that_comes_back_active_is_forced_paused_and_fails(wire):
    t, _ = mk(wire); wire.meta.created_status = "ACTIVE"
    with tenancy.use(t):
        act = actions.propose("ads", "create_campaign", {"name": "T", "objective": "OUTCOME_LEADS"}, "t", account="act_111", demo=False)
        db.decide(act["queue_id"], "approved", "boss"); done = actions.get(act["id"])
    assert done["status"] == "failed" and "PAUSED" in done["error"]
    assert all(o["status"] == "PAUSED" for o in wire.meta.objects.values())

def test_rate_limit_code_retries_then_succeeds(wire):
    t, _ = mk(wire)
    wire.meta.fail_next = [(400, {"error": {"code": 17, "message": "User request limit reached"}}, None),
                           (429, {"error": {"code": 4}}, {"retry-after": "1"})]
    with tenancy.use(t): assert ads_mod.get_adapter("act_111").account()["id"] == "act_111"
    assert len(wire.meta.requests) == 3

def test_server_errors_exhaust_and_raise_redacted(wire):
    t, tok = mk(wire)
    wire.meta.fail_next = [(500, {"error": {"code": 1, "message": f"boom {tok}"}}, None)] * 20
    with tenancy.use(t):
        with pytest.raises(net.LiveError) as e: ads_mod.get_adapter("act_111").account()
    assert tok not in str(e.value) and e.value.status == 500

def test_token_expired_code_190(wire):
    t, tok = mk(wire); del wire.meta.tokens[tok]
    with tenancy.use(t):
        with pytest.raises(net.LiveError) as e: ads_mod.get_adapter("act_111").account()
    assert e.value.code == 190 and "reconnect" in str(e.value)

def test_post_is_not_retried_on_5xx(wire, monkeypatch):
    monkeypatch.setattr(meta, "read_only", lambda: False)
    c = meta.MetaClient("EAAx", "s", tenant="t")
    wire.meta.fail_next = [(503, {"error": {"code": 2}}, None)]
    with ticket(), pytest.raises(net.LiveError): c.post("act_111/campaigns", name="x", status="PAUSED")
    assert len(wire.meta.requests) == 1

def test_webhook_signature_and_handshake():
    raw = b'{"object":"page","entry":[{"id":"p1","changes":[{"field":"leadgen","value":{"leadgen_id":"L1","page_id":"p1"}}]}]}'
    sig = meta.sign(raw, "sec")
    assert meta.verify_signature(raw, sig, "sec")
    assert not meta.verify_signature(raw + b" ", sig, "sec") and not meta.verify_signature(raw, sig, "other")
    assert not meta.verify_signature(raw, "", "sec") and not meta.verify_signature(raw, sig, "")
    assert not meta.verify_signature(raw, sig.replace("sha256=", "sha1="), "sec")
    assert meta.parse_leadgen(json.loads(raw))[0]["leadgen_id"] == "L1"
    assert meta.verify_subscription("subscribe", "vt", "123", "vt") == "123"
    assert meta.verify_subscription("subscribe", "bad", "123", "vt") is None and meta.verify_subscription("subscribe", "vt", "1", None) is None

def test_redaction():
    s = net.redact("https://x/?access_token=EAAabc123&appsecret_proof=ff00 Bearer ya29.abc refresh 1//0gabc client_secret=GOCSPX-1")
    for leak in ("EAAabc123", "ff00", "ya29.abc", "1//0gabc", "GOCSPX-1"): assert leak not in s, s


def test_read_only_is_the_default_reads_work_writes_never_leave_the_box(wire):
    """A connected Meta account is READ-ONLY until the owner switches changes on: insights reads go out signed, writes are refused locally."""
    from operator_ai.live import meta as LM
    from operator_ai import meta_graph
    t, token = mk(wire)
    with tenancy.use(t):
        settings.put("meta_read_only", None, "test")      # unset -> default
        assert LM.read_only()
        c = LM.client_for_tenant("act_111")
        n0 = len(wire.meta.requests) if hasattr(wire.meta, "requests") else None
        with ticket(), pytest.raises(LM.MetaReadOnly): c.post("act_111/campaigns", name="x", status="PAUSED")
        if n0 is not None: assert len(wire.meta.requests) == n0          # nothing was sent
        g = meta_graph.Graph(token, "appsec", account="act_111", mode="live", tenant=t)
        with ticket(), pytest.raises(meta_graph.MetaError) as e: g.request("POST", "act_111/campaigns", op="create_campaign", data={"name": "x"})
        assert e.value.kind == "read_only"
        settings.put("meta_read_only", False, "test"); assert not LM.read_only()


def test_live_writes_only_reach_the_allowlisted_account(monkeypatch):
    from operator_ai import meta_graph
    from operator_ai.live import meta as LM
    monkeypatch.setattr(LM, "read_only", lambda: False)
    monkeypatch.setattr(LM, "allowlist", lambda: ["act_1"])
    for acct, path in (("act_2", "act_2/campaigns"), ("act_1", "act_9/campaigns"), (None, "123/campaigns")):
        g = meta_graph.Graph("EAAx", "s", account=acct, mode="live", tenant="t")
        monkeypatch.setattr(g, "_log", lambda **k: None)
        with ticket(), pytest.raises(meta_graph.MetaError) as e: g.request("POST", path, op="create_campaign", data={"name": "x"})
        assert e.value.kind == "allowlist"
