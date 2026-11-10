"""P2: every alias the master prompt lists resolves; the self-check reports names only (never values); MICROSOFT_CLIENT_SECRET_ID is
never read as the secret; and the Ad Library website is not read automatically unless OPERATOR_ADLIB_WEB_SCRAPE=1."""
import json
import pytest
from fastapi.testclient import TestClient
from operator_ai import oauth_connect as oc, env_selfcheck as es, media_providers as mp

SECRET = "fake-value-that-must-never-appear-9f3c"


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.setattr(oc, "_secret_file", lambda: {})
    import os
    for k in list(os.environ):
        if any(t in k for t in ("DROPBOX", "SALESFORCE", "MICROSOFT", "SQUARE", "TIKTOK", "PINTEREST", "VIMEO", "HIGGSFIELD", "HF_API", "META_AD_LIBRARY", "FOREPLAY")):
            monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(mp, "_secret", lambda n: (os.environ.get(n) or "").strip())


@pytest.mark.parametrize("canonical,alias", [
    ("OPERATOR_DROPBOX_APP_KEY", "OPERATOR_DROPBOX_CLIENT_ID"), ("OPERATOR_DROPBOX_APP_KEY", "DROPBOX_APP_KEY"),
    ("OPERATOR_DROPBOX_APP_SECRET", "OPERATOR_DROPBOX_CLIENT_SECRET"), ("OPERATOR_DROPBOX_APP_SECRET", "DROPBOX_APP_SECRET"),
    ("OPERATOR_SALESFORCE_CONSUMER_KEY", "OPERATOR_SALESFORCE_CLIENT_ID"), ("OPERATOR_SALESFORCE_CONSUMER_SECRET", "OPERATOR_SALESFORCE_CLIENT_SECRET"),
    ("OPERATOR_MICROSOFT_CLIENT_ID", "MICROSOFT_CLIENT_ID"), ("OPERATOR_MICROSOFT_CLIENT_SECRET", "MICROSOFT_CLIENT_SECRET_VALUE"),
    ("OPERATOR_SQUARE_SANDBOX_APP_ID", "SQUARE_SANDBOX_APP_ID"), ("OPERATOR_SQUARE_SANDBOX_SECRET", "SQUARE_SANDBOX_SECRET"),
    ("OPERATOR_SQUARE_PROD_APP_ID", "SQUARE_PROD_APP_ID"), ("OPERATOR_SQUARE_PROD_SECRET", "SQUARE_PROD_SECRET"),
    ("OPERATOR_TIKTOK_CONTENT_CLIENT_KEY", "TIKTOK_CONTENT_CLIENT_KEY"), ("OPERATOR_TIKTOK_SANDBOX_CLIENT_KEY", "TIKTOK_SANDBOX_CLIENT_KEY"),
    ("OPERATOR_PINTEREST_APP_ID", "PINTEREST_APP_ID"), ("OPERATOR_PINTEREST_APP_SECRET", "PINTEREST_APP_SECRET"),
    ("OPERATOR_VIMEO_CLIENT_ID", "VIMEO_CLIENT_ID"),
])
def test_alias_resolves_and_self_check_names_it(monkeypatch, canonical, alias):
    monkeypatch.setenv(alias, SECRET)
    assert oc.env(canonical) == SECRET
    assert es.resolve(canonical) == (True, alias)


def test_canonical_name_wins_over_an_alias(monkeypatch):
    monkeypatch.setenv("OPERATOR_DROPBOX_APP_KEY", "canon"); monkeypatch.setenv("OPERATOR_DROPBOX_CLIENT_ID", "old")
    assert oc.env("OPERATOR_DROPBOX_APP_KEY") == "canon" and es.resolve("OPERATOR_DROPBOX_APP_KEY") == (True, "OPERATOR_DROPBOX_APP_KEY")


def test_tiktok_ads_keeps_its_own_names_apart_from_content_posting(monkeypatch):
    assert oc.PROV["tiktok"]["env"] == ("OPERATOR_TIKTOK_APP_ID", "OPERATOR_TIKTOK_APP_SECRET")
    monkeypatch.setenv("TIKTOK_CONTENT_CLIENT_KEY", SECRET)
    assert oc.env("OPERATOR_TIKTOK_APP_ID") == ""


