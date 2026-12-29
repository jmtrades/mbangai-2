"""DFY A2 / AG-17 (MASTER_FINAL P-06): the "Credits running low" warning reached the member's approval queue as a pending draft email
addressed to themselves. A low-balance warning in a member workspace is an in-app notice only: never an approval card. Payment and plan
notices are unchanged (reviewed drafts). CONTROLLED: no network."""
import uuid

import pytest

from operator_ai import billing_notices as N, credits, db, notifications, tenancy

PW = "correct-horse-battery-1"


@pytest.fixture
def ws(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    with db.use(db.DB): db.init()
    t = f"ag17{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "AG17 Co (TEST)", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(t):
        credits._wallet(); yield t


def test_AG17_low_balance_is_a_notice_not_an_approval_draft(ws, monkeypatch):
    seen = []
    monkeypatch.setattr(notifications, "add", lambda u, title, href, level="info", body="": seen.append(title))
    monkeypatch.setattr(credits, "cost", lambda kind, qty=1: float(qty))
    credits._v2_debit("t", 22_501)   # 30,000 -> 7,499 crosses the Free 25% mark
    assert "Credits running low" in seen
    rows = db.q("SELECT id FROM queue WHERE agent='billing' AND subject LIKE '%running low%'") or []
    assert not rows, rows


def test_AG17_payment_notices_still_queue_a_reviewed_draft(ws):
    N.notice("sca_needed", "o1", "Your card needs a quick check", "Open Billing to confirm.")
    assert db.q("SELECT id FROM queue WHERE agent='billing'")
