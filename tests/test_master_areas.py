"""Master prompt I-5/I-7/I-10: no global onboarding overlay once business + offer are saved (a banner instead), the domain answer on a
plan with no own domains is an honest 402 (never a 404), and the last raw 403/405s for a workspace owner are honest 200s."""
from operator_ai import custom_domains as CD
from tests.exec_fakes import net  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401


def test_remaining_403s_are_honest(app, net):
    c, _ = owner(app)
    for p in ("/api/notifications", "/api/waitlist", "/api/request", "/api/domains"):
        r = c.get(p); assert r.status_code == 200, (p, r.status_code, r.text[:200])
        assert "Not available in your workspace" not in r.text
    r = c.get("/api/accountability"); assert r.status_code == 200, r.text
    assert r.json()["sent"] == 0 and "students" in r.json()


def test_domain_on_a_plan_without_domains_is_402(app, net, monkeypatch):
    c, _ = owner(app)
    monkeypatch.setattr(CD, "limit", lambda: 0)
    for path, body in (("/api/mbang/custom-domains", {"domain": "example.com", "slug": "nope"}), ("/api/mbang/sites/nope/domain", {"domain": "example.com"})):
        r = c.post(path, json=body); assert r.status_code == 402, (path, r.status_code, r.text)
        assert "Your plan includes no own domains." in r.text


def test_onboarding_is_a_banner_once_business_and_offer_are_saved(app, net):
    c, _ = owner(app)
    s = c.get("/api/tenant/onboard").json()
    step = next(x for x in s["steps"] if x["id"] == "business")
    data = {f["id"]: ("Cedar Coaching" if f["id"] == "business_name" else "12-week fat loss coaching" if f["id"] == "offer" else "x")
            for f in step["fields"] if f["required"]}
    r = c.post("/api/tenant/onboard", json={"step": "business", "data": data}); assert r.status_code == 200, r.text
    j = c.get("/api/tenant/onboard").json()
    assert j["needed"] is False and j["banner"] is True                     # no overlay over Settings / Ads / Home
