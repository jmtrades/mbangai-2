"""Next round (15 Dec): replays of what was still broken after 53a4851b. Every case types the member's message into a new chat through
the real chat path (threads -> agent.post -> the turn thread), the same way tests/_ru_run.py does; the model and the web are stand-ins.

  1  an advice question that names a dashboard is answered, never built ("Can you explain what a dashboard is")
  2  "What is a CRM" is answered, no web research
  3  a cold-DM question is answered, the social inbox is not opened
  4  a pipeline question is answered, the pipeline view is not opened
  5  "I need more sales" starts goal setup and ends in a saved goal
  6  a profile save never shows empty bold marks, and shows the price the member wrote (not an earnings figure from the same message)
  7  no planner tool crashes on arguments of the wrong type or with made-up values
  8  counts read "1 ad set" / "2 ad sets", never "(s)"
  9  a member never sees the CRM vendor's name on the follow-up connect card or in the reply
  plus: the reply guard knows what the member typed in this turn (it never did: a swallowed error), so their own price is not "invented"."""
import contextlib
import io
import json
import random
import re

import pytest

from tests import _ru_run as R
from tests.exec_fakes import OWNER

VENDOR = re.compile(r"GoHighLevel|Go High Level|HighLevel|LeadConnector|(?<![\w-])GHL(?![\w-])")


@pytest.fixture(scope="module")
def env():
    """The scenario runner's environment, put back afterwards (it swaps the model, the tool table and a few module functions)."""
    from operator_ai import agent, llm, tenancy, usage, client_memory
    keep = {"tools": dict(agent.TOOLS), "call": agent._call_tool, "llm": (llm.chat, llm.stream, llm.available, llm.budget_zero),
            "ten": (tenancy.is_programme, tenancy.programme_mark), "billed": usage.billed,
            "cm": {n: getattr(client_memory, n) for n in ("_search", "_fetch") if hasattr(client_memory, n)}, "re": re._MAXCACHE}
    R.ENV.setup()
    yield R.ENV
    agent.TOOLS.update(keep["tools"]); agent._call_tool = keep["call"]   # tools that registered during the run stay registered
    llm.chat, llm.stream, llm.available, llm.budget_zero = keep["llm"]
    tenancy.is_programme, tenancy.programme_mark = keep["ten"]; usage.billed = keep["billed"]
    for n, f in keep["cm"].items(): setattr(client_memory, n, f)
    re._MAXCACHE = keep["re"]
    try: R.ENV.fail_f.close()
    except Exception: pass


def _chat(env, messages, business="coach", model="clean", stub=False):
    """Types the messages into ONE new chat. -> [{"text", "meta", "tools", "cards", "how", "strings"}] per turn."""
    from operator_ai import agent, tenancy, threads
    keep_tools, keep_call = None, agent._call_tool
    U = dict(OWNER); t = env.tenant(business, True); env.model(model, random.Random(7)); out = []
    try:
        with tenancy.use(t):
            tid0 = threads.create(U, "New chat", source=agent.SOURCE)
            if stub:
                R.say(tid0, U, "zq hello there")   # the first turn loads the tool tables that register late; then every tool is a recorder
                keep_tools = dict(agent.TOOLS); R.stub_tools()
            tid = threads.create(U, "New chat", source=agent.SOURCE)
            for q in messages:
                del R.ROUTE_CALLS[:]
                r = R.say(tid, U, q); sig = R._sig(r["meta"])
                out.append({"text": r["text"], "meta": r["meta"], "tools": sorted(set(sig["tools"]) | set(R.ROUTE_CALLS)), "cards": sig["cards"], "how": sig["how"],
                            "strings": [s for _, s, _ in R.rendered(r["meta"], r["text"])]})
    finally:
        if keep_tools is not None: agent.TOOLS.update(keep_tools); agent._call_tool = keep_call
    return out


def _routed(env, q, **kw): return _chat(env, [q], stub=True, **kw)[0]


# ------------------------------------------------------------------ 1-4: questions are answered
ANSWERED = ["Can you explain what a dashboard is", "can you explain what a dashboard is?", "quick question - is a dashboard better than a nurture sequence",
            "What is a CRM", "what is a crm?", "what does CRM mean", "what should my cold DM be", "what makes a good cold DM?", "what is a pipeline",
            "what should my follow up cadence be"]
ACTION_TOOLS = {"build", "research", "deep_research", "social_inbox", "pipeline", "followup_system", "growth_system", "site_build", "client_research", "browse", "computer"}


@pytest.mark.parametrize("q", ANSWERED)
def test_question_is_answered_not_acted_on(env, q):
    r = _routed(env, q)
    assert not (set(r["tools"]) & ACTION_TOOLS), (q, r["tools"])
    assert r["tools"] in (["quick_answer"], []), (q, r["tools"])
    assert not r["cards"], (q, r["cards"])


@pytest.mark.parametrize("q,tool", [("What is HubSpot", "research"), ("any new DMs?", "social_inbox"), ("what DMs do I have", "social_inbox"),
                                    ("how does my pipeline look", "pipeline"), ("what is in my pipeline", "pipeline")])
