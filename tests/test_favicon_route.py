"""P8: /favicon.ico answers for logged-out visitors (it 404'd on the live site) by pointing at the web build's icon."""
from tests.test_parity_v3 import client


def test_favicon_redirects_to_app_icon_for_visitors():
    r = client(None).get("/favicon.ico", follow_redirects=False)
    assert r.status_code == 301 and r.headers["location"] == "/preview/icon.svg"
