"""P8 / launch D2: /favicon.ico answers 200 with the MBang AI icon for logged-out visitors (it 404'd on the live site)."""
from tests.test_parity_v3 import client


def test_favicon_is_served_to_visitors():
    r = client(None).get("/favicon.ico", follow_redirects=False)
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/") and len(r.content) > 500
