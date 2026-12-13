"""CLAUDE_ADDENDUM_GAPS section 1: G1 member-page isolation, G2 forged X-Forwarded-For, G3 password hashing, G4 error tracking + alerts,
G5 off-site backups, G6 staging load test guard, G7 CI on staging, G9 HEAD, G10 branded 404, G12 mock payment routes, G37 disclosure
policy. Offline: every HTTP call (error tracker, alert webhook, S3 bucket) is faked."""
import hashlib, json, os, re, sqlite3, tarfile, time, uuid
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request
from operator_ai import app as A, auth, buyer, db, edge_guard, ops_alerts, offsite_backup as OB, sites, upkeep

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def c():
    with TestClient(A.app, raise_server_exceptions=False) as cl: yield cl


def _req(headers, client=("testclient", 50000)):
    return Request({"type": "http", "method": "POST", "path": "/", "headers": [(k.encode(), v.encode()) for k, v in headers.items()], "client": client})


# ---------------------------------------------------------------- G1
def _engine_site(published=True):
    slug = uuid.uuid4().hex[:12]
    d = sites.root() / slug; (d / "engine").mkdir(parents=True)
    m = {"slug": slug, "kind": "webinar", "title": "G1 test page", "tenant": sites._tid(), "username": "owner", "created": time.time(),
         "pages": ["register", "confirm"], "copy": {}, "engine": {"v": 1}, "published": time.time() if published else None}
    (d / "site.json").write_text(json.dumps(m))
    page = ("<!doctype html><html><head><title>Register</title></head><body><h1>Join the free training</h1>"
            "<form action='/s/%s/engine-register'><input name='email'></form>"
            "<script>fetch('/api/me').then(r=>r.text())</script></body></html>") % slug
    (d / "engine" / "register.html").write_text(page); (d / "engine" / "confirm.html").write_text(page)
    return slug


def test_g1_script_page_is_sandboxed_without_same_origin(c, monkeypatch):
    monkeypatch.delenv("OPERATOR_PAGES_ORIGIN", raising=False)
    slug = _engine_site()
    r = c.get(f"/s/{slug}/register")
    assert r.status_code == 200 and "Join the free training" in r.text, r.text[:300]
    csp = r.headers["content-security-policy"]
    assert edge_guard.sandboxed(csp) and "allow-same-origin" not in csp and "allow-scripts" in csp
    assert "googletagmanager" in csp   # the page's own CSP is kept, only the sandbox is added


def test_g1_every_member_page_route_is_sandboxed_or_scriptless(c):
    """Addendum test: each member-page response either has a sandbox CSP without allow-same-origin or can't run member script."""
    slug = _engine_site()
    for path in (f"/s/{slug}/register", f"/s/{slug}/confirm"):
        csp = c.get(path).headers.get("content-security-policy") or ""
        assert edge_guard.sandboxed(csp) or not edge_guard.script_capable(csp), (path, csp)
    for csp in (sites.ENGINE_CSP, "", "default-src 'none'; script-src 'unsafe-inline'", "default-src *"):
        assert edge_guard.script_capable(csp) and edge_guard.sandboxed(edge_guard.harden(csp))
    for csp in (sites._HDR["Content-Security-Policy"], "default-src 'none'; script-src 'self'", "script-src 'nonce-abc'"):
        assert not edge_guard.script_capable(csp)
    assert edge_guard.harden("sandbox allow-scripts allow-same-origin; default-src 'none'").startswith("sandbox allow-scripts;")


def test_g1_opaque_origin_preflight_and_cors_never_with_credentials(c):
    slug = _engine_site()
    p = c.options(f"/s/{slug}/engine-register", headers={"origin": "null", "access-control-request-method": "POST"})
    assert p.status_code == 204 and p.headers["access-control-allow-origin"] == "*" and "access-control-allow-credentials" not in p.headers
    r = c.get(f"/s/{slug}/register", headers={"origin": "null"})
    assert r.headers.get("access-control-allow-origin") == "*" and "access-control-allow-credentials" not in r.headers
    assert c.options("/api/me", headers={"origin": "null", "access-control-request-method": "GET"}).status_code != 204   # never the API


