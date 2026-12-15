"""Upgrade round, phase E: research runs (research_agent.py): plan, read several sites, recover when one fails, check, survive a restart.

Offline, no AI. Real pages are served by a local web server through the app's own safe reader; everything on them is made up (DEMO ...)."""
import contextlib, http.server, json, re, threading, time
import pytest
from fastapi import HTTPException

from exec_fakes import tenant, OWNER
from operator_ai import research_agent as RA, browser_service as bs

P = lambda *paras: "<html><head><title>{t}</title></head><body><main>" + "".join(f"<p>{x}</p>" for x in paras) + "</main></body></html>"
PAGES = {
    "/zorblax-pricing": ("DEMO Zorblax pricing guide", P("DEMO Zorblax pricing starts at 149 dollars a month for the starter plan in this made-up guide for course creators.",
                                                        "The DEMO Zorblax starter plan includes three courses, one website and email support for every customer.",
                                                        "This page was written as a fictional example and the weather today is not relevant to anything here.")),
    "/zorblax-review": ("A DEMO Zorblax review", P("In this fictional review, DEMO Zorblax pricing has three plans and the growth plan costs 199 dollars a month.",
                                                    "Reviewers in this made-up article liked the DEMO Zorblax page builder but found its pricing higher than rivals.")),
    "/quibble-pricing": ("DEMO Quibble pricing", P("DEMO Quibble pricing begins with a free plan, and the paid plan costs 59 dollars a month on this fictional page.",
                                                    "The free DEMO Quibble plan charges a fee on each sale, while the paid plan removes that fee completely.")),
    "/quibble-guide": ("DEMO Quibble explained", P("A made-up guide: DEMO Quibble pricing for the pro plan is 159 dollars a month with no transaction fee on that plan.",
                                                    "The guide says DEMO Quibble suits small course creators who want simple pricing and a quick start.")),
    "/thin": ("Thin", "<html><body><p>Hi.</p></body></html>"),
}

class H(http.server.BaseHTTPRequestHandler):
    hits = []
    def do_GET(self):
        H.hits.append(self.path)
        if self.path == "/robots.txt": self.send_response(404); self.end_headers(); return
        if self.path.startswith("/down"): self.send_response(503); self.end_headers(); self.wfile.write(b"down"); return
        if self.path not in PAGES: self.send_response(404); self.end_headers(); return
        t, body = PAGES[self.path]; b = body.replace("{t}", t).encode()
        self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def log_message(self, *a): pass


@pytest.fixture(scope="module")
def sites():
    """Four 'sites': the same local server on four ports, so each has its own host:port like separate websites do."""
    srvs = [http.server.ThreadingHTTPServer(("127.0.0.1", 0), H) for _ in range(4)]
    for s in srvs: threading.Thread(target=s.serve_forever, daemon=True).start(); bs.ALLOW_TEST_HOSTS.add(f"127.0.0.1:{s.server_address[1]}")
    gap = bs.HOST_GAP_S; bs.HOST_GAP_S = 0
    yield [f"http://127.0.0.1:{s.server_address[1]}" for s in srvs]
    bs.HOST_GAP_S = gap
    for s in srvs: s.shutdown()


@pytest.fixture
def ws(monkeypatch):
    from operator_ai import schema, tenancy, threads
    t = tenant(practice=False)
    monkeypatch.setattr(RA, "_host", lambda u: u.split("//", 1)[-1].split("/", 1)[0].lower())     # here a "site" is host:port
    RA.FETCH = read
    with tenancy.use(t):
        schema.init_bound(); threads.init()
        yield t
    RA.SEARCH = RA.FETCH = RA.SYNTH = None


