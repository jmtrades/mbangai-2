"""t963u: a signed-out browser landing on an OAuth callback gets the sign-in page (303), never a raw JSON 401; API callers still get JSON."""
from fastapi.testclient import TestClient
from tests.test_api_exec import app  # noqa: F401

def test_signed_out_browser_callback_redirects_to_sign_in(app):
    c = TestClient(app)
    for path in ("/oauth/whop/callback?code=x&state=y", "/api/oauth/callback/calendly?code=x&state=y"):
        r = c.get(path, headers={"Accept": "text/html,application/xhtml+xml"}, follow_redirects=False)
        assert r.status_code == 303 and r.headers.get("location") == "/#/signin", (path, r.status_code, r.text[:200])
    r = TestClient(app).get("/oauth/whop/callback?code=x&state=y", headers={"Accept": "application/json"}, follow_redirects=False)
    assert r.status_code == 401 and r.json()["detail"]   # non-browser callers keep the JSON answer