def test_microsoft_secret_id_is_never_read_as_the_secret(monkeypatch):
    monkeypatch.setenv("MICROSOFT_CLIENT_SECRET_ID", SECRET); monkeypatch.setenv("OPERATOR_MICROSOFT_CLIENT_SECRET_ID", SECRET)
    assert oc.env("OPERATOR_MICROSOFT_CLIENT_SECRET") == ""
    assert es.resolve("OPERATOR_MICROSOFT_CLIENT_SECRET") == (False, None)
    assert not [a for v in oc.ENV_ALIAS.values() for a in v if a.endswith("_SECRET_ID")]


@pytest.mark.parametrize("env,want", [
    ({"OPERATOR_HIGGSFIELD_API_KEY": "kid", "OPERATOR_HIGGSFIELD_API_SECRET": "ksec"}, "kid:ksec"),
    ({"OPERATOR_HIGGSFIELD_API_KEY": "kid:ksec"}, "kid:ksec"),
    ({"HIGGSFIELD_API_KEY": "kid:ksec"}, "kid:ksec"),
    ({"HF_API_KEY_ID": "kid", "HF_API_KEY_SECRET": "ksec"}, "kid:ksec"),
    ({"HIGGSFIELD_API_KEY": "no-colon"}, ""),
    ({"OPERATOR_HIGGSFIELD_API_KEY": "kid"}, ""),
])
def test_higgsfield_credentials_from_canonical_and_legacy_names(monkeypatch, env, want):
    for k, v in env.items(): monkeypatch.setenv(k, v)
    assert mp.credentials() == want


def test_higgsfield_combined_legacy_name_satisfies_both_self_check_rows(monkeypatch):
    monkeypatch.setenv("HIGGSFIELD_API_KEY", "kid:ksec")
    g = next(g for g in es.report() if g["id"] == "higgsfield")
    assert g["state"] == "ready" and {n["via"] for n in g["names"] if n["required"]} == {"HIGGSFIELD_API_KEY"}


def test_funnel_engine_names_are_listed_with_their_defaults():
    g = next(g for g in es.report() if g["id"] == "funnel_research")
    names = {n["name"]: n for n in g["names"]}
    assert set(names) >= {"OPERATOR_META_AD_LIBRARY_TOKEN", "OPERATOR_FOREPLAY_API_KEY", "OPERATOR_ADLIB_WEB_SCRAPE", "OPERATOR_SITE_AI_FOOTER", "OPERATOR_FUNNEL_RESEARCH_BUDGET"}
    assert names["OPERATOR_ADLIB_WEB_SCRAPE"]["default"] == "0" and names["OPERATOR_SITE_AI_FOOTER"]["default"] == "0"


def test_every_oauth_provider_has_a_row_and_no_value_ever_appears(monkeypatch):
    for n in ("OPERATOR_DROPBOX_APP_KEY", "OPERATOR_NOTION_CLIENT_ID", "XAI_API_KEY", "OPERATOR_META_AD_LIBRARY_TOKEN"): monkeypatch.setenv(n, SECRET)
    s = es.summary()
    ids = {g["id"] for g in s["groups"]}
    assert set(oc.PROV) <= ids and SECRET not in json.dumps(s)
    dbx = next(g for g in s["groups"] if g["id"] == "dropbox")
    assert dbx["state"] == "partial" and [n["name"] for n in dbx["names"] if not n["present"]] == ["OPERATOR_DROPBOX_APP_SECRET"]


def test_owner_endpoint_lists_names_only(monkeypatch):
    monkeypatch.setenv("OPERATOR_NOTION_CLIENT_ID", SECRET)
    from tests.test_parity_v3 import client
    r = client("owner").get("/api/owner/command/env")
    assert r.status_code == 200 and SECRET not in r.text and r.json()["counts"]["ready"] >= 0


def test_ad_library_website_is_not_read_by_default(monkeypatch, tmp_path):
    from operator_ai import ad_research as AR
    monkeypatch.delenv("OPERATOR_ADLIB_WEB_SCRAPE", raising=False); monkeypatch.setattr(AR, "_dir", lambda: tmp_path)
    calls = []
    def reader(url, shots, timeout_s):
        calls.append(url); return {"text": "", "title": "x", "final_url": url}
    res = AR.research("business coaching", "program", reader=reader, searcher=lambda q: [], use_cache=False, budget_s=30)
    assert not [u for u in calls if "facebook.com/ads/library" in u]
    meta = next(s for s in res["sources"] if s["source"] == "Meta Ad Library")
    assert meta["status"] == "off" and "terms" in meta["detail"]
