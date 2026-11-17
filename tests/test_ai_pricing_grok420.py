"""17 Nov (Junior): grok-4.20 non-reasoning / reasoning list prices, verified from docs.x.ai on 16 Nov 2026."""
import json
from pathlib import Path
from operator_ai import ai_ledger

P = json.loads((Path(ai_ledger.__file__).with_name("ai_pricing.json")).read_text(encoding="utf-8"))

def test_both_grok_420_models_are_verified_with_the_published_prices():
    for m in ("grok-4.20-0309-non-reasoning", "grok-4.20-0309-reasoning"):
        r = P["models"][m]
        assert (r["prompt"], r["cached_prompt"], r["completion"]) == (0.00125, 0.0002, 0.0025)
        lc = r["long_context"]
        assert (lc["threshold_prompt_tokens"], lc["prompt"], lc["cached_prompt"], lc["completion"]) == (200000, 0.0025, 0.0004, 0.005)
        assert r["batch_discount_pct"] == 20 and "input tokens" in r["image_input"]
        v = r["verification"]
        assert v["verified"] is True and "docs.x.ai" in v["source"] and v["verified_at"] == "2026-11-16"
        assert ai_ledger.price_problem(m) is None

def test_estimate_switches_to_the_long_context_rate_at_200k():
    m = "grok-4.20-0309-non-reasoning"
    assert ai_ledger.estimate(m, 1_000_000 // 10, 10_000) == ai_ledger._usd(ai_ledger._dx("0.125") + ai_ledger._dx("0.025"))
    assert ai_ledger.estimate(m, 200_000, 10_000) == ai_ledger._usd(ai_ledger._dx("0.5") + ai_ledger._dx("0.05"))