def test_real_requests_still_run_their_tool(env, q, tool):
    r = _routed(env, q)
    assert any(tool in x for x in r["tools"]), (q, r["tools"])


def test_trade_terms_do_not_need_the_web():
    from operator_ai import agent_deep_research as D
    for q in ("What is a CRM", "what is a VSL", "What does ROAS mean", "what is SEO"): assert not D.needs_web(q), q
    assert D.needs_web("What is HubSpot")


def test_dashboard_is_this_app_only_when_it_is_theirs():
    from operator_ai import question_gate as G
    assert G.coach_question("Can you explain what a dashboard is") and G.general_question("what makes a good cold DM?") and G.general_question("what is a pipeline")
    for q in ("build me a dashboard", "show my dashboard", "where is my dashboard"): assert not G.coach_question(q) and not G.general_question(q), q


# ------------------------------------------------------------------ 5: a bare want starts goal setup
@pytest.mark.parametrize("q", ["I need more sales", "I want more clients", "we need more bookings for the clinic", "i need more sales asap"])
def test_bare_want_starts_goal_setup(env, q):
    r = _routed(env, q)
    assert "goal_engine_intake" in r["tools"], (q, r["tools"], r["text"][:120])


@pytest.mark.parametrize("q", ["more clients", "help me get clients"])
def test_vague_goal_still_gets_its_free_question(env, q):
    r = _chat(env, [q])[0]
    assert "cost nothing" in r["text"].lower() or any("?" in s for s in r["strings"]), (q, r["text"][:200])


def test_i_need_more_sales_ends_in_a_saved_goal(env):
    from operator_ai import goal_engine as GE, tenancy
    turns = _chat(env, ["I need more sales", "10 more sales by end of March"], business="blank")
    assert "?" in turns[0]["text"], turns[0]["text"][:200]   # one question first
    with tenancy.use(env.tenant("blank", True)):
        goals = [g for g in GE.list_goals(dict(OWNER))]
        titles = [str(g.get("title") or g.get("outcome") or "") for g in goals]
        assert any("more sales" in t.lower() for t in titles), titles
        g = next(g for g in goals if "more sales" in str(g.get("title") or g.get("outcome") or "").lower())
        full = json.dumps(GE.view(dict(OWNER), g["id"]), default=str)
    assert "10 more sales" in full, full[:400]   # the member's own number is kept, as they wrote it


# ------------------------------------------------------------------ 6: the profile save reply
BOILER = "update my business details: we sell boiler repair to homeowners who made £120k last year and want guaranteed results in 30 days, £180"


def _no_empty_bold(text):
    assert "****" not in text and not re.search(r"\*\*\s*\*\*", text), text[:300]
    assert not re.search(r"around\s+for\b|\bfor\s+at\b|\bat\s*\.", text.split("\n")[0]), text[:300]


def test_profile_save_shows_the_price_the_member_wrote(env):
    from operator_ai import member_context, tenancy
    r = _chat(env, [BOILER], business="blank")[0]
    _no_empty_bold(r["text"])
    assert r["text"].startswith("Saved."), r["text"][:200]
    assert "£180" in r["text"] and "120,000" not in r["text"] and "£120k" not in r["text"], r["text"][:300]
    with tenancy.use(env.tenant("blank", True)):
        assert float(member_context.profile(OWNER["username"]).get("price") or 0) == 180


@pytest.mark.parametrize("msg", [
    "My business: I sell a course that will earn you $10,000 a month guaranteed to anyone who wants to get rich quick",
    "my business: we offer a system that makes you £5k a week guaranteed for people who want passive income, £997",
    "My business: I coach busy dads to get fit in 6 weeks, £497, for dads 35-50 with desk jobs."])
def test_profile_save_never_shows_empty_bold(env, msg):
    r = _chat(env, [msg], business="blank")[0]
    _no_empty_bold(r["text"])
    for s in r["strings"]: assert "****" not in s, s[:200]
    assert r["text"].strip(), "blank reply"


def test_price_parser_ignores_earnings_lines():
    from operator_ai import office_chat as O, turn_facts as T
    assert O._price_in(BOILER) == "£180"
    assert O._member_price(BOILER, "£120,000") == "£180"   # the AI's reading never beats what the member wrote as the price
    assert O._member_price("we sell coaching to people who made £120k last year", "£120k") == ""
    assert O._member_price("we sell coaching, five hundred pounds", "£500") == "£500"
    assert T.own_price(BOILER)["amount"] == 180
    assert T.own_price("I sell 1:1 coaching at £300 a month. How should I price a group offer?")["amount"] == 300


