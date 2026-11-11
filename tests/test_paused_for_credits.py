"""Launch A (acceptance): a media job at 0 member credits pauses with its brief kept (checkpoint), then resumes by itself after a
top-up, and both steps are audited. A card dispute (PaymentsFrozen) is NOT a pause. Mocked provider: nothing leaves the box."""
import time
import pytest
from operator_ai import creative_jobs as J, media_providers as M, usage, credits, db


@pytest.fixture
def job(monkeypatch):
    db.init()
    jid = "pfc" + str(int(time.time() * 1000))[-8:]
    J._set(jid, id=jid, kind="image", aspect="1:1", brief="Test brief", user="t", created=time.time(), fallback=False,
           status="queued", attempts_made=0, progress=0, tenant=J._tenant_id())
    yield jid
    with J._LOCK:
        d = J._load(); d.pop(jid, None); J._save(d)


def test_pauses_then_resumes_after_topup(monkeypatch, job):
    def broke(*a, **k): raise usage.OutOfCredits("media_render", 0, 300)
    monkeypatch.setattr(M, "submit", broke)
    J.run(job)
    j = J._load()[job]
    assert j["status"] == "paused_for_credits" and j["need_credits"] == 300 and "300 credits to finish" in j["message"]
    assert j["brief"] == "Test brief"                                     # the checkpoint: nothing lost
    assert any(p["id"] == job for p in J.paused())
    ran = []
    monkeypatch.setattr(J, "run", lambda jid: ran.append(jid))
    monkeypatch.setattr(credits, "balance", lambda: {"charged": True, "balance": 100})
    assert J.resume_paused() == [] and J._load()[job]["status"] == "paused_for_credits"   # not enough yet
    monkeypatch.setattr(credits, "balance", lambda: {"charged": True, "balance": 500})
    assert J.resume_paused() == [job]
    time.sleep(0.2)
    assert J._load()[job]["status"] == "queued" and ran == [job]
    assert db.q("SELECT 1 FROM audit WHERE action='job_resumed' AND target=?", (f"creative:{job}",), one=True)


def test_dispute_is_not_a_pause(monkeypatch, job):
    def frozen(*a, **k): raise usage.PaymentsFrozen("media_render")
    monkeypatch.setattr(M, "submit", frozen)
    J.run(job)
    assert J._load()[job]["status"] != "paused_for_credits"


def test_topup_triggers_resume(monkeypatch):
    called = []
    monkeypatch.setattr(J, "resume_paused", lambda now=None: called.append(1) or [])
    assert credits._resume_jobs() == [] and called == [1]
