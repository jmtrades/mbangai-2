"""CM d2 (GA-02): paid checkout stays closed until every trader detail is set and the legal review is recorded; the owner can enter
the details in the console (saved values win over the environment); the entity appears on the legal pages and in the email footer."""
import os
import pytest
from fastapi.testclient import TestClient
from operator_ai import app as A, credits, db, legal, settings, signup_mail

KEYS = ("OPERATOR_LEGAL_ENTITY", "OPERATOR_LEGAL_ADDRESS", "OPERATOR_PUBLIC_URL", "OPERATOR_LEGAL_COMPANY_NO", "OPERATOR_LEGAL_VAT_NO",
        "OPERATOR_LEGAL_TRADING_NAME", "OPERATOR_LEGAL_ICO_NO", "OPERATOR_LEGAL_SHOW_DRAFT")
FULL = {"legal_entity": "Example Trading Ltd", "trading_name": "none", "address": "1 Test Street, Testtown", "company_number": "01234567",
        "vat_number": "none", "ico_number": "ZA000000"}


@pytest.fixture
def real(monkeypatch):
    for k in KEYS: monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(legal, "checkout_ready", legal._checkout_ready)   # undo the conftest stub
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://app.example.test")
    with db.use(db.DB):
        db.init(); settings.put(legal.SETTING, {}); db.x("DELETE FROM settings WHERE k='legal_reviewed_at'")
    yield
    with db.use(db.DB): settings.put(legal.SETTING, {}); db.x("DELETE FROM settings WHERE k='legal_reviewed_at'")


def _fill(reviewed):
    with db.use(db.DB):
        settings.put(legal.SETTING, dict(FULL))
        if reviewed: settings.put("legal_reviewed_at", 1763700000)


def test_empty_fields_keep_checkout_closed_and_pages_list_what_is_missing(real):
    ok, miss = legal.checkout_ready()
    assert not ok and "ICO registration number" in miss and "Legal review recorded" in miss
    assert credits.paid_open() is False   # the switch is on in tests (conftest) but the legal gate keeps it shut
    t = TestClient(A.app).get("/terms").text
    assert legal.DRAFT_TEXT in t and "still missing" in t


def test_filled_but_not_reviewed_still_closed(real):
    _fill(reviewed=False)
    ok, miss = legal.checkout_ready()
    assert not ok and miss == ["Legal review recorded"] and credits.paid_open() is False


def test_filled_and_reviewed_opens_checkout_no_draft_and_entity_everywhere(real):
    _fill(reviewed=True)
    assert legal.checkout_ready() == (True, []) and credits.paid_open() is True
    c = TestClient(A.app)
    for p in ("/terms", "/privacy", "/refunds", "/cookies"):
        t = c.get(p).text
        assert legal.DRAFT_TEXT not in t and "Example Trading Ltd" in t and "ZA000000" in t, p
    html = signup_mail._html("signup", "https://app.example.test/x", "MBang AI")
    assert "operated by Example Trading Ltd" in html and "1 Test Street" in html


def test_switch_off_still_closed(real, monkeypatch):
    _fill(reviewed=True); monkeypatch.delenv("OPERATOR_PAID_PLANS_OPEN", raising=False)
    assert credits.paid_open() is False


def test_email_footer_has_no_placeholder_when_unset(real):
    html = signup_mail._html("signup", "https://app.example.test/x", "MBang AI")
    assert "operated by" not in html and "{" not in html.split("<style")[0][-200:]


def test_owner_form_saves_and_member_workspace_is_refused(real, monkeypatch):
    from operator_ai import tenancy
    c = TestClient(A.app)
    got = legal.owner_legal_save(dict(FULL), {"username": "owner"})
    assert got["checkout_ready"] is False and got["missing"] == ["Legal review recorded"]
    assert {f["key"]: f["value"] for f in got["fields"]}["legal_entity"] == "Example Trading Ltd"
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    with pytest.raises(Exception): legal.owner_legal({"username": "m"})
