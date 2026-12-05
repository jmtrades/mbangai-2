"""t945u / t946u live findings for web tasks: cross-process forwarding, box-wide browser cap, planner cycles, one price (planner AI inside
the browser-minute quote), sign-ins kept and listed, explicit site asks routed as web tasks, live facts looked up on the web."""
import json, os, time

import pytest

from operator_ai.agentpc import browser_session as BS
from operator_ai.agentpc import web_agent as WA


class S:
    def __init__(self, goal="find what example.com is for", plan=None):
        self.goal = goal; self.plan = plan or []; self.planned = 0; self.summary = None; self.effects = []; self.last_obs = {}


def test_cycle_between_pages_is_a_loop():
    s = S(plan=[{"do": "goto", "url": "https://en.wikipedia.org/wiki/Example.com"}, {"do": "goto", "url": "https://www.rfc-editor.org/info/rfc6761"},
                {"do": "click", "selector": '[data-mbx="7"]', "label": "Press '6.5'"},
                {"do": "goto", "url": "https://en.wikipedia.org/wiki/Example.com/"}, {"do": "goto", "url": "https://www.rfc-editor.org/info/rfc6761"},
                {"do": "click", "selector": '[data-mbx="9"]', "label": "Press '6.5'"}])
    assert WA.looping(s, {"do": "goto", "url": "https://en.wikipedia.org/wiki/Example.com"})
    assert WA.looping(s, {"do": "click", "selector": '[data-mbx="3"]', "label": "Press '6.5'"})   # same control, new ref number
    assert not WA.looping(s, {"do": "goto", "url": "https://www.iana.org/domains/reserved"})
    assert not WA.looping(s, {"do": "click", "label": "Press 'Submit'", "confirm": True})   # an approved step is never cut off


def test_wrap_up_answers_from_the_pages_read_with_sources():
    s = S(); WA.note_page(s, "https://www.iana.org/help/example-domains", {"title": "Example Domains", "text": "reserved for documentation"})
    out = WA.wrap_up(s, lambda sysm, p: {"do": "done", "summary": "example.com is reserved for documentation (RFC 2606)."}, "loop")
    assert "reserved for documentation" in out and "https://www.iana.org/help/example-domains" in out and s.unfinished == "loop"


def test_wrap_up_without_pages_is_honest():
    s = S(); out = WA.wrap_up(s, lambda *a: {"do": "click"}, "I reached the limit of 25 steps")
    assert out.startswith("I couldn't finish this in the browser") and "Nothing was submitted" in out


def test_planner_ai_is_inside_the_browser_minute_price(monkeypatch):
    from operator_ai import llm, usage
    seen = []
    monkeypatch.setattr(llm, "chat", lambda *a, **k: (seen.append(usage.action_active()), {"do": "done", "summary": "ok"})[1])
    assert WA.llm_decide("s", "p")["do"] == "done" and seen == [True]


def test_box_wide_browser_count(monkeypatch, tmp_path):
    monkeypatch.setattr(BS, "_peer_dir", lambda: tmp_path)
    (tmp_path / "otherboot.json").write_text(json.dumps({"live": 2, "at": time.time()}))
    (tmp_path / "deadboot.json").write_text(json.dumps({"live": 2, "at": time.time() - 120}))
    (tmp_path / f"{BS.BOOT}.json").write_text(json.dumps({"live": 1, "at": time.time()}))
    assert BS.peer_live() == 2
    monkeypatch.setattr(BS, "live_count", lambda m=None: 0); monkeypatch.setattr(BS, "free_mb", lambda: 3000)
    assert BS.capacity()["ok"] is (BS.MAX_LIVE > 2)
    BS.publish_live(); assert json.loads((tmp_path / f"{BS.BOOT}.json").read_text())["live"] == 0


def test_remembered_sites_and_sign_out(tmp_path):
    fut = time.time() + 86400
    BS.seal_cookies(tmp_path, [{"name": "rack.session", "value": "SECRETVALUE", "domain": "the-internet.herokuapp.com", "path": "/", "expires": -1},
                               {"name": "sid", "value": "x", "domain": ".shop.example.co.uk", "path": "/", "expires": fut},
                               {"name": "old", "value": "y", "domain": "gone.example.com", "path": "/", "expires": time.time() - 10}], "m1")
    sites = BS.remembered_sites(tmp_path, "m1")
    assert [x["site"] for x in sites] == ["example.co.uk", "herokuapp.com"]
    assert "SECRETVALUE" not in json.dumps(sites) and sites[1]["session_only"] is True
    assert BS.forget_site(tmp_path, "herokuapp.com", "m1") == 1
    assert [x["site"] for x in BS.remembered_sites(tmp_path, "m1")] == ["example.co.uk"]
    assert b"SECRETVALUE" not in (tmp_path / BS.JAR).read_bytes()   # sealed, never plain


@pytest.mark.parametrize("text", ["Go to https://example.com, click the link on that page, then tell me what that page says",
                                  "Go to https://example.com and click the link on the page, then tell me the title of the page it opens",
                                  "Fill in the order form at httpbin.org/forms/post with the name Test Member for me"])
def test_explicit_site_asks_are_web_tasks_first(text, monkeypatch):
    monkeypatch.setattr(WA, "enabled", lambda: True)
    r = WA.early(text, None, {"username": "m"})
    assert r and r[0]["calls"][0]["tool"] == "web_task"


@pytest.mark.parametrize("text", ["Add Jane Smith to my CRM and tag her hot", "Build me a booking page for my coaching", "What is example.com?",
                                  "Send me the link to my funnel page"])
def test_other_asks_keep_their_routes(text, monkeypatch):
    monkeypatch.setattr(WA, "enabled", lambda: True)
    assert WA.early(text, None, {"username": "m"}) is None


@pytest.mark.parametrize("q,web", [("What are the British Museum's opening hours this weekend?", True), ("What are Calendly's pricing plans?", True),
                                   ("What time does Tesco Express close on Sundays?", True), ("Does Zoom have a free trial?", True),
                                   ("How do I write a better hook?", False), ("What should my pricing plans be?", False),
                                   ("How should I price my Coaching offer?", False)])
def test_live_facts_use_the_web_on_their_own(q, web):
    from operator_ai import agent_deep_research as adr
    assert adr.needs_web(q) is web


def test_internal_listener_reaches_this_process(monkeypatch):
    import httpx
    from fastapi import FastAPI
    from operator_ai import api_browser
    app = FastAPI()
    @app.get("/ping")
    def ping(): return {"pid": os.getpid()}
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False); monkeypatch.setattr(BS, "WORKER_URL", "")
    url = api_browser.start_internal_listener(app)
    assert url and url.startswith("http://127.0.0.1:") and BS.WORKER_URL == url
    for _ in range(50):
        try:
            r = httpx.get(url + "/ping", timeout=2, trust_env=False)
            if r.status_code == 200: break
        except httpx.HTTPError: time.sleep(0.1)
    assert r.json()["pid"] == os.getpid()
