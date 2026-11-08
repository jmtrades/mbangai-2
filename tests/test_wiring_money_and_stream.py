"""Wiring pass: money display works in exact decimals, and a turn's own clean-ups run before text is shown, never after. Offline, no AI."""
from decimal import Decimal
from operator_ai import advice_math as AM, agent, scaling_plan as SP


def test_money_display_is_exact_decimal():
    assert AM.money(1.005) == "£1.00"        # half-even on the exact value 1.005 (binary float formatting also gave 1.00 only by accident of its expansion)
    assert AM.money(1.015) == "£1.02"        # exact 1.015 rounds half-even to 1.02; the binary value would have printed 1.01
    assert AM.money(Decimal("1234.5")) == "£1,234" and AM.money(2500) == "£2,500" and AM.money(None) == "unknown"
    assert AM.money(float("nan")) == "unknown" and AM.money(float("inf")) == "unknown"   # never prints nan or inf as an amount
    assert AM.pct_change(10, 15)["points"] == 5 and AM.pct_change(10, 15)["relative_pct"] == 50
    assert AM.pct_change(0.1 + 0.2, 0.6)["points"] == 0.3   # no 0.30000000000000004


def test_percentages_in_advice_are_not_truncated_by_binary_error():
    b = AM.ad_budget({"price": 1000.0, "margin": 0.29, "close": 0.07, "units": 3, "horizon": 90, "currency": "£"})
    assert "29% margin" in b["why_ceiling"]     # int(0.29 * 100) on floats gave 28
    assert "7% close rate" in b["book_note"]    # int(0.07 * 100) on floats gave 7, int(0.57 * 100) gave 56: exact either way now


def test_scaling_plan_stays_exact_and_keeps_its_json_types():
    p = SP.compute({"revenue": "10000.10", "price": "3000", "goal": "30000.30", "calls": 20, "show": 60, "close": 25})
    assert p["status"] == "ok" and p["gap"] == 20000 and isinstance(p["gap"], int)
    assert isinstance(p["sales_now"], float) and isinstance(p["calls_needed_exact"], float)
    assert isinstance(p["scenarios"][0]["revenue_projected"], int)
    assert p["scenarios"][0]["revenue_projected"] == 10000   # today's rates held reproduces today's revenue exactly, no drift
    huge = SP.compute({"revenue": 10 ** 30, "price": 10 ** 3, "goal": 2 * 10 ** 30, "calls": 20, "show": 60, "close": 25})   # room for any figure validate() accepts
    assert huge["status"] in ("ok", "invalid")


class _T:
    """A turn stand-in with the real Turn streaming and a recorder for what reached the screen."""
    def __init__(self):
        self.text = ""; self.events = []; self.user = {"username": "m"}; self.user_text = "q"; self.tid = None; self.halt = False
    def emit(self, ev, save=True):
        self.events.append(ev)
        if ev.get("t") == "delta": self.text += ev["text"]
    def persist(self): pass
    def constraints(self): return None
    def _prior(self): return ""
    guard = agent.Turn.guard; _put = agent.Turn._put; say = agent.Turn.say; stream = agent.Turn.stream


def test_a_post_hook_may_drop_a_whole_segment():
    t = _T()
    assert agent.Turn.say(t, "Keep this.", pace=False, post=lambda x: "") == ""
    assert "Keep this" not in t.text


def test_hook_runs_before_text_is_shown_and_no_rewrite_is_emitted(monkeypatch):
    pieces = ["Your numbers are in. ", "Open /s/abc123/register for the page. ", "All done."]
    monkeypatch.setattr(agent.llm, "stream", lambda *a, **k: iter(pieces))
    t = _T(); out = agent.Turn.stream(t, "s", "u", "", post=lambda x: x.replace("/s/abc123/register", "https://example.test/s/abc123/register"))
    shown = "".join(e["text"] for e in t.events if e.get("t") == "delta")
    assert "https://example.test/s/abc123/register" in shown and " /s/abc123" not in shown and out
    assert not [e for e in t.events if e.get("t") == "final_text"]


def test_general_and_quick_answers_no_longer_rewrite_shown_text():
    import inspect
    from operator_ai import agent_general, agent_plus
    for fn in (agent_general.t_answer,):
        src = inspect.getsource(fn); assert "final_text" not in src and "post=_post" in src
    src = inspect.getsource(agent_plus); assert 'post=_post' in src and src.count('"final_text"') == 0
