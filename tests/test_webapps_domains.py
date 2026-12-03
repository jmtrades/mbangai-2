"""webapps-domains (3 Dec 2026): the web app builder (spec -> schema + CRUD API + auth), the isolated SQLite preview, the publish
gate ('needs hosting approval') and 'Connect your domain' (DNS records + verification by lookup, TLS behind the same gate).
Offline: DNS and the hosting provider are fakes; nothing leaves the box, nothing is bought or created."""
import io
import json
import shutil
import subprocess
import time
import uuid
import zipfile
from pathlib import Path

import pytest

from operator_ai import config, webapp_codegen as G, webapp_domains as D, webapp_preview as PV, webapp_publish as P, webapp_spec as S

SPEC = {"name": "Client tracker", "entities": [
    {"name": "Client", "fields": [{"name": "Full name", "type": "text", "required": True},
                                  {"name": "email", "type": "email", "unique": True},
                                  {"name": "stage", "type": "choice", "options": ["lead", "call booked", "client"]},
                                  {"name": "paid", "type": "boolean"}, {"name": "value", "type": "money"},
                                  {"name": "next call", "type": "datetime"}]},
    {"name": "notes", "fields": [{"name": "title", "type": "text", "required": True}, {"name": "body", "type": "longtext"}]}]}


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for k in ("OPERATOR_WEBAPP_HOSTING", *P.CloudflareAdapter.ENV, *P.RenderAdapter.ENV, "OPERATOR_WEBAPP_CNAME_TARGET"):
        monkeypatch.delenv(k, raising=False)
    yield
    for p in list(PV._P.values()): p.close()
    PV._P.clear()


# ------------------------------------------------------------------ spec
def test_spec_normalises_names_and_keeps_only_safe_identifiers():
    s = S.validate(SPEC)
    assert [e["name"] for e in s["entities"]] == ["client", "notes"]
    assert [f["name"] for f in s["entities"][0]["fields"]][:2] == ["full_name", "email"]
    assert s["auth"] is True and s["entities"][0]["label"] == "Clients"


@pytest.mark.parametrize("bad", [
    {"name": "x", "entities": []},
    {"name": "x", "entities": [{"name": "users", "fields": ["a"]}]},
    {"name": "x", "entities": [{"name": "c", "fields": [{"name": "id"}]}]},
    {"name": "x", "entities": [{"name": "c", "fields": [{"name": "a", "type": "blob"}]}]},
    {"name": "x", "entities": [{"name": "c", "fields": [{"name": "s", "type": "choice", "options": []}]}]},
    {"name": "x", "entities": [{"name": "\"; DROP TABLE users; --", "fields": ["a"]}]},
    {"name": "x", "entities": [{"name": f"t{i}", "fields": ["a"]} for i in range(13)]},
    {"name": "x", "entities": [{"name": "c", "fields": ["a", "A"]}]},
])
def test_spec_rejects_unsafe_or_oversized_input(bad):
    if bad["entities"] and bad["entities"][0]["name"].startswith('"'):
        s = S.validate(bad)   # punctuation is stripped to a safe identifier, never passed through
        assert s["entities"][0]["name"] == "drop_table_users"; return
    with pytest.raises(S.SpecError): S.validate(bad)


def test_draft_from_plain_ask_finds_the_tables():
    s = S.draft_from_text("an app to track clients, bookings and invoices")
    assert [e["name"] for e in s["entities"]] == ["client", "booking", "invoice"]
    assert any(f["type"] == "money" for f in s["entities"][2]["fields"])


# ------------------------------------------------------------------ generator
def test_generated_bundle_is_complete_and_the_schema_runs():
    import sqlite3
    files = G.generate(SPEC)
    assert set(files) == {"schema.sql", "src/worker.js", "public/index.html", "wrangler.toml", "README.md", "app.json"}
    c = sqlite3.connect(":memory:"); c.execute("PRAGMA foreign_keys=ON"); c.executescript(files["schema.sql"])
    tabs = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"users", "sessions", "client", "notes"} <= tabs
    c.execute("INSERT INTO users(email, pw_hash) VALUES ('a@b.co','x')")
    with pytest.raises(sqlite3.IntegrityError): c.execute("INSERT INTO client(owner_id, full_name, stage) VALUES (1, 'A', 'nope')")   # CHECK on choice
    with pytest.raises(sqlite3.IntegrityError): c.execute("INSERT INTO client(owner_id, full_name) VALUES (99, 'A')")                 # owner must exist
    with pytest.raises(sqlite3.IntegrityError): c.execute("INSERT INTO users(email, pw_hash) VALUES ('A@B.CO','y')")                  # email unique, any case
    assert "database_id = \"SET_AT_PUBLISH\"" in files["wrangler.toml"]
    assert "PBKDF2" in files["README.md"] and "100,000" in files["README.md"]
    z = zipfile.ZipFile(io.BytesIO(G.bundle_zip(SPEC)))
    assert "client-tracker/src/worker.js" in z.namelist()


