"""Junior's round on 53d72055, C-1 (audit item 26): one provider error locked AI writing for about 2.5 minutes and the chat called
it a budget problem ("AI writing is paused for this workspace ... ask the workspace owner to check the AI budget").

Cause: after a failure the spend ledger holds every paid call as `supplier_unverified` until a real call succeeds again; llm turned
that into SpendBlocked, which the chat labels as the budget sentence, and the on-demand key check was rate-limited by the time of the
last check, not by the failure. Now a provider failure has its own label, and the next turn re-verifies straight away.

Real spend ledger (temp dir, tests/_spend_fixture.py, cap $1.00) and the real llm.chat / llm.stream; only httpx is faked (a loopback
stand-in for the provider), over HTTP through /api/mbang/agent/threads."""
import json

import pytest

from operator_ai import ai_ledger, config, llm
from tests import _spend_fixture as F
from tests.audit596_kit import client, turn

ASK = "Write me a short follow-up email for a lead who asked about price"
BUDGET_WORDS = ("paused for this workspace", "check the ai budget", "ai budget")


class _Resp:
    def __init__(self, code, text="Hi Sam, thanks for asking about the price. It is 75 pounds per session."):
        self.status_code, self.text, self._t = code, ("" if code == 200 else '{"error":"upstream error"}'), text
    def json(self):
        return {"choices": [{"message": {"content": self._t}}], "usage": {"prompt_tokens": 40, "completion_tokens": 20, "total_tokens": 60}}
    def raise_for_status(self): pass


class Provider:
    """What the loopback fake provider did in the tester's fm26.py: answers OK, one HTTP 500, then healthy again."""
    def __init__(self): self.calls, self.codes = [], []
    def post(self, url, json=None, headers=None, timeout=None, **kw):
        self.calls.append(json)
        code = self.codes.pop(0) if self.codes else 200
        if (json.get("response_format") or {}).get("type") == "json_object":
            return _Resp(code, '{"action": "reply", "reply": "Hi Sam, thanks for asking about the price. It is 75 pounds per session."}')
        return _Resp(code)
    def real(self): return [c for c in self.calls if c.get("max_tokens") != 1]   # not the 1-token key check


@pytest.fixture
def provider(tmp_path, monkeypatch):
    aps = [{"id": f"apr-{p}", "tenant": "*", "member": "*", "purpose": p, "provider": "xai", "model": config.LLM_MODEL,
            "max_cost_usd": 0.5, "max_total_usd": 1.0} for p in ("chat", "stream", "probe")]
    # only the ledger moves to the temp dir (F.setup would move the whole data dir and the app would rebuild its indexes there)
    led = tmp_path / "ai_ledger"; led.mkdir()
    monkeypatch.setattr(ai_ledger, "_dir", lambda: led)
    monkeypatch.setenv("OPERATOR_AI_CANDIDATE_COMMIT", F.CANDIDATE)
    monkeypatch.delenv("OPERATOR_AI_LEDGER", raising=False); monkeypatch.delenv("OPERATOR_AI_LEDGER_ACTIVATION", raising=False)
    F.write_pricing(tmp_path, monkeypatch); ai_ledger.init_ledger()
    F.write_activation(tmp_path, monkeypatch, aps, cap_usd=1.0)
    F.llm_reachable(monkeypatch)
    monkeypatch.setattr(llm, "_proxied", lambda: False); monkeypatch.setattr(llm, "_stub_on", lambda: False)
    monkeypatch.setattr(llm, "_cache_dir", lambda: None); monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    monkeypatch.setattr(llm, "BACKUP_MODEL", "")
    # the wait between key checks is made long, so the result never depends on how slow the machine is: on 53d72055 the next turn
    # inside that wait is held (the bug, whatever the clock); now a failure newer than the last check is re-checked straight away
    monkeypatch.setattr(llm, "SUPPLIER_RECHECK", 3600.0)
    saved = dict(llm._ST); llm._ST.update(last_ok=None, last_err=None, last_err_at=None, kind=None, fails=0, model_err_at=None)
    llm._sup["at"] = 0.0; llm.clear_fallback()
    from operator_ai import embeddings   # keyword search only: loading the embedding model takes minutes on a cold machine and is not under test
    def no_model(): raise RuntimeError("embedding model not loaded in this test")
    monkeypatch.setattr(embeddings, "model", no_model)
    p = Provider()
    monkeypatch.setattr(llm.httpx, "post", p.post)
    def no_stream(*a, **k): raise llm.httpx.ConnectError("stream not offered by the stand-in")   # never sent: the turn uses chat()
    monkeypatch.setattr(llm.httpx, "stream", no_stream)
    from operator_ai import jobs   # the 12 demo job workers poll the database every 0.3 s; on a slow disk they starve the turn under test
    client("owner"); jobs._stop.set()
    yield p
    jobs._stop.clear()
    llm._ST.clear(); llm._ST.update(saved); llm.clear_fallback(); llm._sup["at"] = 0.0


