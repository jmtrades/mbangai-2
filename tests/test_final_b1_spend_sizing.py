"""FINAL B1: the lifetime ceiling stays $5 unless Junior raises it on Render; a cap hit shows members 'paused, back tomorrow',
never canned text passed off as AI."""
from operator_ai import ai_ledger as L

def test_lifetime_default_is_the_5_dollar_launch_limit(monkeypatch):
    monkeypatch.delenv("OPERATOR_AI_STANDING_LIFETIME_USD", raising=False)
    assert L.standing_max_total() == 5.00

def test_only_an_env_set_by_junior_raises_it_and_typos_fall_back(monkeypatch):
    monkeypatch.setenv("OPERATOR_AI_STANDING_LIFETIME_USD", "60")
    assert L.standing_max_total() == 60.0
    for bad in ("abc", "-1", "0", "99999"):
        monkeypatch.setenv("OPERATOR_AI_STANDING_LIFETIME_USD", bad)
        assert L.standing_max_total() == 5.00, bad

def test_standing_record_over_the_limit_is_held(monkeypatch, tmp_path):
    import json
    monkeypatch.delenv("OPERATOR_AI_STANDING_LIFETIME_USD", raising=False)
    f = tmp_path / "standing.json"
    f.write_text(json.dumps({"id": "x", "approver": "J", "approved_at": "t", "enabled": True, "ledger_id": "l", "pricing_sha256": "p",
                             "models": ["m"], "max_cost_usd": 0.1, "daily_global_usd": 1, "daily_tenant_usd": 0.25, "total_cap_usd": 50}))
    monkeypatch.setenv("OPERATOR_AI_STANDING_FILE", str(f))
    st = L.standing()
    assert st["state"] == "HELD" and any("passes the $5.00 limit" in r for r in st["reasons"])

def test_daily_cap_hit_says_paused_back_tomorrow():
    m = L.member_pause_message("today's $1.00 AI budget is used up (resets 00:00 UTC)")
    assert m == L.PAUSE_TODAY and "back tomorrow" in m
    assert L.member_pause_message("this workspace's $0.25 AI budget for today is used up (resets 00:00 UTC)") == L.PAUSE_TODAY
    assert L.member_pause_message("the standing approval's $5.00 total is used up") == L.PAUSE_TOTAL
    assert L.member_pause_message("pricing not verified") is None

def test_pause_lines_never_name_the_provider_or_ledger():
    for m in (L.PAUSE_TODAY, L.PAUSE_TOTAL):
        low = m.lower()
        assert not any(w in low for w in ("xai", "grok", "ledger", "openai", "anthropic"))

def test_no_ai_reply_leads_with_the_pause_notice(monkeypatch):
    from operator_ai.agents import coach
    from operator_ai import llm, credits
    monkeypatch.setattr(credits, "empty", lambda *a, **k: False)
    monkeypatch.setattr(llm, "spend_block_reason", lambda purpose="chat": "today's $1.00 AI budget is used up (resets 00:00 UTC)")
    out = coach._client_no_cover("How do I get more calls booked?")
    assert out.startswith("**" + L.PAUSE_TODAY) and "Built-in method guidance" in out   # the fallback stays labelled

def test_coach_status_reports_pause(monkeypatch):
    from operator_ai import app, llm, settings
    monkeypatch.setattr(settings, "get", lambda k, d=None: 100000 if k == "ai_token_budget" else d)
    monkeypatch.setattr(llm, "spend_block_reason", lambda purpose="chat": "this workspace's $0.25 AI budget for today is used up (resets 00:00 UTC)")
    st = app._coach_ai_state()
    assert st["on"] is False and st["message"] == L.PAUSE_TODAY and st.get("paused") == "today"

def test_cost_script_reads_ledger_only():
    src = (__import__("pathlib").Path(__file__).resolve().parents[1] / "scripts" / "ai_cost_per_answer.py").read_text(encoding="utf-8")
    assert "_state()" in src and "reserve" not in src and "commit(" not in src and "llm" not in src
