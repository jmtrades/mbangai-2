"""w5 browser service: SSRF guard (every hop), robots, budgets, metering, per-tenant isolated contexts, screenshots."""
import http.server, threading, uuid, pytest
from pathlib import Path
from operator_ai import browser_service as bs, db

@pytest.fixture(scope="module", autouse=True)
def _db(): db.init()

BAD = ["http://169.254.169.254/latest/meta-data/", "http://[fd00:ec2::254]/", "http://127.0.0.1/", "http://localhost/", "http://foo.localhost/",
       "http://10.0.0.5/", "http://2130706433/", "http://0x7f000001/", "http://017700000001/", "http://127.0.0.1.nip.io/", "http://10-0-0-1.sslip.io/",
       "http://metadata.google.internal/", "http://metadata/", "http://intranet.corp/", "http://user:pw@example.com/", "http://example.com:8080/",
       "file:///etc/passwd", "javascript:alert(1)", "gopher://example.com/", "ftp://example.com/", "http://[::ffff:127.0.0.1]/", "http://printer.local/",
       "http://example.com\\@169.254.169.254/", "http://localtest.me/", "http://svc.internal/"]

@pytest.mark.parametrize("url", BAD)
def test_guard_refuses(url):
    with pytest.raises(bs.BrowseError): bs.guard_url(url)

def test_guard_ip_classes():
    for ip in ("169.254.169.254", "100.100.100.200", "10.1.2.3", "172.16.0.1", "192.168.1.1", "127.0.0.1", "0.0.0.0", "100.64.0.1", "::1", "fe80::1", "fc00::1", "::ffff:10.0.0.1"):
        assert bs.ip_blocked(ip), ip
    for ip in ("93.184.216.34", "8.8.8.8", "2606:4700::1111"): assert not bs.ip_blocked(ip), ip

def test_guard_resolved_private(monkeypatch):
    monkeypatch.setattr(bs, "_resolve", lambda h: {"10.0.0.7"})
    with pytest.raises(bs.BrowseError): bs.guard_url("https://rebind.example.com/")
    monkeypatch.setattr(bs, "_resolve", lambda h: {"93.184.216.34"})
    assert bs.guard_url("https://example.com/x").hostname == "example.com"

def test_guard_public_wildcard_ok(monkeypatch):
    monkeypatch.setattr(bs, "_resolve", lambda h: {"93.184.216.34"})
    assert bs.guard_url("http://93-184-216-34.sslip.io/")

# ---------------------------------------------------------------- a local fixture site (allow-listed host:port for tests only)
PAGES = {
    "/ok": (200, {}, "<html><head><title>Fixture Coach</title><meta name='description' content='Online fitness coach for busy dads'></head><body><h1>Hello</h1><p>Coaching for busy dads.</p><a href='/next'>next</a></body></html>"),
    "/next": (200, {}, "<title>Next</title><p>second page</p>"),
    "/redir-ok": (302, {"Location": "/ok"}, ""),
    "/redir-meta": (302, {"Location": "http://169.254.169.254/latest/meta-data/"}, ""),
    "/redir-local": (302, {"Location": "http://localhost:9/secret"}, ""),
    "/sub": (200, {}, "<title>Sub</title><img src='http://10.0.0.1/pixel.png'><img src='http://169.254.169.254/x.png'><p>has private sub-resources</p>"),
    "/setcookie": (200, {"Set-Cookie": "sid=tenant-a-secret; Path=/"}, "<title>cookie set</title>"),
    "/echo": (200, {}, "<title>echo</title><script>document.write('COOKIE=' + document.cookie)</script>"),
    "/private/x": (200, {}, "<title>private</title>"),
    "/robots.txt": (200, {"Content-Type": "text/plain"}, "User-agent: *\nDisallow: /private/\n"),
    "/wall": (200, {}, "<title>Login • Instagram</title><p>Log in to see photos and videos from friends.</p>"),
}

class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        st, hd, body = PAGES.get(self.path.split("?")[0], (404, {}, "nope"))
        self.send_response(st)
        hd = {"Content-Type": "text/html; charset=utf-8", **hd}
        for k, v in hd.items(): self.send_header(k, v)
        self.end_headers(); self.wfile.write(body.encode())

