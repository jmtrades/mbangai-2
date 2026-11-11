"""Launch package B: members' own domains. Mocked Netlify, DNS-over-HTTPS and HTTPS checks: nothing leaves the box, nothing is bought."""
import json, time, uuid
import pytest
from operator_ai import custom_domains as CD, domains, settings

DNS = {}

class FakeNetlify:
    def __init__(self, fail=None): self.calls, self.fail = [], fail
    def attach(self, sid, primary, aliases):
        self.calls.append(("attach", sid, primary, tuple(aliases)))
        if self.fail: raise CD.NetlifyError(self.fail)
        return {"default_domain": "brave-site-123.netlify.app", "name": "brave-site-123"}
    def detach(self, sid, domain): self.calls.append(("detach", sid, domain)); return {}
    def provision_ssl(self, sid): self.calls.append(("ssl", sid)); return {"state": "pending"}

@pytest.fixture
def env(monkeypatch):
    DNS.clear()
    monkeypatch.setattr(domains, "doh", lambda name, typ, client=None: DNS.get((name, typ), []))
    monkeypatch.setenv("OPERATOR_CUSTOM_DOMAIN_TARGET", "mbang-ai.onrender.com")
    monkeypatch.setattr(CD, "netlify_available", lambda: True)
    monkeypatch.setattr(CD, "limit", lambda: 5)
    monkeypatch.setattr(CD, "_tid", lambda t="cdt" + uuid.uuid4().hex[:8]: t)   # a fresh workspace per test
    real_get = settings.get
    monkeypatch.setattr(settings, "get", lambda k, d=None: "site-abc" if str(k).startswith("ex_netlify_site_live_") else real_get(k, d))
    made = []
    yield made
    c = CD._c()
    try:
        for d in made: c.execute("DELETE FROM custom_domains WHERE domain=?", (d,))
    finally: c.close()

def _dom(made, sub=""):
    d = f"{sub}t{uuid.uuid4().hex[:8]}.com"; made.append(d.split(".", 1)[1] if sub else d); return d

def _approve(d, user=None, **kw):
    card = CD.public(CD.get(d))["card"]; assert card and card["hash"]
    return CD.approve(d, user or {"username": "m"}, card["hash"], **kw)

def _advance(d, https=lambda h: True, netlify=None, times=1, now=None):
    r = CD.get(d)
    for _ in range(times): r = CD.step(r, now=now, https=https, netlify=netlify)
    return r


def test_builtin_full_path_to_live_with_https_confirmed(env):
    d = _dom(env)
    r = CD.request(d, "s1", "builtin", {"username": "m"})
    assert r["state"] == "awaiting_approval" and r["card"]["summary"].startswith("Connect " + d)
    r = _approve(d)
    assert r["state"] == "pending_dns" and r["awaiting_owner"]
    assert r["records"] == [{"type": "A", "host": "@", "value": "216.24.57.1", "ttl": 3600, "note": "or ALIAS/ANAME @ -> mbang-ai.onrender.com if your registrar offers it"},
                            {"type": "CNAME", "host": "www", "value": "mbang-ai.onrender.com", "ttl": 3600}]
    assert "Add these 2 records at your registrar" in r["status"] and "up to 48 hours" in r["status"]
    assert _advance(d)["state"] == "pending_dns"                                   # nothing in DNS yet
    DNS[(d, "A")] = ["216.24.57.1"]; DNS[(f"www.{d}", "CNAME")] = ["mbang-ai.onrender.com"]
    assert _advance(d)["state"] == "verifying"
    assert _advance(d)["state"] == "ssl_issuing"
    assert _advance(d)["state"] == "ssl_issuing"                                   # waiting for the owner's Render step
    CD.owner_mark_done(d, {"username": "owner"})
    assert _advance(d, https=lambda h: False)["state"] == "ssl_issuing"            # no HTTPS yet -> not live
    r = _advance(d, https=lambda h: h == d)
    assert r["state"] == "live" and "valid certificate" in r["detail"]
    assert CD.resolve(d)[1]["slug"] == "s1" and CD.resolve("www." + d)[1]


def test_netlify_path_attaches_records_and_provisions_ssl(env):
    d = _dom(env); nf = FakeNetlify()
    CD.request(d, "s2", "netlify", {"username": "m"}, primary="www")
    r = _approve(d, netlify=nf)
    assert nf.calls[0] == ("attach", "site-abc", f"www.{d}", (d,))
    assert r["records"][0]["value"] == "75.2.60.5" and r["records"][1] == {"type": "CNAME", "host": "www", "value": "brave-site-123.netlify.app", "ttl": 3600}
    DNS[(d, "A")] = ["75.2.60.5"]; DNS[(f"www.{d}", "CNAME")] = ["brave-site-123.netlify.app"]
    _advance(d, netlify=nf); assert ("ssl", "site-abc") in nf.calls
    _advance(d, netlify=nf)
    assert _advance(d, https=lambda h: h == f"www.{d}", netlify=nf)["state"] == "live"
    CD.request_remove(d, {"username": "m"})
    r = _approve(d, netlify=nf)
    assert r["state"] == "removed" and nf.calls[-1] == ("detach", "site-abc", d) and "weren't touched" in r["status"]
    assert CD.resolve(d) == (False, None)

def test_subdomain_records(env):
    d = _dom(env, "join.")
    CD.request(d, "s3", "builtin", {"username": "m"})
    r = _approve(d)
    assert r["records"] == [{"type": "CNAME", "host": "join", "value": "mbang-ai.onrender.com", "ttl": 3600}]

