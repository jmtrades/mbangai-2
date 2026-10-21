"""M6: the React preview is served at /preview/ alongside the classic UI (which stays the default at /)."""
import json, re, subprocess, shutil
from pathlib import Path
import pytest
from tests.test_v2 import client

WEB = Path(__file__).resolve().parents[1] / "web"
DIST = WEB / "dist"
built = pytest.mark.skipif(not (DIST / "index.html").exists(), reason="web/dist not built (cd web && npm run verify)")

@built
def test_preview_served_with_csp_and_classic_ui_stays_default():
    c = client(None)
    r = c.get("/preview/"); assert r.status_code == 200 and '<div id="root">' in r.text
    csp = r.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "frame-ancestors 'none'" in csp and r.headers["x-robots-tag"] == "noindex"
    asset = re.search(r'/preview/(assets/[^"]+\.js)', r.text).group(1)
    a = c.get("/preview/" + asset); assert a.status_code == 200 and "immutable" in a.headers["cache-control"]
    assert c.get("/preview/anything/deep#/queue").text == r.text                       # SPA fallback
    assert c.get("/preview/..%2f..%2foperator_ai/app.py").text == r.text                # no traversal out of dist
    assert c.get("/preview/../operator_ai/app.py").status_code in (200, 404) and "FastAPI" not in c.get("/preview/../operator_ai/app.py").text
    home = c.get("/"); assert home.status_code == 200 and "/preview/assets" not in home.text   # classic UI still the default

@built
def test_preview_build_has_no_secrets_or_external_loads():
    for f in DIST.rglob("*"):
        if f.suffix in (".js", ".css", ".html"):
            t = f.read_text(errors="ignore")
            assert not re.search(r"xai-[A-Za-z0-9]{20,}|EAA[A-Za-z0-9]{30,}|api_key=", t), f
            assert not re.search(r"https?://(?:fonts|cdn|unpkg)", t), f

@pytest.mark.skipif(not shutil.which("node") or not (WEB / "node_modules").exists(), reason="node deps not installed")
def test_ui_design_and_naming_checks_pass():
    r = subprocess.run(["node", "scripts/check.mjs"], cwd=WEB, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr

def test_preview_screens_use_existing_role_features():
    """Each preview screen is gated by an existing auth feature, so roles see exactly what the API allows."""
    from operator_ai import auth
    app = (WEB / "src" / "App.tsx").read_text()
    feats = re.findall(r'feature: "(\w+)"', app)
    assert feats == ["dashboard", "coach", "queue", "diagnostic"]
    for f in feats: assert f in auth.ACCESS
