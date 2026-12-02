"""CLAUDE_JUNIOR_ITEMS_d108d5db JI-08 / JI-09: for every provider in oauth_connect.PROV (plus Meta's api_meta.CALLBACK), the URI in
docs/REDIRECT_URIS.md equals what the code sends. CONNECT_SETUP.md lists the Meta callback and the data-deletion callback."""
import re
from pathlib import Path
import pytest
from operator_ai import oauth_connect as O, api_meta

ROOT = Path(__file__).resolve().parent.parent
DOC = (ROOT / "docs/REDIRECT_URIS.md").read_text(encoding="utf-8")
BASE = "https://mbangai.com"


@pytest.fixture(autouse=True)
def live_base(monkeypatch):
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", BASE)


def _doc_uris():
    return set(re.findall(r"`(https://mbangai\.com/[^`\s]+)`", DOC))


@pytest.mark.parametrize("p", sorted(O.PROV))
def test_each_provider_uri_in_the_doc_equals_the_code(p):
    if p == "meta": uri = BASE + api_meta.CALLBACK
    else: uri = O.redirect_uri(p)
    assert uri in _doc_uris(), (p, uri)


def test_meta_row_and_connect_setup():
    assert BASE + api_meta.CALLBACK in _doc_uris()
    cs = (ROOT / "docs/CONNECT_SETUP.md").read_text(encoding="utf-8")
    assert BASE + api_meta.CALLBACK in cs
    assert "Add this to Facebook Login for Business → Valid OAuth Redirect URIs" in cs
    assert f"{BASE}/meta/data-deletion" in cs and f"{BASE}/meta/data-deletion" in DOC


def test_no_stale_uri_in_the_doc():
    from operator_ai import google_signin
    code = ({BASE + api_meta.CALLBACK} | {O.redirect_uri(p) for p in O.PROV if p != "meta"} | {f"{BASE}/meta/data-deletion"}
            | {google_signin.redirect_uri()})   # B-05: members' Google sign-in callback (was missing from the doc)
    callbacks = {u for u in _doc_uris() if "callback" in u}
    assert callbacks <= code, sorted(callbacks - code)


def test_in_app_meta_setup_text_lists_the_callback():
    t = (ROOT / "web/src/components/MetaCards.tsx").read_text(encoding="utf-8")
    assert BASE + api_meta.CALLBACK in t and "Valid OAuth Redirect URIs" in t and f"{BASE}/meta/data-deletion" in t
