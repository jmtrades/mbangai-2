"""CLAUDE_JUNIOR_ITEMS_d108d5db JI-05 (NJ-AP-10): the Autopilot rules the training doesn't cover are DATA with a proposed default
(operator_ai/judgement_defaults.py), read through one accessor (judgement.get -> value, source, who changed it, when). The workspace owner
can edit them within bounds ("Autopilot rules not covered by the training"); locked rows are hard limits; every change is audited.
These are the defaults pending Junior's approval, not approved values."""
import pytest
from operator_ai import db, judgement, operator_brain as B
from tests.test_v2 import client

DEFAULTS = {
    "vsl.j.thresholds": {"play_rate_min": 50, "avg_watch_min": 25},
    "funnel.j.min_sample": {"visitors": 100, "low_optin_visitors": 200, "low_optin_below_pct": 2},
    "outreach.j.call_script_human": {"on": True},
    "outreach.j.dm_caps": {"instagram": 30, "facebook": 30, "linkedin": 20, "x": 20, "new_account_days": 30, "new_account_factor": 0.5, "stop_on_warning": True},
    "email.j.stop_rates": {"spam_pct": 0.1, "bounce_pct": 5},
    "sms.j.quiet_hours": {"start": "21:00", "end": "08:00"},
    "crm.j.idempotent_tags": {"on": True},
    "crm.j.no_delete": {"on": True},
    "crm.j.stages": {"stages": ["New", "Contacted", "Booked", "Showed", "Offer made", "Won/Lost"], "tags": ["warm", "lukewarm", "cold"], "map_existing": True},
    "crm.j.stale_7d": {"days": 7},
    "acct.j.daily_checkin": {"time": "08:30", "days": "weekdays"},
    "acct.j.member_owns": {"on": True},
    "acct.j.miss_twice": {"misses": 2},
    "acct.j.streak": {"on": True},
    "ap.j.budget_readback_tolerance": {"pct": 20},
    "ap.j.max_step_default": {"pct": 20},
    "ap.j.pause_standing": {"on": True},
    "ap.j.retry": {"retries": 3, "backoff": True, "only": "5xx/429"},
    "ap.j.spike": {"x": 1.5},
    "ads.g.spend_no_conv_rule": {"x_target_cpa": 1.5, "conversions": 0},
}
LOCKED = {"outreach.j.call_script_human", "crm.j.idempotent_tags", "crm.j.no_delete", "acct.j.member_owns"}


@pytest.fixture
def owner():
    c = client("owner"); judgement.reset_all("test"); return c


def test_all_20_rows_are_present_with_the_proposed_defaults(owner):
    rows = {r["id"]: r for r in owner.get("/api/owner/judgement").json()["rows"]}
    assert set(rows) == set(DEFAULTS) and len(rows) == 20
    for rid, v in DEFAULTS.items():
        assert rows[rid]["value"] == v, rid
        assert rows[rid]["source"] == "default" and rows[rid]["wording"] and rid not in rows[rid]["wording"], rid
        assert rows[rid]["locked"] == (rid in LOCKED), rid
    g = judgement.get("ap.j.spike")
    assert g["value"] == {"x": 1.5} and g["source"] == "default" and g["changed_by"] is None and g["changed_at"] is None


def test_owner_edit_within_bounds_persists_is_audited_and_changes_the_brains_decision(owner):
    assert B.is_spike(16.0, 10.0) is True                                   # 1.6x a 10/day budget is a spike at the 1.5x default
    r = owner.post("/api/owner/judgement/ap.j.spike", json={"value": {"x": 2.0}})
    assert r.status_code == 200, r.text
    g = judgement.get("ap.j.spike")
    assert g["value"] == {"x": 2.0} and g["source"] == "owner" and g["changed_by"] and g["changed_at"]
    assert B.is_spike(16.0, 10.0) is False                                  # the owner's 2.0x no longer raises the alarm at 1.6x
    assert db.q("SELECT 1 FROM audit WHERE action='judgement_changed' AND target='ap.j.spike'", one=True)


def test_out_of_bounds_edits_are_422(owner):
    for rid, v in (("ap.j.max_step_default", {"pct": 35}), ("ap.j.max_step_default", {"pct": 5}), ("ap.j.spike", {"x": 3.5}),
                   ("ap.j.budget_readback_tolerance", {"pct": 60}), ("sms.j.quiet_hours", {"start": "23:00", "end": "05:00"}),
                   ("outreach.j.dm_caps", {"instagram": 150}), ("email.j.stop_rates", {"spam_pct": 2}), ("email.j.stop_rates", {"bounce_pct": 0.5}),
                   ("sms.j.quiet_hours", {"start": "nine"})):
        r = owner.post(f"/api/owner/judgement/{rid}", json={"value": v})
        assert r.status_code == 422, (rid, v, r.status_code, r.text)
    assert judgement.get("ap.j.max_step_default")["value"] == {"pct": 20}


def test_locked_rows_refuse_edits_with_403(owner):
    for rid in LOCKED:
        r = owner.post(f"/api/owner/judgement/{rid}", json={"value": {"on": False}})
        assert r.status_code == 403 and "hard limit" in r.json()["detail"], (rid, r.text)


def test_non_owner_gets_403():
    c = client("setter")
    assert c.get("/api/owner/judgement").status_code == 403
    assert c.post("/api/owner/judgement/ap.j.spike", json={"value": {"x": 2.0}}).status_code == 403


def test_reset_restores_the_default(owner):
    assert owner.post("/api/owner/judgement/crm.j.stale_7d", json={"value": {"days": 10}}).status_code == 200
    assert judgement.get("crm.j.stale_7d")["value"] == {"days": 10}
    assert owner.post("/api/owner/judgement/crm.j.stale_7d/reset", json={}).status_code == 200
    g = judgement.get("crm.j.stale_7d")
    assert g["value"] == {"days": 7} and g["source"] == "default"


def test_member_bundles_show_no_rule_ids():
    import re
    from tests import test_next_da246_bundle_scan as S
    rx = re.compile("|".join(re.escape(k) for k in DEFAULTS))
    bad = {p.name: sorted(set(rx.findall(p.read_text(encoding="utf-8", errors="replace")))) for p in S._chunks()}
    assert not {k: v for k, v in bad.items() if v}, bad