def test_g1_option_a_pages_origin(c, monkeypatch):
    monkeypatch.setenv("OPERATOR_PAGES_ORIGIN", "https://pages.example.test")
    assert edge_guard.mode() == "separate-origin" and edge_guard.pages_host() == "pages.example.test"
    slug = _engine_site()
    r = c.get(f"/s/{slug}/register?utm_source=x", follow_redirects=False)
    assert r.status_code == 308 and r.headers["location"] == f"https://pages.example.test/s/{slug}/register?utm_source=x"
    r = c.get(f"/s/{slug}/register", headers={"cookie": "opai_session=abc"}, follow_redirects=False)   # signed-in preview: sandboxed here
    assert r.status_code == 200 and edge_guard.sandboxed(r.headers["content-security-policy"])
    ph = {"host": "pages.example.test"}
    r = c.get(f"/s/{slug}/register", headers=ph)
    assert r.status_code == 200 and "sandbox" not in r.headers["content-security-policy"]   # its own origin: pixels work normally
    for p in ("/api/me", "/", "/#/signin", "/api/auth/login"):
        assert c.get(p, headers=ph).status_code == 404, p
    assert c.post("/api/auth/login", headers=ph, json={"username": "a", "password": "b"}).status_code == 404
    monkeypatch.setenv("OPERATOR_PAGES_ORIGIN", "javascript:alert(1)"); assert edge_guard.pages_origin() == ""
    monkeypatch.setenv("OPERATOR_PAGES_ORIGIN", "http://evil.example"); assert edge_guard.pages_origin() == ""


def test_g1_webinar_room_script_is_nonced_and_json_is_escaped():
    from operator_ai import webinar_system as W
    s = W._js("</script><script>alert(1)</script>")
    assert "</script>" not in s and "<" not in s and json.loads(s) == "</script><script>alert(1)</script>"
    src = (ROOT / "operator_ai" / "webinar_system.py").read_text(encoding="utf-8")
    assert "T={_js(token)}" in src and "SL={_js(slides)}" in src and "script-src 'nonce-{n}'" in src


# ---------------------------------------------------------------- G2
def test_g2_client_ip_ignores_forged_leftmost_entries(monkeypatch):
    monkeypatch.delenv("RENDER", raising=False); monkeypatch.delenv("OPERATOR_TRUSTED_PROXY_HOPS", raising=False)
    assert buyer.client_ip(_req({"x-forwarded-for": "6.6.6.6, 9.9.9.9"})) == "9.9.9.9"              # local public proxy appends
    assert buyer.client_ip(_req({"x-forwarded-for": "6.6.6.6"}, ("203.0.113.5", 1))) == "203.0.113.5"   # direct caller: header ignored
    monkeypatch.setenv("RENDER", "true")
    assert buyer.client_ip(_req({"x-forwarded-for": "1.1.1.1, 2.2.2.2, 9.9.9.9"}, ("1.1.1.1", 1))) == "9.9.9.9"
    monkeypatch.setenv("OPERATOR_TRUSTED_PROXY_HOPS", "2")   # Cloudflare in front of Render
    assert buyer.client_ip(_req({"x-forwarded-for": "6.6.6.6, 9.9.9.9, 172.70.0.1"}, ("6.6.6.6", 1))) == "9.9.9.9"


def test_g2_on_render_the_cloudflare_edge_header_wins_over_any_xff(monkeypatch):
    monkeypatch.delenv("OPERATOR_TRUSTED_PROXY_HOPS", raising=False); monkeypatch.delenv("OPERATOR_CLIENT_IP_HEADER", raising=False)
    monkeypatch.setenv("RENDER", "true")
    h = {"x-forwarded-for": "6.6.6.6, 172.70.0.1, 10.0.0.2", "cf-connecting-ip": "9.9.9.9"}
    assert buyer.client_ip(_req(h, ("6.6.6.6", 1))) == "9.9.9.9"   # no hop count to guess, even with two Cloudflare layers
    monkeypatch.setenv("OPERATOR_CLIENT_IP_HEADER", "off")
    assert buyer.client_ip(_req(h, ("6.6.6.6", 1))) == "10.0.0.2"   # switched off: falls back to the hop rule
    monkeypatch.delenv("RENDER")
    monkeypatch.delenv("OPERATOR_CLIENT_IP_HEADER")
    assert buyer.client_ip(_req({"cf-connecting-ip": "1.2.3.4"}, ("203.0.113.5", 1))) == "203.0.113.5"   # off Render it's never trusted


