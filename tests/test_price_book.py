"""Billing v2 B1: versioned price book (immutable versions, audited publish), action maths incl. per-second video, the fallback
formula, outcomes, the legacy config adapter, the 4x floor check and the box-only flags. No network, no Stripe."""
import uuid
import pytest
from operator_ai import price_book as P, credits, db, settings, usage


@pytest.fixture(autouse=True)
def fresh_book(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    with db.use(db.DB): db.init()
    yield
    try: P._path().unlink()
    except OSError: pass
    P._cache["m"] = None


def _v(): return "pb-test-" + uuid.uuid4().hex[:8]


def test_video_regression_and_action_maths():
    assert P.action_credits("video_4k", 5) == 2250 and P.action_credits("video_1080p", 5) == 500
    assert P.action_credits("coach_answer") == 45 and P.action_credits("video_review", 10) == 450
    assert P.action_credits("voice_minute", 3) == 135 and P.action_credits("chat_quick", 0.5) == 6   # rounded up to whole credits
    with pytest.raises(KeyError): P.action_credits("nope")


def test_fallback_formula_never_zero_for_paid_work():
    assert P.fallback_credits(0.006) == 9 and P.fallback_credits(0.0151) == 23          # ceil(0.0151 x 9 / 0.006) = ceil(22.65)
    assert P.fallback_credits(0.0000001) == 1 and P.fallback_credits(0) == 0


def test_outcomes_maths():
    o = P.outcomes(40000)
    assert o["funnels"] == 36 and o["coaching_answers"] == 888 and o["short_videos_1080p"] == 80 and o["webinars"] == 24
    assert P.outcomes(-5)["funnels"] == 0


def test_publish_is_versioned_immutable_and_audited():
    v = _v(); d = P.draft_from_current(v, actions={**P.current()["actions"], "chat_quick": {"credits": 13, "unit": "reply"}})
    b = P.publish(d, by="owner", note="test bump")
    assert b["version"] == v and P.action_credits("chat_quick") == 13 and P.get(v)["actions"]["chat_quick"]["credits"] == 13
    with pytest.raises(ValueError, match="already exists"): P.publish(d, by="owner")
    with pytest.raises(ValueError, match="already exists"): P.publish(P.draft_from_current(P.DEFAULT_BOOK["version"]), by="owner")
    with db.use(db.DB): assert db.q("SELECT 1 FROM audit WHERE action='price_book_published' AND target=?", (v,), one=True)
    assert P.get(P.DEFAULT_BOOK["version"])["actions"]["chat_quick"]["credits"] == 12   # the old version is still readable, unchanged
    bad = P.draft_from_current(_v()); del bad["actions"]["image"]
    with pytest.raises(ValueError, match="missing image"): P.publish(bad, by="owner")


def test_free_actions_only_when_owner_configures_them():
    assert P.action_credits("report_weekly") == 70
    P.publish(P.draft_from_current(_v(), free_actions=["report_weekly"]), by="owner")
    assert P.action_credits("report_weekly") == 0


def test_legacy_config_adapter_and_locked_edits():
    c = credits.config()
    assert c["plans"]["growth"]["monthly_credits"] == 40000 and c["default_plan"] == "free" and c["price_book_version"] == P.current()["version"]
    assert c["packs"]["pack_5k"]["credits"] == 5000 and c["packs"]["pack_5k"]["price_minor"] == 6500 and c["packs"]["pack_5k"]["currency"] == "gbp"   # F-004: pounds
    assert credits.cost("video_4k", 5) == 2250 and credits.rate("coach_answer") == 45
    assert credits.cost("media_render", 1) == P.fallback_credits(0.04)                       # legacy kind outside an action: fallback
    with usage.action("image"): assert credits.cost("media_render", 1) == 0 and credits.rate("tokens") == 0   # covered by the action
    with pytest.raises(ValueError, match="price book"): credits.set_config({"plans": {"x": {"label": "X", "monthly_credits": 1}}})
    credits.set_config({"low_pct": 0.2})                                                      # non-price settings still work
    try: credits._cfg_path().unlink()
    except OSError: pass
    credits._cc["m"] = None


def test_v1_path_kept_when_forced_off(monkeypatch):
    monkeypatch.setenv("OPERATOR_BILLING_V2", "0")
    assert not P.v2_enabled() and credits.config()["plans"]["starter"]["monthly_credits"] == 5000
    monkeypatch.setenv("OPERATOR_BILLING_V2", "1")          # there is no env value that forces it ON: it falls back to the flag
    assert P.v2_enabled() == P.flag("billing_v2_enabled")


def test_flags_default_off_in_production_and_box_only(monkeypatch):
    from operator_ai import live_ops
    monkeypatch.setattr(live_ops, "production", lambda: True)
    assert not any(P.flag(f) for f in P.FLAGS)
    monkeypatch.setattr(live_ops, "production", lambda: False)
    assert P.flag("billing_v2_enabled")
    assert set(P.FLAGS) <= settings.BOX_ONLY


def test_floor_check_four_x():
    at = P.floor_check(credit_usd=P.FALLBACK_CREDIT_USD)
    assert at["below"] == [] and at["ratios"]["video_4k"] >= 4
    cheapest = P.floor_check()
    # Junior's rule (pb-2026-11-11c; metered fallback included): EVERY action sells for at least 4.5x its worst-case provider cost at the cheapest credit price.
    assert P.FLOOR_MULTIPLE == 4.5 and cheapest["below"] == [], cheapest["below"]
    bad = [k for k, r in cheapest["ratios"].items() if r is not None and r < 4.5]
    assert bad == [], {k: cheapest["ratios"][k] for k in bad}
    # The cheapest real credit price (Agency founding annual) is reported, not hidden: see docs/billing/REPORT.md decisions.
    assert cheapest["cheapest"] == "plan:agency:founding_y" and abs(cheapest["credit_usd"] - 9970 / 12 / 250000) < 1e-6


def test_publishing_a_below_floor_book_is_refused():
    d = P.draft_from_current("t-below-" + __import__("uuid").uuid4().hex[:6])
    d["actions"] = dict(d["actions"]); d["actions"]["chat_quick"] = {"credits": 6, "unit": "reply"}   # the old 2.5x price
    with pytest.raises(ValueError, match="below 4.5x"): P.publish(d, by="owner")


def test_metered_fallback_is_in_the_floor_and_readiness():
    f = P.floor_check(); assert f["ratios"]["metered_fallback"] >= 4.5 and "metered_fallback" not in f["below"]
    d = P.draft_from_current("t-fb-" + __import__("uuid").uuid4().hex[:6]); d["fallback_multiplier"] = 8   # the old 4.43x
    with pytest.raises(ValueError, match="metered_fallback"): P.publish(d, by="owner")
    from operator_ai import launch_readiness
    item = [i for i in launch_readiness.report()["items"] if i["key"] == "price_floor"][0]
    assert item["ok"] and "all clear" in item["detail"]