def read(url):
    """The test's page reader: the app's own address guard (private addresses refused), then a plain GET of the local fixture page.
    (The app's real reader dials through its pinning proxy, which its own tests cover.)"""
    import html, urllib.request
    bs.guard_url(url)
    try:
        with urllib.request.urlopen(url, timeout=10) as r: raw = r.read().decode("utf-8", "replace")
    except Exception as e: raise bs.BrowseError("That page didn't answer.", "network") from e
    title = (re.search(r"<title>(.*?)</title>", raw, re.S) or [None, ""])[1]
    text = html.unescape(re.sub(r"\s+", " ", re.sub(r"</p>", "\n", re.sub(r"<title>.*?</title>", "", raw, flags=re.S))))
    text = "\n".join(x.strip() for x in re.sub(r"<[^>]+>", "", re.sub(r"</p>", "\n", raw.split("<body>")[-1])).split("\n") if x.strip())
    return {"final_url": url, "title": title, "text": text}


def engine(sites, dead=("zorblax", "quibble")):
    """A search that answers like the web does: a dead site first for some subjects, then the real pages on different sites."""
    a, b, c, d = sites
    def search(q, n):
        ql = q.lower(); out = []
        if "zorblax" in ql: out = ([{"url": a + "/down-zorblax", "title": "down"}] if "zorblax" in dead else []) + [{"url": a + "/zorblax-pricing", "title": "Z"}, {"url": b + "/zorblax-review", "title": "ZR"}]
        elif "quibble" in ql: out = ([{"url": c + "/down-quibble", "title": "down"}, {"url": c + "/thin", "title": "thin"}] if "quibble" in dead else []) + [{"url": c + "/quibble-pricing", "title": "Q"}, {"url": d + "/quibble-guide", "title": "QG"}]
        return out[:n]
    return search

def finish(un, run, seconds=30):
    end = time.time() + seconds
    while time.time() < end:
        r = RA.get(un, run["id"])
        if r["status"] != "running": return r
        time.sleep(0.05)
    raise AssertionError("the run did not finish: " + json.dumps([(s["id"], s["status"]) for s in r["steps"]]))

Q = "compare DEMO Zorblax and DEMO Quibble on pricing"


# ------------------------------------------------------------------ plan
def test_a_comparison_becomes_a_step_per_thing_then_check_and_answer():
    p = RA.plan("Compare DEMO Zorblax, DEMO Quibble and DEMO Podlet on pricing")
    assert p["kind"] == "compare" and p["subjects"] == ["DEMO Zorblax", "DEMO Quibble", "DEMO Podlet"] and p["angle"] == "pricing"
    assert [s["id"] for s in p["steps"]] == ["s1", "s2", "s3", "check", "answer"] and p["steps"][0]["query"] == "DEMO Zorblax pricing"
    assert RA.plan("research DEMO Zorblax vs DEMO Quibble for course hosting")["subjects"] == ["DEMO Zorblax", "DEMO Quibble"]
    p = RA.plan("find what DEMO Zorblax charges; then check their refund policy")
    assert p["kind"] == "parts" and [s["label"] for s in p["steps"][:2]] == ["Find what DEMO Zorblax charges", "Check their refund policy"]
    p = RA.plan("how do pilates studios get new members", about="pilates studio owners")
    assert p["kind"] == "question" and len(p["steps"]) == 4 and all(s["status"] == "pending" for s in p["steps"])
    assert len(RA.plan("compare " + ", ".join(f"DEMO Thing{i}" for i in range(9)))["steps"]) <= RA.MAX_STEPS + 1     # never an endless plan
    with pytest.raises(RA.ResearchError): RA.plan("research")


# ------------------------------------------------------------------ several sites, a failing site, sources
def test_three_steps_across_several_sites_finish_with_the_right_answer_and_sources(ws, sites):
    RA.SEARCH = engine(sites, dead=())
    run = RA.start("boss", Q, background=False)
    assert run["status"] == "done" and [s["status"] for s in run["steps"]] == ["done", "done", "done", "done"]
    assert len(run["sources"]) == 4 and len({s["host"] for s in run["sources"]}) == 4                  # four different sites were read
    a = run["answer"]
    assert "**DEMO Zorblax**" in a and "**DEMO Quibble**" in a
    assert "149 dollars a month" in a and "59 dollars a month" in a                                     # the right figures, from the pages
    assert "weather" not in a                                                                          # nothing off the point
    for line in a.split("\n"):
        if line.strip() and not line.startswith("**"): assert line.rstrip().endswith("]"), line        # every sentence carries its source number
    assert {int(n) for n in RA._MARK.findall(a)} <= {s["n"] for s in run["sources"]}
    assert run["removed"] == 0 and "backed by the page it came from" in run["steps"][2]["note"] and "cite" not in json.dumps(RA.view(run)).lower() and run["couldnt"] == []
    assert [n["ask"] for n in run["next"]][:1] == [f"make a slide deck about {Q}"]                      # and a next step