def test_g2_no_stray_client_host_or_xff_reads():
    bad = []
    for p in (ROOT / "operator_ai").rglob("*.py"):
        if p.name in ("buyer.py", "public_proxy.py"): continue
        t = p.read_text(encoding="utf-8", errors="ignore")
        code = "\n".join(l.split("#", 1)[0] for l in t.splitlines())   # comments may name the header
        if re.search(r"\.client\.host|[\"']x-forwarded-for[\"']|request\.client\b", code, re.I): bad.append(str(p.relative_to(ROOT)))
    assert bad == [], bad


def test_g2_main_login_throttle_holds_with_rotating_forged_xff(c):
    from operator_ai import auth as AU
    AU._FAILS.clear()
    codes = [c.post("/api/auth/login", json={"username": f"nobody-g2-{uuid.uuid4().hex[:6]}", "password": "wrong-password"},
                    headers={"x-forwarded-for": f"10.9.{i}.{i}, 198.51.100.7"}).status_code for i in range(25)]
    assert 429 in codes and codes[-1] == 429, codes
    AU._FAILS.clear()


def test_g2_tenant_login_throttle_holds_with_rotating_forged_xff(c):
    from operator_ai import tenancy, auth as AU
    AU._FAILS.clear()
    tid = "g2" + uuid.uuid4().hex[:8]
    tenancy.provision(tid, f"Client {tid}", "client", None, owner_username="boss", owner_password="right-password-123")
    codes = [c.post(f"/t/{tid}/auth/login", json={"username": "boss", "password": "wrong"}, headers={"x-forwarded-for": f"10.8.{i}.1, 198.51.100.8"}).status_code
             for i in range(12)]
    assert codes[-1] == 429 and codes[0] == 401, codes
    AU._FAILS.clear()


def test_g2_app_login_throttle_key_ignores_forged_entries():
    from operator_ai import app_logins
    keys = {app_logins._throttle("abcdefabcdef", _req({"x-forwarded-for": f"10.7.{i}.1, 198.51.100.9"}))[1] for i in range(20)}
    assert keys == {("abcdefabcdef", "198.51.100.9")}


# ---------------------------------------------------------------- G3
def test_g3_new_hashes_use_600k_and_16_byte_salt_on_the_public_host(monkeypatch):
    monkeypatch.setenv("RENDER", "true"); monkeypatch.setenv("OPERATOR_PW_ITERATIONS", "1000")
    h = auth.hashpw("correct horse")
    scheme, n, salt, dig = h.split("$")
    assert scheme == "pbkdf2_sha256" and int(n) == 600_000 and len(salt) == 32 and auth.checkpw("correct horse", h) and not auth.checkpw("x", h)
    assert not auth.needs_rehash(h)
    monkeypatch.setenv("OPERATOR_PW_ITERATIONS", "900000"); assert auth.needs_rehash(h)   # raising the factor upgrades next time


def test_g3_old_hash_still_verifies_and_is_upgraded_on_login(c, monkeypatch):
    monkeypatch.delenv("RENDER", raising=False)
    salt = "0123456789abcdef"; legacy = f"{salt}${hashlib.pbkdf2_hmac('sha256', b'old-password-1', salt.encode(), 100_000).hex()}"
    assert auth.checkpw("old-password-1", legacy) and not auth.checkpw("nope", legacy) and auth.needs_rehash(legacy)
    name = f"g3-{uuid.uuid4().hex[:8]}"
    with db.use(db.DB):
        auth.create_user(name, "coach", "G3 Coach", pw="x-temp-password", demo=False)
        db.x("UPDATE users SET pw=? WHERE username=?", (legacy, name))
        assert auth.login(name, "wrong") is None and db.q("SELECT pw FROM users WHERE username=?", (name,), one=True)["pw"] == legacy
        assert auth.login(name, "old-password-1")
        new = db.q("SELECT pw FROM users WHERE username=?", (name,), one=True)["pw"]
        assert new.startswith("pbkdf2_sha256$") and new != legacy and auth.checkpw("old-password-1", new)
        assert auth.login(name, "old-password-1")   # still signs in after the upgrade


