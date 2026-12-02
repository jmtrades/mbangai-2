"""Junior's round on 53d72055, C-7 (audit item 27, extended): DNS rebinding in browse.py and the yt-dlp path.

browse.py checked a host (and cached the verdict with no expiry), then Chrome under Playwright looked the name up again by itself;
yt-dlp did the same after video_links' check. A name that answers "public" first and "127.0.0.1" second reached this box's own ports.

Now both programs are given pin_proxy as their only way out. These tests play the attack: the FIRST lookup of rebind.example returns
a public address and every LATER lookup returns 127.0.0.1, where a real loopback server (the victim) is listening. The request must
not reach it. No Chrome and no yt-dlp binary is needed: the tests speak to the proxy the way those programs do (an HTTP proxy request
and a CONNECT), and check the launch flags / command line that make them use it. The one outside connection the proxy would open (to
the public address) is recorded instead of made."""
import http.server
import socket
import threading

import pytest

from operator_ai import browse, footage_import, video_links
from tests.audit596_kit import lazy

pin_proxy = lazy("pin_proxy")   # new module: imported on first use so each test fails on its own item at 53d72055

PUBLIC = "93.184.216.34"
HOST = "rebind.example"


@pytest.fixture
def victim():
    """A server on this box's loopback: what a rebinding attack is after (an admin port, the app's own API, cloud metadata)."""
    hits = []
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path); self.send_response(200); self.end_headers(); self.wfile.write(b"SECRET-FROM-LOOPBACK")
        def log_message(self, *a): pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield {"hits": hits, "port": srv.server_address[1]}
    srv.shutdown(); srv.server_close()


@pytest.fixture
def rebinding(monkeypatch, victim):
    """getaddrinfo(rebind.example): public the first time, 127.0.0.1 every time after. Other names resolve as usual."""
    real = socket.getaddrinfo
    seen = {"lookups": 0, "connects": []}
    def fake(host, port, *a, **k):
        if host == HOST:
            seen["lookups"] += 1
            ip = PUBLIC if seen["lookups"] == 1 else "127.0.0.1"
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port or 0))]
        return real(host, port, *a, **k)
    monkeypatch.setattr(socket, "getaddrinfo", fake)
    def upstream(ip, port, timeout=20):
        seen["connects"].append((ip, port))
        if ip.startswith("127."):                                             # if the proxy were fooled, the victim really would be hit
            return socket.create_connection((ip, victim["port"]), timeout)
        raise OSError("the public site is not reachable from the test box")   # the checked public address: recorded, not dialled
    import importlib
    monkeypatch.setattr(importlib.import_module("operator_ai.pin_proxy"), "connect_upstream", upstream)   # the module itself, not the lazy handle
    from operator_ai import egress_dns
    monkeypatch.setattr(egress_dns, "tunnel_mode", lambda: False)
    browse._HOST_OK.clear(); pin_proxy.LOG.clear()
    return seen


def _via_proxy(request_bytes):
    host, port = pin_proxy.address().split(":")
    s = socket.create_connection((host, int(port)), 10)
    try:
        s.sendall(request_bytes); s.settimeout(10)
        out = b""
        while True:
            try: chunk = s.recv(65536)
            except OSError: break
            if not chunk: break
            out += chunk
        return out
    finally:
        s.close()


