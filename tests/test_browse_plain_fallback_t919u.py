"""t919u: on live the sandboxed browser fails to LAUNCH (Playwright TargetClosedError), which is not a BrowseError, so the browse
tool's guarded plain-read fallback never ran and members saw "Browser didn't finish". Now any browser failure that isn't a
blocked/credits refusal falls back to the guarded plain HTTP read."""
from operator_ai import agent_web, browser_service as bs, link_reader as lr


class _Turn:
    def __init__(self, text): self.user_text = text; self.steps = []; self.said = []
    def step(self, sid, **kw): self.steps.append(kw)
    def say(self, t): self.said.append(t)
    def emit(self, e): pass
    def question(self, *a, **k): pass


def _boom(*a, **k): raise RuntimeError("BrowserType.launch: Target page, context or browser has been closed")


def test_launch_failure_falls_back_to_plain_read(monkeypatch):
    monkeypatch.setattr(bs, "run_in_thread", _boom)
    monkeypatch.setattr(lr, "_plain", lambda url: {"final_url": url, "title": "Example Domain", "wall": None,
                                                   "text": "This domain is for use in documentation examples without needing permission. " * 4})
    t = _Turn("Open https://example.com and tell me what it says.")
    r = agent_web.t_browse(t, "s1", {"url": "https://example.com"}, None)
    assert r.get("page_text") and "documentation examples" in r["page_text"], r
    assert any("plain read" in (s.get("label") or "") for s in t.steps)


def test_blocked_address_is_not_retried(monkeypatch):
    def blocked(*a, **k): raise bs.BrowseError("I can only open public web links.", "blocked")
    monkeypatch.setattr(bs, "run_in_thread", blocked)
    called = []
    monkeypatch.setattr(lr, "_plain", lambda url: called.append(url))
    t = _Turn("Open http://169.254.169.254/")
    r = agent_web.t_browse(t, "s1", {"url": "http://169.254.169.254/"}, None)
    assert r.get("blocked") and not called