# ---------------------------------------------------------------- G4
@pytest.fixture
def sent(monkeypatch):
    out = []
    monkeypatch.setattr(ops_alerts, "_transport", lambda url, body, headers, **k: out.append({"url": url, "body": body, "headers": headers}) or 200)
    monkeypatch.setattr(ops_alerts, "_spawn", lambda fn: fn())
    ops_alerts._SEEN.clear()
    return out


def test_g4_not_configured_says_so(monkeypatch, sent):
    for k in ("OPERATOR_SENTRY_DSN", "SENTRY_DSN", "OPERATOR_ALERT_WEBHOOK", "OPERATOR_ALERT_EMAIL"): monkeypatch.delenv(k, raising=False)
    st = ops_alerts.status()
    assert st["error_tracker"]["state"] == "not configured" and st["alerts"]["configured"] is False and "not configured" in st["alerts"]["state"]
    assert ops_alerts.capture_exception(RuntimeError("x"))["sent"] is False and ops_alerts.alert("disk", "x")["skipped"] == "not configured"
    assert ops_alerts.start() is False and sent == []


def test_g4_forced_exception_sends_one_scrubbed_event(c, monkeypatch, sent):
    monkeypatch.setenv("OPERATOR_SENTRY_DSN", "https://pubkey123@o1.ingest.example.test/42")
    path = "/api/test-g4-boom/{item}"
    added = False
    if not any(getattr(r, "path", "") == path for r in A.app.router.routes):
        def boom(item: str): raise RuntimeError("password=hunter2 for jane.doe@example.com key sk_live_ABCDEFGHIJKLMNOP and +44 7700 900123")
        A.app.add_api_route(path, boom, methods=["GET"]); added = True
    try:
        for _ in range(3): assert c.get("/api/test-g4-boom/jane.doe@example.com?token=abc").status_code == 500
    finally:
        if added:   # the route is this test's: leave it and later files' route scans answer 500 for a path that is not the product
            A.app.router.routes[:] = [r for r in A.app.router.routes if getattr(r, "path", "") != path]
            A.app.openapi_schema = None
    assert len(sent) == 1, sent   # de-duplicated
    ev = sent[0]; blob = json.dumps(ev)
    assert ev["url"] == "https://o1.ingest.example.test/api/42/store/" and "sentry_key=pubkey123" in ev["headers"]["x-sentry-auth"]
    for bad in ("hunter2", "jane.doe", "example.com", "sk_live", "7700", "token=abc", "abc"):
        assert bad not in json.dumps(ev["body"]["exception"]) + json.dumps(ev["body"]["tags"]), bad
    assert ev["body"]["exception"]["values"][0]["type"] == "RuntimeError" and ev["body"]["tags"]["route"] == "/api/:x/:x"
    assert "request" not in ev["body"] and "user" not in ev["body"] and "vars" not in blob


def test_g4_each_alert_sent_once_then_cleared(monkeypatch, sent):
    monkeypatch.setenv("OPERATOR_ALERT_WEBHOOK", "https://hooks.example.test/T1")
    monkeypatch.delenv("OPERATOR_ALERT_EMAIL", raising=False)
    try: ops_alerts._state_file().unlink()
    except OSError: pass
    conds = {"disk": "Disk almost full: 900 MB free.", "backup": "Last backup is 30 hours old.", "ai_cap": "The AI spend cap is reached."}
    monkeypatch.setattr(ops_alerts, "conditions", lambda sysm=None, now=None: dict(conds))
    r1 = ops_alerts.check(now=1000.0); r2 = ops_alerts.check(now=1100.0)
    assert sorted(r1["alerted"]) == sorted(conds) and r2["alerted"] == [] and len(sent) == 3
    assert all(s["body"]["text"] == s["body"]["content"] and s["url"] == "https://hooks.example.test/T1" for s in sent)
    conds.pop("disk"); r3 = ops_alerts.check(now=1200.0)
    assert r3["cleared"] == ["disk"] and sent[-1]["body"]["text"].endswith("Cleared: disk")
    assert ops_alerts.check(now=1000.0 + 3 * 3600)["alerted"] and len(sent) == 6   # after the cooldown, still-active alerts repeat once