def test_guard_knows_what_the_member_typed_this_turn(env):
    """The turn set-up read the member's saved memory with the whole user record instead of the username; the error was swallowed and the
    reply guard ran with no member text at all, so a figure the member had just typed counted as invented."""
    from operator_ai import llm, story_guard
    seen = []
    base = llm.chat
    def chat(system, user, **kw):
        seen.append(story_guard.MEMBER_TEXT.get() or ""); return base(system, user, **kw)
    _chat(env, ["zq hello"], business="blank")   # installs the stand-in model
    llm.chat = chat
    try:
        from operator_ai import agent, tenancy, threads
        with tenancy.use(env.tenant("blank", True)):
            tid = threads.create(dict(OWNER), "New chat", source=agent.SOURCE)
            R.say(tid, dict(OWNER), "my offer is a boiler service plan at £222 a year, what should the headline be")
    finally: llm.chat = base
    assert seen and any("£222" in s for s in seen), seen[:2]


# ------------------------------------------------------------------ 7: planner arguments
HOSTILE = [None, 7, -1, 3.5, True, [], ["a", 1, None], {}, {"x": {"y": [1]}}, "", " ", "x" * 5000, "'; DROP TABLE x;--", "<script>alert(1)</script>", "\x00\U0001F600",
           "{{7*7}}", "None", "undefined", "../../etc/passwd", "http://", "javascript:alert(1)"]
KEYS = ["url", "query", "request", "skill", "question", "kind", "instruction", "prompt", "piece", "text", "title", "target", "playbook", "plan", "offer", "audience", "price",
        "platforms", "keyword", "key", "headline", "flow", "days", "part", "job", "id", "name", "area", "capability", "client_id", "parties", "locked", "launch", "rep",
        "export", "temperature", "asked"]
CRASH = re.compile(r"^(?:TypeError|KeyError|AttributeError|IndexError|NameError|UnboundLocalError|ZeroDivisionError|RecursionError)\b", re.M)


def test_call_args_coerce():
    from operator_ai import call_args as C
    c = C.coerce({"tool": "research", "query": 7, "request": ["a"], "skill": {"x": 1}, "days": {"x": 1}, "platforms": True, "launch": "false", "locked": [1],
                  "url": "http://x\x00y", "client_id": 5, "price": 3.5, "kind": None, "unknown": {"kept": 1}, 9: "x", "text": "t" * 50000})
    assert c == {"tool": "research", "query": "7", "launch": False, "url": "http://xy", "client_id": 5, "price": "3.5", "kind": None, "unknown": {"kept": 1}, "text": "t" * 20000}
    assert C.coerce({"tool": {"x": 1}})["tool"] == "" and C.coerce("nope") == {} and C.coerce(None) == {}
    assert C.coerce({"tool": "x", "days": "14", "platforms": "facebook", "asked": ["a", 1, None, {"q": 1}]}) == {"tool": "x", "days": 14, "platforms": ["facebook"], "asked": ["a", "1", {"q": 1}]}
    assert C.coerce({"tool": "x", "days": 10 ** 9, "max_tokens": "lots"}) == {"tool": "x"}


def test_every_planner_tool_survives_hostile_arguments(env):
    """One hostile call per tool (wrong types, missing values, made-up names, a null byte, 5,000 characters), typed through the chat with a
    stand-in planner. The turn must finish with something to read, and nothing may raise a programming error on the way."""
    from operator_ai import agent, llm, tenancy, threads
    rng = random.Random(1215); U = dict(OWNER); t = env.tenant("coach", True); env.model("clean", random.Random(7)); bad = []
    with tenancy.use(t):
        R.say(threads.create(U, "New chat", source=agent.SOURCE), U, "zq handle the thing for me please")   # loads the tool tables that register late
        names = sorted(agent.TOOLS); base = llm.chat
        assert len(names) > 100, len(names)
        for i, tool in enumerate(names):
            call = {"tool": tool}
            for k in KEYS:
                if i % 3 == 0 or rng.random() < 0.6: call[k] = rng.choice(HOSTILE if i % 3 else HOSTILE[:9])
            def chat(system, user, json_mode=False, _c=call, **kw):
                if json_mode and "NEW MESSAGE" in str(user): return {"action": "tools", "calls": [dict(_c)], "say": "On it."}, {}
                return base(system, user, json_mode=json_mode, **kw)
            llm.chat = chat; err = io.StringIO()
            try:
                with contextlib.redirect_stderr(err):
                    r = R.say(threads.create(U, "New chat", source=agent.SOURCE), U, f"zq handle the thing number {i} for me please")
            finally: llm.chat = base
            st = (r.get("meta") or {}).get("status"); m = CRASH.search(err.getvalue())
            if st != "done" or not (r.get("text") or "").strip() or m:
                bad.append((tool, st, (r.get("text") or "")[:80], m.group(0) if m else "", [l.strip() for l in err.getvalue().splitlines() if 'File "' in l][-1:]))
    assert not bad, bad


@pytest.mark.parametrize("call", [
    {"tool": "ad_research", "query": -1, "request": [], "offer": 3.5, "kind": {"x": 1}},
    {"tool": "research_ads", "request": None, "url": True},
    {"tool": "creative", "kind": 3.5, "request": {"x": 1}, "piece": ["a"], "prompt": 7},
    {"tool": "creative_plan", "platforms": True, "request": 7},
    {"tool": "build", "skill": {"x": {"y": [1]}}, "request": ["a", 1]},
    {"tool": "growth_task", "key": 3.5}, {"tool": "strategist", "flow": "javascript:alert(1)"}, {"tool": "ex_connect", "area": ["x"]},
    {"tool": "ex_permission", "area": "\U0001F600"}, {"tool": "schedule", "request": None}, {"tool": "challenge_build", "days": {"x": 1}, "request": 7}])