def test_mismatch_message_and_timeout(env):
    d = _dom(env)
    CD.request(d, "s4", "builtin", {"username": "m"}); _approve(d)
    DNS[(d, "A")] = ["1.2.3.4"]
    r = _advance(d)
    assert r["state"] == "dns_mismatch" and "Your root (@) A record points to 1.2.3.4; it should point to 216.24.57.1." in r["detail"]
    DNS.clear()
    r = _advance(d); assert r["state"] == "pending_dns"
    r = CD.get(d); r["created"] = time.time() - 73 * 3600; CD._save(r)
    r = _advance(d); assert r["state"] == "verification_timeout" and CD.public(r)["retry"]
    assert CD.retry(d, {"username": "m"})["state"] == "pending_dns"

def test_ssl_failed_after_a_day(env):
    d = _dom(env)
    CD.request(d, "s5", "builtin", {"username": "m"}); _approve(d); CD.owner_mark_done(d, {"username": "o"})
    DNS[(d, "A")] = ["216.24.57.1"]; DNS[(f"www.{d}", "CNAME")] = ["mbang-ai.onrender.com"]
    _advance(d, times=2)
    r = CD.get(d); r["since"] = time.time() - 25 * 3600; CD._save(r)
    assert _advance(d, https=lambda h: False)["state"] == "ssl_failed"

def test_live_domain_reverified_daily(env):
    d = _dom(env)
    CD.request(d, "s6", "builtin", {"username": "m"}); _approve(d); CD.owner_mark_done(d, {"username": "o"})
    DNS[(d, "A")] = ["216.24.57.1"]; DNS[(f"www.{d}", "CNAME")] = ["mbang-ai.onrender.com"]
    assert _advance(d, times=3)["state"] == "live"
    DNS[(d, "A")] = ["9.9.9.9"]
    r = _advance(d); assert r["state"] == "dns_mismatch" and CD.resolve(d) == (True, None)

def test_approval_required_and_bound(env):
    d = _dom(env)
    CD.request(d, "s7", "builtin", {"username": "m"})
    assert CD.resolve(d) == (True, None)
    with pytest.raises(CD.DomainError): CD.approve(d, {"username": "m"}, "wrong-hash")
    assert CD.get(d)["state"] == "awaiting_approval" and not CD.get(d)["records"]
    assert _approve(d, yes=False)["state"] == "removed"

def test_netlify_provider_error_is_plain(env):
    d = _dom(env)
    CD.request(d, "s8", "netlify", {"username": "m"})
    r = _approve(d, netlify=FakeNetlify(fail="Netlify refused that domain (it may already be used by another Netlify site)."))
    assert r["state"] == "provider_error" and "{" not in r["status"]

def test_plan_limit(env, monkeypatch):
    monkeypatch.setattr(CD, "limit", lambda: 0)
    with pytest.raises(CD.DomainError) as e: CD.request(_dom(env), "s9", "builtin", {"username": "m"})
    assert e.value.code == "plan_limit" and "Upgrade" in str(e.value) and "free MBang AI address" in str(e.value)
    monkeypatch.setattr(CD, "limit", lambda: 1)
    CD.request(_dom(env), "s9", "builtin", {"username": "m"})
    with pytest.raises(CD.DomainError) as e: CD.request(_dom(env), "s10", "builtin", {"username": "m"})
    assert e.value.code == "plan_limit"

def test_cross_tenant_claim_refused(env, monkeypatch):
    d = _dom(env)
    CD.request(d, "s11", "builtin", {"username": "m"})
    monkeypatch.setattr(CD, "_tid", lambda: "other-tenant-" + d)
    with pytest.raises(CD.DomainError) as e: CD.request(d, "x", "builtin", {"username": "x"})
    assert e.value.code == "claimed"
    with pytest.raises(CD.DomainError): CD.approve(d, {"username": "x"}, CD.get(d)["pending_hash"])

def test_invalid_domain(env):
    with pytest.raises(CD.DomainError): CD.request("not a domain", "s", "builtin", {})

def test_netlify_setup_required_without_keys(env, monkeypatch):
    monkeypatch.setattr(CD, "netlify_available", lambda: False)
    with pytest.raises(CD.DomainError) as e: CD.request(_dom(env), "s", "netlify", {})
    assert e.value.code == "setup_required" and str(e.value) == "Netlify publishing isn't available yet. Use built-in hosting."
    from operator_ai import oauth_connect as oc, connector_states as CS
    from tests.test_connector_states import _cid
    from operator_ai import exec_hub; exec_hub.load_areas()
    monkeypatch.setattr(oc, "_raw", lambda n: "")
    s = CS.launch_state(_cid("netlify"), {})
    assert s["state"] == "setup_required" and s["member_text"] == "Netlify publishing isn't available yet. Use built-in hosting."

def test_unverified_host_is_not_served(env):
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    d = _dom(env)
    CD.request(d, "s12", "builtin", {"username": "m"}); _approve(d)
    c = TestClient(app)
    for h in (d, "www." + d):
        r = c.get("/", headers={"host": h}); assert r.status_code == 404 and r.text == "Not found"
        assert c.get("/api/me", headers={"host": h}).status_code == 404
    assert c.get(f"/d/{d}/").status_code == 404

def test_platform_host_skips_registry(env, monkeypatch):
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://mbangai.com")
    monkeypatch.setattr(CD, "get", lambda d: (_ for _ in ()).throw(AssertionError("registry read for the app's own host")))
    assert CD.resolve("mbangai.com") == (False, None) and CD.resolve("www.mbangai.com") == (False, None)
