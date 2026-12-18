"""Exercise the actual public signup and the owner's decision independently of provider access."""
import json
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from tests.test_api_exec import app, owner  # noqa: F401
from operator_ai import db, tenancy, sites, workspace, funnel_delivery as delivery, funnel_studio as studio


@pytest.fixture
def published(app, monkeypatch):
    monkeypatch.setenv("OPERATOR_TEMPLATE_FALLBACK", "1")
    c, tid = owner(app)
    with tenancy.use(tid):
        slug = sites.build("vsl", {"role": "owner", "username": "builder"}, "# Elm\n\nA service for booking more appointments",
                           "Elm", ask="a landing page for an appointment setter")["slug"]
        m = sites._meta(slug)
        m.update(published=True, demo=False)
        sites._save_site(sites.root() / slug / "site.json", m)
    return c, TestClient(app), tid, slug, f"/api/assistant/sites/{slug}/delivery"


def test_delivery(published, monkeypatch, app):
    c, visitor, tid, slug, api = published
    assert visitor.get(api).status_code == 401
    assert c.get(api).json()["kind"] == "local"
    other, _ = owner(app)
    assert other.get(api).status_code == 404
    calls = []

    class Sink:
        status = 202

        def request(self, method, path, body, headers):
            calls.append((path, json.loads(body), headers["Idempotency-Key"]))

        def getresponse(self):
            return self

        def close(self):
            pass

    monkeypatch.setattr(workspace, "pinned_ips", lambda url: (workspace._syntax_check(url), ["203.0.113.5"]))
    monkeypatch.setattr(workspace, "_open_pinned", lambda u, ips, timeout: Sink())
    cfg = {"kind": "webhook", "revision": "", "url": "https://hooks.example.com/secretpath?key=secretkey"}
    r = c.post(api, json=cfg)
    assert r.status_code == 200 and "secret" not in r.text, r.text[:150]
    assert not r.json()["ready"]
    rev = r.json()["revision"]
    with tenancy.use(tid):
        assert "secretpath" not in str(delivery._config(slug))
    assert c.post(api, json=cfg).status_code == 409
    res = visitor.post(f"/s/{slug}/submit", data={"_page": "apply", "name": "Jo Day", "email": "jo@example.org",
                      "phone": "12345", "q1": "Private answer"}, follow_redirects=False)
    assert res.status_code == 303 and not calls
    lead, = c.get(api).json()["leads"]
    path = api + "/" + lead["event"] + "/send"
    approve = {"proof": lead["proof"], "revision": rev, "confirm": True}
    assert c.post(path, json=approve).status_code == 409 and not calls
    assert c.post(api + "/test", json=approve).json()["ready"]
    assert calls[0][1]["email"] == "test@example.invalid"
    assert other.post(path, json=approve).status_code == 404
    assert c.post(path, json={**approve, "confirm": "false"}).status_code == 409
    assert c.post(path, json={**approve, "proof": "wrong"}).status_code == 409
    assert c.post(path, json=approve).json()["leads"][0]["state"] == "accepted"
    assert c.post(path, json=approve).status_code == 409
    assert len(calls) == 2
    assert calls[1] == ("/secretpath?key=secretkey", {"name": "Jo Day", "email": "jo@example.org",
                       "slug": slug, "type": "funnel.lead", "id": lead["event"]}, lead["event"])
    assert c.post(api, json={"revision": rev, "kind": "local"}).json()["kind"] == "local"
    assert c.post(api + "/test", json=approve).status_code == 409