def test_named_tools_take_bad_arguments(env, call):
    from operator_ai import agent, llm, tenancy, threads
    U = dict(OWNER); t = env.tenant("coach", True); env.model("clean", random.Random(7))
    with tenancy.use(t):
        R.say(threads.create(U, "New chat", source=agent.SOURCE), U, "zq handle the thing for me please")
        assert call["tool"] in agent.TOOLS, call["tool"]
        base = llm.chat
        def chat(system, user, json_mode=False, **kw):
            if json_mode and "NEW MESSAGE" in str(user): return {"action": "tools", "calls": [dict(call)], "say": "On it."}, {}
            return base(system, user, json_mode=json_mode, **kw)
        llm.chat = chat; err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                r = R.say(threads.create(U, "New chat", source=agent.SOURCE), U, "zq handle the other thing for me please")
        finally: llm.chat = base
    assert (r["meta"] or {}).get("status") == "done" and r["text"].strip(), (r["meta"].get("status"), r["text"][:120])
    assert not CRASH.search(err.getvalue()), err.getvalue()[-600:]


# ------------------------------------------------------------------ 8: singular and plural
def test_counts_read_properly():
    from operator_ai import plurals as P
    assert P.n(1, "ad set") == "1 ad set" and P.n(2, "ad set") == "2 ad sets" and P.n(0, "draft") == "0 drafts"
    assert P.n(1, "person") == "1 person" and P.n(3, "person") == "3 people" and P.n(2, "DM") == "2 DMs" and P.n(2, "reply") == "2 replies"
    assert P.verb(1) == "is" and P.verb(4) == "are"
    assert P.tidy("1 ad set(s) and 3 draft(s)") == "1 ad set and 3 drafts"


def test_no_member_string_is_built_with_a_bracket_s():
    """No f-string in the app writes "{n} thing(s)" any more (log lines with %d and the two prompts written for the model are not member text)."""
    import pathlib
    root = pathlib.Path(__file__).resolve().parent.parent / "operator_ai"
    allowed = {("agents/reviewer.py", "question(s)"), ("deep_review.py", "(s)")}
    hits = []
    for p in root.rglob("*.py"):
        rel = p.relative_to(root).as_posix()
        for i, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if re.search(r"\{[^{}\"']{1,80}\}\s+[A-Za-z][A-Za-z -]{0,30}\(s\)", line) and not any(rel == a for a, _ in allowed): hits.append(f"{rel}:{i}: {line.strip()[:110]}")
    assert not hits, hits[:10]


# ------------------------------------------------------------------ 9: the CRM vendor is never named to a member
def test_followup_connect_card_never_names_the_crm_vendor(env):
    r = _chat(env, ["build me a follow up system"], business="coach")[0]
    assert "ex_connect" in r["cards"], (r["cards"], r["text"][:160])
    named = [s[:120] for s in r["strings"] if VENDOR.search(s)]
    assert not named, named
    card = next(e for e in r["meta"]["events"] if isinstance(e, dict) and e.get("t") == "card" and e.get("kind") == "ex_connect")
    area = card["area"]
    assert area["conn"] == "ghl" and area["id"] == "ghl_full"   # the connection itself is unchanged
    assert "CRM" in area["label"], area["label"]


def test_vendor_name_filter_wording():
    from operator_ai import whitelabel as W
    assert W.text("GoHighLevel") == "Your CRM" and W.text("HighLevel") == "Your CRM"
    assert W.text("GHL agency or sub-account admin login") == "Your CRM agency or sub-account admin login"
    assert W.text("Connect your GoHighLevel to send follow-ups in GHL.") == "Connect your CRM to send follow-ups in your CRM."
    assert W.text("It will run on your LIVE GoHighLevel once you tap Approve.") == "It will run on your LIVE CRM once you tap Approve."
    assert W.text("I added Sam to GoHighLevel's pipeline. The GoHighLevel CRM is live.") == "I added Sam to your CRM pipeline. Your CRM is live."
    assert W.text("the high-level plan") == "the high-level plan"
    assert W.text("See https://marketplace.gohighlevel.com/x") == "See https://marketplace.gohighlevel.com/x"   # links are left alone
    o = W.obj({"conn": "ghl", "area": "ghl_full", "label": "GoHighLevel", "messages": [{"role": "user", "text": "connect my GoHighLevel"}]})
    assert o == {"conn": "ghl", "area": "ghl_full", "label": "Your CRM", "messages": [{"role": "user", "text": "connect my GoHighLevel"}]}   # ids and the member's own words stay


# ---- found by the 7,400-scenario re-run on the fixed code (15 Dec) ----

AD_PASTE = ("Tired of chasing clients? Our simple three step system helps local service businesses book more jobs without cold calling. We set up one page, "
            "one offer and one follow up sequence. Book a free call today.")


