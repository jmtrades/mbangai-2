"""Round on 0811935b (LOW, no item number): the move_stage card's delivery line showed the raw GoHighLevel JSON
('move_stage -> {"opportunity": {...}}'). The card now says which deal moves from which stage to which, and the applied line
says "Moved <deal> from <stage> to <stage>." On the GoHighLevel stand-in, never the real CRM."""
import pytest
from operator_ai import db
from tests import sbx_kit as K


@pytest.fixture
def env(monkeypatch, standins):
    K.sandbox_env(monkeypatch); K.real_owner(); K.connect_ghl()
    g = standins.ghl
    g.contacts.clear(); g.opps.clear()
    c = g.add_contact("MBANG-TEST Mo", "Ver", "test+mv@example.invalid", added_days_ago=3)
    g.opp = g.add_opp(c, K.SG.STG_NEW, name="MBANG-TEST Mo deal")
    yield standins


def test_move_stage_card_and_delivery_name_the_deal_and_stages(env):
    from operator_ai.adapters import ghl
    g = env.ghl
    oid = g.opp["id"] if isinstance(g.opp, dict) else g.opp
    with db.use(db.DB):
        r = ghl.propose("move_stage", {"opp_id": oid, "stage_id": K.SG.STG_BOOKED}, "sbx-owner", why="test")
        row = db.q("SELECT * FROM queue WHERE id=?", (r["queue_id"],), one=True)
        assert "Change: Move MBANG-TEST Mo deal from New Lead to Booked" in row["body"], row["body"]
        row = dict(row); row["meta"] = __import__("json").loads(row["meta"]) if isinstance(row["meta"], str) else row["meta"]
        out = ghl.apply(row)
    assert out.endswith("Moved MBANG-TEST Mo deal from New Lead to Booked."), out
    assert "{" not in out and "pipelineStageId" not in out
    assert g.opps[oid]["pipelineStageId"] == K.SG.STG_BOOKED
