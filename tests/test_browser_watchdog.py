"""A hung renderer must not hold a browser slot forever (one slot blocked research for every member on launch-day QA):
the session watchdog kills that session's own Chrome, the stuck call raises, and the slot is free again.
And when every browser is busy, research still answers from plain-HTML reads instead of failing."""
import shutil, threading, time
import pytest
from operator_ai import browser_service as bs, research

@pytest.mark.skipif(not (shutil.which("google-chrome") or shutil.which("chromium")), reason="no Chrome on this machine")
def test_watchdog_frees_a_hung_session(monkeypatch):
    monkeypatch.setattr(bs, "WATCHDOG_GRACE_S", 1)
    t0 = time.time(); box = {}
    def go():
        try:
            with bs.Session("wd-test", deadline_s=2) as s:
                s._ctx.new_page().evaluate("() => { while (true) {} }")     # no Playwright timeout applies to this
        except Exception as e: box["e"] = e
    th = threading.Thread(target=go); th.start(); th.join(60)
    assert not th.is_alive() and "e" in box and time.time() - t0 < 40
    assert bs._GLOBAL.acquire(timeout=1); bs._GLOBAL.release()             # the slot was given back

def test_research_falls_back_to_plain_reads_when_browsers_busy(monkeypatch):
    class Busy:
        def __init__(self, *a, **k): pass
        def __enter__(self): raise bs.BrowseError("All browsers are busy right now. Try again in a minute.", "busy")
        def __exit__(self, *a): pass
    monkeypatch.setattr(bs, "Session", Busy)
    monkeypatch.setattr(bs, "fetch", lambda u, tenant=None: {"final_url": u, "title": "DEMO source", "text": "DEMO readable text. " * 40, "wall": None})
    monkeypatch.setattr(research, "summarise", lambda goal, src: (f"{len(src)} sources [1]", "llm"))
    r = research.run("busy dads training", 2, 3, True, None, None, search=lambda q, n: [{"url": f"https://example.com/{q[:5]}/{i}", "title": "t", "snippet": "s"} for i in range(n)])
    assert len(r["sources"]) == 2 and r["sources"][0]["url"].startswith("https://example.com/")