def test_domain_page_and_draft(published, monkeypatch):
    monkeypatch.setenv("OPERATOR_DRAFT_PREVIEW_OPEN", "0")
    from operator_ai import custom_domains as cd
    c, visitor, tid, slug, api = published
    monkeypatch.setattr(cd, "builtin_target", lambda: "app.example.org")
    monkeypatch.setattr(cd, "limit", lambda: 2)
    import secrets
    host = secrets.token_hex(5) + ".example.org"
    approved = c.post(api.replace("/delivery", "/domain"), json={"domain": host, "path": "builtin"})
    assert approved.status_code == 200, approved.text
    decision = {"hash": approved.json()["card"]["hash"]}
    path = "/api/assistant/custom-domains/" + host + "/approve"
    assert c.post(path, json={**decision, "yes": "false"}).status_code == 400
    assert c.post(path, json={**decision, "yes": True}).json()["records"]
    monkeypatch.setattr(cd, "resolve", lambda h: (True, {"domain": host, "tenant": tid, "slug": slug, "state": "live"})
                        if h == host else (False, None))
    headers = {"host": host}
    r = visitor.get("/landing", headers=headers)
    assert r.status_code == 200, (r.status_code, r.text[:160])
    assert 'data-offer-experience="appointments"' in r.text
    assert "sha256-" + studio.HASH in r.headers["Content-Security-Policy"]
    assert 'href="/apply"' in r.text and "proof-ph" not in r.text
    assert visitor.get("/api/assistant/custom-domains", headers=headers).status_code == 404
    assert visitor.get("/fx/fonts/inter.woff2", headers=headers).status_code == 200
    r = visitor.post("/submit", headers=headers, data={"_page": "apply", "name": "Jo", "email": "jo@example.org"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/confirm"
    assert c.get(api).json()["leads"][0]["name"] == "Jo"
    with tenancy.use(tid):
        m = sites._meta(slug)
        m.update(published=False)
        sites._save_site(sites.root() / slug / "site.json", m)
    assert visitor.get("/landing", headers=headers).status_code == 404


def test_native(published, monkeypatch):
    c, visitor, tid, slug, api = published
    from operator_ai import exec_hub as hub
    hub.load_areas()
    for kind in delivery.NATIVE:
        op, p = delivery.native_fields(kind, "Jo Day", "jo@example.org")
        assert "jo@example.org" in str(p)
        assert hub.AREAS[kind]["ops"][op]["describe"](p)
    assert c.post(api, json={"kind": "ghl_full", "revision": ""}).status_code == 409
    monkeypatch.setattr(delivery, "_ready", lambda k: "generation-1")
    cfg = c.post(api, json={"kind": "ghl_full", "revision": ""}).json()
    visitor.post(f"/s/{slug}/submit", data={"_page": "apply", "name": "Jo Day", "email": "jo@example.org"})
    lead, = c.get(api).json()["leads"]
    path = api + "/" + lead["event"] + "/send"
    payload = {"proof": lead["proof"], "revision": cfg["revision"], "confirm": True}
    monkeypatch.setattr(delivery, "_ready", lambda k: "generation-2")
    assert c.post(path, json=payload).status_code == 409
    monkeypatch.setattr(delivery, "_ready", lambda k: "generation-1")
    actions = []
    def propose(aid, op, payload, user):
        actions.append((aid, op, payload))
        return {"id": "test", "mode": "live", "status": "awaiting"}
    monkeypatch.setattr(hub, "propose", propose)
    monkeypatch.setattr(hub, "public", lambda xid: {"mode": "live", "status": "awaiting"})
    assert c.post(path, json=payload).json()["leads"][0]["state"] == "awaiting"
    assert actions == [("ghl_full", "upsert_contact", {"firstName": "Jo", "lastName": "Day", "email": "jo@example.org", "source": "MBang funnel"})]
    assert c.post(path, json=payload).status_code == 409
    with tenancy.use(tid):
        assert db.q("SELECT count(*) AS n FROM funnel_handoffs", one=True)["n"] == 1


@pytest.mark.parametrize("url", ["http://hooks.test/", "https://127.0.0.1/", "https://user@hooks.test/",
                                 "https://hooks.test:80/", "https://hooks.test/#a", "https://hooks.test//path"])
def test_webhook_restrictions(url):
    with pytest.raises(HTTPException):
        delivery._parse(url)


def test_experiences():
    for term, mode in [("athlete strength","practice"), ("painting course","learning"), ("furniture","service"), ("missed calls","appointments")]:
        assert studio.profile(term, {}) == mode
    attack = '"><script>alert(1)</script>'
    assert "<script>" not in studio.panel({"brand": attack, "sub": attack, "cta": attack}, "appointments")


def test_builtin_certificate_before_publication(published, monkeypatch):
    import secrets
    from operator_ai import custom_domains as cd
    c, visitor, tid, slug, api = published
    host = secrets.token_hex(6) + ".com"
    monkeypatch.setattr(cd, "builtin_target", lambda: "app.example.org")
    monkeypatch.setattr(cd, "limit", lambda: 2)
    path = api.replace("/delivery", "/domain")
    r = c.post(path, json={"domain": "www." + host, "path": "builtin"})
    assert r.json()["hostname"] == "www." + host
    c.post("/api/assistant/custom-domains/" + host + "/approve", json={"hash": r.json()["card"]["hash"], "yes": True})
    headers = {"host": "www." + host}
    assert visitor.get(cd.TLS_CHECK, headers=headers).status_code == 404
    monkeypatch.setattr(cd, "_check_dns", lambda *a: (True, [], False))
    cd.owner_mark_done(host, {"username": "platform"})
    row = cd.step(cd.step(cd.get(host)))
    assert row["state"] == "ssl_issuing"
    assert visitor.get("/", headers=headers).status_code == 404
    assert visitor.get("/landing", headers=headers).status_code == 404
    probe = visitor.get(cd.TLS_CHECK, headers=headers)
    assert probe.status_code == 204 and not probe.content

    class Local:
        def request(self, method, path):
            assert method == "GET" and path == cd.TLS_CHECK

        def getresponse(self):
            self.status = probe.status_code
            self.getheader = probe.headers.get
            return self

        def close(self):
            pass

    monkeypatch.setattr(workspace, "pinned_ips", lambda url: (workspace._syntax_check(url), ["203.0.113.5"]))
    monkeypatch.setattr(workspace, "_open_pinned", lambda *a, **kw: Local())
    assert cd.step(row)["state"] == "live"
    assert visitor.get("/landing", headers=headers).status_code == 200
    assert c.post(path, json={"domain": host}).status_code == 409
    with tenancy.use(tid):
        card = cd.request_remove(host, {"username": "boss"})
        assert cd.resolve(host)[1]["slug"] == slug
        assert cd.approve(host, {"username": "boss"}, card["card"]["hash"], False)["state"] == "live"
