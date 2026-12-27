"""Bot fix on 0811935b, P-2 (C-1 recovery): after one provider error the in-turn key check also failed (the provider was still down
that second), and then every turn for the next 30 s was held with "re-checking" although the provider was healthy again (tester: the
fake provider's call count stayed flat until a 35 s wait). Now the wait between key checks starts at 1 s and doubles per failed check.
Same real ledger (cap $1.00) and loopback provider stand-in as tests/test_fix53_c01_provider_recovery.py."""
import time

import pytest

from operator_ai import ai_ledger, llm
from tests.audit596_kit import client, turn
from tests.test_fix53_c01_provider_recovery import ASK, BUDGET_WORDS, _low, provider  # noqa: F401  (fixture)


def _age(seconds):
    """Pretend `seconds` have passed since the last key check and the last failure (both move together)."""
    llm._sup["at"] -= seconds
    with llm._stl:
        for k in ("last_err_at", "model_err_at"):
            if llm._ST.get(k): llm._ST[k] -= seconds


def test_turn_two_seconds_after_a_failed_recheck_reaches_the_provider(provider):
    o = client("owner")
    turn(o, "Write me a two line thank-you note for a new client")
    assert ai_ledger.supplier()["verified"]
    llm._sup["at"] = llm.time.time()
    provider.codes = [500, 500]                                   # the call fails, and so does the key check right after it
    with pytest.raises(llm.LLMError): llm.chat("You write short notes.", "One line please.")
    with pytest.raises((llm.LLMError, llm.SpendBlocked)): llm.chat("You write short notes.", "One line please.")
    assert not ai_ledger.supplier()["verified"] and not provider.codes
    _age(2.0)                                                     # 2 s later the provider is healthy
    before = len(provider.real())
    _, m = turn(o, ASK)
    low = _low(m)
    assert len(provider.real()) > before, "a healthy provider was skipped for 30 s after one failed re-check: " + m["text"][:300]
    assert ai_ledger.supplier()["verified"] and "re-checking" not in low
    for w in BUDGET_WORDS: assert w not in low
    assert ai_ledger.budget_status()["state"] == "ACTIVE"


class _StillClock:
    """llm's clock, standing still: only _age() moves time on. On a slow machine more than the first 1 s wait passed between two calls that
    are meant to be back to back, and the second one rightly checked again."""
    def __init__(self): self.now = time.time()
    def time(self): return self.now
    def __getattr__(self, name): return getattr(time, name)


def test_backoff_doubles_while_the_provider_stays_down(provider, monkeypatch):
    client("owner")
    monkeypatch.setattr(llm, "time", _StillClock())
    llm._sup.update(at=llm.time.time(), fails=0)
    provider.codes = [500] * 50
    probes = lambda: len([c for c in provider.calls if c.get("max_tokens") == 1])
    with pytest.raises(llm.LLMError): llm.chat("You write short notes.", "One line please.")
    waits = []
    for _ in range(4):
        n = probes()
        with pytest.raises((llm.LLMError, llm.SpendBlocked)): llm.chat("You write short notes.", "One line please.")
        with pytest.raises((llm.LLMError, llm.SpendBlocked)): llm.chat("You write short notes.", "One line please.")
        assert probes() - n <= 1, "re-checked on every call"     # back-to-back calls share one check
        waits.append(llm._recheck_wait()); _age(waits[-1] + 0.01)
    assert waits == sorted(waits) and waits[-1] > waits[0], waits
    assert llm._recheck_wait() <= llm.SUPPLIER_RECHECK