def _low(m): return (m["text"] + " " + json.dumps(m["meta"])).lower()


def test_provider_500_then_recovers_next_turn(provider):
    o = client("owner")
    assert ai_ledger.budget_status()["state"] == "ACTIVE", ai_ledger.budget_status()
    turn(o, "Write me a two line thank-you note for a new client")           # 1. the provider answers: a normal turn
    assert provider.real(), "control: the first turn reached the provider"
    assert ai_ledger.supplier()["verified"]
    llm._sup["at"] = llm.time.time()                                          # the key check ran a moment ago (as in a process that just started)

    provider.codes = [500] * 1                                                # 2. HTTP 500 once
    with pytest.raises(llm.LLMError): llm.chat("You write short notes.", "One line please.")
    assert not ai_ledger.supplier()["verified"]

    before = len(provider.real())                                             # 3. healthy again: the very next turn must get a real answer
    _, m = turn(o, ASK)
    low = _low(m)
    assert len(provider.real()) > before, "the next turn never reached the healthy provider: " + m["text"][:300]
    assert ai_ledger.supplier()["verified"]
    for w in BUDGET_WORDS: assert w not in low, (w, m["text"][:400])
    assert "is an outline" not in low and "re-checking" not in low, m["text"][:400]
    b = ai_ledger.budget_status()
    assert b["state"] == "ACTIVE" and b["health"] == "ok"


def test_supplier_unverified_label_not_budget(provider, monkeypatch):
    """While the provider is still failing, the hold is called what it is: a provider failure being re-checked. Never the budget."""
    # P-2 added a 1 s minimum wait after this was written, and that is the wait that applied here. Set in this test only:
    # tests/test_botfix_p2_recheck.py shares the fixture and checks that the wait grows from that minimum
    monkeypatch.setattr(llm, "SUPPLIER_RECHECK_MIN", 3600.0)
    o = client("owner")
    turn(o, "Write me a two line thank-you note for a new client")
    llm._sup["at"] = llm.time.time()
    provider.codes = [500] * 50                                               # the provider stays down, key check included
    with pytest.raises(llm.LLMError): llm.chat("You write short notes.", "One line please.")
    _, m = turn(o, ASK)
    low = _low(m)
    for w in BUDGET_WORDS: assert w not in low, (w, m["text"][:400])
    # while it stays down the re-check is not repeated on every call: one 1-token check, then at most one per SUPPLIER_RECHECK seconds
    probes = lambda: len([c for c in provider.calls if c.get("max_tokens") == 1])
    n = probes()
    for _ in range(3):
        with pytest.raises(llm.LLMError): llm.chat("You write short notes.", "One line please.")
    assert probes() == n, "a provider that stays down was re-checked on every call"

    # the ledger's hold itself: its own kind and label
    with pytest.raises(llm.SpendBlocked) as ei: llm._ledger_begin({"model": config.LLM_MODEL, "max_tokens": 50, "messages": []}, "chat")
    assert ei.value.code == "supplier_unverified"
    assert llm.error_kind(ei.value) == "provider_recheck"
    what, todo = llm.FALLBACK_WORDS["provider_recheck"]
    assert "provider failed a moment ago" in what.lower() and "re-checking" in what.lower() and "minute" in todo.lower()
    assert "budget" not in (what + todo).lower() and "paused" not in (what + todo).lower()
    assert "provider_recheck" not in llm.NON_TRANSIENT
    assert "budget" not in llm.friendly(ei.value).lower() and "spend blocked" not in llm.friendly(ei.value).lower()
    llm.clear_fallback()

    # the cap or a missing approval is still the budget sentence, and 401/402/403 keep their non-transient labels
    assert llm.error_kind(llm.SpendBlocked("over_cap", "the $1.00 cap is used up")) == "spend_blocked"
    assert llm.error_kind(llm.SpendBlocked("no_approval", "no approval binds chat calls")) == "spend_blocked"
    assert llm.error_kind(llm.LLMError("HTTP 401: bad key")) == "auth" and llm.error_kind(llm.LLMError("HTTP 402: credits")) == "credits"
    for k in ("auth", "credits", "spend_blocked"): assert k in llm.NON_TRANSIENT
