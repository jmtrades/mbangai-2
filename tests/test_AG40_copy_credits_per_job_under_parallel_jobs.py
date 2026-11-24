"""LAUNCH_MASTER P0-04 / AG-40: creative_jobs._run_inhouse itemised "N credits were used to write the copy" from the workspace balance
drop, so a parallel job's spend was counted too. The copy write has its own charge box; the itemised figure is only this job's row.
DEMO client workspace; no network, no AI."""
import uuid

import pytest

from operator_ai import creative_jobs, credits, db, price_book, tenancy

PW = "correct-horse-battery-1"


@pytest.fixture
def ws(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    with db.use(db.DB): db.init()
    t = f"ag40{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "QA TEST Copy", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(t):
        assert price_book.v2_enabled() and credits._charged()
        credits.set_plan("growth"); credits._wallet()
        yield t


def test_AG40_copy_credits_per_job_under_parallel_jobs(ws, monkeypatch):
    def write(j):   # while this job writes its copy, another job in the workspace spends 300 credits
        credits.charge_action("media_render", 5, "QA TEST another job's render")
        return {"headline": "QA TEST headline", "body": "b", "cta": "c"}
    monkeypatch.setattr(creative_jobs, "_copy_for", write)
    copy, cr = creative_jobs._copy_charged({"kind": "image", "user": "boss"}, "qa-job-1")
    assert copy["headline"] == "QA TEST headline"
    assert cr == 0, f"the other job's 300 credits were itemised as this job's copy cost: {cr}"
