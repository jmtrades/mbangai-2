"""A ledger hold really denies spending, keeps the authoritative history, and leaves the $40 total (with the $15 smoke slice inside it) alone.
Temp ledger with test-verified prices; no provider is called."""
import pytest
from operator_ai import ai_ledger as L
from tests import _spend_fixture as F


@pytest.fixture
def ready(tmp_path, monkeypatch):
    F.setup(tmp_path, monkeypatch, activate=True); F.verified_supplier(monkeypatch)
    assert not L.hold_state()["active"]


def _reserve(): return L.reserve("chat", 1.0, tenant="t", member="m")


def test_hold_denies_a_new_reservation_and_says_why(ready):
    assert _reserve()
    L.hold("DEMO incident")
    with pytest.raises(L.LedgerHeld) as e: _reserve()
    assert e.value.code == "on_hold" and "DEMO incident" in str(e.value.reason if hasattr(e.value, "reason") else e.value)
    with pytest.raises(L.LedgerHeld): L.check(1.0, "chat", tenant="t", member="m")
    assert "on hold" in (L.block_reason(purpose="chat", tenant="t", member="m") or "")
    s = L.budget_status(); assert s["state"] == "HELD" and s["hold"] is True and "DEMO incident" in s["reason"]


def test_hold_beats_a_valid_activation_and_every_purpose(ready):
    L.hold("DEMO stop")
    for purpose in ("chat", "smoke-test", "eval"):
        with pytest.raises(L.LedgerHeld) as e: L.reserve(purpose, 0.01, tenant="t", member="m")
        assert e.value.code == "on_hold"


def test_a_call_already_in_flight_still_settles_during_a_hold(ready):
    rid = _reserve(); L.hold("DEMO mid-call")
    L.commit(rid, 0.5, {"prompt_tokens": 1, "completion_tokens": 1})
    s = L.summary(); assert s["committed_usd"] == 0.5 and s["open"] == []


def test_release_needs_a_person_and_a_reason_then_spend_resumes(ready):
    L.hold("DEMO one")
    for by, why in (("", "ok"), ("sam", ""), (None, None)):
        with pytest.raises(L.LedgerError): L.release_hold(why, by)
    with pytest.raises(L.LedgerHeld): _reserve()              # a refused release changes nothing
    L.release_hold("DEMO cleared", "sam")
    assert not L.hold_state()["active"] and _reserve()
    with pytest.raises(L.LedgerError): L.release_hold("nothing to release", "sam")
    L.hold("DEMO two")                                          # the latest entry decides, so a second hold holds again
    with pytest.raises(L.LedgerHeld): _reserve()


def test_history_and_caps_are_untouched(ready):
    rid = _reserve(); L.commit(rid, 2.0, {"prompt_tokens": 1, "completion_tokens": 1})
    before = L.summary(); ident = L.identity(); entries = len(L._read_entries())
    L.hold("DEMO audit"); L.release_hold("DEMO done", "sam")
    after = L.summary()
    assert L.verify()["ok"] and L.identity() == ident and len(L._read_entries()) == entries + 2
    assert [e["op"] for e in L._read_entries()][-2:] == ["hold", "hold"] and L._read_entries()[-1]["by"] == "sam"
    for k in ("committed_usd", "reserved_usd", "unknown_usd", "total_cap_usd", "smoke_cap_usd", "smoke_included_in_total", "remaining_usd"): assert after[k] == before[k], k
    assert L.TOTAL_CAP_USD == 40.00 and L.SMOKE_CAP_USD == 15.00 and after["smoke_included_in_total"] is True


def test_hold_survives_a_restart_because_it_lives_in_the_chain(ready):
    L.hold("DEMO persists")
    assert L.hold_state() == {"active": True, "reason": "DEMO persists", "at": L.hold_state()["at"]}
    # nothing in memory: a second read replays the file
    assert [e for e in L._read_entries() if e["op"] == "hold"][-1]["reason"] == "DEMO persists"


def test_cli_release(ready, capsys):
    L._cli(["hold", "DEMO cli"]); L._cli(["release-hold", "DEMO ok", "--by", "sam"])
    assert not L.hold_state()["active"]
    with pytest.raises(SystemExit): L._cli(["release-hold", "no name"])   # --by is required