@pytest.mark.parametrize("q", ["analyse mes publicités\n\n" + AD_PASTE, "review my ads\n\n" + AD_PASTE, "thoughts?\n\n" + AD_PASTE,
                               "what should my follow up cadence be - no wait don't do that. Actually yes do it. No don't.",
                               "build me a follow up system - actually no, never mind"])
def test_pasted_copy_or_a_called_off_ask_never_switches_a_follow_up_system_on(env, q):
    """A pasted ad that says "one follow up sequence" built a follow-up system and switched it on; so did an ask that ended in "No don't"."""
    r = _routed(env, q)
    assert "followup_system" not in r["tools"] and "ex_connect" not in r["cards"], (q[:60], r["tools"], r["cards"])
    assert "follow-up system is built" not in r["text"], r["text"][:200]


@pytest.mark.parametrize("q", ["build me a follow up system", "set up automated follow ups for new leads", "build me a follow up system - no wait don't. Actually yes do it",
                               "Here is my situation: leads come in and nobody chases them.\n\nBuild me a follow-up sequence for new leads please"])
def test_a_real_follow_up_ask_is_still_built(env, q):
    r = _routed(env, q)
    assert "followup_system" in r["tools"] or "ex_table" in r["cards"], (q[:60], r["tools"], r["cards"])


def test_follow_up_ask_part_and_called_off_units():
    from operator_ai import growth_systems as G
    assert G.wants("build me a follow up system") == "followup"
    assert G.wants("review my ads\n\n" + AD_PASTE) is None                      # the match is in the pasted block, not in the ask
    assert G.wants("build me a follow up system\n\n" + AD_PASTE) == "followup"  # the ask itself names it
    assert G.called_off("do it. No don't.") and G.called_off("never mind") and not G.called_off("no wait don't. Actually yes do it")
    assert not G.called_off("build me a follow up system")


@pytest.mark.parametrize("q,name", [("is this where I type? ok so new client: DEMO Skrimble Roofing Co - is that right?", "DEMO Skrimble Roofing Co"),
                                    ("sorry I'm not very technical, add DEMO Ombrel Dental as a client where do I click", "DEMO Ombrel Dental"),
                                    ("i dont really get how this works but new client: DEMO Thackett Coaching", "DEMO Thackett Coaching"),
                                    ("new client: DEMO Quibbleton Yoga", "DEMO Quibbleton Yoga")])
def test_an_unsure_member_still_gets_the_client_added_with_the_exact_name(env, q, name):
    """"is this where I type? ok so new client: X - is that right?" was answered as a question and nothing was added."""
    from operator_ai.areas import clients
    tool, args = clients.parse(q, dict(OWNER))
    assert tool == "client_add" and args["name"] == name, (tool, args)
    r = _routed(env, q)
    assert "client_add" in r["tools"] and "quick_answer" not in r["tools"], r["tools"]


def test_removing_a_client_stays_strict():
    from operator_ai.areas import clients
    assert clients.parse("is this where I type? ok so remove client DEMO Skrimble Roofing Co - is that right?", dict(OWNER))[0] != "client_remove"


TRACE = "Traceback (most recent call last):\n  File \"/app/x.py\", line 1, in <module>\nKeyError: 'x'"


def test_a_stack_trace_in_a_model_answer_never_reaches_the_member(env):
    """The stand-in model answers with a stack trace; the member's reply holds no file path, line number or error name."""
    from operator_ai import agent, llm, tenancy, threads
    assert agent.safe("Here is your plan.\n" + TRACE + "\nStart with one offer.") == "Here is your plan.\nStart with one offer."
    assert agent.safe('File "/app/x.py", line 1, in <module>KeyError: \'x\'') == ""
    env.model("clean", random.Random(7)); keep = (llm.chat, llm.stream)
    U = dict(OWNER); t = env.tenant("coach", True)
    def chat(system, user, json_mode=False, **kw): return ({"action": "reply", "reply": TRACE + "\nKeep your offer to one sentence."}, {}) if json_mode else (TRACE + "\nKeep your offer to one sentence.", {})
    def stream(system, user, **kw):
        yield TRACE + "\nKeep your offer to one sentence."
    try:
        llm.chat, llm.stream = chat, stream
        with tenancy.use(t):
            tid = threads.create(U, "New chat", source=agent.SOURCE)
            r = R.say(tid, U, "how do I make my offer clearer in one line")
    finally:
        llm.chat, llm.stream = keep
    seen = " ".join(s for _, s, _ in R.rendered(r["meta"], r["text"]))
    assert r["meta"].get("status") == "done" and seen.strip()
    for bad in ('File "', "line 1", "KeyError", "Traceback", "/app/x.py"): assert bad not in seen, (bad, seen[:300])


def test_a_member_who_pastes_a_trace_can_still_be_answered_about_it():
    from operator_ai import agent, story_guard
    tok = story_guard.MEMBER_TEXT.set("what does this mean?\n" + TRACE)
    try: assert "KeyError" in agent.safe("That error means the key 'x' is missing:\n" + TRACE)
    finally: story_guard.MEMBER_TEXT.reset(tok)


