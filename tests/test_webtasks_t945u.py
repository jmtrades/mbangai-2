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


def test_typed_values_must_come_from_the_member():
    s = S(goal="Fill in the order form at httpbin.org/forms/post with the name Test Member for me")
    assert WA.grounded("Test Member", s, "Type into 'Customer name:'") and WA.grounded("test member", s, "Type into 'Customer name:'")
    assert not WA.grounded("123-456-7890", s, "Type into 'Telephone:'") and not WA.grounded("test@example.com", s, "Type into 'E-mail address:'")
    assert not WA.grounded("Jane Doe", s, "Type into 'Your name'")
    assert WA.grounded("Hi, could you tell me your prices?", s, "Type into 'Message'")      # free text is written from the task
    assert not WA.grounded("call me on 07700 900123", s, "Type into 'Message'")           # ...but never a made-up number


def test_planner_never_types_an_invented_value():
    s = S(goal="Fill in the form with the name Test Member"); s.search_hits = []
    class D:
        def observe(self): return {"url": "https://httpbin.org/forms/post", "title": "", "text": "Customer name Telephone"}
        def controls(self): return [{"ref": 1, "kind": "field", "label": "Customer name:", "tag": "input"}, {"ref": 2, "kind": "field", "label": "Telephone:", "tag": "input"}]
        def url(self): return "https://httpbin.org/forms/post"
    calls = []
    def decide(sysm, p):
        calls.append(p)
        return {"do": "fill", "ref": 2, "value": "123-456-7890"}
    assert WA.make_planner(decide)(s, D()) is None
    assert "what should I put in" in s.summary and len(calls) == 3 and "DON'T TYPE INTO" in calls[-1]
    assert s.unfinished   # asking the member is never reported as "reached the expected end of the task"


def test_planner_never_presses_log_out_unless_asked():
    s = S(goal="Log in to https://the-internet.herokuapp.com/login and tell me what the secure area page says"); s.search_hits = []
    class D:
        def observe(self): return {"url": "https://the-internet.herokuapp.com/secure", "title": "The Internet", "text": "Secure Area. Welcome to the Secure Area."}
        def controls(self): return [{"ref": 1, "kind": "link", "label": "Logout", "tag": "a"}]
        def url(self): return "https://the-internet.herokuapp.com/secure"
    seq = [{"do": "click", "ref": 1}, {"do": "done", "summary": "The secure area says: Welcome to the Secure Area."}]
    prompts = []
    def decide(sysm, p): prompts.append(p); return seq.pop(0) if seq else {"do": "click", "ref": 1}
    assert WA.make_planner(decide)(s, D()) is None
    assert "Welcome to the Secure Area" in s.summary and "NEVER press log out" in prompts[1]
    s2 = S(goal="Sign me out of the-internet.herokuapp.com")
    assert not WA.SIGN_OUT_ASK.search(s.goal) and WA.SIGN_OUT_ASK.search(s2.goal)


# ------------------------------------------------------------------ live t945u: a click that times out must not crash the whole task
import http.server, socketserver, threading
from operator_ai import browser_service as _bsvc


