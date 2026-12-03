"""domains-v1: agentic domain acquisition (sandbox registrar), autonomous funnel on the domain, Host/`/d/` serving, lead capture, bundle,
real-registrar stub behind a one-tap spend approval. No network: availability + prices are injected/faked."""
import io, json, zipfile, pytest
from fastapi.testclient import TestClient
from operator_ai import tenancy, sites, domains, domain_agent as da, autofunnel, db, exec_hub as hub
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401

@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.setattr(sites.llm, "budget_zero", lambda: True)
    monkeypatch.setattr(domains, "price", lambda d: {"registration": 11.08, "renewal": 11.08, "currency": "USD"})

def free_all_but(*taken): return lambda d: "taken" if d in taken else "available"

def test_candidates_never_use_protected_names_and_score_prefers_short_com():
    c = da.candidates("Bright Path Coaching", "client acquisition programme", "fitness coaches")
    assert c and all(not da.PROTECTED.search(x) for x in c)
    protected = da.candidates("MBang Haynes", "Fladlien", "Devin")   # every input word is protected: the agent still proposes names, none of them protected
    assert protected and all(not da.PROTECTED.search(x) for x in protected), protected
    assert not any(w in x.lower() for x in protected for w in ("mbang", "haynes", "fladlien", "devin"))
    assert da.score("brightpath.com", "Bright Path") > da.score("brightpath.co", "Bright Path") > da.score("bright-path99.co", "Bright Path")

def test_acquire_picks_best_available_and_registers_in_sandbox():
    r = da.acquire("Bright Path", "coaching offer", "fitness", tenant="tA", username="boss", checker=free_all_but("brightpath.com"))
    assert r["ok"] and r["domain"] != "brightpath.com" and r["sandbox"] and r["registration"]["status"] == "registered"
    row = da.get(r["domain"]); assert row["sandbox"] and row["registrar"] == "sandbox" and "SANDBOX" in row["label"] and len(row["dns"]) == 2
    assert [s["step"] for s in r["steps"]] == ["candidates", "availability", "pick", "register", "dns"]

def test_unknown_or_taken_names_are_never_registered():
    r = da.acquire("Nowhere Name", tenant="tA", checker=lambda d: "unknown")
    assert not r["ok"] and not any(da.get(c["domain"]) for c in r["candidates"])

def test_real_registrar_off_without_keys_falls_back_to_sandbox():
    r = da.acquire("Keyless Brand", tenant="tA", registrar="porkbun", checker=free_all_but())
    assert r["ok"] and r["sandbox"] and any("falling back" in s["detail"] for s in r["steps"])
    with pytest.raises(PermissionError): da.PorkbunRegistrar().register("keylessbrand.com", {"tenant": "tA"})

def test_real_purchase_is_an_approval_card_with_exact_price(net):  # noqa: F811
    t = tenant(practice=False)
    with tenancy.use(t):
        a = hub.propose("domain_registrar", "register", {"domain": "keylessbrand.com", "price": 11.08, "currency": "USD"}, OWNER, None)
        assert a["status"] in ("awaiting", "failed", "setup") and not any("domain/create" in str(c) for c in getattr(net, "calls", []))
        if a["status"] == "awaiting": assert "11.08" in (a.get("summary") or a.get("describe") or json.dumps(a))

def test_autofunnel_builds_serves_captures_leads_and_bundles():
    t = tenant()
    with tenancy.use(t):
        res = autofunnel.run({"username": "boss", "role": "owner"}, "Bright Path", "coaching offer", "fitness coaches", checker=free_all_but())
        assert res["ok"] and res["kind"] == "vsl" and res["pages"] == ["watch", "apply", "confirm"]
        d, slug = res["domain"], res["slug"]
        m = sites._meta(slug); assert m["domain_funnel"]["domain"] == d and da.get(d)["slug"] == slug
        z = zipfile.ZipFile(io.BytesIO(autofunnel.bundle(m, "https://app.example")))
        names = z.namelist(); assert {"index.html", "watch.html", "apply.html", "confirm.html", "netlify.toml"} <= set(names)
        idx = z.read("index.html").decode(); assert "Proof placeholder" in idx and 'href="apply.html"' in idx
        assert f'action="https://app.example/s/{slug}/submit"' in z.read("apply.html").decode()
    from operator_ai import app as A
    c = TestClient(A.app, follow_redirects=False)
    r = c.get(f"/d/{d}/watch"); assert r.status_code == 200 and "SANDBOX DOMAIN" in r.text and "Proof placeholder" in r.text
    body = r.text.replace(autofunnel.PROOF_PLACEHOLDER, "")
    for bad in ("MBang", "Haynes", "Fladlien", "Devin", "testimonial", "£", "$"): assert bad.lower() not in body.lower()
    assert "built-in draft (AI writing was off)" in r.text and "drafted with AI" not in r.text   # build1: AI-off build is labelled as a built-in draft
    r = c.get("/apply", headers={"host": d}); assert r.status_code == 200 and 'action="/submit"' in r.text
    assert c.get("/api/health", headers={"host": d}).status_code == 404
    r = c.post("/submit", headers={"host": d}, data={"_page": "apply", "name": "QA Lead", "email": "qa@example.com"})
    assert r.status_code == 303 and r.headers["location"] == "/confirm"
    r = c.post(f"/d/{d}/submit", data={"_page": "apply", "name": "QA Two", "email": "qa2@example.com"}); assert r.headers["location"] == f"/d/{d}/confirm"
    with tenancy.use(t):
        rows = db.q("SELECT name,source,demo FROM leads WHERE source LIKE ?", (f"funnel:{d}%",))
        assert {r["name"] for r in rows} == {"QA Lead", "QA Two"} and all(r["demo"] == 0 for r in rows)
    da.delete(d); assert c.get(f"/d/{d}/watch").status_code == 404

def test_chat_routes_autonomous_domain_funnel():
    from operator_ai import agent_exec as X
    from operator_ai.areas import domain_registrar as DR
    X.register()
    assert "domain_funnel_auto" in X.TOOLS
    assert DR.R_AUTO.search("find a domain and build the funnel for Bright Path Coaching")
    assert not DR.R_AUTO.search("is brightpath.com available?")
    assert DR.R_BRAND.search("find a domain and build the funnel for Bright Path Coaching").group(1).strip() == "Bright Path Coaching"