def test_it_recovers_when_a_site_fails_and_never_tries_the_same_page_twice(ws, sites):
    H.hits.clear(); RA.SEARCH = engine(sites)
    run = RA.start("boss", Q, background=False)
    assert run["status"] == "done" and len(run["sources"]) == 4                                         # still the full answer
    assert "149 dollars" in run["answer"] and "59 dollars" in run["answer"]
    bad = {c["url"].rsplit("/", 1)[-1] for c in run["couldnt"]}
    assert bad == {"down-zorblax", "down-quibble", "thin"}                                              # it says what it could not read
    assert "could not be read" in run["steps"][0]["note"] and "other sites" in run["steps"][1]["note"]
    pages = [h for h in H.hits if h != "/robots.txt"]
    assert len(pages) == len(set(pages)), pages                                                         # no page fetched twice: no going round in circles


def test_when_a_step_finds_nothing_it_rewords_then_says_so_and_the_rest_still_finishes(ws, sites):
    a, b, c, d = sites; asked = []
    def search(q, n):
        asked.append(q)
        if "quibble" in q.lower(): return [{"url": c + "/down-1", "title": "x"}] if len([x for x in asked if "quibble" in x.lower()]) == 1 else []
        return engine(sites, dead=())(q, n)
    RA.SEARCH = search
    run = RA.start("boss", Q, background=False)
    s1, s2 = run["steps"][0], run["steps"][1]
    assert s1["status"] == "done" and s2["status"] == "blocked" and "could not read anything useful" in s2["note"]
    assert len([x for x in asked if "quibble" in x.lower()]) == RA.REWORDS + 1                           # it re-worded the search, a set number of times, then stopped
    assert run["status"] == "done" and "149 dollars" in run["answer"] and "Quibble" not in run["answer"] # nothing is invented for the part it could not read

def test_when_nothing_can_be_read_there_is_no_made_up_answer(ws, sites):
    def boom(q, n): raise RuntimeError("search is down")
    RA.SEARCH = boom
    run = RA.start("boss", Q, background=False)
    assert run["status"] == "done" and run["answer"] == "" and run["sources"] == [] and "Nothing was made up" in run["error"]
    assert "RuntimeError" not in json.dumps(RA.view(run)) and "Traceback" not in json.dumps(RA.view(run))

def test_private_addresses_are_never_read(ws, sites):
    RA.SEARCH = lambda q, n: [{"url": "http://169.254.169.254/latest/meta-data", "title": "m"}, {"url": "http://localhost:1/x", "title": "l"}, {"url": "file:///etc/passwd", "title": "f"}] + engine(sites, dead=())(q, n)
    run = RA.start("boss", Q, background=False)
    assert run["status"] == "done" and len(run["sources"]) == 4
    assert all(s["url"].startswith("http://127.0.0.1:") for s in run["sources"])
    assert {c["url"] for c in run["couldnt"]} == {"http://169.254.169.254/latest/meta-data", "http://localhost:1/x"}