def test_worker_js_is_valid_module_syntax(tmp_path):
    if not shutil.which("node"): pytest.skip("node not installed")
    p = tmp_path / "worker.mjs"; p.write_text(G.worker_js(S.validate(SPEC)))
    r = subprocess.run(["node", "--check", str(p)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr


def test_titles_and_labels_cannot_inject_html_or_script():
    s = S.validate({"name": "</script><script>alert(1)</script>", "entities": [{"name": "c", "label": "<img src=x onerror=1>", "fields": ["a"]}]})
    h = G.index_html(s)
    assert "<script>alert" not in h and "</script><script>" not in h
    assert "<img" not in G.worker_js(s).replace("\\u003c", "")


# ------------------------------------------------------------------ preview: isolated temp SQLite
def _signup(p, email="a@ex.com"):
    st, j = PV.handle(p, "POST", "auth/signup", body={"email": email, "password": "correct horse 1"})
    assert st == 201, j
    return "Bearer " + j["token"]


def test_preview_lives_in_its_own_temp_dir_never_the_data_dir():
    p = PV.create("t1", SPEC)
    data = Path(config.DATA_DIR).resolve()
    assert p.db.exists() and data not in p.db.resolve().parents and p.dir.name.startswith("mbang-webapp-preview-")
    assert oct(p.dir.stat().st_mode & 0o777) == "0o700"
    d = p.dir; PV.delete("t1", p.id); assert not d.exists()


def test_preview_refuses_a_location_inside_the_data_dir(monkeypatch):
    monkeypatch.setenv("OPERATOR_WEBAPP_PREVIEW_DIR", str(Path(config.DATA_DIR) / "sub"))
    with pytest.raises(PV.PreviewError): PV.create("t1", SPEC)


def test_preview_full_crud_with_auth_and_validation(monkeypatch):
    monkeypatch.setattr(PV, "ITERATIONS", 1000)
    p = PV.create("t1", SPEC)
    assert PV.handle(p, "GET", "client")[0] == 401
    a = _signup(p)
    assert PV.handle(p, "POST", "auth/signup", body={"email": "a@ex.com", "password": "correct horse 1"})[0] == 409
    assert PV.handle(p, "POST", "auth/login", body={"email": "a@ex.com", "password": "wrong password"})[0] == 401
    st, row = PV.handle(p, "POST", "client", a, {"full_name": "Ana", "email": "ana@ex.com", "stage": "lead", "paid": False, "value": 497, "next_call": "2026-12-04T10:00"})
    assert st == 201 and row["full_name"] == "Ana" and row["paid"] == 0
    assert PV.handle(p, "POST", "client", a, {"email": "x@ex.com"})[0] == 400                  # required
    assert PV.handle(p, "POST", "client", a, {"full_name": "B", "stage": "vip"})[0] == 400     # choice
    assert PV.handle(p, "POST", "client", a, {"full_name": "B", "email": "nope"})[0] == 400    # email
    assert PV.handle(p, "POST", "client", a, {"full_name": "B", "email": "ana@ex.com"})[0] == 409   # unique
    assert PV.handle(p, "PATCH", f"client/{row['id']}", a, {"stage": "client"})[1]["stage"] == "client"
    assert PV.handle(p, "GET", "client", a)[1]["items"][0]["stage"] == "client"
    assert PV.handle(p, "GET", "client/abc", a)[0] == 404 and PV.handle(p, "GET", "users", a)[0] == 404
    assert PV.handle(p, "DELETE", f"client/{row['id']}", a)[0] == 200
    assert PV.handle(p, "GET", f"client/{row['id']}", a)[0] == 404


def test_preview_users_never_see_each_others_records(monkeypatch):
    monkeypatch.setattr(PV, "ITERATIONS", 1000)
    p = PV.create("t1", SPEC)
    a, b = _signup(p, "a@ex.com"), _signup(p, "b@ex.com")
    rid = PV.handle(p, "POST", "notes", a, {"title": "secret"})[1]["id"]
    assert PV.handle(p, "GET", "notes", b)[1]["items"] == []
    assert PV.handle(p, "GET", f"notes/{rid}", b)[0] == 404
    assert PV.handle(p, "PUT", f"notes/{rid}", b, {"title": "pwned"})[0] == 404
    assert PV.handle(p, "DELETE", f"notes/{rid}", b)[0] == 404
    assert PV.handle(p, "GET", f"notes/{rid}", a)[1]["title"] == "secret"
    assert PV.handle(p, "POST", "auth/logout", a)[0] == 200 and PV.handle(p, "GET", "notes", a)[0] == 401


def test_preview_belongs_to_its_workspace_and_expires():
    p = PV.create("t1", SPEC)
    with pytest.raises(PV.PreviewError) as e: PV.get("t2", p.id)
    assert e.value.status == 404
    d = p.dir; p.created -= PV.PREVIEW_TTL + 1
    with pytest.raises(PV.PreviewError): PV.get("t1", p.id)
    assert not d.exists()


def test_preview_caps_evict_the_oldest_and_delete_its_files():
    ps = [PV.create("t1", SPEC) for _ in range(PV.PER_TENANT + 1)]
    assert not ps[0].dir.exists() and ps[0].id not in PV._P and len([x for x in PV._P.values() if x.tenant == "t1"]) == PV.PER_TENANT


def test_preview_database_size_is_capped(monkeypatch):
    monkeypatch.setattr(PV, "ITERATIONS", 1000); monkeypatch.setattr(PV, "MAX_PAGES", 12)
    p = PV.create("t1", SPEC); a = _signup(p)
    codes = {PV.handle(p, "POST", "notes", a, {"title": "x", "body": "y" * 19000})[0] for _ in range(40)}
    assert 400 in codes   # "The preview database is full", never an unbounded file


# ------------------------------------------------------------------ the real worker.js behaves like the preview
SCENARIO = [
    {"method": "GET", "path": "client"},
    {"method": "POST", "path": "auth/signup", "body": {"email": "a@ex.com", "password": "correct horse 1"}, "save": "A"},
    {"method": "POST", "path": "auth/signup", "body": {"email": "b@ex.com", "password": "correct horse 2"}, "save": "B"},
    {"method": "POST", "path": "auth/signup", "body": {"email": "c@ex.com", "password": "short"}},
    {"method": "POST", "path": "auth/login", "body": {"email": "a@ex.com", "password": "nope nope nope"}},
    {"method": "POST", "path": "client", "as": "A", "body": {"full_name": "Ana", "email": "ana@ex.com", "stage": "lead", "paid": True, "value": 12.5}},
    {"method": "POST", "path": "client", "as": "A", "body": {"full_name": "Bo", "stage": "vip"}},
    {"method": "POST", "path": "client", "as": "A", "body": {"email": "x@ex.com"}},
    {"method": "POST", "path": "client", "as": "A", "body": {"full_name": "Cy", "email": "ana@ex.com"}},
    {"method": "GET", "path": "client/1", "as": "B"},
    {"method": "PUT", "path": "client/1", "as": "B", "body": {"full_name": "pwned"}},
    {"method": "PATCH", "path": "client/1", "as": "A", "body": {"stage": "client"}},
    {"method": "GET", "path": "client", "as": "A"},
    {"method": "GET", "path": "users", "as": "A"},
    {"method": "GET", "path": "client/0", "as": "A"},
    {"method": "DELETE", "path": "client/1", "as": "B"},
    {"method": "DELETE", "path": "client/1", "as": "A"},
    {"method": "GET", "path": "client/1", "as": "A"},
    {"method": "GET", "path": "auth/me", "as": "A"},
    {"method": "POST", "path": "auth/logout", "as": "A", "body": {}},
    {"method": "GET", "path": "auth/me", "as": "A"},
]


def _py_run(steps):
    p = PV.create("parity", SPEC); toks, out = {}, []
    for s in steps:
        st, j = PV.handle(p, s["method"], s["path"], ("Bearer " + toks[s["as"]]) if s.get("as") in toks else None, s.get("body"))
        if s.get("save") and j.get("token"): toks[s["save"]] = j["token"]
        out.append([st, j])
    return out


def test_published_worker_and_preview_answer_the_same(tmp_path):
    node = shutil.which("node")
    if not node: pytest.skip("node not installed")
    if subprocess.run([node, "-e", "require('node:sqlite')"], capture_output=True).returncode: pytest.skip("node:sqlite unavailable")
    files = G.generate(SPEC)
    (tmp_path / "worker.mjs").write_text(files["src/worker.js"]); (tmp_path / "schema.sql").write_text(files["schema.sql"])
    r = subprocess.run([node, "--no-warnings", str(Path(__file__).with_name("webapp_worker_harness.mjs")), str(tmp_path / "worker.mjs"), str(tmp_path / "schema.sql")],
                       input=json.dumps(SCENARIO), capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-2000:]
    js, py = json.loads(r.stdout), _py_run(SCENARIO)
    assert [x[0] for x in js] == [x[0] for x in py] == [401, 201, 201, 400, 401, 201, 400, 400, 409, 404, 404, 200, 200, 404, 404, 404, 200, 404, 200, 200, 401]
    assert js[11][1]["stage"] == py[11][1]["stage"] == "client" and js[5][1]["paid"] == py[5][1]["paid"] == 1
    assert all(x[1].get("error") == y[1].get("error") for x, y in zip(js, py) if x[0] >= 400)


# ------------------------------------------------------------------ publish gate
class FakeHttp:
    def __init__(self): self.calls = []
    def request(self, method, url, **kw):
        self.calls.append((method, url, kw))
        if url.endswith("/d1/database"): return {"result": {"uuid": "db-123"}}
        if "/custom_hostnames" in url and method == "POST":
            return {"result": {"id": "ch-1", "status": "pending", "ownership_verification": {"type": "txt", "name": "_cf-custom-hostname.www.brand.com", "value": "abc"},
                               "ssl": {"status": "pending_validation", "validation_records": [{"txt_name": "_acme-challenge.www.brand.com", "txt_value": "xyz"}]}}}
        if "/custom_hostnames/" in url: return {"result": {"id": "ch-1", "status": "active", "ssl": {"status": "active"}}}
        return {"result": {}}


def test_publish_is_gated_until_hosting_is_approved_and_calls_nothing():
    h = FakeHttp()
    out = P.publish("t1", SPEC, http=h)
    assert out["status"] == "needs_hosting_approval" and out["published"] is False and out["label"] == "Beta"
    assert "Beta" in out["message"] and h.calls == []
    assert P.status()["publish"] == "needs_hosting_approval"


def test_publish_approved_but_not_connected_still_waits(monkeypatch):
    monkeypatch.setenv("OPERATOR_WEBAPP_HOSTING", "cloudflare")
    h = FakeHttp(); out = P.publish("t1", SPEC, http=h)
    assert out["status"] == "needs_hosting_approval" and "account isn't connected" in out["why"] and h.calls == []


def _cf_on(monkeypatch):
    monkeypatch.setenv("OPERATOR_WEBAPP_HOSTING", "cloudflare")
    for k in P.CloudflareAdapter.ENV: monkeypatch.setenv(k, "test-" + k.lower())


def test_cloudflare_adapter_request_shapes_when_approved(monkeypatch):
    _cf_on(monkeypatch)
    h = FakeHttp(); out = P.publish("t1", SPEC, http=h)
    assert out["status"] == "published" and out["database"] == "db-123"
    (m1, u1, k1), (m2, u2, k2), (m3, u3, k3) = h.calls
    assert m1 == "POST" and u1.endswith("/accounts/test-cf_account_id/d1/database")
    assert m2 == "POST" and u2.endswith("/d1/database/db-123/query") and "CREATE TABLE" in k2["json"]["sql"]
    assert m3 == "PUT" and "/workers/dispatch/namespaces/test-cf_dispatch_namespace/scripts/m-" in u3
    meta = json.loads(k3["files"]["metadata"][1])
    assert meta["main_module"] == "worker.js" and meta["bindings"] == [{"type": "d1", "name": "DB", "database_id": "db-123"}]


# ------------------------------------------------------------------ connect your domain
@pytest.fixture
def dns():
    table = {}
    yield table, (lambda name, typ: table.get((name, typ), []))


def _tid(): return "wd" + uuid.uuid4().hex[:8]


def _host(sub="www"): return f"{sub}.b{uuid.uuid4().hex[:8]}.com" if sub else f"b{uuid.uuid4().hex[:8]}.com"


def test_connect_shows_the_records_to_add():
    t, h = _tid(), _host()
    d = D.connect(t, "https://" + h.upper() + "/pricing", "my-app")
    assert d["state"] == "pending_dns" and d["host"] == h and d["label"] == "Beta"
    cname, txt = d["records"]
    assert cname == {"type": "CNAME", "host": "www", "value": "connect.mbangai.com", "ttl": 3600}
    assert txt["type"] == "TXT" and txt["host"] == f"_mbang-verify.{h}" and txt["value"].startswith("mbang-verify=") and len(txt["value"]) > 30
    apex = D.connect(t, _host(None))
    assert apex["records"][0]["type"] == "ALIAS" and "www." in apex["records"][0]["note"]


@pytest.mark.parametrize("bad", ["127.0.0.1", "localhost", "foo.local", "app.mbangai.com", "mbangai.com", "x.onrender.com",
                                 "www.brand.com:8080", "-bad-.com", "a..com", "nodot", "x" * 64 + ".com"])
def test_connect_refuses_bad_and_platform_hosts(bad):
    with pytest.raises(D.DomainError): D.connect(_tid(), bad)


def test_a_domain_can_only_belong_to_one_workspace():
    h = _host(); D.connect(_tid(), h)
    with pytest.raises(D.DomainError) as e: D.connect(_tid(), h)
    assert e.value.status == 409


def test_verify_by_dns_lookup_then_tls_waits_for_hosting_approval(dns):
    table, res = dns
    t, h = _tid(), _host(); d = D.connect(t, h)
    tok = d["records"][1]["value"]
    now = time.time()
    v = D.verify(t, h, resolver=res, now=now)
    assert v["state"] == "pending_dns" and "doesn't point to connect.mbangai.com" in v["detail"] and "TXT" in v["detail"]
    assert D.verify(t, h, resolver=res, now=now + 1)["checked"] == now          # throttled: no second lookup within 10s
    table[(h, "CNAME")] = ["elsewhere.net"]
    assert "it points to elsewhere.net" in D.verify(t, h, resolver=res, now=now + 20)["detail"]
    table[(h, "CNAME")] = ["connect.mbangai.com"]; table[(f"_mbang-verify.{h}", "TXT")] = [tok]
    v = D.verify(t, h, resolver=res, now=now + 40)
    assert v["state"] == "tls_waiting_approval" and "Beta" in v["status"]
    with pytest.raises(D.DomainError): D.verify(_tid(), h, resolver=res)          # other workspaces can't touch it


def test_apex_with_flattened_a_records_verifies(dns):
    table, res = dns
    t, h = _tid(), _host(None); d = D.connect(t, h)
    table[(h, "A")] = ["104.16.1.1", "104.16.2.2"]; table[("connect.mbangai.com", "A")] = ["104.16.2.2", "104.16.1.1"]
    table[(f"_mbang-verify.{h}", "TXT")] = [d["records"][1]["value"]]
    assert D.verify(t, h, resolver=res)["state"] == "tls_waiting_approval"


def test_dns_outage_is_said_plainly_and_retried(dns):
    t, h = _tid(), _host(); D.connect(t, h)
    v = D.verify(t, h, resolver=lambda n, ty: None)
    assert v["state"] == "pending_dns" and "couldn't reach DNS" in v["detail"]


def test_tls_goes_live_through_the_adapter_once_hosting_is_approved(dns, monkeypatch):
    table, res = dns
    _cf_on(monkeypatch)
    t, h = _tid(), _host(); d = D.connect(t, h)
    table[(h, "CNAME")] = ["connect.mbangai.com"]; table[(f"_mbang-verify.{h}", "TXT")] = [d["records"][1]["value"]]
    fh = FakeHttp(); now = time.time()
    v = D.verify(t, h, resolver=res, http=fh, now=now)
    assert v["state"] == "live"   # add_hostname then status 'active' in the same check (fake provider answers active)
    assert any(r["host"] == "_acme-challenge.www.brand.com" for r in v["records"])
    m, u, k = fh.calls[0]
    assert m == "POST" and u.endswith("/zones/test-cf_saas_zone_id/custom_hostnames")
    assert not any("/storage/kv/" in c[1] for c in fh.calls)   # no published app named, so nothing is routed and k["json"]["hostname"] == h and k["json"]["ssl"]["method"] == "txt"


def test_remove_frees_the_domain():
    t, h = _tid(), _host(); D.connect(t, h)
    assert D.remove(t, h)["state"] == "removed"
    assert D.connect(_tid(), h)["state"] == "pending_dns"


# ------------------------------------------------------------------ HTTP surface
def _app(monkeypatch, tenant="wa-api"):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from operator_ai import api_custom_domains, api_webapps, auth
    a = FastAPI(); a.include_router(api_custom_domains.router)
    c = TestClient(a)
    assert c.get("/api/mbang/webapps/status").status_code == 401     # member sign-in required
    monkeypatch.setattr(auth, "current", lambda r: {"role": "owner", "username": "m", "demo": 0})
    monkeypatch.setattr(auth, "_client", lambda: False)
    monkeypatch.setattr(api_webapps, "_tid", lambda: tenant)
    return c


def test_http_build_preview_publish_and_domain_flow(monkeypatch):
    monkeypatch.setattr(PV, "ITERATIONS", 1000)
    c = _app(monkeypatch)
    st = c.get("/api/mbang/webapps/status").json()
    assert st["preview"] == "available" and st["hosting"]["publish"] == "needs_hosting_approval" and st["label"] == "Beta"
    spec = c.post("/api/mbang/webapps/draft", json={"text": "track my clients and invoices"}).json()["spec"]
    assert "src/worker.js" in c.post("/api/mbang/webapps/generate", json={"spec": spec}).json()["files"]
    assert c.post("/api/mbang/webapps/generate", json={"spec": {"entities": []}}).status_code == 400
    z = c.post("/api/mbang/webapps/download", json={"spec": spec})
    assert z.status_code == 200 and z.headers["content-type"] == "application/zip"
    pv = c.post("/api/mbang/webapps/previews", json={"spec": spec}).json()
    page = c.get(pv["url"])
    assert page.status_code == 200 and "nonce-" in page.headers["content-security-policy"] and "frame-ancestors 'none'" in page.headers["content-security-policy"]
    r = c.post(pv["api"] + "/auth/signup", json={"email": "z@ex.com", "password": "correct horse 9"})
    assert r.status_code == 201
    tok = r.json()["token"]
    assert c.post(pv["api"] + "/client", json={"full_name": "Zed"}, headers={"authorization": "Bearer " + tok}).status_code == 201
    assert c.post(pv["api"] + "/client", content="x", headers={"authorization": "Bearer " + tok, "content-type": "text/plain"}).status_code == 400
    pub = c.post("/api/mbang/webapps/publish", json={"spec": spec})
    assert pub.status_code == 202 and pub.json()["status"] == "needs_hosting_approval"
    h = _host()
    d = c.post("/api/mbang/webapps/domains", json={"host": h}).json()
    assert d["records"][0]["type"] == "CNAME"
    assert [x["host"] for x in c.get("/api/mbang/webapps/domains").json()["domains"]] == [h]
    assert c.post(f"/api/mbang/webapps/domains/{h}/remove").json()["state"] == "removed"
    assert c.delete(f"/api/mbang/webapps/previews/{pv['id']}").json() == {"ok": True}
    assert c.get(pv["url"]).status_code == 404
    studio = c.get("/api/mbang/webapps/studio")
    assert studio.status_code == 200 and "Beta" in studio.text and "script-src 'nonce-" in studio.headers["content-security-policy"]


def test_http_previews_are_private_to_the_workspace(monkeypatch):
    c = _app(monkeypatch, "wa-one")
    pv = c.post("/api/mbang/webapps/previews", json={"spec": SPEC}).json()
    from operator_ai import api_webapps
    monkeypatch.setattr(api_webapps, "_tid", lambda: "wa-two")
    assert c.get(pv["url"]).status_code == 404 and c.get(pv["api"] + "/model").status_code == 404


def test_publish_then_domain_routes_the_hostname_to_that_app(dns, monkeypatch):
    table, res = dns
    _cf_on(monkeypatch)
    t = _tid(); fh = FakeHttp()
    out = P.publish(t, SPEC, http=fh)
    h = _host(); d = D.connect(t, h, "client-tracker")
    table[(h, "CNAME")] = ["connect.mbangai.com"]; table[(f"_mbang-verify.{h}", "TXT")] = [d["records"][1]["value"]]
    D.verify(t, h, resolver=res, http=fh)
    kv = [c for c in fh.calls if "/storage/kv/namespaces/test-cf_routes_kv_id/values/host:" + h in c[1]]
    assert len(kv) == 1 and kv[0][0] == "PUT" and kv[0][2]["content"] == out["app_ref"].encode()


def test_dispatch_worker_is_valid_module_syntax(tmp_path):
    if not shutil.which("node"): pytest.skip("node not installed")
    p = tmp_path / "dispatch.mjs"; p.write_text(P.DISPATCH_WORKER_JS)
    assert subprocess.run(["node", "--check", str(p)], capture_output=True, timeout=60).returncode == 0
