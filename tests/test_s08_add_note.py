"""S8 [HIGH] (sandbox wiring run, 1 Dec 2026): approving a "GHL add note" card always failed.

At 596beae5 ACTIONS["add_note"] passed contact_id while LiveGHL.add_note / MockGHL.add_note took `cid`: the owner saw "NOT SENT:
something went wrong" and no request was made (TypeError: add_note() got an unexpected keyword argument 'contact_id')."""
import inspect
import pytest
from operator_ai import db
from tests import sbx_kit as K


@pytest.fixture
def env(monkeypatch, standins):
    K.sandbox_env(monkeypatch); K.real_owner(); K.connect_ghl()
    yield standins


def test_ghl_actions_match_adapter_signatures():
    from operator_ai.adapters import ghl
    for cls in (ghl.MockGHL, ghl.LiveGHL):
        for action, names in ghl.ACTIONS.items():
            params = inspect.signature(getattr(cls, action)).parameters
            assert all(n in params for n in names), (cls.__name__, action, names, list(params))
    assert ghl.self_check() is True                       # the same check runs at import (startup), so a mismatch never reaches a tap
    saved = ghl.ACTIONS["add_note"]
    try:
        ghl.ACTIONS["add_note"] = ("cid_that_does_not_exist", "body")
        with pytest.raises(RuntimeError, match="add_note"): ghl.self_check()
    finally: ghl.ACTIONS["add_note"] = saved


def test_add_note_card_applies(env):
    from operator_ai.adapters import ghl
    g = env.ghl; o = K.real_owner()
    with db.use(db.DB):
        r = ghl.propose("add_note", {"contact_id": g.jane, "body": "MBANG-TEST note from the card"}, "sbx-owner")
    assert g.sent("POST", "/notes") == []                                       # nothing before the tap
    d = o.post(f"/api/queue/{r['queue_id']}/decide", json={"decision": "approved"}); assert d.status_code == 200, d.text
    sent = g.bodies("POST", f"/contacts/{g.jane}/notes")
    assert sent == [{"body": "MBANG-TEST note from the card"}], (sent, d.text)
    assert [n["body"] for n in g.notes[g.jane]] == ["MBANG-TEST note from the card"]     # readback: the note is on the contact
    with db.use(db.DB):
        assert not db.q("SELECT 1 FROM audit WHERE action='delivery_failed' AND detail LIKE '%add_note%'")
