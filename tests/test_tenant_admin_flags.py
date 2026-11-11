"""Launch: billing flags and launch sign-offs are set only from the box (scripts/tenant_admin.py), never over HTTP; turning anything
on needs Junior's recorded yes; every change is audited."""
import importlib.util
from pathlib import Path
from operator_ai import db, settings

spec = importlib.util.spec_from_file_location("tenant_admin", Path(__file__).resolve().parents[1] / "scripts" / "tenant_admin.py")
TA = importlib.util.module_from_spec(spec); spec.loader.exec_module(TA)


def test_billing_flag_on_needs_juniors_yes_and_is_audited(capsys):
    with db.use(db.DB): db.init()
    assert TA.main(["billing-flag", "auto_refill_enabled", "on"]) == 2 and "refused" in capsys.readouterr().out
    assert TA.main(["billing-flag", "not_a_flag", "on", "--juniors-yes", "chat 11 Nov 10:00"]) == 2
    assert TA.main(["billing-flag", "auto_refill_enabled", "on", "--juniors-yes", "chat 11 Nov 10:00"]) == 0
    with db.use(db.DB):
        assert settings.get("auto_refill_enabled") is True
        assert db.q("SELECT 1 FROM audit WHERE action='billing_flag_on' AND target='setting:auto_refill_enabled'", one=True)
    assert TA.main(["billing-flag", "auto_refill_enabled", "off"]) == 0   # off never needs anything
    with db.use(db.DB): assert settings.get("auto_refill_enabled") is False


def test_signoff_needs_a_note_and_a_yes():
    with db.use(db.DB): db.init()
    assert TA.main(["signoff", "legal_reviewed_at", "Smith & Co solicitors, letter 12 Nov"]) == 2
    assert TA.main(["signoff", "legal_reviewer_note", "x", "--juniors-yes", "chat 11 Nov 10:00"]) == 2   # only *_at names
    assert TA.main(["signoff", "legal_reviewed_at", "Smith & Co solicitors, letter 12 Nov", "--juniors-yes", "email 12 Nov 09:00"]) == 0
    from operator_ai import legal
    assert legal._reviewed()["solicitor_reviewed"] is True
    with db.use(db.DB):
        settings.put("legal_reviewed_at", None, by="test"); settings.put("legal_reviewer_note", None, by="test")
    assert legal._reviewed()["solicitor_reviewed"] is False


def test_signoffs_refused_over_http():
    from fastapi.testclient import TestClient
    from tests.test_parity_v3 import client
    c = client("owner")
    r = c.post("/api/settings", json={"legal_reviewed_at": 1})
    assert r.status_code in (400, 403, 422)