def test_browse_rebinding_blocked(rebinding, victim, monkeypatch):
    # 1. the page reader's own check: the first lookup says public, so the page is allowed to open (this is the attack's first step)
    assert browse._host_ok(f"http://{HOST}/") is True
    assert rebinding["lookups"] == 1
    # 2. Chrome now asks for the page. It is given the proxy and nothing else, so the NAME arrives here; the second lookup says
    #    127.0.0.1 and the request is refused. The loopback server never sees it.
    for req in (f"GET http://{HOST}/admin HTTP/1.1\r\nHost: {HOST}\r\n\r\n", f"CONNECT {HOST}:443 HTTP/1.1\r\nHost: {HOST}:443\r\n\r\n"):
        out = _via_proxy(req.encode())
        assert out.startswith(b"HTTP/1.1 403"), out[:200]
        assert b"SECRET-FROM-LOOPBACK" not in out
    assert victim["hits"] == [], "the request reached loopback"
    assert not [c for c in rebinding["connects"] if c[0].startswith("127.")], rebinding["connects"]
    # 3. and when the name is honest the proxy connects to the address it CHECKED, with one lookup per request (never a second one)
    rebinding["lookups"] = 0; rebinding["connects"].clear()
    out = _via_proxy(f"GET http://{HOST}/ HTTP/1.1\r\nHost: {HOST}\r\n\r\n".encode())
    assert rebinding["lookups"] == 1 and rebinding["connects"] == [(PUBLIC, 80)], (rebinding["lookups"], rebinding["connects"])
    assert out.startswith(b"HTTP/1.1 403") and b"could not be reached" in out            # the stand-in refuses the dial; nothing leaks
    # 4. the proxy refuses what the reader refuses: raw addresses, internal names, other ports, writes over plain http
    for req, why in ((b"GET http://127.0.0.1/ HTTP/1.1\r\n\r\n", b"raw IPs"), (b"CONNECT 169.254.169.254:443 HTTP/1.1\r\n\r\n", b"raw IPs"),
                     (b"GET http://localhost/ HTTP/1.1\r\n\r\n", b"internal"), (f"CONNECT {HOST}:8443 HTTP/1.1\r\n\r\n".encode(), b"443"),
                     (f"GET http://{HOST}:8080/ HTTP/1.1\r\n\r\n".encode(), b"80"), (f"POST http://{HOST}/ HTTP/1.1\r\nContent-Length: 0\r\n\r\n".encode(), b"read-only")):
        out = _via_proxy(req)
        assert out.startswith(b"HTTP/1.1 403") and why in out, (req, out[:200])
    assert victim["hits"] == []
    # 5. Chrome is launched so that it cannot go round the proxy: every request, loopback included, and no lookups of its own
    args = browse.launch_args("opai-read=test")
    assert f"--proxy-server=http://{pin_proxy.address()}" in args and "--proxy-bypass-list=<-loopback>" in args, args
    assert "--dns-prefetch-disable" in args and "--force-webrtc-ip-handling-policy=disable_non_proxied_udp" in args, args
    assert pin_proxy.address().startswith("127.0.0.1:")                                    # the proxy itself listens on loopback only
    import inspect
    assert "args=launch_args(tag)" in inspect.getsource(browse.read)                        # the reader really launches with them
    # 6. the reader's verdict cache expires (it had no expiry: one public answer covered the name for the life of the process)
    assert browse.HOST_OK_TTL <= 60
    browse._HOST_OK.clear(); rebinding["lookups"] = 0
    assert browse._host_ok(f"http://{HOST}/") is True                                      # lookup 1: public
    assert browse._host_ok(f"http://{HOST}/") is True and rebinding["lookups"] == 1       # inside the TTL: reused
    t = browse.time.time()
    monkeypatch.setattr(browse.time, "time", lambda: t + browse.HOST_OK_TTL + 1)
    assert browse._host_ok(f"http://{HOST}/") is False and rebinding["lookups"] == 2      # after it: checked again, and now it is loopback


def test_video_download_rebinding_blocked(rebinding, victim, monkeypatch, tmp_path):
    # the downloader is run with the pin proxy as its only way out, in both places that call it
    ran = {}
    def fake_run(cmd, **kw):
        ran["cmd"] = list(cmd)
        out = next(a for a in cmd if a.endswith("a.%(ext)s")).replace("%(ext)s", "m4a")
        open(out, "wb").write(b"AUDIO")
        class R: returncode = 0; stdout = ""; stderr = ""
        return R()
    monkeypatch.setattr(video_links, "exe", lambda: "yt-dlp"); monkeypatch.setattr(video_links, "consent", lambda *a, **k: True)
    monkeypatch.setattr(video_links, "RUN", fake_run)
    assert video_links.download_audio("https://vimeo.com/123456", user="boss", max_secs=60) == b"AUDIO"
    cmd = ran["cmd"]
    i = cmd.index("--proxy")
    assert cmd[i + 1] == f"http://{pin_proxy.address()}" and i < cmd.index("--"), cmd       # an option, before the "--" that ends options
    assert cmd[-1] == "https://vimeo.com/123456" and cmd[-2] == "--"
    import inspect
    assert "pin_proxy.ytdlp_args()" in inspect.getsource(footage_import._download_page)      # the footage importer's call too
    # what yt-dlp then does: CONNECT to the video host through the proxy. The name rebinds to loopback after the first lookup
    # (the first was the app's own check): refused, and the loopback server is never reached.
    assert browse._host_ok(f"https://{HOST}/v/1") is True and rebinding["lookups"] == 1      # the check sees a public address
    out = _via_proxy(f"CONNECT {HOST}:443 HTTP/1.1\r\nHost: {HOST}:443\r\n\r\n".encode())
    assert out.startswith(b"HTTP/1.1 403"), out[:200]
    assert victim["hits"] == [] and not [c for c in rebinding["connects"] if c[0].startswith("127.")], (victim["hits"], rebinding["connects"])
    assert pin_proxy.LOG and pin_proxy.LOG[-1][0] == HOST and pin_proxy.LOG[-1][2] is None and "non-public" in pin_proxy.LOG[-1][3]