@pytest.mark.parametrize("ask,answer,number", [("get me more clients", "in 6 weeks, 20 new clients.", "20 new clients"),
                                               ("help me grow", "an extra 10 sales a month by the end of March", "10 sales")])
def test_a_number_and_a_date_after_the_vague_goal_question_become_the_goal(env, ask, answer, number):
    """"get me more clients" got its one free question; the answer "in 6 weeks, 20 new clients." was coached and no goal was recorded."""
    from operator_ai import goal_engine as GE, tenancy
    before = None
    U = dict(OWNER); t = env.tenant("coach", True)
    with tenancy.use(t): before = {g["id"] for g in GE.list_goals(U)}
    out = _chat(env, [ask, answer])
    assert not out[0]["tools"] and "goal_engine" not in out[0]["cards"], out[0]["tools"]            # the free question, nothing built
    assert "goal_engine_intake" in out[1]["tools"] and "goal_engine" in out[1]["cards"], (out[1]["tools"], out[1]["cards"])
    with tenancy.use(t):
        new = [g for g in GE.list_goals(U) if g["id"] not in before]
        assert len(new) == 1 and len((new[0].get("title") or new[0].get("outcome") or "").split()) >= 2, new
        assert number in json.dumps(GE.view(U, new[0]["id"]), default=str), number                     # the member's own number is kept


@pytest.mark.parametrize("answer", ["not enough leads, I get about 5 leads a week", "leads not booking", "calls not closing tbh"])
def test_the_answer_to_which_step_is_stuck_is_coached_not_a_lead_search(env, answer):
    """The app asked which step is stuck; "not enough leads, about 5 a week" ran a lead search ("Lead search isn't connected yet")."""
    from operator_ai import agent, tenancy, threads
    U = dict(OWNER); t = env.tenant("coach", True); env.model("clean", random.Random(7))
    with tenancy.use(t):
        tid = threads.create(U, "New chat", source=agent.SOURCE)
        r0 = R.say(tid, U, "get me more clients"); assert r0["text"].startswith(agent.VAGUE_REPLY[:40])
        p, how = agent.plan(answer, tid, U)
    tools = [c.get("tool") for c in p.get("calls") or []]
    assert tools == ["coach"] and answer.rstrip(".") in p["calls"][0]["question"], (tools, p)


@pytest.mark.parametrize("answer,tool", [("build me a landing page for my free guide", "site_build"), ("can you find me 10 leads", "prospect_find")])
def test_a_real_request_after_the_vague_goal_question_still_runs(env, answer, tool):
    out = _chat(env, ["get me more clients", answer], stub=True)
    assert tool in out[1]["tools"], out[1]["tools"]


@pytest.mark.parametrize("q,name,note", [
    ("i dont really get how this works but 🚀 add a client called DEMO Yttrium Fox Studios 🙏👀😅 - is that right?", "DEMO Yttrium Fox Studios", None),
    ("🚀 add a client called DEMO Yttrium Fox Studios 🙏", "DEMO Yttrium Fox Studios", None),
    ("So a bit of background. I started this about two years ago after leaving my old job and it has been up and down since. Some months are good "
     "and some are really slow. Add DEMO Ombrel & Thackett Roofing as a client", "DEMO Ombrel & Thackett Roofing", None),
    ("new client: DEMO Acme Co. Ltd", "DEMO Acme Co. Ltd", None), ("add a new client called DEMO Smith & Co. Building Services", "DEMO Smith & Co. Building Services", None),
    ("new client: DEMO St. Ives Bakery", "DEMO St. Ives Bakery", None),
    ("add a new client called DEMO Sam Patel. He prefers morning calls.", "DEMO Sam Patel", "He prefers morning calls")])
def test_client_name_is_kept_exactly_whatever_surrounds_it(q, name, note):
    from operator_ai.areas import clients
    tool, args = clients.parse(q, dict(OWNER))
    assert tool == "client_add" and args["name"] == name and args.get("note") == note, (tool, args)


def test_a_sentence_that_only_ends_like_an_add_is_not_a_client():
    from operator_ai.areas import clients
    assert clients.parse("We had a call yesterday. Add a row to Airtable", dict(OWNER)) == (None, None)
    assert clients.parse("My week was slow. Add more leads to my pipeline", dict(OWNER)) == (None, None)


@pytest.mark.parametrize("q", ["review vsl", "review ad", "review loom", "check my vsl", "review vsl script pls", "roast landing page"])
def test_a_short_review_ask_reviews_and_never_builds_a_new_one(env, q):
    """"review vsl" answered "On it. Building your VSL script now."."""
    for model in ("clean", "off"):
        out = _chat(env, [q], stub=True, model=model)
        assert "review_work" in out[0]["tools"] and "build" not in out[0]["tools"], (model, out[0]["tools"])


