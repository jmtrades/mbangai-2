"""Fix-all P0-8 (81b79317): hosted member pages load the self-hosted design fonts (/fx/fonts/*.woff2) under their own CSP.
Every member-page CSP builder carries font-src 'self' data:, the fonts the design layer references are allowed by it, and the font
route answers opaque-origin (G1 sandbox) requests with Access-Control-Allow-Origin: *."""
import inspect, re
from operator_ai import sites, webinarrun, vslfunnel, app_logins, webinar_system, tools_builder, funnel_design as FD


def _dirs(csp):
    out = {}
    for part in (csp or "").split(";"):
        bits = part.strip().split()
        if bits: out.setdefault(bits[0].lower(), bits[1:])
    return out


def _font_allowed(csp, url):
    d = _dirs(csp); src = d.get("font-src", d.get("default-src", []))
    if url.startswith("data:"): return "data:" in src
    if url.startswith("/") or not re.match(r"^[a-z]+:", url): return "'self'" in src
    return any(url.startswith(s.rstrip("*")) for s in src if s.startswith("https:"))


def _fonts_in(html_doc):
    return re.findall(r"url\(\"?([^\")]+\.woff2)\"?\)", html_doc)


WEBINAR = {"copy": {"booking_url": "https://cal.example.com/x", "pixel": "123"}, "event": {"mode": "evergreen", "why_video": "https://youtu.be/x"}}
VSL = {"published": True}
VSL_COPY = {"video": "https://youtu.be/x", "booking_url": "https://cal.example.com/x", "allow_iframe": True}


def _builders():
    return {
        "webinarrun watch": webinarrun._csp(WEBINAR, False),
        "webinarrun room": webinarrun._csp(WEBINAR, True),
        "webinarrun headers": webinarrun._hdr(WEBINAR, False)["Content-Security-Policy"],
        "vslfunnel": vslfunnel._csp(VSL, VSL_COPY),
        "sites engine": sites.ENGINE_CSP,
        "sites pages": sites._HDR["Content-Security-Policy"],
        "app logins": app_logins._HDR["Content-Security-Policy"],
        "tools": tools_builder.TOOL_CSP,
    }


def test_every_member_page_csp_has_font_src_self_and_data():
    for name, csp in _builders().items():
        d = _dirs(csp)
        assert "font-src" in d, name
        assert "'self'" in d["font-src"] and "data:" in d["font-src"], (name, csp)


def test_webinar_room_csp_has_font_src():
    src = inspect.getsource(webinar_system.w_room)
    assert "font-src 'self' data:" in src


def test_fonts_the_design_layer_references_are_allowed_by_each_csp():
    page = FD.apply("<html><head></head><body><h1>Hi</h1></body></html>", FD.design_for({"niche": "fitness coach for dads"}, brand="Fit Dads"))
    urls = _fonts_in(page) + ["data:font/woff2;base64,AAAA"]
    assert any(u.startswith("/fx/fonts/") for u in urls)
    for name, csp in _builders().items():
        for u in urls:
            assert _font_allowed(csp, u), (name, u, csp)


def test_font_route_serves_cross_origin_for_the_sandbox():
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    c = TestClient(app)
    for f in ("inter", "spacegrotesk"):
        r = c.get(f"/fx/fonts/{f}.woff2")
        assert r.status_code == 200 and r.headers["content-type"].startswith("font/woff2")
        assert r.headers.get("access-control-allow-origin") == "*"
    assert c.get("/fx/fonts/..%2Fsecret.woff2").status_code == 404
