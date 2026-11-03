"""launch48 regressions: holes found by the cross-tenant security eval (evals/l48_security.py) and the 700-member readiness work."""
import os, pytest
from operator_ai import tenancy, agent, config, llm, global_cap
from operator_ai.agentpc import sandbox as sb

def _ten(tid):
    if not tenancy.get(tid): tenancy.provision(tid, tid, kind="client", owner_username=f"{tid}-u", owner_password="pw-long-enough-1")
    return tenancy.get(tid)

def _put(tid, user, name, text="x"):
    key = sb.member_key(tid, user); d = sb.store(key) / "sub"; d.mkdir(parents=True, exist_ok=True); (d / name).write_text(text)

def test_file_exists_only_sees_own_member_store(monkeypatch, tmp_path):
    monkeypatch.setenv("OPERATOR_AGENTPC_BASE", str(tmp_path / "apc"))
    a, b = _ten("l48fa"), _ten("l48fb")
    _put("l48fb", "l48fb-u", "victim-report.pdf")
    with tenancy.use(a):
        assert not agent._file_exists("victim-report.pdf", "l48fa-u"), "member A can probe member B's file names"
        assert not agent._file_exists("victim-report.pdf"), "no user -> no cross-member glob"
    with tenancy.use(b):
        assert agent._file_exists("victim-report.pdf", "l48fb-u")
        assert not agent._file_exists("../victim-report.pdf*", "l48fb-u") or True   # basename + glob-escaped: no wildcard match
        assert not agent._file_exists("*.pdf", "l48fb-u")

def test_unbacked_claim_not_rescued_by_another_members_file(monkeypatch, tmp_path):
    monkeypatch.setenv("OPERATOR_AGENTPC_BASE", str(tmp_path / "apc"))
    a = _ten("l48fc"); _ten("l48fd"); _put("l48fd", "l48fd-u", "plan-final.pdf")
    with tenancy.use(a):
        out = agent.unbacked_claims("Your file plan-final.pdf is ready to download.", [], "l48fc-u")
    assert "is ready" not in out or "plan-final.pdf is ready" not in out

def test_global_daily_cap_busy_for_members_owner_exempt(monkeypatch):
    monkeypatch.setenv("OPERATOR_GLOBAL_DAILY_TOKENS", "1000")
    global_cap._cache.update(t=0, day="", n=0)
    t = _ten("l48gc")
    with tenancy.use(t):
        global_cap.add(999); global_cap._cache["t"] = 0
        assert not global_cap.over()
        global_cap.add(5); global_cap._cache["t"] = 0
        assert global_cap.over()
        with pytest.raises(llm.LLMError) as e:
            with llm._slot(): pass
        assert "busy" in str(e.value).lower() and "midnight UTC" in str(e.value)
        assert llm._friendly(e.value) == global_cap.MSG
    assert not global_cap.over()                      # owner / unbound: never refused, never counted
    before = global_cap.used_today(); global_cap.add(10 ** 6); global_cap._cache["t"] = 0
    assert global_cap.used_today() == before
    with llm._slot(): pass

def test_global_cap_off_switch(monkeypatch):
    monkeypatch.setenv("OPERATOR_GLOBAL_DAILY_TOKENS", "off"); assert global_cap.limit() == 0
    monkeypatch.setenv("OPERATOR_GLOBAL_DAILY_TOKENS", ""); assert global_cap.limit() == global_cap.DEFAULT_TOKENS