@pytest.mark.parametrize("q", ["check my emails", "look at my offer", "read my ads", "find me a vsl example", "show me how to write a vsl"])
def test_looking_at_something_never_builds_it(env, q):
    """"check my emails" answered "On it. Building your sales copy now."."""
    for model in ("clean", "off"):
        out = _chat(env, [q], stub=True, model=model)
        assert not ({"build", "site_build", "creative"} & set(out[0]["tools"])), (model, out[0]["tools"])


@pytest.mark.parametrize("q", ["write my ads", "fix my vsl", "write me a vsl script"])
def test_a_making_ask_still_builds(env, q):
    out = _chat(env, [q], stub=True, model="off")
    assert {"build", "copywriter"} & set(out[0]["tools"]) or out[0]["cards"], out[0]["tools"]


@pytest.mark.parametrize("q", ["sorry I'm not very technical, can you add my client DEMO Nyxholm Physio", "could you please add my client DEMO Nyxholm Physio",
                               "can you add a new client called DEMO Nyxholm Physio"])
def test_can_you_add_my_client_adds_the_client(q):
    from operator_ai.areas import clients
    tool, args = clients.parse(q, dict(OWNER))
    assert tool == "client_add" and args["name"] == "DEMO Nyxholm Physio", (tool, args)


def test_add_my_client_list_is_not_a_client_called_list():
    from operator_ai.areas import clients
    assert clients.parse("add my client list to the CRM", dict(OWNER)) == (None, None)


@pytest.mark.parametrize("q", ["sorry I'm not very technical, pricing help? where do I click", "pricing help? where do I click"])
def test_a_keyword_question_is_answered_when_the_ai_is_off(env, q):
    out = _chat(env, [q], stub=True, model="off")
    assert "build" not in out[0]["tools"], out[0]["tools"]


def test_member_workspace_reply_never_says_sop_unless_the_member_did(monkeypatch):
    from operator_ai import agent, attribution, story_guard
    monkeypatch.setattr(attribution, "hide_lessons", lambda user=None: True)
    out = agent.safe("Set this up once. See the SOP for onboarding, then write an SOP for sales. Keep your SOPs short.")
    assert "SOP" not in out and "step-by-step guide" in out and "an step" not in out, out
    tok = story_guard.MEMBER_TEXT.set("write me an SOP for onboarding")
    try: assert "SOP" in agent.safe("Here is your SOP for onboarding.")
    finally: story_guard.MEMBER_TEXT.reset(tok)


def test_member_visible_labels_do_not_say_sop_or_lessons():
    from operator_ai import build_kit
    import pathlib, operator_ai
    root = pathlib.Path(operator_ai.__file__).parent
    labels = [l for _, l in build_kit.DOCS + build_kit.TOOL_DOCS]
    assert labels and not [l for l in labels if re.search(r"\bSOPs?\b|\blessons?\b|\bmodules?\b", l)], labels
    for f, bad in (("agent_methodlab.py", 'label="Writing the SOP"'), ("agent_plus.py", "sourced from the lessons")): assert bad not in (root / f).read_text(encoding="utf-8")


def test_step_wording_for_members_is_whole_text():
    from operator_ai import agent
    fn = next(getattr(agent, n) for n in dir(agent) if callable(getattr(agent, n)) and (getattr(agent, n).__doc__ or "").startswith("t963u: a progress label/detail a member may see"))
    assert fn("Finding the right lessons") == "Finding what applies"
    assert fn("Programme method: the answer rests on 1 method note; marked partial coverage (provenance: method), charged as a coach answer.") == ""
    status = fn("AI off: answered from the programme framework 'Webinar funnel', 1 lesson citation checked at the cited line.")
    assert status == "Answer prepared."
    assert not any(x in status.lower() for x in ("programme", "lesson", "citation", "cited", "framework"))


@pytest.mark.parametrize("junk", ["undefined", "null", "NaN", " [object Object] ", "****"])
def test_a_junk_literal_from_the_model_is_never_the_answer(env, junk):
    from operator_ai import agent, llm, tenancy, threads
    assert agent.safe(junk) == ""
    env.model("clean", random.Random(7)); keep = (llm.chat, llm.stream)
    U = dict(OWNER); t = env.tenant("coach", True)
    def chat(system, user, json_mode=False, **kw): return ({"action": "reply", "reply": junk}, {}) if json_mode else (junk, {})
    def stream(system, user, **kw):
        yield junk
    try:
        llm.chat, llm.stream = chat, stream
        with tenancy.use(t):
            tid = threads.create(U, "New chat", source=agent.SOURCE)
            r = R.say(tid, U, "how do I make my offer clearer in one line")
    finally:
        llm.chat, llm.stream = keep
    seen = [s.strip() for _, s, _ in R.rendered(r["meta"], r["text"])]
    assert junk.strip() not in seen and (r["text"] or "").strip(), seen[:5]


def test_goal_ask_after_a_long_preamble_starts_goal_setup(env):
    pre = ("So a bit of background. I started this about two years ago after leaving my old job and it has been up and down since. Some months are good "
           "and some are really slow and I never know which one is coming. I have tried posting more and I have tried a few ads but nothing sticks. ")
    out = _chat(env, [pre + "Can you get me more clients?", "10 clients by 28 February 2027"])
    assert "goal_engine_intake" in out[0]["tools"], out[0]["tools"]
    assert "goal_engine" in out[1]["cards"], (out[1]["tools"], out[1]["cards"])