@pytest.fixture(scope="module")
def site():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    bs.ALLOW_TEST_HOSTS.add(f"127.0.0.1:{port}"); bs.HOST_GAP_S = 0
    yield f"http://127.0.0.1:{port}"
    srv.shutdown(); bs.ALLOW_TEST_HOSTS.discard(f"127.0.0.1:{port}")

def test_fetch_follows_safe_redirect(site):
    r = bs.fetch(site + "/redir-ok")
    assert r["final_url"].endswith("/ok") and r["title"] == "Fixture Coach" and r["meta"]["description"].startswith("Online fitness") and r["hops"] == 1

@pytest.mark.parametrize("path", ["/redir-meta", "/redir-local"])
def test_fetch_rechecks_redirects(site, path):
    with pytest.raises(bs.BrowseError): bs.fetch(site + path)

def test_fetch_respects_robots(site):
    with pytest.raises(bs.BrowseError) as e: bs.fetch(site + "/private/x")
    assert e.value.kind == "robots"

def test_wall_detected_not_bypassed(site):
    assert bs.fetch(site + "/wall")["wall"] == "login_wall"

def test_daily_budget_and_metering(site):
    from operator_ai import settings
    before = bs.usage_today()["pages"]
    settings.put("browser_daily_pages", before + 1)
    try:
        bs.fetch(site + "/ok")
        with pytest.raises(bs.BrowseError) as e: bs.fetch(site + "/ok")
        assert e.value.kind == "budget"
    finally: settings.put("browser_daily_pages", 300)
    assert bs.usage_today()["pages"] == before + 1

# ---------------------------------------------------------------- real headless Chrome
chrome = pytest.mark.skipif(not Path(bs.CHROME).exists(), reason="no chrome")

@chrome
def test_session_reads_with_screenshots(site):
    with bs.Session("t-a", max_pages=3) as s:
        p = s.read(site + "/ok")
    assert p["title"] == "Fixture Coach" and "busy dads" in p["text"] and p["meta"].get("description")
    for k in ("desk", "phone"): assert (bs.shots_dir() / p["shots"][k].rsplit("/", 1)[-1]).exists()

@chrome
def test_browser_redirect_to_metadata_blocked(site):
    with bs.Session("t-a") as s:
        try: p = s.read(site + "/redir-meta", shots=False)
        except bs.BrowseError: p = None
        assert any("169.254.169.254" in u for u in s.blocked)
    assert p is None or "169.254" not in p["final_url"]

@chrome
def test_browser_subresources_blocked(site):
    with bs.Session("t-a") as s:
        s.read(site + "/sub", shots=False)
        assert any("10.0.0.1" in u for u in s.blocked) and any("169.254.169.254" in u for u in s.blocked)

@chrome
def test_page_budget_per_session(site):
    with bs.Session("t-a", max_pages=1) as s:
        s.read(site + "/ok", shots=False)
        with pytest.raises(bs.BrowseError) as e: s.read(site + "/next", shots=False)
    assert e.value.kind == "budget"

@chrome
def test_contexts_isolated_between_tenants(site):
    with bs.Session("tenant-a") as a:
        a.read(site + "/setcookie", shots=False); ca = a.context_id
        assert "tenant-a-secret" in a.read(site + "/echo", shots=False)["text"]   # same session keeps its own cookie
    with bs.Session("tenant-b") as b:
        p = b.read(site + "/echo", shots=False)
    assert "tenant-a-secret" not in p["text"] and b.context_id != ca and p["tenant"] == "tenant-b"

@chrome
def test_robots_in_browser(site):
    with bs.Session("t-a") as s:
        with pytest.raises(bs.BrowseError): s.read(site + "/private/x", shots=False)

def test_shots_dir_per_tenant():
    from operator_ai import tenancy
    a, b = f"wa{uuid.uuid4().hex[:6]}", f"wb{uuid.uuid4().hex[:6]}"
    tenancy.provision(a, "A Co"); tenancy.provision(b, "B Co")
    with tenancy.use(a): da = bs.shots_dir(); ka = bs._tenant_key()
    with tenancy.use(b): db_ = bs.shots_dir(); kb = bs._tenant_key()
    assert da != db_ and ka == a and kb == b
