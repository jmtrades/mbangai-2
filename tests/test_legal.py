"""Public legal pages + Meta data-deletion callback (signed_request verified with the app secret)."""
import base64, hashlib, hmac, json
import pytest
from fastapi.testclient import TestClient
from operator_ai import app as A, settings, db, legal

SECRET = "test-app-secret"

def _sr(payload, secret=SECRET):
    p = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    s = base64.urlsafe_b64encode(hmac.new(secret.encode(), p.encode(), hashlib.sha256).digest()).decode().rstrip("=")
    return f"{s}.{p}"

@pytest.fixture
def c(monkeypatch):
    for k in ("OPERATOR_LEGAL_ENTITY", "OPERATOR_LEGAL_ADDRESS", "OPERATOR_SUPPORT_EMAIL", "OPERATOR_PUBLIC_URL", "OPERATOR_META_APP_SECRET",
              "OPERATOR_LEGAL_COMPANY_NO", "OPERATOR_LEGAL_VAT_NO", "OPERATOR_LEGAL_TRADING_NAME"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(legal, "_env", lambda k, d="": __import__("os").environ.get(k, d))
    with db.use(db.DB): db.init()
    return TestClient(A.app)

def test_pages_public_and_draft_until_details_set(c, monkeypatch):
    for p in ("/privacy", "/terms", "/data-deletion", "/support"):
        r = c.get(p); assert r.status_code == 200 and "Draft: pending legal review" in r.text and "Legal entity" in r.text
    assert "Limited Use" in c.get("/privacy").text and "income" in c.get("/terms").text
    assert "Disconnect" in c.get("/support").text and "/support" in c.get("/privacy").text and legal.readiness()["urls"]["support"].endswith("/support")
    monkeypatch.setenv("OPERATOR_LEGAL_ENTITY", "Acme Ltd"); monkeypatch.setenv("OPERATOR_LEGAL_ADDRESS", "1 High St, London")
    monkeypatch.setenv("OPERATOR_SUPPORT_EMAIL", "help@acme.test"); monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://app.acme.test")
    monkeypatch.setenv("OPERATOR_LEGAL_COMPANY_NO", "none"); monkeypatch.setenv("OPERATOR_LEGAL_VAT_NO", "none"); monkeypatch.setenv("OPERATOR_LEGAL_TRADING_NAME", "none")   # Phase 4: declared, not left as a placeholder
    r = c.get("/privacy"); assert "Draft" not in r.text and "Acme Ltd" in r.text and "help@acme.test" in r.text
    assert legal.readiness()["ready"] and legal.readiness()["urls"]["meta_data_deletion_callback"] == "https://app.acme.test/meta/data-deletion"

def test_http_public_url_not_ready(monkeypatch):
    monkeypatch.setattr(legal, "_env", lambda k, d="": {"OPERATOR_LEGAL_ENTITY": "A", "OPERATOR_LEGAL_ADDRESS": "B", "OPERATOR_SUPPORT_EMAIL": "c@d.e", "OPERATOR_PUBLIC_URL": "http://x"}.get(k, d))
    r = legal.readiness(); assert not r["ready"] and any("https" in m for m in r["missing"])

def test_signed_request_verification():
    assert legal.parse_signed_request(_sr({"algorithm": "HMAC-SHA256", "user_id": "42"}), SECRET)["user_id"] == "42"
    for bad in (_sr({"algorithm": "HMAC-SHA256", "user_id": "42"}, "wrong"), "nonsense", _sr({"algorithm": "MD5", "user_id": "1"})):
        with pytest.raises(ValueError): legal.parse_signed_request(bad, SECRET)
    with pytest.raises(ValueError): legal.parse_signed_request(_sr({"algorithm": "HMAC-SHA256"}), "")

def test_meta_callback_deletes_and_returns_code(c, monkeypatch):
    monkeypatch.setenv("OPERATOR_META_APP_SECRET", SECRET)
    erased = []
    monkeypatch.setattr(legal, "_erase_meta_user", lambda uid: erased.append(uid) or 1)
    assert c.post("/meta/data-deletion", data={"signed_request": _sr({"algorithm": "HMAC-SHA256", "user_id": "42"}, "forged")}).status_code == 400
    assert erased == []
    r = c.post("/meta/data-deletion", data={"signed_request": _sr({"algorithm": "HMAC-SHA256", "user_id": "42"})})
    j = r.json(); assert r.status_code == 200 and j["confirmation_code"].startswith("DEL-") and j["url"].endswith(j["confirmation_code"])
    assert erased == ["42"]
    s = c.get(f"/data-deletion/status?code={j['confirmation_code']}"); assert "Completed" in s.text
    with db.use(db.DB): row = db.q("SELECT subject FROM data_deletion_requests WHERE code=?", (j["confirmation_code"],), one=True)
    assert row["subject"] != "42"   # raw Facebook id isn't kept
    assert "No request found" in c.get("/data-deletion/status?code=DEL-NOPE").text

def test_erase_clears_matching_workspace_only():
    from operator_ai import connections
    with db.use(db.DB):
        db.init()
        settings.put("meta_user_id", "777", "t"); connections.save("meta_ads", {"access_token": "EAAtok", "app_secret": "sec"}, "t")
        assert bool(connections.get("meta_ads", "access_token"))
        legal._erase_meta_user("999"); assert settings.get("meta_user_id") == "777" and bool(connections.get("meta_ads", "access_token"))
        assert legal._erase_meta_user("777") >= 1 and not settings.get("meta_user_id")
        assert not bool(connections.get("meta_ads", "access_token"))
