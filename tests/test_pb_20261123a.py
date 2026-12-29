"""MASTER_FINAL PART 4 (pricing), group 4a: the draft price book pb-2026-11-23a and the margin guard.

P-01 test_pb_20261123a_validates: the draft passes validate() and floor_check() (>= 4.5x), and carries the section 4.2 / 4.3 changes.
P-11 test_pricing_margin_positive: the section 4.5 worst-case table is computed from the book (assumptions in the book as
margin_assumptions) and every plan, billing period and pack row is positive. CONTROLLED: pure functions, no network, no AI."""
import copy

import pytest

from operator_ai import price_book as pb


def test_pb_20261123a_validates():
    historical = pb.get("pb-2026-11-11c")
    d = pb.PRICE_BOOK_DRAFT_20261123
    assert d["version"] == "pb-2026-11-23a"
    assert pb.validate(copy.deepcopy(d)) is True
    fc = pb.floor_check(book=d)
    assert fc["below"] == [] and min(fc["ratios"].values()) >= pb.FLOOR_MULTIPLE
    # section 4.2 / 4.3 changes, nothing else moved
    assert d["free"]["open_signup_monthly"] == 1500 and d["free"]["monthly_credits"] == 500 and d["free"]["welcome_credits"] == 2000
    assert d["plan_features"]["free"]["live_funnels"] == 2
    assert d["low_balance_pcts"] == [30, 10]
    assert d["included_actions"]["free"] == {"coach_answer": 150, "chat_quick": 300}
    for p in ("starter", "growth", "scale", "agency"): assert d["included_actions"][p] == {"coach_answer": 300, "chat_quick": 600}
    assert d["actions"] == historical["actions"] and d["plans"] == historical["plans"] and d["packs"] == historical["packs"]
    # the default book is untouched (old ledger rows keep resolving to their version)
    assert historical["version"] == "pb-2026-11-11c" and historical["low_balance_pcts"] == [25, 10]
    assert "included_actions" not in historical


def test_draft_is_not_published_by_code():
    """Section 4.7: Claude ships the draft; Junior or the verifier publishes it from the owner screen."""
    assert pb.current()["version"] != "pb-2026-11-23a"


def test_pricing_margin_positive():
    d = pb.PRICE_BOOK_DRAFT_20261123
    m = pb.margin_table(d)
    a = d["margin_assumptions"]
    assert a["stripe_pct"] == 2.9 and a["stripe_fixed_usd"] == 0.30 and a["autopilot_usd_per_member"] == 1.08
    assert m["worst_credit_usd"] == pytest.approx(0.000727, abs=1e-6)
    rows = {r["key"]: r for r in m["rows"]}
    # every plan x billing period and every pack (list and member price) is in the table
    for p in ("starter", "growth", "scale", "agency"):
        for b in ("m", "y", "founding_m", "founding_y"): assert f"plan:{p}:{b}" in rows
    for k in d["packs"]:
        for w in ("list", "member"): assert f"pack:{k}:{w}" in rows
    assert all(r["margin_usd"] > 0 for r in m["rows"]), [r for r in m["rows"] if r["margin_usd"] <= 0]
    # spot checks against the section 4.5 table (cents)
    assert rows["plan:starter:m"]["margin_usd"] == pytest.approx(42.11, abs=0.02)
    assert rows["plan:starter:founding_y"]["margin_usd"] == pytest.approx(14.33, abs=0.02)
    assert rows["plan:agency:m"]["margin_usd"] == pytest.approx(820.60, abs=0.05)
    assert rows["pack:pack_1k:list"]["margin_usd"] == pytest.approx(11.98, abs=0.02)
    assert m["lowest_plan"]["key"] == "plan:starter:founding_y"   # 4.5: lowest plan row, $14.33/month
    assert m["lowest"]["key"] == "pack:pack_1k:member" and m["lowest"]["margin_usd"] == pytest.approx(10.04, abs=0.02)   # per sale
    assert pb.floor_check(book=d)["below"] == []


def test_margin_guard_fails_a_losing_book():
    """The guard is real: a book that sells below cost shows a non-positive row."""
    d = copy.deepcopy(pb.PRICE_BOOK_DRAFT_20261123)
    d["plans"]["starter"]["monthly_credits"] = 200000
    assert any(r["margin_usd"] <= 0 for r in pb.margin_table(d)["rows"])
