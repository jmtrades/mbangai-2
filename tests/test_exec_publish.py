"""Netlify publishing: site create once + zip deploy (Netlify Forms, AI note kept), custom domain + DNS records, gating, tenant isolation, chat."""
import io, json, zipfile, pytest
from operator_ai import tenancy, sites, exec_hub as hub
from tests.exec_fakes import net, tenant, OWNER, COACH, Resp  # noqa: F401

@pytest.fixture(autouse=True)
def _no_ai(monkeypatch): monkeypatch.setattr(sites.llm, "budget_zero", lambda: True)

MD = "# Webinar\nHook: Get your first 10 clients without cold calling\n## Outline\n- One\n- Two\n"
def _t(live=True): return tenant("netlify", {"token": "nfp_secret"}, live=live, area="publish_site")
def _run(op, p, user=OWNER):
    a = hub.propose("publish_site", op, p, user); assert a["status"] == "awaiting"
    return hub.decide(a["id"], "approved", OWNER)

def test_publish_creates_once_then_redeploys(net):
    net.on("POST", "/api/v1/sites/", {"id": "dep1", "state": "uploaded", "ssl_url": "https://x.netlify.app"})
    net.on("POST", "/api/v1/sites", {"id": "S1", "name": "x"})
    net.on("GET", "/sites/S1/deploys/dep1", {"id": "dep1", "state": "ready", "ssl_url": "https://x.netlify.app"})   # Phase H: the deploy is read back
    t = _t()
    with tenancy.use(t):
        s = sites.build("webinar", {"username": "boss"}, MD, "Webinar plan")
        d = _run("publish", {"slug": s["slug"], "title": "Webinar"})
        assert d["status"] == "done" and d["result"]["url"] == "https://x.netlify.app" and d["result"]["site_id"] == "S1" and d["result"]["confirmed"] is True
        dep = [c for c in net.calls if "/deploys" in c["url"]][0]
        assert dep["method"] == "POST"
        assert dep["url"].endswith("/sites/S1/deploys") and dep["headers"]["Content-Type"] == "application/zip" and dep["headers"]["Authorization"] == "Bearer nfp_secret"
        z = zipfile.ZipFile(io.BytesIO(dep["data"])); names = z.namelist()
        assert "index.html" in names and "README.txt" not in names
        h = z.read("index.html").decode()
        assert 'data-netlify="true"' in h and 'name="form-name" value="register"' in h and 'method="post"' in h and "Built-in draft · the business can edit it anytime" in h and "drafted with AI" not in h and "Preview, not live" not in h
        _run("publish", {"slug": s["slug"]})
        assert sum(1 for c in net.calls if c["url"].endswith("/api/v1/sites")) == 1
        assert [c["method"] for c in net.calls if "/deploys" in c["url"]] == ["POST", "GET", "POST", "GET"]   # two deploys, each read back once
        assert "nfp_secret" not in json.dumps(d)

def test_domain_dns_and_validation(net):
    net.on("POST", "/deploys", {"id": "d"}); net.on("POST", "/api/v1/sites", {"id": "S2"})
    net.on("PATCH", "/sites/S2", {"name": "brand-funnel", "default_domain": "brand-funnel.netlify.app"})
    net.on("GET", "/sites/S2/deploys/d", {"id": "d", "state": "ready"})   # Phase H: the deploy is read back
    net.on("GET", "/sites/S2", {"id": "S2", "custom_domain": "join.brand.com"}, {"id": "S2", "custom_domain": "brand.com"})   # and the domain on the site
    t = _t()
    with tenancy.use(t):
        s = sites.build("webinar", {"username": "boss"}, MD, "Webinar plan")
        early = _run("domain", {"slug": s["slug"], "domain": "join.brand.com"}); assert early["status"] == "failed" and "isn't published" in early["error"]["message"]
        _run("publish", {"slug": s["slug"]})
        bad = _run("domain", {"slug": s["slug"], "domain": "not a domain"}); assert bad["status"] == "failed" and bad["error"]["kind"] == "invalid"
        sub = _run("domain", {"slug": s["slug"], "domain": "https://Join.Brand.com/"})
        assert sub["status"] == "done" and sub["result"]["confirmed"] is True
        assert sub["result"]["dns"] == [{"type": "CNAME", "name": "join", "value": "brand-funnel.netlify.app"}]
        assert [c for c in net.calls if c["method"] == "PATCH"][0]["json"] == {"custom_domain": "join.brand.com"}
        apex = _run("domain", {"slug": s["slug"], "domain": "brand.com"})
        assert {"type": "A", "name": "@", "value": "75.2.60.5"} in apex["result"]["dns"] and apex["result"]["confirmed"] is True
        assert [c["url"].rsplit("/", 1)[-1] for c in net.calls if c["method"] == "GET"] == ["d", "S2", "S2"]

