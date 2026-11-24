"""CORRECTIONS C-14 (E-17, E-26): /api/credits said plan_label "Free (programme)", charged true; /api/tenant/billing said plan
"Early access", charged false; /api/me currency "" while credits said gbp; the goal question's example said "$20 a day" in a GBP
workspace. Now: one label, one flag, the workspace currency on all three endpoints and in goal_question. CONTROLLED: no network."""
from operator_ai import operator_brain as B, tenancy
from tests.test_api_exec import app, owner  # noqa: F401


def test_C14_three_endpoints_agree(app):  # noqa: F811
    c, tid = owner(app)
    cr = c.get("/api/credits").json(); bi = c.get("/api/tenant/billing").json(); me = c.get("/api/me").json()
    assert bi["plan"] == cr["plan_label"], (bi, cr.get("plan_label"))
    assert bi["charged"] == cr["charged"], (bi, cr.get("charged"))
    cur = str(cr.get("currency") or "").upper()
    assert cur and me.get("currency") == cur, (me.get("currency"), cr.get("currency"))
    sym = {"GBP": "£", "USD": "$", "EUR": "€"}[cur]
    with tenancy.use(tid):
        q = B.goal_question("more clients", member=(me.get("user") or me).get("username"))
    other = {"£", "$", "€"} - {sym}
    assert sym in q and not any(o in q for o in other), q
