from unittest.mock import Mock
import pytest
from operator_ai import llm, tenancy, runtime
from operator_ai.agents import onboarding, ads_ops


class Trace:
    def __init__(self, *a, **k):
        self.id = 1
        self.llm_used = []

    def plan(self, labels):
        self.labels = labels

    def tool(self, name, args, fn, plan_idx=None, summarize=None):
        return fn()

    def finish(self, output):
        return output


@pytest.mark.parametrize("online", [False, True])
def test_no_brief(monkeypatch, online):
    ad = Mock(account_id="DEMO")
    ad.name = "DEMO"
    ad.list_objects.return_value = ad.insights.return_value = []
    monkeypatch.setattr(ads_ops.ads_mod, "get_adapter", lambda account: ad)
    monkeypatch.setattr(ads_ops, "Run", Trace)
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    monkeypatch.setattr(runtime, "replay", lambda *a: None)
    monkeypatch.setattr(ads_ops.retrieval, "recall", lambda *a, **kw: [])
    monkeypatch.setattr(ads_ops.external, "snippets", lambda *a: [])
    monkeypatch.setattr(ads_ops.tools, "persona", lambda *a: "")
    def reply(*a, **kw):
        if not online:
            raise llm.LLMError("offline")
        return {"creatives": [{"name": "DEMO unrelated"}]}, None
    monkeypatch.setattr(llm, "chat", reply)
    output = ads_ops.run(brief=None)
    assert not output["creatives"] and "offer" in output["diagnosis"].lower()


def test_gap_trace(monkeypatch):
    class End(Exception):
        pass

    class Gaps(Trace):
        def tool(self, name, args, fn, plan_idx=None, summarize=None):
            if plan_idx == 2:
                summary = summarize([{"ref": "E1", "title": "DEMO private title"}])
                assert "DEMO private" not in str(summary)
                assert "lesson" not in (name + self.labels[2]).lower()
                raise End
            return 1 if plan_idx == 0 else ["sales"]

    monkeypatch.setattr(onboarding, "Run", Gaps)
    with pytest.raises(End):
        onboarding.run({"name": "DEMO Student"})