# ------------------------------------------------------------------ the self-check
def test_the_check_removes_what_the_sources_do_not_say():
    texts = {"1": {"text": "DEMO Zorblax pricing starts at 149 dollars a month for the starter plan."}, "2": {"text": "DEMO Quibble has a free plan and a paid plan at 59 dollars a month."}}
    draft = ("**DEMO Zorblax**\nDEMO Zorblax pricing starts at 149 dollars a month. [1] DEMO Zorblax costs 999 dollars a month. [1] DEMO Zorblax is the market leader with 2 million users. [1]\n\n"
             "**DEMO Quibble**\nDEMO Quibble has a free plan. [2] It is loved by everyone. A paid plan costs 59 dollars a month. [2] Zorblax starter plan pricing is 149 dollars. [9]\n\n**Verdict**\nQuibble is cheaper by 90 dollars. [1][2]")
    text, removed = RA.check(draft, texts)
    assert text == "**DEMO Zorblax**\nDEMO Zorblax pricing starts at 149 dollars a month. [1]\n\n**DEMO Quibble**\nDEMO Quibble has a free plan. [2] A paid plan costs 59 dollars a month. [2]"
    assert removed == 5                                   # a wrong number, an invented claim, a sentence with no source, a source that does not exist, a sum the pages never state
    assert RA.supported("The starter plan is 149 dollars a month. [1]", texts["1"]["text"]) and not RA.supported("The starter plan is 150 dollars a month. [1]", texts["1"]["text"])

def test_a_writers_answer_goes_through_the_same_check_and_a_bad_one_is_replaced_by_quotes(ws, sites):
    RA.SEARCH = engine(sites, dead=())
    RA.SYNTH = lambda run, texts: "**Summary**\nDEMO Zorblax pricing starts at 149 dollars a month for the starter plan. [1] DEMO Zorblax guarantees you will make 10000 dollars. [1] DEMO Quibble pricing begins with a free plan. [3]"
    run = RA.start("boss", Q, background=False)
    assert "149 dollars a month" in run["answer"] and "free plan" in run["answer"] and "10000" not in run["answer"] and run["removed"] == 1
    assert "Removed 1 sentence" in run["steps"][2]["note"]
    RA.SYNTH = lambda run, texts: "DEMO Zorblax is simply the best choice for everybody and costs 5 dollars. [1]"
    run = RA.start("boss", Q, background=False)
    assert "5 dollars." not in run["answer"] and "149 dollars a month" in run["answer"] and "**DEMO Quibble**" in run["answer"]   # nothing survived, so the pages are quoted instead


# ------------------------------------------------------------------ leaving and coming back, restarts
def test_a_run_carries_on_in_the_background_and_its_progress_can_be_read_at_any_time(ws, sites):
    gate = threading.Event(); real = engine(sites, dead=())
    def slow(q, n):
        if "quibble" in q.lower(): gate.wait(20)
        return real(q, n)
    RA.SEARCH = slow
    run = RA.start("boss", Q)                                                   # returns at once; the work is in the background
    assert run["status"] == "running"
    end = time.time() + 15
    while time.time() < end and RA.get("boss", run["id"])["steps"][1]["status"] != "running": time.sleep(0.05)
    mid = RA.view(RA.get("boss", run["id"]))
    assert mid["status"] == "running" and mid["steps"][0]["status"] == "done" and mid["steps"][1]["status"] == "running" and mid["progress"] == {"done": 1, "of": 4}
    assert "text" not in json.dumps(mid["sources"]) and mid["answer"] == ""      # the member "leaves" here...
    gate.set()
    done = finish("boss", run)                                                  # ...and on coming back the finished answer is there
    assert done["status"] == "done" and len(done["sources"]) == 4 and "59 dollars" in done["answer"]

def test_a_run_interrupted_by_a_restart_picks_up_where_it_stopped_without_redoing_finished_steps(ws, sites, monkeypatch):
    H.hits.clear(); real = engine(sites, dead=())
    def dies(q, n):
        if "quibble" in q.lower(): raise SystemExit("the server stopped")       # the process dies in the middle of step 2
        return real(q, n)
    RA.SEARCH = dies
    run = RA.start("boss", Q, background=False) if False else None
    p = RA.plan(Q); run = {"id": "ab" * 8, "question": Q, "kind": p["kind"], "status": "running", "steps": p["steps"], "sources": [], "answer": "", "removed": 0, "couldnt": [], "next": [],
                           "created": time.time(), "tid": None, "about": "", "error": ""}
    RA._save("boss", run, {})
    with pytest.raises(SystemExit): RA.advance("boss", run["id"])
    left = RA._load("boss", run["id"])
    assert left["status"] == "running" and left["steps"][0]["status"] == "done" and left["steps"][1]["status"] == "running" and len(left["sources"]) == 2
    first = [h for h in H.hits if "zorblax" in h]
    RA.SEARCH = real                                                             # the server is back
    assert RA.get("boss", run["id"], resume=True)["status"] == "running"         # a fresh save is not "stale" yet: nothing is started twice
    left["beat"] = time.time() - RA.STALE_S - 5; RA._write(RA._path("boss", run["id"]), left)
    assert RA.get("boss", run["id"]).get("resumed")                              # looking at it again picks it up
    done = finish("boss", run)
    assert done["status"] == "done" and len(done["sources"]) == 4 and "149 dollars" in done["answer"] and "59 dollars" in done["answer"]
    assert [h for h in H.hits if "zorblax" in h] == first                         # the finished step was not read again