class _Covered(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        if self.path.startswith("/target"): body = "<h1>Target page</h1><p>The reserved name is for documentation.</p>"
        elif self.path.startswith("/results"): body = "<h1>Results</h1><p>First result: Camden Town station</p>"
        elif self.path.startswith("/s"): body = ("<form action=/results method=get><label for=q>Search</label><input id=q name=q><button type=submit>Go</button></form>"
                                                  "<div style='position:fixed;inset:0;background:rgba(0,0,0,.01);z-index:9'></div>")
        elif self.path.startswith("/long"): body = "<p>" + ("filler words " * 600) + "</p><h2 id=Museum>Museum</h2><p>It opened as a museum in 1994.</p>"
        else: body = ("<h1>Covered</h1><a id=l href=/target>Root Zone Database</a>"
                      "<div style='position:fixed;inset:0;background:rgba(0,0,0,.01);z-index:9'></div>")
        b = ("<!doctype html><html><head><title>T</title></head><body>" + body + "</body></html>").encode()
        self.send_response(200); self.send_header("Content-Type", "text/html"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)


class _Srv(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


def test_a_control_that_cannot_be_pressed_is_a_note_not_a_crash(monkeypatch, tmp_path):
    v = BS.browser_probe()
    if v["state"] != "available": pytest.skip("no member browser can launch here: " + v["why"])
    srv = _Srv(("127.0.0.1", 0), _Covered); hp = f"127.0.0.1:{srv.server_address[1]}"
    threading.Thread(target=srv.serve_forever, daemon=True).start(); _bsvc.ALLOW_TEST_HOSTS.add(hp)
    monkeypatch.setattr(BS, "CONTROL_TIMEOUT_MS", 1500)
    monkeypatch.setattr(BS.MANAGER, "driver_factory", BS.PlaywrightDriver)
    BS.MANAGER.reset(); WA._Q.clear()
    prompts = []
    def decide(sysm, p):
        prompts.append(p)
        if "Target page" in p: return {"do": "done", "summary": "The page says the reserved name is for documentation."}
        if "STEPS THAT DIDN'T WORK" in p: return {"do": "goto", "url": f"http://{hp}/target"}
        import re as _re
        ref = int(_re.search(r"^\[(\d+)\] \S+ \S+ 'Root Zone Database'", p, _re.M).group(1))
        return {"do": "click", "ref": ref}
    try:
        kind, s = WA.submit({"username": "wa-covered"}, "owner", "open the root zone link and tell me what it says", f"http://{hp}/", decide=decide, root=tmp_path, vision=False)
        end = time.time() + 40
        while s.state not in ("completed", "failed") and time.time() < end: time.sleep(0.1)
        assert s.state == "completed", (s.state, s.reason)
        assert "documentation" in s.result["summary"] and any("STEPS THAT DIDN'T WORK" in p for p in prompts)
    finally:
        BS.MANAGER.reset(); WA._Q.clear(); _bsvc.ALLOW_TEST_HOSTS.discard(hp); srv.shutdown()


def test_live_fact_about_a_named_place_is_searched_not_treated_as_a_contact():
    from operator_ai import agent_deep_research as adr
    q = "What are the British Museum's opening hours this weekend?"
    assert adr.live_fact(q) and adr.needs_web(q)
    assert not adr.live_fact("What did Tom say about price?") and not adr.needs_web("What did Tom say about price?")
    assert adr.live_fact("How much is Calendly's Teams plan?") and adr.live_fact("What time does Tesco Express close today?")
    assert not adr.live_fact("What are my prices?") and not adr.live_fact("what should our plans be")


def test_sites_list_marks_where_the_member_signed_in(tmp_path):
    prof = tmp_path / "p"; prof.mkdir()
    BS.seal_cookies(prof, [{"name": "sid", "value": "x", "domain": "the-internet.herokuapp.com", "path": "/", "expires": -1},
                           {"name": "_ga", "value": "y", "domain": ".wikipedia.org", "path": "/", "expires": time.time() + 9999}])
    BS.mark_signed_in(prof, "the-internet.herokuapp.com")
    rows = BS.remembered_sites(prof)
    assert [(r["site"], r["signed_in"]) for r in rows] == [("herokuapp.com", True), ("wikipedia.org", False)]
    assert all("value" not in r for r in rows)
    assert BS.forget_site(prof, "herokuapp.com") == 1 and "herokuapp.com" not in BS._signed_in(prof)


def test_plain_links_with_action_words_in_a_title_are_not_gated():
    ctl = [{"ref": 1, "kind": "click", "tag": "a", "label": "Post-war uses and legacy", "href": "#Post-war_uses"},
           {"ref": 2, "kind": "click", "tag": "a", "label": "Order of the British Empire", "href": "/wiki/Order_of_the_British_Empire"},
           {"ref": 3, "kind": "click", "tag": "a", "label": "Unsubscribe", "href": "/unsubscribe?u=1"},
           {"ref": 4, "kind": "click", "tag": "button", "label": "Post comment", "submit": True},
           {"ref": 5, "kind": "click", "tag": "a", "label": "Pay now", "href": "/pay"},
           {"ref": 6, "kind": "click", "tag": "a", "label": "Make a Donation", "href": "https://supporting.openstreetmap.org/donate/"}]
    st = lambda ref: WA.to_step({"do": "click", "ref": ref}, ctl, "https://x.test/")
    assert not st(1).get("confirm") and not st(2).get("confirm")
    assert st(3).get("confirm") and st(4).get("confirm") and st(5).get("confirm") and st(6).get("confirm")   # live: OSM 'Make a Donation'


def test_page_read_retries_while_a_click_is_still_navigating():
    calls = []
    class P:
        def evaluate(self, js, arg=None):
            calls.append(1)
            if len(calls) < 3: raise RuntimeError("Execution context was destroyed, most likely because of a navigation")
            return ["ok"]
        def wait_for_load_state(self, *a, **k): pass
    assert BS._eval(P(), "js", "css") == ["ok"] and len(calls) == 3
    class Q(P):
        def evaluate(self, js, arg=None): raise RuntimeError("SyntaxError: bad js")
    with pytest.raises(RuntimeError): BS._eval(Q(), "js")


def test_running_a_search_is_not_gated_but_a_lone_go_on_a_form_is():
    srch = [{"ref": 1, "kind": "field", "tag": "input", "label": "Search", "name": "query"}, {"ref": 2, "kind": "click", "tag": "input", "label": "Go", "submit": True}]
    assert not WA.to_step({"do": "click", "ref": 2, "consequential": True}, srch, "https://www.openstreetmap.org/").get("confirm")
    form = [{"ref": 1, "kind": "field", "tag": "input", "label": "Card number"}, {"ref": 2, "kind": "click", "tag": "button", "label": "Go", "submit": True}]
    assert WA.to_step({"do": "click", "ref": 2, "consequential": True}, form, "https://shop.test/").get("confirm")


def test_a_screenshot_that_times_out_is_not_a_crash():
    class D:
        def masked_png(self): raise TimeoutError("Timeout 30000ms exceeded")
    class Sx: state = "running"; shots = []
    assert BS.Manager._agent_shot(BS.MANAGER, Sx(), D(), "x") is None


def test_one_start_at_a_time_per_member_across_processes(monkeypatch):
    seen = []
    monkeypatch.setattr(BS.MANAGER, "owner_elsewhere", lambda tenant, username, *a, **k: seen.append(username) or {"id": "x", "worker_url": "http://127.0.0.1:1"})
    _bsvc.ALLOW_TEST_HOSTS.add("127.0.0.1:9")
    try:
        with pytest.raises(BS.BrowserError) as e:
            BS.MANAGER.start({"username": "wa-race"}, "owner", start_url="http://127.0.0.1:9/", plan=[{"do": "goto", "url": "http://127.0.0.1:9/"}], run=False)
    finally: _bsvc.ALLOW_TEST_HOSTS.discard("127.0.0.1:9")
    assert e.value.code == "busy" and "browser pane" in e.value.msg and seen == ["wa-race"]


def test_member_lock_serialises(tmp_path, monkeypatch):
    import threading
    monkeypatch.setattr(BS, "_peer_dir", lambda: tmp_path)
    order = []
    def worker(n):
        with BS._member_lock("k"):
            order.append(("in", n)); time.sleep(0.2); order.append(("out", n))
    ts = [threading.Thread(target=worker, args=(i,)) for i in range(2)]
    [x.start() for x in ts]; [x.join() for x in ts]
    assert order[0][0] == "in" and order[1][0] == "out" and order[2][0] == "in"


def _covered_site():
    srv = _Srv(("127.0.0.1", 0), _Covered); hp = f"127.0.0.1:{srv.server_address[1]}"
    threading.Thread(target=srv.serve_forever, daemon=True).start(); _bsvc.ALLOW_TEST_HOSTS.add(hp)
    return srv, hp


def test_covered_search_button_falls_back_to_enter_and_anchor_text_is_read(monkeypatch, tmp_path):
    v = BS.browser_probe()
    if v["state"] != "available": pytest.skip("no member browser can launch here: " + v["why"])
    srv, hp = _covered_site()
    monkeypatch.setattr(BS, "CONTROL_TIMEOUT_MS", 1500)
    monkeypatch.setattr(BS.MANAGER, "driver_factory", BS.PlaywrightDriver)
    BS.MANAGER.reset(); WA._Q.clear()
    import re as _re
    def decide(sysm, p):
        if "First result: Camden Town station" in p: return {"do": "done", "summary": "First result: Camden Town station."}
        ctl = {m.group(2): int(m.group(1)) for m in _re.finditer(r"^\[(\d+)\] \S+ \S+ '([^']*)'", p, _re.M)}
        if "Type into 'Search'" not in p.split("STEPS SO FAR", 1)[1].split("\n", 1)[0]: return {"do": "fill", "ref": ctl["Search"], "value": "camden"}
        return {"do": "click", "ref": ctl["Go"]}
    try:
        kind, s = WA.submit({"username": "wa-search"}, "owner", "search for camden and tell me the first result", f"http://{hp}/s", decide=decide, root=tmp_path, vision=False)
        end = time.time() + 40
        while s.state not in ("completed", "failed") and time.time() < end: time.sleep(0.1)
        assert s.state == "completed" and "Camden Town station" in s.result["summary"], (s.state, s.reason)
        BS.MANAGER.reset(); WA._Q.clear()
        seen = []
        def d2(sysm, p):
            seen.append(p); return {"do": "done", "summary": "1994" if "opened as a museum in 1994" in p else "not found"}
        kind, s2 = WA.submit({"username": "wa-anchor"}, "owner", "when did it open as a museum", f"http://{hp}/long#Museum", decide=d2, root=tmp_path, vision=False)
        end = time.time() + 40
        while s2.state not in ("completed", "failed") and time.time() < end: time.sleep(0.1)
        assert s2.result["summary"] == "1994" and "top of the page skipped" in seen[0]
    finally:
        BS.MANAGER.reset(); WA._Q.clear(); _bsvc.ALLOW_TEST_HOSTS.discard(hp); srv.shutdown()


def test_explicit_web_asks_are_not_the_coaching_redirect():
    from operator_ai import off_topic as OT
    for q in ("Use my browser to open https://www.gov.uk/bank-holidays and tell me the next bank holiday in England and Wales",
              "check BBC weather", "Check the BBC weather", "go to https://www.gov.uk/bank-holidays",
              "open gov.uk/bank-holidays", "look up bank holidays on gov.uk",
              "Use my browser to open https://www.bbc.co.uk/weather and tell me what it says for London"):
        assert OT.explicit_web_ask(q) and not OT.is_off_topic(q), q
    for q in ("What's the weather in Leeds tomorrow?", "What's the capital of France?", "What is 12 x 7?", "Give me a recipe for lasagne"):
        assert not OT.explicit_web_ask(q) and OT.is_off_topic(q), q
    assert not OT.explicit_web_ask("add Jane to my CRM") and not OT.explicit_web_ask("Write a hook for my webinar")
    assert not OT.explicit_web_ask("build me a landing page about the weather on bbc.co.uk")


def test_explicit_web_asks_route_as_a_web_task(monkeypatch):
    monkeypatch.setattr(WA, "enabled", lambda: True)
    for q in ("Use my browser to open https://www.gov.uk/bank-holidays and tell me the next bank holiday",
              "check BBC weather", "go to https://www.gov.uk/bank-holidays"):
        out, kind = WA.early(q, "t", {"username": "wa"})
        assert kind == "web_task" and out["calls"][0]["tool"] == "web_task" and out["calls"][0]["request"] == q, q
    assert WA.early("add Jane to my CRM", "t", {"username": "wa"}) is None
    assert WA.early("What's the weather in Leeds tomorrow?", "t", {"username": "wa"}) is None


def test_pane_session_start_does_not_ask_for_a_credit_confirm():
    import inspect
    from operator_ai import api_browser
    src = inspect.getsource(api_browser.start)
    assert "cost_confirm.require" not in src and "browser_meter.caps" not in src
