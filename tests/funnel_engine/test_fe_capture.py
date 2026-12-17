"""P6 step 5: page capture (F5.4, acceptance #3). Browser tests run against a local fixture server; they never touch the internet."""
import http.server, os, shutil, socketserver, threading
import pytest
from operator_ai.funnel_engine import capture as C, teardown as T

FIX = os.path.join(os.path.dirname(os.path.dirname(__file__)), "fixtures", "refs", "r001")


def test_robots_rules_without_browser():
    txt = "User-agent: MBangAI-FunnelResearch\nDisallow: /private/\n\nUser-agent: *\nAllow: /\n"
    assert C.robots_allows("https://x.test/lp", fetch=lambda u: txt)
    assert not C.robots_allows("https://x.test/private/lp", fetch=lambda u: txt)
    assert C.robots_allows("https://x.test/lp", fetch=lambda u: None)                  # no robots.txt
    def boom(u): raise IOError("down")
    assert not C.robots_allows("https://x.test/lp", fetch=boom)                         # unreachable -> conservative


def test_refuses_ad_library_and_disallowed_without_launching():
    launched = []
    with pytest.raises(C.CaptureRefused): C.capture("https://www.facebook.com/ads/library/?id=1", launch=lambda: launched.append(1))
    with pytest.raises(C.CaptureRefused): C.capture("https://x.test/private/a", robots_fetch=lambda u: "User-agent: *\nDisallow: /private/", launch=lambda: launched.append(1))
    with pytest.raises(C.CaptureRefused): C.capture("ftp://x.test/a", launch=lambda: launched.append(1))
    assert launched == []


def test_tracking_inventory():
    t = C.tracking_inventory(["https://connect.facebook.net/en_US/fbevents.js", "https://www.googletagmanager.com/gtm.js?id=GTM-X"], ["fbq('track', 'Lead"])
    assert t["meta_pixel"] and t["gtm"] and t["custom_events"] == ["Lead"]


def test_throttle_spaces_requests():
    slept = []
    C._last_hit.clear()
    C._throttle("https://a.test/x", sleep=slept.append); C._throttle("https://a.test/y", sleep=slept.append); C._throttle("https://b.test/y", sleep=slept.append)
    assert len(slept) == 1 and 0 < slept[0] <= 1.0


# ---- browser ----

class _H(http.server.SimpleHTTPRequestHandler):
    methods = []
    def log_message(self, *a): pass
    def do_GET(self):
        _H.methods.append(("GET", self.path)); return super().do_GET()
    def do_POST(self):
        _H.methods.append(("POST", self.path)); self.send_response(200); self.end_headers()


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    d = tmp_path_factory.mktemp("site")
    for f in ("register.html", "thanks.html"): shutil.copy(os.path.join(FIX, f), d / f)
    # The archived reference expires. Serve a future deadline only on this local copy.
    import datetime as dt
    import re
    page = d / "register.html"
    deadline = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=2)
    page.write_text(re.sub(r'data-deadline="[^"]+"', f'data-deadline="{deadline.isoformat()}"',
                           page.read_text(encoding="utf-8")), encoding="utf-8")
    (d / "robots.txt").write_text("User-agent: *\nDisallow: /private/\n")
    (d / "private").mkdir(); (d / "private" / "x.html").write_text("<h1>no</h1>")
    (d / "posty.html").write_text("<html><body><header><h1>Hi</h1></header><script>fetch('/collect',{method:'POST',body:'x'});"
                                  "var f=document.createElement('form');f.method='post';f.action='/collect';document.body.appendChild(f);f.submit();</script></body></html>")
    handler = lambda *a, **k: _H(*a, directory=str(d), **k)
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler); srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def _can_launch():
    try:
        from playwright.sync_api import sync_playwright
        from operator_ai.chrome_bin import path
        if not os.path.isfile(path()): return False
        with sync_playwright() as p:
            from operator_ai.chrome_bin import quiet_args
            p.chromium.launch(executable_path=path(), args=quiet_args(offline_proxy=True)).close()
        return True
    except Exception:
        return False


browser = pytest.mark.skipif(not _can_launch(), reason="no Chromium available")


@pytest.mark.browser
@browser
def test_capture_r001(site, tmp_path):
    C._last_hit.clear(); _H.methods.clear()
    cap = C.capture(f"{site}/register.html", tenant_dir=tmp_path, robots_fetch=None, allow_private=True)
    reg = cap["pages"][0]
    assert os.path.getsize(reg["shots"]["desktop"]) > 5000 and os.path.getsize(reg["shots"]["mobile"]) > 5000
    assert reg["modal"]["opened"] and len(reg["modal"]["fields"]) == 4             # revealed, never typed into
    assert reg["countdown"]["present"] and reg["countdown"]["ticking"]
    assert "Inter" in (reg["inventory"]["styles"]["h1"]["font"] or "") and reg["inventory"]["styles"]["h1"]["weight"] == "800"
    assert [p["role"] for p in cap["pages"]] == ["register", "confirm"]            # public link followed
    assert not any(m == "POST" for m, _ in _H.methods)
    td, raw = C.to_teardown(cap, "R-001-live")
    assert T.sequence(td["pages"][0])[:2] == ["hero", "learn"] and td["pages"][0]["form"]["two_step_modal"]
    assert os.path.isfile(os.path.join(cap["dir"], "raw_text.json")) and os.path.isfile(os.path.join(cap["dir"], "capture.json"))


@pytest.mark.browser
@browser
def test_capture_blocks_posts(site, tmp_path):
    C._last_hit.clear(); _H.methods.clear()
    cap = C.capture(f"{site}/posty.html", tenant_dir=tmp_path, follow=False, allow_private=True)
    assert any(b["method"] == "POST" for b in cap["blocked"])
    assert not any(m == "POST" for m, _ in _H.methods)


@pytest.mark.browser
@browser
def test_capture_obeys_robots(site, tmp_path):
    with pytest.raises(C.CaptureRefused): C.capture(f"{site}/private/x.html", tenant_dir=tmp_path, allow_private=True)


def test_ssrf_guard_refuses_private_addresses():
    launched = []
    for u in ("http://127.0.0.1/lp", "http://10.0.0.5/lp", "http://169.254.169.254/latest/meta-data", "http://localhost:8080/x", "http://[::1]/x"):
        with pytest.raises(C.CaptureRefused): C.capture(u, robots_fetch=lambda x: None, launch=lambda: launched.append(1))
    assert launched == []
