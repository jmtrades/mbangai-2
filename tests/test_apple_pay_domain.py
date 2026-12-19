"""Apple Pay domain verification file: served on one exact path, exact bytes, text/plain, to a signed-out visitor."""
import hashlib

import pytest
from fastapi.testclient import TestClient

from operator_ai import app as A, paywall, public_site

PATH = "/.well-known/apple-developer-merchantid-domain-association"
SHA256 = "5fad72542b4eaec09eb2792c3a9eba5296dfcf59ed001583a02145588e7c5a72"   # the file Apple issued (Downloads, 19 Dec 2026)


@pytest.fixture
def c(): return TestClient(A.app)   # no cookie: a signed-out visitor


def test_repo_copy_is_the_file_apple_issued():
    b = public_site.APPLE_PAY_FILE.read_bytes()
    assert len(b) == 228 and hashlib.sha256(b).hexdigest() == SHA256
    assert b"\r" not in b and b"\n" not in b


@pytest.mark.parametrize("host", ["testserver", "mbangai.com"])
def test_exact_bytes_text_plain_signed_out_no_redirect(c, host):
    # identity: a client that does not ask for gzip gets the raw bytes on the wire; gzip: the app's own compression decodes to the same bytes
    for enc in ("identity", "gzip"):
        r = c.get(PATH, headers={"host": host, "accept-encoding": enc}, follow_redirects=False)
        assert r.status_code == 200 and not r.headers.get("location")
        assert r.headers["content-type"].split(";")[0].strip() == "text/plain"
        assert r.content == public_site.APPLE_PAY_FILE.read_bytes() and hashlib.sha256(r.content).hexdigest() == SHA256
        assert len(r.content) == 228 and b"<" not in r.content   # no HTML wrapper
        if enc == "identity": assert not r.headers.get("content-encoding")


def test_served_with_the_paywall_on(c, monkeypatch):
    monkeypatch.setenv("OPERATOR_PAYWALL", "1")
    assert paywall.member_may(PATH)
    r = c.get(PATH, follow_redirects=False)
    assert r.status_code == 200 and hashlib.sha256(r.content).hexdigest() == SHA256


@pytest.mark.parametrize("path", [PATH + "/", PATH + ".txt", PATH + "/x", PATH.upper(), "/apple-developer-merchantid-domain-association",
                                  "/.well-known/apple-developer-merchantid-domain-association2", "/.well-known/"])
def test_lookalike_paths_do_not_serve_it(c, path):
    r = c.get(path, follow_redirects=False)
    body = public_site.APPLE_PAY_FILE.read_bytes()
    assert body not in r.content
    assert r.status_code != 200 and PATH != (r.headers.get("location") or "").split("?")[0].replace("http://testserver", "")
