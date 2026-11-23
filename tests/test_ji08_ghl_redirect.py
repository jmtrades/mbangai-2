"""CLAUDE_JUNIOR_ITEMS_d108d5db JI-08: HighLevel's marketplace app registers https://mbangai.com/oauth/crm/callback, so that is the
redirect_uri the code sends (authorize AND token exchange). The old /api/oauth/callback/leadconnector route still accepts returns."""
import json
from pathlib import Path
import pytest
from fastapi.routing import APIRoute
from operator_ai import oauth_connect as O, app as A

ROOT = Path(__file__).resolve().parent.parent
CRM = "https://mbangai.com/oauth/crm/callback"


@pytest.fixture(autouse=True)
def live_base(monkeypatch):
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://mbangai.com")


def test_redirect_uri_is_the_registered_pretty_alias():
    assert O.redirect_uri("leadconnector") == CRM


def test_both_callback_paths_are_allowed_and_reach_the_leadconnector_handler():
    assert O.redirect_allowed(CRM, "leadconnector")
    assert O.redirect_allowed("https://mbangai.com/api/oauth/callback/leadconnector", "leadconnector")
    assert O.provider_for_slug("crm") == "leadconnector"
    def flat(rs):   # FastAPI >= 0.13x wraps include_router (same walk as tests/test_tenant_isolation_matrix._flat)
        for r in rs:
            if hasattr(r, "effective_route_contexts"): yield from r.effective_route_contexts()
            elif hasattr(r, "path"): yield r
    paths = {r.path for r in flat(A.app.routes)}
    assert "/oauth/{slug}/callback" in paths and "/api/oauth/callback/{provider}" in paths


def test_token_exchange_sends_the_same_redirect_uri_as_authorize(monkeypatch):
    from operator_ai import db
    monkeypatch.setenv("OPERATOR_GHL_CLIENT_ID", "cid"); monkeypatch.setenv("OPERATOR_GHL_CLIENT_SECRET", "sec")
    for k in O.PROV["leadconnector"]["env"]: monkeypatch.setenv(k, "x")
    sent = {}
    def post(url, data=None, json_body=None, auth=None, headers=None, **k):
        sent.update(data or json_body or {}); return {"access_token": "a", "refresh_token": "r", "expires_in": 3600, "locationId": "L1"}
    monkeypatch.setattr(O, "_post", post)
    aid = next(a for a, p in O.AREA_PROVIDER.items() if p == "leadconnector")
    user = {"username": "owner_demo", "role": "owner"}
    from urllib.parse import urlsplit, parse_qs
    with db.use(db.DB):
        db.init()
        url = O.start("leadconnector", aid, user)
        q = parse_qs(urlsplit(url).query)
        assert q["redirect_uri"] == [CRM]
        try: O.callback("leadconnector", {"code": "c", "state": q["state"][0]}, user)
        except Exception: pass
    assert sent.get("redirect_uri") == CRM, sent


def test_docs_list_the_crm_callback_for_highlevel():
    for doc in ("docs/REDIRECT_URIS.md", "docs/CONNECT_SETUP.md"):
        t = (ROOT / doc).read_text(encoding="utf-8")
        assert CRM in t, doc
        assert "https://mbangai.com/api/oauth/callback/leadconnector" not in t, doc
