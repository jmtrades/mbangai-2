"""Phase 4: non-members see only the landing page, even with the app served directly (no public proxy, as on Render).
Anonymous: "/" and /preview/ are door.html, the app bundle is 404, only the door's own assets load. Signed in: the app."""
import json, re
import pytest
from fastapi.testclient import TestClient
from operator_ai import door_gate
from tests.test_api_exec import app, owner  # noqa: F401

pytestmark = pytest.mark.skipif(not door_gate.built(), reason="web/dist not built (npm run build in web/)")


def _entry(html, name):
    m = re.search(r'src="/preview/assets/(' + name + r'-[^"]+\.js)"', html); return m and m.group(1)


def test_anonymous_gets_only_the_landing_page(app):
    c = TestClient(app)
    for p in ("/", "/preview/", "/preview/index.html", "/preview/some/deep/link"):
        r = c.get(p, headers={"accept": "text/html"}, follow_redirects=False)
        if r.status_code == 302: assert r.headers["location"] == "/"; continue
        assert r.status_code == 200 and _entry(r.text, "door") and not _entry(r.text, "app"), p
    door = c.get("/").text
    assert c.get("/preview/assets/" + _entry(door, "door")).status_code == 200      # the door's own bundle loads
    idx = (door_gate.WEB_DIST / "index.html").read_text(encoding="utf-8")
    app_js = _entry(idx, "app"); assert app_js
    assert c.get("/preview/assets/" + app_js).status_code == 404                    # the app bundle needs a sign-in
    for f in ("icon.svg", "manifest.webmanifest", "theme-init.js", "door-route.js"): assert c.get("/preview/" + f).status_code == 200, f
    for p in ("/terms", "/privacy", "/ai-disclaimer", "/refunds", "/acceptable-use", "/cookies", "/support"): assert c.get(p).status_code == 200, p


def test_signed_in_member_gets_the_app(app):
    c, _ = owner(app)
    r = c.get("/"); assert r.status_code == 200 and _entry(r.text, "app") and not _entry(r.text, "door")
    idx = (door_gate.WEB_DIST / "index.html").read_text(encoding="utf-8")
    assert c.get("/preview/assets/" + _entry(idx, "app")).status_code == 200
    c.post("/api/auth/logout")
    c.cookies.clear()
    assert _entry(c.get("/").text, "door")                                          # signed out: back to the landing page


def test_door_assets_list_excludes_the_app_bundle():
    a = door_gate.door_assets()
    assert a and not any(n.startswith("app-") for n in a)
    assert json.loads((door_gate.WEB_DIST / "door-assets.json").read_text(encoding="utf-8"))["entry"].startswith("assets/door-")
