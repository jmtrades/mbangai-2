"""Billing v2 B12: the Billing view's maths (Node, web/scripts/billing.test.mjs) and its API contract: the summary shape, the opt-in
automatic top-up (exact consent text, off is immediate), the member's monthly spend cap, the CSV export, and the cancel flow being
reachable on the page. DEMO client workspace created through an invite; setup mode (no Stripe key); no network."""
import re, shutil, subprocess, uuid
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
PW = "billing-ui-password-1"


def test_billing_maths_under_node():
    node = shutil.which("node")
    if not node: pytest.skip("node isn't installed")
    r = subprocess.run([node, "--test", str(ROOT / "web/scripts/billing.test.mjs")], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]


def test_page_has_unticked_auto_refill_visible_cancel_and_no_countdowns():
    src = (ROOT / "web/src/views/Billing.tsx").read_text(encoding="utf-8")
    assert 'type="checkbox" checked={arOn}' in src and "useState(false); const [arPack" in src          # unticked until the member ticks it
    assert "Cancel plan" in src and "Yes, cancel" in src and "Keep my plan" in src and "Pause plan" in src   # one confirmation step
    code = re.sub(r"/\*[\s\S]*?\*/", "", src).lower()
    assert not any(w in code for w in ("countdown", "only left", "hurry", "expires in"))
    cp = (ROOT / "web/src/components/credits.tsx").read_text(encoding="utf-8")
    assert "useState(false)" in cp and "canConfirm(tier, ticked)" in cp


@pytest.fixture(scope="module")
def member(monkeypatch_module=None):
    import os
    os.environ.pop("OPERATOR_STRIPE_PLATFORM_SECRET_KEY", None); os.environ.pop("OPERATOR_BILLING_V2", None)
    from operator_ai.app import app
    from operator_ai import buyer
    code = buyer.new_invite("billing-ui test", 7, "test"); buyer._RL.clear()
    c = TestClient(app); c.__enter__()
    user = f"bui{uuid.uuid4().hex[:6]}"
    r = c.post("/api/signup", json={"invite": code, "business": "Billing UI Co (TEST)", "display": "Bui", "username": user, "password": PW,
                                    "accept_terms": True})
    assert r.status_code == 200, r.text
    yield c


def test_summary_contract(member):
    j = member.get("/api/credits/billing").json()
    assert j["charged"] and "payments" not in j and "paid_open" in j   # F-004
    for k in ("balance", "lots", "plans", "actions", "packs_book", "auto_refill", "spend_cap_minor", "spent_this_month_minor", "upgrade_hint",
              "paused_jobs", "roi", "state"):
        assert k in j, k
    ids = {p["id"] for p in j["plans"]}
    assert ids.isdisjoint({"starter", "growth", "scale", "agency"})   # retired £79 plans must not be offered to members
    assert "membership" in ids or j.get("membership")
    assert "starter" not in ids
    assert j["lots"] and j["lots"][0]["source"] == "allowance"


def test_auto_refill_needs_the_exact_consent_and_turns_off_at_once(member):
    c = member.get("/api/credits/auto-refill/consent?pack=pack_1k").json()
    assert c["text"].startswith("Top up automatically: when my balance drops below 1,000 credits") and c["cap"] == 3
    assert member.post("/api/credits/auto-refill", json={"enabled": True, "pack": "pack_1k", "consent_text": "yes"}).status_code == 409
    r = member.post("/api/credits/auto-refill", json={"enabled": True, "pack": "pack_1k", "consent_text": c["text"]})
    assert r.status_code == 200 and r.json()["enabled"] == 1
    assert member.get("/api/credits/billing").json()["auto_refill"]["enabled"] == 1
    assert member.post("/api/credits/auto-refill", json={"enabled": False}).json()["enabled"] == 0


def test_spend_cap_blocks_top_ups_above_it(member):
    assert member.post("/api/credits/spend-cap", json={"monthly_cap_minor": 1000}).status_code == 200
    r = member.post("/api/credits/topup", json={"pack": "pack_1k"})                      # $19 > $10 cap
    assert r.status_code == 400 and "spend cap" in r.json()["detail"]
    assert member.post("/api/credits/spend-cap", json={"monthly_cap_minor": 0}).json()["monthly_spend_cap_minor"] is None
    assert member.post("/api/credits/topup", json={"pack": "pack_1k"}).status_code == 200


def test_history_csv(member):
    r = member.get("/api/credits/history.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv") and r.text.startswith("date_utc,what,credits,action,detail")


def test_billing_page_does_not_advertise_retired_starter_prices():
    src = (ROOT / "web/src/views/Billing.tsx").read_text(encoding="utf-8")
    assert "d.membership" in src and 'data-testid="membership"' in src
    assert "£79" not in src and "Starter" not in src
