"""CLAUDE_MASTER_COMPLETE_f630ce8f NEW-02 (N12): the brain-draft approval card says exactly what approving it does. No publish / send
handler exists for these draft kinds yet, so approving marks the draft ready and makes NO delivery attempt, and no card or deliverable
text claims it "publishes or sends"."""
import json
import pytest
from operator_ai import db, mbang
from operator_ai import operator_brain as B
from operator_ai import app as A


@pytest.fixture()
def owner():
    from tests.test_v2 import client
    c = client("owner")
    B.init()
    return c


@pytest.mark.parametrize("kind", sorted(B.DRAFT_CHANGE))
def test_approving_a_brain_draft_marks_it_ready_and_sends_nothing(owner, monkeypatch, kind):
    attempts = []
    monkeypatch.setattr(A, "_delivery_fn", lambda r, _real=A._delivery_fn: (attempts.append(r["kind"]), _real(r))[1])
    from operator_ai import action_safety
    monkeypatch.setattr(action_safety, "safe_deliver", lambda *a, **k: pytest.fail("a delivery was attempted for a brain draft"))
    j = {"member": "owner", "domain": "funnel", "id": 990001}
    did, qid = B._make_draft(j, f"page:Variant {kind}", {"kind": kind}, "I'm drafting a new version (judgement, not from a lesson).")
    q = db.q("SELECT * FROM queue WHERE id=?", (qid,), one=True)
    d = mbang.deliverable(did)
    for txt in (q["body"] if "body" in q.keys() else "", q["title"] if "title" in q.keys() else "", json.dumps(dict(q), default=str), d["markdown"]):
        assert "publishes or sends" not in txt and "publish or send it" not in txt, txt
    assert B.DRAFT_APPROVE_NOTE in json.dumps(dict(q), default=str) and B.DRAFT_APPROVE_NOTE in d["markdown"]
    # CORRECTIONS_d108d5db item 1: the card title must not say "publish"; no queue field may say publish or send (nothing goes out)
    assert q["subject"] == f"Draft {kind} ready: Variant {kind}", q["subject"]
    import re as _re
    for col in q.keys():
        v = q[col]
        if isinstance(v, str):
            assert not _re.search(r"publish|\bsend|\bsent\b", v, _re.I), (col, v)
    r = owner.post(f"/api/queue/{qid}/decide", json={"decision": "approved"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["status"] == "approved" and out["delivery"] == B.DRAFT_APPROVED and out["delivery_ok"] is True, out
    assert "NOT SENT" not in out["delivery"]


def test_the_real_builder_card_ad_pack_says_nothing_about_publishing_or_sending(owner, monkeypatch):
    """CLAUDE_WIRING_TEST_ACCOUNTS 2.1: every brain-draft enqueue path, not only the fallback brief. An ads "creative" draft is built by
    ad_pack.save (LB-08); its card is checked field by field and approving it makes no delivery attempt."""
    import re as _re
    from operator_ai import ad_pack, action_safety
    def fake_save(u):
        did = mbang.save(u["username"], "ad_pack", "Ad pack", "test", "# Ad pack. Three paused ad sets.", [], {}, None, False)
        return {"deliverable_id": did}
    monkeypatch.setattr(ad_pack, "save", fake_save)
    monkeypatch.setattr(action_safety, "safe_deliver", lambda *a, **k: pytest.fail("a delivery was attempted for a brain draft"))
    did, qid = B._make_draft({"member": "owner", "domain": "ads", "id": 990002}, "ad:Hook B", {"kind": "creative"}, "I'm drafting a new creative.")
    q = db.q("SELECT * FROM queue WHERE id=?", (qid,), one=True)
    assert q["kind"] == "brain-draft" and q["subject"] == "Ad pack ready: Hook B", dict(q)
    assert json.loads(q["meta"])["brain"]["builder"] == "ad_pack"
    for col in q.keys():
        if isinstance(q[col], str): assert not _re.search(r"publish|\bsend|\bsent\b", q[col], _re.I), (col, q[col])
    out = owner.post(f"/api/queue/{qid}/decide", json={"decision": "approved"}).json()
    assert out["delivery"] == B.DRAFT_APPROVED and out["delivery_ok"] is True, out


def test_every_brain_draft_enqueue_goes_through_make_draft():
    """Residual grep (2.1): the only places that enqueue a brain-draft card are the two branches of _make_draft."""
    import pathlib, re as _re
    root = pathlib.Path(__file__).resolve().parents[1] / "operator_ai"
    hits = []
    for f in root.rglob("*.py"):
        for i, line in enumerate(f.read_text(encoding="utf-8", errors="ignore").splitlines()):
            if _re.search(r"enqueue\([^)]*[\"']brain-draft[\"']", line): hits.append((f.name, i))
    assert [h[0] for h in hits] == ["operator_brain.py", "operator_brain.py"], hits
