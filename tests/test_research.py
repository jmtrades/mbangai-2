"""w5 (C) research: queries -> guarded reads -> cited summary (offline: local fixture site + stubbed search)."""
import http.server, threading, pytest
from operator_ai import browser_service as bs, research, db

ARTICLE = ("<title>Getting coaching clients</title><nav>Home\nPricing\nLogin</nav><article><p>Online fitness coaches usually get clients from Instagram by posting "
           "consistently to one specific audience every week.</p><p>A free lead magnet such as a short guide turns followers into email subscribers for coaches.</p>"
           "<p>Unrelated sentence about the weather being quite pleasant in the spring months here.</p>" + "<p>filler text for length only here.</p>" * 20 + "</article>")
PAGES = {"/a": ARTICLE, "/b": ARTICLE.replace("Instagram", "TikTok"), "/wall": "<title>Log in</title><p>Log in to continue</p>"}

class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        b = PAGES.get(self.path); self.send_response(200 if b else 404); self.send_header("Content-Type", "text/html"); self.end_headers()
        self.wfile.write((b or "no").encode())

@pytest.fixture(scope="module")
def site():
    db.init()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    bs.ALLOW_TEST_HOSTS.add(f"127.0.0.1:{port}"); bs.HOST_GAP_S = 0
    yield f"http://127.0.0.1:{port}"
    srv.shutdown()

def test_expand_fallback():
    qs = research.expand("How do online fitness coaches get clients from Instagram?")
    assert qs and "fitness" in qs[0] and "how" not in qs[0].split()

def test_expand_needs_goal():
    with pytest.raises(bs.BrowseError): research.expand("  ")

def test_run_cites_sources_and_skips_blocked(site):
    hits = [{"title": "A", "url": site + "/a", "snippet": "a"}, {"title": "meta", "url": "http://169.254.169.254/latest", "snippet": ""},
            {"title": "W", "url": site + "/wall", "snippet": ""}, {"title": "B", "url": site + "/b", "snippet": "b"}]
    r = research.run("how fitness coaches get clients from instagram", max_sources=2, shots=False, search=lambda q, n: hits)
    assert [s["n"] for s in r["sources"]] == [1, 2] and r["mode"] == "extractive"
    assert "[1]" in r["summary"] and "Instagram" in r["summary"] and "weather" not in r["summary"] and "Pricing" not in r["summary"]
    why = {s["url"]: s["why"] for s in r["skipped"]}
    assert "http://169.254.169.254/latest" in why and site + "/wall" in why

def test_run_survives_search_failure():
    def boom(q, n): raise RuntimeError("down")
    r = research.run("anything at all here", search=boom)
    assert r["sources"] == [] and r["mode"] == "none"
