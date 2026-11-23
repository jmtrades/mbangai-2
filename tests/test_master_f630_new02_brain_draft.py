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