def test_other_tenant_site_refused_and_coach(net):
    t1 = _t()
    with tenancy.use(t1): s = sites.build("vsl", {"username": "boss"}, MD, "VSL")
    t2 = _t()
    with tenancy.use(t2):
        d = _run("publish", {"slug": s["slug"]}); assert d["status"] == "failed" and d["error"]["kind"] == "not_found" and not net.calls
        a = hub.propose("publish_site", "publish", {"slug": s["slug"]}, COACH)
        with pytest.raises(PermissionError): hub.decide(a["id"], "approved", COACH)

def test_auth_error(net):
    net.on("POST", "/api/v1/sites", Resp(401, {"message": "Access Denied"}))
    t = _t()
    with tenancy.use(t):
        s = sites.build("webinar", {"username": "boss"}, MD, "W")
        d = _run("publish", {"slug": s["slug"]}); assert d["status"] == "failed" and d["error"]["kind"] == "auth"

def test_chat_routes_and_practice(net):
    from operator_ai import agent_plus as AP, agent_exec as X
    from tests.test_agent_exec import T
    tool = lambda s: (AP.fast_plan(s, 1, OWNER) or [{"calls": [{"tool": None}]}])[0]["calls"][0]["tool"]
    assert tool("publish my funnel to netlify") == "netlify_publish"
    assert tool("put my webinar page live") == "netlify_publish"
    assert tool("connect join.mybrand.com to my funnel") == "funnel_domain"
    assert tool("connect netlify") == "ex_connect"
    assert tool("publish these ads on instagram") != "netlify_publish"
    t = tenant()
    with tenancy.use(t):
        tn = T("publish my funnel to netlify"); X.TOOLS["netlify_publish"](tn, 1, {}, OWNER); assert "no built funnel" in " ".join(tn.said)
        s = sites.build("webinar", {"username": "boss"}, MD, "Webinar plan")
        tn = T("publish my webinar funnel to netlify"); X.TOOLS["netlify_publish"](tn, 1, {}, OWNER)   # Netlify not connected: hosted here, behind the approval card (audit 596 item 1)
        a = tn.cards("ex_action")[-1]["action"]; said = " ".join(tn.said)
        assert a["area"] == "hosted_site" and a["op"] == "publish" and a["status"] == "awaiting" and a["payload"]["slug"] == s["slug"]   # the workspace's own link, not Netlify
        assert not tn.cards("site") and not sites._meta(s["slug"]).get("published")          # asking publishes nothing
        assert "Tap Approve" in said and "Nothing is public yet" in said and "It's live" not in said
        d = hub.decide(a["id"], "approved", OWNER, wait=True)                                 # the owner's tap: hosted here, real link
        assert d["status"] == "done" and d["result"]["where"] == "hosted" and d["result"]["url"].endswith(f"/s/{s['slug']}/register")
        assert sites._meta(s["slug"])["published"]["url"] == d["result"]["url"]
    t = tenant("netlify", {"token": "nfp_x"}, area="publish_site")   # connected (live off): the gated Netlify publish
    with tenancy.use(t):
        s = sites.build("webinar", {"username": "boss"}, MD, "Webinar plan")
        tn = T("publish my webinar funnel to netlify"); X.TOOLS["netlify_publish"](tn, 1, {}, OWNER)
        a = tn.cards("ex_action")[-1]["action"]; assert a["status"] == "awaiting" and a["payload"]["slug"] == s["slug"]
        d = hub.decide(a["id"], "approved", OWNER); assert d["status"] == "done" and "practice" in d["result"]["url"]
    assert net.calls == []
