"""N-3 (round on 0811935b): browser_service and agentpc/browser_session checked the host, then called route.fetch, which runs in
Playwright's driver and looked the name up again (Chrome's --proxy-server flag never applied to it). Both now launch with Playwright's
`proxy` option set to the pin proxy, which covers Chrome AND route.fetch. Reuses the C-7 rebinding attack: the first lookup of
rebind.example is public, every later one is 127.0.0.1 (a real loopback server, the victim). Nothing may reach it."""
import inspect
import pytest
from operator_ai import pin_proxy, browser_service
from operator_ai.agentpc import browser_session
from tests.test_fix53_c07_rebinding import victim, rebinding, HOST  # noqa: F401  (same attack fixtures)

def test_n3_both_launches_use_the_pin_proxy_for_chrome_and_fetch():
    src = inspect.getsource(browser_service.BrowserSession.__enter__) if hasattr(browser_service, "BrowserSession") else inspect.getsource(browser_service)
    assert "proxy=pin_proxy.playwright_proxy()" in src and "*pin_proxy.hardening_args()" in src
    seen = {}
    class FakeChromium:
        def launch_persistent_context(self, profile, **kw): seen.update(kw); return "ctx"
    class FakePW: chromium = FakeChromium()
    class Self: viewport, profile, channel = (800, 600), "/tmp/x", None
    browser_session._channels = (lambda real: (lambda: ["chromium"]))(browser_session._channels)
    assert browser_session.PlaywrightDriver._launch(Self(), FakePW()) == "ctx"
    assert seen["proxy"] == {"server": pin_proxy.url()}
    assert "--proxy-bypass-list=<-loopback>" in seen["args"] and "--dns-prefetch-disable" in seen["args"]
    assert pin_proxy.url().startswith("http://127.0.0.1:")

def test_n3_plain_http_tunnel_stays_read_only(rebinding, victim):
    """Playwright tunnels plain http with CONNECT :80. Allowed (pinned), but a write inside the tunnel is refused before any dial."""
    from tests.test_fix53_c07_rebinding import _via_proxy
    rebinding["lookups"] = 5   # every lookup now answers 127.0.0.1: refused at the check
    out = _via_proxy(f"CONNECT {HOST}:80 HTTP/1.1\r\n\r\nGET /admin HTTP/1.1\r\nHost: {HOST}\r\n\r\n".encode())
    assert out.startswith(b"HTTP/1.1 403") and b"SECRET" not in out
    import importlib
    pp = importlib.import_module("operator_ai.pin_proxy")
    real = pp.resolve_pinned
    pp.resolve_pinned = lambda h, p: "93.184.216.34"
    try:
        out = _via_proxy(f"CONNECT {HOST}:80 HTTP/1.1\r\n\r\nPOST /x HTTP/1.1\r\nHost: {HOST}\r\nContent-Length: 0\r\n\r\n".encode())
    finally:
        pp.resolve_pinned = real
    assert b"read-only" in out and rebinding["connects"] == []          # nothing outside was dialled for the write
    assert victim["hits"] == []

def _pw_request():
    try:
        from playwright.sync_api import sync_playwright
        pw = sync_playwright().start()
    except Exception as e: pytest.skip(f"Playwright can't start here: {e}")
    return pw

@pytest.mark.parametrize("scheme", ["http", "https"])
def test_n3_route_fetch_style_request_cannot_rebind(rebinding, victim, scheme):
    # 1. the session's own guard: the first lookup says public, so the request is allowed to go ahead (the attack's first step)
    browser_service.guard_url(f"{scheme}://{HOST}/admin")
    assert rebinding["lookups"] == 1
    # 2. Playwright's driver-side fetch, configured exactly as both launches are now: the NAME goes to the pin proxy, which looks it
    #    up once more, gets 127.0.0.1 and refuses. The loopback server never sees a request.
    pw = _pw_request()
    try:
        rc = pw.request.new_context(proxy=pin_proxy.playwright_proxy(), ignore_https_errors=False)
        try:
            r = rc.get(f"{scheme}://{HOST}/admin", max_redirects=0, timeout=15000, fail_on_status_code=False)
            body = r.body()
            assert r.status == 403 and b"SECRET-FROM-LOOPBACK" not in body, (r.status, body[:200])
        except Exception as e:   # https: the refused CONNECT surfaces as a tunnel error, which is the refusal
            assert "403" in str(e) or "tunnel" in str(e).lower() or "ECONNRESET" in str(e) or "socket hang up" in str(e), str(e)[:300]
        finally:
            rc.dispose()
    finally:
        pw.stop()
    assert victim["hits"] == [], "the request reached loopback"
    assert not [c for c in rebinding["connects"] if c[0].startswith("127.")], rebinding["connects"]
    assert rebinding["lookups"] >= 2                                   # the second lookup happened in the proxy, where it is checked