# ------------------------------------------------------------------ private to the member, routes, flag, erasure
def test_a_run_is_only_ever_the_members_own(ws, sites):
    RA.SEARCH = engine(sites, dead=())
    run = RA.start("first_member", Q, background=False)
    assert RA.get("first_member", run["id"]) and RA.get("second_member", run["id"]) is None and RA.recent("second_member") == []
    for bad in ("../" + run["id"], run["id"] + ".texts", "", "zz", run["id"].upper(), run["id"] + "/../x"): assert RA.get("first_member", bad) is None, bad
    assert not RA.delete("second_member", run["id"]) and [r["id"] for r in RA.recent("first_member")] == [run["id"]]
    assert RA.delete("first_member", run["id"]) and RA.get("first_member", run["id"]) is None and RA._texts("first_member", run["id"]) == {}

def test_the_routes_serve_the_owner_and_nobody_else(ws, sites, monkeypatch):
    from operator_ai import api_brand as API, member_features as MF, erasure
    RA.SEARCH = engine(sites, dead=())
    run = RA.start("first_member", Q, background=False)
    mine, other = {"username": "first_member", "role": "student"}, {"username": "second_member", "role": "student"}
    v = API.research_run(run["id"], u=mine)
    assert v["status"] == "done" and v["progress"] == {"done": 4, "of": 4} and len(v["sources"]) == 4 and "tries" not in json.dumps(v["steps"]) and "about" not in v
    assert [r["id"] for r in API.research_runs(u=mine)["runs"]] == [run["id"]] and API.research_runs(u=other)["runs"] == []
    for call in (lambda: API.research_run(run["id"], u=other), lambda: API.research_run_delete(run["id"], u=other), lambda: API.research_run("../x", u=mine)):
        with pytest.raises(HTTPException) as e: call()
        assert e.value.status_code == 404
    monkeypatch.setitem(MF.FEATURES, "agent.research", {"visible": False, "why": "test"})
    with pytest.raises(HTTPException) as e: API.research_run(run["id"], u=mine)
    assert e.value.status_code == 404
    with pytest.raises(RA.ResearchError): RA.start("first_member", Q)
    monkeypatch.setitem(MF.FEATURES, "agent.research", {"visible": True})
    assert API.research_run_delete(run["id"], u=mine) == {"deleted": run["id"]}
    assert "research_runs" in erasure.OWNER_SCOPES


# ------------------------------------------------------------------ chat routing
ROUTED = ["compare DEMO Zorblax and DEMO Quibble on pricing", "Compare Kajabi, Teachable and Podia for course hosting", "research Kajabi vs Teachable", "can you research ClickFunnels versus Kartra on pricing",
          "please compare Calendly and Acuity", "look into Notion vs Coda for client portals", "research the best webinar platforms across several sites", "investigate email tools for coaches using multiple sources",
          "do a step by step research on how pilates studios price memberships"]
NOT_ROUTED = ["compare my two offers", "compare these two headlines", "compare my ads this week vs last week", "which is better, option A or B?", "what is a webinar", "research my niche",
              "make me ad creatives", "build my brand kit from @demohandle", "compare https://example.com and https://example.org", "how do I compare prices in my funnel", "write a comparison post about Kajabi vs Teachable",
              "do deep research on Alex Hormozi", "who is the CEO of Stripe", "research", "compare"]

