"""VSL funnel end to end: follow-up edits (headline, colour, video, Stripe order page), hosted publish, own-domain check/checkout hand-off,
forwarding records and auto-verification. No network: RDAP / Porkbun / DoH / HTTP are faked."""
import re, pytest, httpx
from operator_ai import tenancy, sites, domains, agent_plus as AP, agent_exec as X, exec_hub as hub, ad_design as D
from operator_ai.areas import publish_site as PS
from tests.exec_fakes import net, tenant, OWNER, Resp  # noqa: F401
from tests.test_agent_exec import T

MD = "# VSL\nHook: Book more discovery calls from one simple video\n## Outline\n- One\n- Two\n"
STUDENT = {"role": "student", "username": "stu"}

@pytest.fixture(autouse=True)
def _no_ai(monkeypatch):
    monkeypatch.setattr(sites.llm, "budget_zero", lambda: True)
    monkeypatch.setattr(sites.llm, "chat", lambda *a, **k: ({"text": "See how one short video books your calls"}, None))
    monkeypatch.setattr(PS.oauth_connect if hasattr(PS, "oauth_connect") else __import__("operator_ai.oauth_connect").oauth_connect, "public_base", lambda r=None: "https://pub.example")

class FakeHttp:
    def __init__(self, taken=(), dns=None, fwd=None): self.taken, self.dns, self.fwd, self.calls = set(taken), dns or {}, fwd or {}, []
    def get(self, url, params=None, headers=None, timeout=None, follow_redirects=None):
        self.calls.append(url)
        if "rdap.org" in url: return Resp(200 if url.rsplit("/", 1)[1] in self.taken else 404, {})
        if "dns.google" in url:
            ans = self.dns.get((params["name"], params["type"]), [])
            return Resp(200, {"Answer": [{"type": {"A": 1, "CNAME": 5}[params["type"]], "data": a} for a in ans]})
        host = url.split("//")[1].split("/")[0]
        if host in self.fwd: return Resp(301, {}, {"location": self.fwd[host]})
        raise httpx.ConnectError("no dns")
    def post(self, url, json=None, headers=None, timeout=None):
        self.calls.append(url); return Resp(200, {"status": "SUCCESS", "pricing": {"com": {"registration": "11.08", "renewal": "11.08"}, "co.uk": {"registration": "5.66", "renewal": "5.66"}}})

def _route(t, tid=1, u=OWNER):
    r = AP.fast_plan(t, tid, u); return r[0]["calls"][0]["tool"] if r else None

def test_edits_follow_ups_and_guards():
    t = tenant()
    with tenancy.use(t):
        s = sites.build("vsl", {"username": "boss", "role": "owner"}, MD, "VSL", thread_id=77)
        assert _route("change the headline to Fill your calendar from one video", 77) == "funnel_edit"
        assert _route("make it blue", 77) == "funnel_edit" and _route("make it blue", 5) is None or _route("make it blue", 5) != "funnel_edit"
        assert _route("now publish it", 77) == "netlify_publish" and _route("put it on my own domain", 77) == "funnel_domain"
        tn = T("change the headline to Fill your calendar from one video", 77); X.TOOLS["funnel_edit"](tn, 1, {}, OWNER)
        m = sites._meta(s["slug"]); assert m["copy"]["headline"] == "Fill your calendar from one video" and m["edits"]
        tn = T("make the headline punchier", 77); X.TOOLS["funnel_edit"](tn, 1, {}, OWNER)
        assert sites._meta(s["slug"])["copy"]["headline"] == "See how one short video books your calls"
        tn = T("make it green", 77); X.TOOLS["funnel_edit"](tn, 1, {}, OWNER)
        h = sites.finish(sites._meta(s["slug"]), sites.render("vsl", "watch", sites._meta(s["slug"])["copy"], lambda p: p))
        d = sites._meta(s["slug"]).get("design")   # design-variety: the asked-for green, darkened just enough for white button text to pass WCAG AA
        assert (f"--acc:{d['accent']}" in h and d["accent_in"] == "#16a34a" and D.contrast(d["accent"], "#ffffff") >= 4.5) if d else "--acc:#16a34a" in h
        tn = T("add my video https://www.youtube.com/watch?v=dQw4w9WgXcQ", 77); X.TOOLS["funnel_edit"](tn, 1, {}, OWNER)
        m = sites._meta(s["slug"]); h = sites.finish(m, sites.render("vsl", "watch", m["copy"], lambda p: p))
        assert 'src="https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ"' in h and "Your VSL plays here" not in h
        tn = T("change the headline to Make £10k a month guaranteed", 77); X.TOOLS["funnel_edit"](tn, 1, {}, OWNER)
        assert "left that line" in " ".join(tn.said) and "£10k" not in sites._meta(s["slug"])["copy"]["headline"]
        tn = T("add a payment link to the funnel", 77); X.TOOLS["funnel_edit"](tn, 1, {}, OWNER)
        assert "buy.stripe.com" in " ".join(tn.said) and "order" not in sites._meta(s["slug"])["pages"]
        with pytest.raises(ValueError): sites.edit(s["slug"], OWNER, {"pay_url": "https://evil.example/pay"})
        tn = T("use this payment link https://buy.stripe.com/test_abc123 on the funnel", 77); X.TOOLS["funnel_edit"](tn, 1, {}, OWNER)
        m = sites._meta(s["slug"]); assert m["pages"][:2] == ["watch", "order"]
        o = sites.render("vsl", "order", m["copy"], lambda p: p); assert 'href="https://buy.stripe.com/test_abc123"' in o and "Pay securely with Stripe" in o
        assert not re.search(r"[£$€]\s?\d", o)
        w = sites.render("vsl", "watch", m["copy"], lambda p: "#" + p); assert 'href="#order"' in w