def test_g4_conditions_cover_the_alert_list(monkeypatch):
    from operator_ai import metrics
    monkeypatch.setattr(metrics, "system", lambda s: {"alerts": [{"key": "errors", "text": "5% failed"}, {"key": "disk", "text": "Disk almost full"},
                                                                 {"key": "workers", "text": "No leader"}, {"key": "queue", "text": "300 jobs"},
                                                                 {"key": "backup", "text": "Last backup is 40 hours old."}]})
    monkeypatch.setattr(metrics, "_budget", lambda: {"thresholds": {"100": True}})
    monkeypatch.setattr(upkeep, "stale_alert", lambda now=None, notify=True: ["Backup restore drill is 9.0 days old"])
    k = ops_alerts.conditions({})
    assert {"errors", "disk", "workers", "queue", "backup", "ai_cap", "drill"} <= set(k)


def test_g4_scrub_and_path_mask():
    fake_key = "AKIA" + "ABCDEFGHIJKLMNOP"   # fake AWS-shaped id, split so the secret scanner doesn't flag the test itself
    s = ops_alerts.scrub("Bearer abc.def.ghi user bob@x.io token: 123456789 https://x.test/a?b=c " + fake_key)
    for bad in ("bob@x.io", "abc.def", "123456789", "x.test", "AKIAABCD"): assert bad not in s
    assert ops_alerts.scrub_path("/s/my-slug/register?e=a@b.c") == "/s/:x/register" and ops_alerts.scrub_path("/api/leads/123/outreach") == "/api/leads/:x/outreach"


# ---------------------------------------------------------------- G5
class FakeS3:
    def __init__(self): self.objs, self.calls = {}, []
    def __call__(self, method, url, headers, body=None, out=None, timeout=300):
        assert headers["authorization"].startswith("AWS4-HMAC-SHA256 Credential=AKTEST/") and "x-amz-date" in headers
        self.calls.append((method, url))
        from urllib.parse import urlsplit, parse_qs, unquote
        u = urlsplit(url); key = unquote(u.path.split("/", 2)[2]) if u.path.count("/") >= 2 else ""
        if method == "PUT":
            data = body.read() if hasattr(body, "read") else body; assert len(data) == int(headers["content-length"])
            self.objs[key] = (data, time.time()); return 200, {}, b""
        if method == "DELETE": self.objs.pop(key, None); return 204, {}, b""
        if method == "GET" and not key:
            pre = parse_qs(u.query).get("prefix", [""])[0]
            items = "".join(f"<Contents><Key>{k}</Key><Size>{len(v[0])}</Size><LastModified>{time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(v[1]))}</LastModified></Contents>"
                            for k, v in sorted(self.objs.items()) if k.startswith(pre))
            return 200, {}, f'<?xml version="1.0"?><ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/"><IsTruncated>false</IsTruncated>{items}</ListBucketResult>'.encode()
        if method == "GET":
            if key not in self.objs: return 404, {}, b""
            out.write(self.objs[key][0]); return 200, {}, b""
        return 400, {}, b""


@pytest.fixture
def s3(monkeypatch, tmp_path):
    import base64
    env = {"OPERATOR_OFFSITE_S3_ENDPOINT": "https://acct.r2.example.test", "OPERATOR_OFFSITE_S3_BUCKET": "mb-backups", "OPERATOR_OFFSITE_S3_REGION": "auto",
           "OPERATOR_OFFSITE_S3_ACCESS_KEY_ID": "AKTEST", "OPERATOR_OFFSITE_S3_SECRET_ACCESS_KEY": "secret-test", "OPERATOR_OFFSITE_KEEP": "2",
           "OPERATOR_OFFSITE_BACKUP_KEY": base64.b64encode(b"k" * 32).decode()}
    for k, v in env.items(): monkeypatch.setenv(k, v)
    fake = FakeS3(); monkeypatch.setattr(OB, "_request", fake)
    bk = tmp_path / "backups"; bk.mkdir(); monkeypatch.setattr(upkeep, "backup_dir", lambda: bk)
    return fake, bk