@pytest.mark.parametrize("t", ROUTED)
def test_multi_step_research_asks_reach_the_run(ws, t):
    from operator_ai import agent_research as AR
    got = AR.fast(t, 1, dict(OWNER))
    assert got and got[0]["calls"][0]["tool"] == "research_run", t

@pytest.mark.parametrize("t", NOT_ROUTED)
def test_everything_else_keeps_its_old_path(ws, t):
    from operator_ai import agent_research as AR
    assert AR.fast(t, 1, dict(OWNER)) is None, t

def test_flag_off_nothing_is_caught(ws, monkeypatch):
    from operator_ai import agent_research as AR, member_features as MF
    monkeypatch.setitem(MF.FEATURES, "agent.research", {"visible": False, "why": "test"})
    assert all(AR.fast(t, 1, dict(OWNER)) is None for t in ROUTED)


# ------------------------------------------------------------------ replay through the real chat path
BANNED = re.compile(r"(?<![A-Za-z])(claude|gpt(?:-?\d\w*)?|chatgpt|grok|anthropic|openai|xai|lessons?|modules?|cited|citations?|sops?|gohighlevel|highlevel|ghl|haynes)(?![A-Za-z])", re.I)
JUNK = re.compile(r"\[object Object\]|\bundefined\b|(?<![\w'])None(?![\w'])|\*{3,}|Traceback")

@pytest.fixture
def chat(ws, monkeypatch):
    from operator_ai import agent, db, threads, usage
    monkeypatch.setattr(usage, "billed", lambda *a, **k: contextlib.nullcontext())
    U = dict(OWNER)
    def say(tid, text):
        threads.add_message(tid, "user", text)
        mid = threads.add_message(tid, "assistant", "", meta={"agent": 1, "status": "running"})
        agent.run_turn(tid, mid, U, text)
        r = db.q("SELECT text, meta FROM messages WHERE id=?", (mid,), one=True)
        meta = json.loads(r["meta"] or "{}")
        ev = [e for e in (meta.get("events") or meta.get("blocks") or []) if isinstance(e, dict)]
        return {"text": r["text"] or "", "events": ev, "cards": [e for e in ev if e.get("t") == "card"]}
    say.new = lambda title="chat": threads.create(U, title)
    yield say
    for k in [k for k, t in agent._BUS.items() if t.done]: agent._BUS.pop(k, None)


def test_replay_one_ask_plans_reads_recovers_and_answers_with_sources(chat, sites):
    RA.SEARCH = engine(sites)
    r = chat(chat.new(), Q)
    card = next((c for c in r["cards"] if c.get("kind") == "research_run"), None)
    assert card, r["text"][:300]
    run = RA.get(OWNER["username"], card["id"])
    assert run["status"] == "done" and len(run["sources"]) == 4
    t = r["text"]
    assert "149 dollars a month" in run["answer"] and "59 dollars a month" in run["answer"]            # the checked answer, shown word for word in the card
    assert "read 4 pages on 4 different sites" in t and "every source is listed there" in t
    assert RA.view(run)["sources"][0].keys() >= {"n", "url", "title", "host"} and len({s["url"] for s in run["sources"]}) == 4   # the card lists each source with its link
    assert "I could not read 3 pages" in t and "Next step:" in t and "Nothing was submitted, posted, bought or signed into" in t
    assert not BANNED.search(t) and not JUNK.search(t)
    steps = [e for e in r["events"] if e.get("t") == "step" and "-s" in str(e.get("id") or "")]
    assert steps, "the chat showed no live steps"

def test_replay_when_the_new_path_cannot_start_the_old_research_still_answers(chat, sites, monkeypatch):
    from operator_ai import agent
    def boom(*a, **k): raise RuntimeError("disk full")
    monkeypatch.setattr(RA, "start", boom)
    seen = []
    monkeypatch.setitem(agent.TOOLS, "research", lambda turn, sid, c, user: (seen.append(c), turn.say("Found with the earlier research path."), {"tool": "research", "final": True})[-1])
    r = chat(chat.new(), Q)
    assert seen and "earlier research path" in r["text"] and not any(c.get("kind") == "research_run" for c in r["cards"]) and "RuntimeError" not in r["text"]
