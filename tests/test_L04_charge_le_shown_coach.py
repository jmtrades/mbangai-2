"""LAUNCH_TODAY L-04, the coach half of tests/test_L04_charge_le_shown.py::test_L04_charge_le_shown (see the note there): 2,000 generated
token counts through the coach charge box; the ledger row is never above the published 'a coach answer uses up to N'.
Its own file so each half finishes inside the gate's time for one file. CONTROLLED: a member workspace, no network, no AI."""
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_edge_cases import boss  # noqa: F401
from tests.test_L04_charge_le_shown import _ttl, charges_never_above_shown  # noqa: F401


def test_L04_charge_le_shown_coach(app, boss):
    charges_never_above_shown(app, "coach", "coach_answer", 405)