def _archive(bk, n):
    src = bk / f"src{n}"; src.mkdir()
    con = sqlite3.connect(str(src / "operator.db")); con.execute("CREATE TABLE t(x)"); con.execute("INSERT INTO t VALUES ('PLAINTEXT-MARKER')"); con.commit(); con.close()
    p = bk / f"data_2026112{n}T000000Z.tgz"
    with tarfile.open(p, "w:gz") as t: t.add(src / "operator.db", arcname="data/operator.db")
    os.utime(p, (time.time() + n, time.time() + n))
    return p


def test_g5_off_until_configured(monkeypatch):
    for k in OB.ENV: monkeypatch.delenv(k, raising=False)
    st = OB.status(); assert st["configured"] is False and st["state"].startswith("not configured")
    assert OB.upload()[0] is False and OB.age_alert() is None and "offsite" not in upkeep.due()


def test_g5_encryption_roundtrip_and_tamper(tmp_path):
    k = os.urandom(32); src = tmp_path / "a.bin"; src.write_bytes(os.urandom(OB.CHUNK + 1234))
    enc, dec = tmp_path / "a.enc", tmp_path / "a.out"
    OB.encrypt_file(src, enc, k); OB.decrypt_file(enc, dec, k); assert dec.read_bytes() == src.read_bytes()
    raw = bytearray(enc.read_bytes()); raw[40] ^= 1; (tmp_path / "bad.enc").write_bytes(bytes(raw))
    with pytest.raises(Exception): OB.decrypt_file(tmp_path / "bad.enc", dec, k)
    (tmp_path / "short.enc").write_bytes(enc.read_bytes()[: OB.CHUNK // 2])
    with pytest.raises(Exception): OB.decrypt_file(tmp_path / "short.enc", dec, k)
    with pytest.raises(Exception): OB.decrypt_file(enc, dec, os.urandom(32))


def test_g5_sigv4_matches_aws_examples():
    e = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"; ak, sk = "AKIAIOSFODNN7EXAMPLE", "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"
    a = OB.sign("GET", "https://examplebucket.s3.amazonaws.com/test.txt", {"host": "examplebucket.s3.amazonaws.com", "range": "bytes=0-9",
                "x-amz-content-sha256": e, "x-amz-date": "20130524T000000Z"}, e, "us-east-1", ak, sk, "20130524T000000Z")
    assert a.endswith("Signature=f0e8bdb87c964420e857bd35b5d6ed310bd44f0170aba48dd91039c6036bdb41")
    b = OB.sign("GET", "https://examplebucket.s3.amazonaws.com/?max-keys=2&prefix=J", {"host": "examplebucket.s3.amazonaws.com",
                "x-amz-content-sha256": e, "x-amz-date": "20130524T000000Z"}, e, "us-east-1", ak, sk, "20130524T000000Z")
    assert b.endswith("Signature=34b48302e7b5fa45bde8084f4b7868a86f0a534bc59db6670ed5711ef69dc6f7")


def test_g5_upload_is_encrypted_pruned_and_drill_reads_back(s3):
    fake, bk = s3
    for n in (1, 2, 3):
        _archive(bk, n); ok, msg = OB.upload(); assert ok, msg
    keys = sorted(fake.objs); assert keys == ["backups/data_20261122T000000Z.tgz.enc", "backups/data_20261123T000000Z.tgz.enc"], keys   # KEEP=2
    for data, _ in fake.objs.values():
        assert data.startswith(OB.MAGIC) and b"PLAINTEXT-MARKER" not in data and b"SQLite format" not in data
    assert not list(bk.glob(".offsite-*"))   # the local encrypted temp copy is removed
    rep = OB.drill()
    assert rep["ok"] and rep["databases"] == 1 and rep["object"] == "data_20261123T000000Z.tgz.enc" and rep["rto_s"] >= 0 and rep["rpo_h"] is not None, rep
    assert any(m == "GET" and "data_20261123" in u for m, u in fake.calls)


def test_g5_upkeep_steps_and_age_alert(s3, monkeypatch):
    fake, bk = s3
    try: upkeep._state_file().unlink()
    except OSError: pass
    _archive(bk, 4)
    assert OB.age_alert() == "No off-site backup copy has been made yet."
    upkeep._save("backup", True, "ok")
    assert "offsite" in upkeep.due() and "offsite_drill" in upkeep.due()
    r = upkeep.offsite(); assert r["ok"] and r["ok_at"] and OB.status()["fresh"] is True and OB.age_alert() is None
    assert "offsite" not in upkeep.due()
    assert OB.age_alert(now=time.time() + 30 * 3600).startswith("Off-site backup copy is")
    monkeypatch.setattr(OB, "upload", lambda: (False, "upload failed: boom"))
    r2 = upkeep.offsite(); assert not r2["ok"] and r2["ok_at"] == r["ok_at"]   # a failed try keeps the last good copy's time
    d = upkeep.offsite_drill(); assert d["ok"] and "rto" in d["msg"] and "rpo" in d["msg"]


# ---------------------------------------------------------------- G6 / G7
def test_g6_load_test_refuses_production(monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("load_staging", ROOT / "scripts" / "load_staging.py"); L = importlib.util.module_from_spec(spec); spec.loader.exec_module(L)
    monkeypatch.setenv("OPERATOR_LOAD_TARGET", "staging")
    assert "production" in L.refuse_reason("https://mbangai.com") and "production" in L.refuse_reason("https://www.mbangai.com/x")
    assert L.refuse_reason("https://mbang-staging.onrender.com") is None
    monkeypatch.delenv("OPERATOR_LOAD_TARGET")
    assert "OPERATOR_LOAD_TARGET" in L.refuse_reason("https://mbang-staging.onrender.com")
    assert L.main(["--base", "https://mbangai.com"]) == 2


def test_g7_ci_runs_on_staging():
    assert "staging" in (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8").split("branches:", 1)[1].splitlines()[0]
    assert "checksPass" in (ROOT / "docs" / "DEPLOY_SAFETY.md").read_text(encoding="utf-8")


# ---------------------------------------------------------------- G9 / G10 / G12 / G37
@pytest.mark.parametrize("path", ["/", "/pricing", "/terms", "/privacy", "/about", "/contact", "/security", "/robots.txt", "/.well-known/security.txt"])
def test_g9_head_on_public_pages(c, path):
    r = c.head(path)
    assert r.status_code == 200 and r.content == b"", (path, r.status_code)
    assert c.get(path).status_code == 200


def test_g10_branded_404(c):
    r = c.get("/nope-xyz-g10", headers={"accept": "text/html"})
    assert r.status_code == 404 and "text/html" in r.headers["content-type"]
    for link in ("href='/'", "href='/pricing'", "href='/#/signin'"): assert link in r.text
    assert "nope-xyz" not in r.text and "Traceback" not in r.text and "detail" not in r.text
    from operator_ai import config
    assert config.BRAND in r.text
    assert c.get("/api/nope-xyz-g10").headers["content-type"].startswith("application/json")


def test_g12_mock_payment_routes_off_on_the_public_host(c, monkeypatch):
    monkeypatch.delenv("OPERATOR_ENV", raising=False); monkeypatch.setenv("OPERATOR_PUBLIC_EDGE", "1")
    assert c.post("/api/payments/mock/webhook", content=b"").status_code == 404
    monkeypatch.delenv("OPERATOR_PUBLIC_EDGE")
    assert c.post("/api/payments/mock/webhook", content=b"{}", headers={"x-mock-signature": "nope"}).status_code == 401   # dev/test unchanged
    monkeypatch.setenv("OPERATOR_ENV", "production")
    assert c.post("/api/payments/mock/webhook", content=b"").status_code in (403, 404)   # the production guard answers first


def test_g37_security_txt_policy_resolves(c):
    t = c.get("/.well-known/security.txt").text
    pol = re.search(r"^Policy: (\S+)$", t, re.M).group(1)
    assert pol.endswith("/security")
    r = c.get("/" + pol.split("/", 3)[3])
    assert r.status_code == 200 and "Reporting a security problem" in r.text and "mailto:" in r.text