def test_hosted_publish_and_csp(net):
    t = tenant()
    with tenancy.use(t):
        s = sites.build("vsl", {"username": "boss", "role": "owner"}, MD, "VSL", thread_id=9)
        sites.edit(s["slug"], OWNER, {"video": "https://vimeo.com/76979871"})
        tn = T("now publish it", 9); X.TOOLS["netlify_publish"](tn, 1, {}, OWNER)
        a = tn.cards("ex_action")[-1]["action"]     # audit 596 item 1: asking makes the approval card; nothing is public until the owner's tap
        assert a["area"] == "hosted_site" and a["op"] == "publish" and a["status"] == "awaiting" and a["payload"]["slug"] == s["slug"]
        assert not tn.cards("site") and not sites._meta(s["slug"]).get("published") and "Tap Approve" in " ".join(tn.said) and "pub.example" not in " ".join(tn.said)
        d = hub.decide(a["id"], "approved", OWNER, wait=True); assert d["status"] == "done", d
        url = d["result"]["url"]; assert url == f"https://pub.example/s/{s['slug']}/watch" and sites._meta(s["slug"])["published"]["url"] == url
        tn = T("now publish it", 9); X.TOOLS["netlify_publish"](tn, 1, {}, OWNER)          # live now: the chat shows the card and the link
        assert tn.cards("site")[-1]["site"]["published"]["url"] == url and url in " ".join(tn.said) and not tn.cards("ex_action")
        m = sites._meta(s["slug"]); h = sites.finish(m, sites.render("vsl", "watch", m["copy"], lambda p: p))
        assert "Preview, not live" not in h and "Built-in draft · the business can edit it anytime" in h and "drafted with AI" not in h   # build1: AI-off build
    assert net.calls == []

def test_domain_search_checkout_and_verify(monkeypatch):
    f = FakeHttp(taken={"acmecoaching.com"})
    monkeypatch.setattr(domains, "httpx", f); domains._price_cache.update(at=0, p={})
    t = tenant()
    with tenancy.use(t):
        s = sites.build("vsl", {"username": "boss", "role": "owner"}, MD, "VSL", thread_id=3)
        sites.edit(s["slug"], OWNER, {"brand": "Acme Coaching"})
        tn = T("put it on my own domain", 3); X.TOOLS["funnel_domain"](tn, 1, {}, OWNER)
        rows = tn.cards("domain")[-1]["rows"]; byd = {r["domain"]: r for r in rows}
        assert byd["acmecoaching.com"]["status"] == "taken" and byd["acmecoaching.co.uk"]["status"] == "available"
        assert byd["acmecoaching.co.uk"]["price"]["registration"] == "5.66"
        assert byd["acmecoaching.co.uk"]["checkout"][0]["url"] == "https://porkbun.com/checkout/search?q=acmecoaching.co.uk"
        said = " ".join(tn.said); assert "porkbun.com/checkout" in said and "I don't buy anything" in said
        tn = T("is joinacme.com available?", 3); X.TOOLS["funnel_domain"](tn, 1, {}, OWNER); assert tn.cards("domain")[-1]["rows"][0]["domain"] == "joinacme.com"
        # bought -> forwarding records + pending; registrar forward later appears -> tick verifies
        tn = T("I bought acmecoaching.co.uk", 3); X.TOOLS["funnel_domain"](tn, 1, {}, OWNER)
        a = tn.cards("ex_action")[-1]["action"]     # audit 596 item 1: the domain (which also publishes the page) waits on an approval card
        assert a["area"] == "hosted_site" and a["op"] == "domain" and a["status"] == "awaiting" and a["payload"]["domain"] == "acmecoaching.co.uk"
        assert not tn.cards("ex_table") and not sites._meta(s["slug"]).get("published") and not sites._meta(s["slug"]).get("domain")
        done = hub.decide(a["id"], "approved", OWNER, wait=True); assert done["status"] == "done", done
        rec = done["result"]["dns"][0]; assert rec["type"].startswith("URL forward") and rec["value"].endswith(f"/s/{s['slug']}/watch")
        assert sites._meta(s["slug"])["published"]["url"] == rec["value"]
        d = sites._meta(s["slug"])["domain"]; assert d["status"] == "pending" and d["mode"] == "forward"
        f.fwd["acmecoaching.co.uk"] = d["target"]
        assert PS.tick(10 ** 10) == 1 and sites._meta(s["slug"])["domain"]["status"] == "live"
        tn = T("is my domain live?", 3); X.TOOLS["funnel_domain"](tn, 1, {}, OWNER); assert "connected" in " ".join(tn.said)

def test_netlify_dns_verify(monkeypatch):
    f = FakeHttp(dns={("brand.com", "A"): ["75.2.60.5"], ("www.brand.com", "CNAME"): ["x.netlify.app"]}); monkeypatch.setattr(domains, "httpx", f)
    ok, why = domains.verify({"name": "brand.com", "mode": "netlify", "records": domains.records("brand.com", "netlify", "x.netlify.app")}); assert ok, why
    ok, why = domains.verify({"name": "join.brand.com", "mode": "netlify", "records": domains.records("join.brand.com", "netlify", "x.netlify.app")})
    assert not ok and "CNAME join" in why
    assert domains.norm("https://Join.Brand.com/x") == "join.brand.com" and domains.norm("not a domain") is None and domains.apex("a.b.co.uk") == "b.co.uk"