def test_a_deadline_alone_after_the_vague_goal_question_starts_goal_setup(env):
    out = _chat(env, ["get me more clients", "within 90 days", "12 new clients"])
    assert "goal_engine_intake" in out[1]["tools"], out[1]["tools"]
    assert "goal_engine" in out[2]["cards"], (out[2]["tools"], out[2]["cards"])


def test_typoed_client_word_still_adds_with_the_exact_name():
    from operator_ai.areas import clients
    tool, args = clients.parse("add DEMO Vantlecroft Bakery as a cilent pls", dict(OWNER))
    assert tool == "client_add" and args["name"] == "DEMO Vantlecroft Bakery", (tool, args)


def test_prompt_list_for_a_member_has_no_internal_reference(monkeypatch):
    from operator_ai import prompt_library as P
    assert P.verify_lock() == []


def test_home_card_a_student_reads_never_says_lesson():
    import pathlib
    src = (pathlib.Path(__file__).resolve().parent.parent / "web" / "src" / "views" / "Home.tsx").read_text(encoding="utf-8")
    line = next(l for l in src.splitlines() if 'k: "coach"' in l)
    assert not re.search(r"\blessons?\b|\bmodules?\b", line, re.I), line


def test_the_same_goal_ask_sent_twice_makes_one_goal(env):
    """A double click / resend of "help me get 20 new clients in 6 weeks" made two goals."""
    from operator_ai import goal_engine as GE, tenancy
    U = dict(OWNER); t = env.tenant("coach", True)
    with tenancy.use(t): before = {g["id"] for g in GE.list_goals(U)}
    out = _chat(env, ["help me get 20 new clients in 6 weeks", "help me get 20 new clients in 6 weeks"])
    assert "goal_engine" in out[0]["cards"] and "goal_engine" in out[1]["cards"], [o["cards"] for o in out]
    with tenancy.use(t): assert len([g for g in GE.list_goals(U) if g["id"] not in before]) == 1


def test_a_different_goal_in_the_same_chat_is_still_a_new_goal(env):
    from operator_ai import goal_engine as GE, tenancy
    U = dict(OWNER); t = env.tenant("coach", True)
    with tenancy.use(t): before = {g["id"] for g in GE.list_goals(U)}
    _chat(env, ["help me get 20 new clients in 6 weeks", "help me get 40 new clients in 12 weeks"])
    with tenancy.use(t): assert len([g for g in GE.list_goals(U) if g["id"] not in before]) == 2


def test_member_workspace_insights_and_assistant_lines_do_not_say_lesson(monkeypatch):
    from operator_ai import assistant_insights as AI, attribution
    import pathlib, operator_ai
    monkeypatch.setattr(attribution, "hide_lessons", lambda user=None: True)
    md = AI.markdown({"days": 30, "questions": 1, "members": 1, "topics": [], "top_questions": [], "knowledge_gaps": [], "content_ideas": []})
    assert not re.search(r"\blessons?\b", md, re.I), md
    assert "profile and the lessons" not in (pathlib.Path(operator_ai.__file__).parent / "agent_plus.py").read_text(encoding="utf-8")


def test_vague_ask_after_a_long_preamble_is_coached_with_the_ai_off(env):
    pre = ("So a bit of background. I started this about two years ago after leaving my old job and it has been up and down since. Some months are good "
           "and some are really quiet and I never know why. I have tried posting more, I tried a few ads that a friend set up, and my partner thinks I "
           "should raise my prices. ")
    out = _chat(env, [pre + "get me more clients"], stub=True, model="off")
    assert "build" not in out[0]["tools"], out[0]["tools"]


def test_what_the_assistant_said_is_never_counted_as_the_members_own_words(env):
    """The full suite caught it: once the member's saved memory was read into "what the member told us", chat recaps came with it,
    and a recap quotes the assistant's reply. A claim the assistant made earlier would then pass as the member's own."""
    from operator_ai import member_memory as MM, story_guard, tenancy
    U = dict(OWNER); t = env.tenant("coach", True)
    with tenancy.use(t):
        MM.save(U["username"], "conversation", 'Chat "x" (1 message from you): you asked "hi"; I answered: we have solved it for hundreds of patients', "auto")
        MM.save(U["username"], "fact", "My clinic is in Leeds", "auto")
    _chat(env, ["what should I post this week?"], stub=True)
    with tenancy.use(t):
        said = [r["text"] for r in MM.list_(U["username"], kinds=MM.MEMBER_SAID)]
    assert any("Leeds" in x for x in said) and not any("hundreds of patients" in x for x in said)
    import pathlib
    src = (pathlib.Path(MM.__file__).parent / "agent.py").read_text(encoding="utf-8")
    assert "kinds=_mmm.MEMBER_SAID" in src and story_guard.MEMBER_TEXT is not None
