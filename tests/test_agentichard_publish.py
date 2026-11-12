"""agentichard: fulfilment publish actions run once. A double tap on 'Approve & go live' publishes once, keeps one approval
record, and audits the repeat (no second notification / no second go-live)."""
from operator_ai import tenancy, sites, db, vslfunnel as V
from tests.exec_fakes import tenant, OWNER
from tests.test_vslfunnel import _offline, _preconfirmed, _build   # noqa: F401  (autouse fixtures: offline, no AI, builds pre-confirmed)

def test_vsl_double_go_live_publishes_once():
    t = tenant()
    with tenancy.use(t):
        f, _ = _build(951); slug = f["slug"]
        a = V.request_publish(slug, OWNER); url = sites._meta(slug)["published"]["url"]
        b = V.request_publish(slug, OWNER)
        assert a["live_url"] and b.get("already") is True and sites._meta(slug)["published"]["url"] == url
        rows = db.q("SELECT id, status FROM queue WHERE kind='funnel-publish' AND meta LIKE ?", (f'%"vsl_funnel": "{slug}"%',))
        assert len(rows) == 1 and rows[0]["status"] == "approved"
        assert db.q("SELECT COUNT(*) n FROM audit WHERE action='funnel_publish_repeat_ignored' AND target=?", (slug,), one=True)["n"] == 1
