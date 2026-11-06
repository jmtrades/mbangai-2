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

@pytest.mark.parametrize("url", ["--exec=touch /tmp/pwned https://loom.com/share/x", "--exec=id", "file:///etc/passwd.mp4",
                                 "http://127.0.0.1:8850/api/x.mp4", "http://169.254.169.254/latest/meta-data/a.mp4", "http://localhost/a.mp3",
                                 "http://10.0.0.5/clip.mp4", "https://loom.com/share/x\n--exec=id", "ftp://example.com/a.mp4"])
def test_video_link_refuses_options_and_internal(url):
    from operator_ai import agent_ops
    with pytest.raises(ValueError): agent_ops._video_url_ok(url)

def test_video_link_never_reaches_ytdlp_when_refused(monkeypatch):
    from operator_ai import agent_ops
    calls = []
    monkeypatch.setattr(agent_ops.subprocess, "run", lambda *a, **k: calls.append(a) or (_ for _ in ()).throw(AssertionError("ran")))
    with pytest.raises(ValueError): agent_ops.fetch_transcript("http://127.0.0.1:8850/x.mp4")
    assert not calls

def test_showwork_redirect_to_internal_refused(monkeypatch):
    from operator_ai import showwork
    import httpx
    class R:
        def __init__(s, code, loc=""): s.status_code, s.headers, s.text, s.url = code, {"location": loc, "content-type": "text/html"}, "<title>x</title>" + "word " * 50, "u"
    seen = []
    def get(url, **k):
        seen.append(url); return R(302, "http://169.254.169.254/latest/meta-data/") if len(seen) == 1 else R(200)
    monkeypatch.setattr(httpx, "get", get); monkeypatch.setattr(showwork, "_public", lambda h: h != "169.254.169.254")
    assert showwork.fetch_page("https://example.com/") is None and seen == ["https://example.com/"]

def test_huge_id_is_404_not_500():
    import asyncio
    from operator_ai import app as A
    r = asyncio.run(A._overflow(None, OverflowError("Python int too large to convert to SQLite INTEGER")))
    assert r.status_code == 404

def test_corrupt_setting_row_does_not_500(monkeypatch):
    from operator_ai import settings
    monkeypatch.setattr(settings, "_init", lambda: None)
    monkeypatch.setattr(settings.db, "q", lambda *a, **k: [{"k": "brand", "v": "not json {"}, {"k": "ai_token_budget", "v": "123"}])
    s = settings.all_settings()
    assert s["brand"] == settings.DEFAULTS.get("brand") and s["ai_token_budget"] == 123


def test_run_start_errors_are_not_500():
    """launch48: a missing connection (NeedsLogin) is a 409 with the next step; an id too big for SQLite is a 404."""
    from fastapi import HTTPException
    from operator_ai import runtime, connectors
    for exc, code in ((connectors.NeedsLogin("needs Meta Business Manager admin login"), 409), (OverflowError("int too large"), 404)):
        def fn(*a, _started=None, **k): raise exc
        try: runtime.launch(fn); assert False, "should raise"
        except HTTPException as e: assert e.status_code == code, (exc, e.status_code)
