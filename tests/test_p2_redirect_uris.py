"""P2 (Junior, 17 Nov): one documented redirect per provider, character-for-character equal to oauth_connect.redirect_uri(), and a
connector with no app credentials reports setup_required with missing setting NAMES only. No OAuth is completed, nothing stored."""
import re
from pathlib import Path
import pytest
from operator_ai import oauth_connect as O

DOC = (Path(__file__).resolve().parents[1] / "docs/connectors/REDIRECT_URIS.md").read_text(encoding="utf-8")
ROWS = re.findall(r"^\| [^|]+\(`([a-z_]+)`\) \| (\S+) \|", DOC, re.M)

FAILING_AT_PROVIDER = {   # the exact strings Junior registers in each provider console (CLAUDE_PROMPT.md P2)
    "close": "https://mbangai.com/oauth/close/callback",
    "linkedin": "https://mbangai.com/oauth/linkedin/callback",
    "pipedrive": "https://mbangai.com/oauth/pipedrive/callback",
    "paypal": "https://mbangai.com/oauth/paypal/callback",
    "salesforce": "https://mbangai.com/oauth/salesforce/callback",
    "square": "https://mbangai.com/oauth/square/callback",
    "google": "https://mbangai.com/api/oauth/callback/google",
}


@pytest.fixture(autouse=True)
def live_base(monkeypatch):
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://mbangai.com")


def test_docs_list_every_provider_once():
    names = [p for p, _ in ROWS]
    assert len(names) >= 30 and len(names) == len(set(names))
    assert set(FAILING_AT_PROVIDER) <= set(names)


@pytest.mark.parametrize("p,uri", FAILING_AT_PROVIDER.items())
def test_the_failing_providers_emit_exactly_the_string_junior_registers(p, uri):
    assert O.redirect_uri(p) == uri
    assert O.redirect_allowed(uri, p)


def test_every_documented_redirect_matches_the_code():
    for p, uri in ROWS:
        got = (O.public_base() + "/api/assistant/meta/oauth/callback") if p == "meta" else O.redirect_uri(p)
        assert got == uri, f"{p}: docs {uri} != code {got}"


def test_probe_url_advertises_the_same_redirect(monkeypatch):
    import urllib.parse
    monkeypatch.setattr(O, "creds", lambda p: ("test-client-id", "test-secret"))
    for p in FAILING_AT_PROVIDER:
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(O.probe_url(p)).query)
        assert q["redirect_uri"] == [FAILING_AT_PROVIDER[p]], p


def test_tiktok_ads_without_its_own_app_keys_is_setup_required_with_names_only(monkeypatch):
    for k in ("OPERATOR_TIKTOK_APP_ID", "OPERATOR_TIKTOK_APP_SECRET"): monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("OPERATOR_TIKTOK_SANDBOX_CLIENT_KEY", "sbx-key-not-real")        # TikTok POSTING keys never stand in for Ads
    monkeypatch.setenv("OPERATOR_TIKTOK_SANDBOX_CLIENT_SECRET", "sbx-secret-not-real")
    miss = O.missing("tiktok")
    assert miss == ["OPERATOR_TIKTOK_APP_ID", "OPERATOR_TIKTOK_APP_SECRET"]
    aid = next(a for a, q in O.AREA_PROVIDER.items() if q == "tiktok")
    i = O.info(aid)
    assert i["ready"] is False and i["missing"] == miss and "not-real" not in repr(i)
    with pytest.raises(O.SetupNeeded):
        O.start("tiktok", aid, {"username": "owner"})


def test_every_provider_without_credentials_is_setup_required_with_names_only(monkeypatch):
    import os
    for k in list(os.environ):
        if k.startswith("OPERATOR_") and any(s in k for s in ("CLIENT", "SECRET", "APP_ID", "APP_KEY", "CONSUMER")): monkeypatch.delenv(k, raising=False)
    for aid, p in O.AREA_PROVIDER.items():
        if p == "meta": continue
        i = O.info(aid)
        if i["ready"]: continue            # a credential from the vault file, not env: nothing to assert here
        assert all(re.fullmatch(r"OPERATOR_[A-Z0-9_]+", m) for m in i["missing"]), (p, i["missing"])
        with pytest.raises(O.SetupNeeded):
            O.start(p, aid, {"username": "owner"})
