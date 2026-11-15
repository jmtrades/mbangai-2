"""capmap-v1: course playbook store, routing, builder attachment, generic playbook runner, licence scrub for member workspaces,
practice actions for key-gated capabilities. Offline (lexical matcher, rules writer)."""
import json, re, uuid
from operator_ai import agent, capmap, db, mbang, tenancy

ITEMS = [
    {"id": "WEB-9001", "category": "webinar", "kind": "framework", "title": "Use the framework: Chat segmentation prompt in the webinar opening",
     "desc": "Ask the webinar audience to type 1 or 2 in the chat to segment beginners from experienced buyers",
     "steps": ["Ask viewers to type 1 in the chat if they are a beginner and 2 if they have tried before, as MBang does in every webinar opening."],
     "cites": ["course/transcripts/x.txt L1-4 (Webinar lesson)"], "lesson": "Webinar lesson", "deliverable": "Webinar plan", "executor": "build:webinar", "needs_keys": ""},
    {"id": "EML-9002", "category": "email_sms", "kind": "procedure", "title": "Send a no-show recovery sequence within the hour",
     "desc": "When a booked prospect misses the call, send a recovery sequence of three messages within the hour to rebook them",
     "steps": ["Message the no-show within an hour with a rebook link.", "Follow up on day two with a short check-in."],
     "cites": ["sops/no_show.md §2"], "lesson": "", "deliverable": "Email/SMS sequence (drafts, approval-gated)", "executor": "tool:email_sequence", "needs_keys": "email_send"},
    {"id": "KPI-9003", "category": "kpis_reporting", "kind": "metric", "title": "Track the application to booked call rate weekly",
     "desc": "Application to booked call rate: booked calls divided by applications, tracked every week", "steps": ["Booked calls / applications"],
     "cites": ["sops/kpis.md §1"], "lesson": "", "deliverable": "KPI tracker", "executor": "tool:growth_task", "needs_keys": ""},
]

def _seed():
    from tests.test_parity_v3 import client
    client("owner"); capmap.seed(ITEMS, None, version=1)

def test_seed_and_lexical_match():
    _seed()
    assert capmap.stats()["playbooks"] == 3
    (pb, s), = capmap.match("Help me send a no-show recovery sequence for my business. Build me what I need.")
    assert pb["id"] == "EML-9002" and s > 0.8
    assert capmap.match("chat segmentation in my webinar", skill="webinar")[0][0]["id"] == "WEB-9001"
    assert capmap.public_name(ITEMS[0]["title"]) == "Chat segmentation prompt in the webinar opening"

def test_route_replaces_the_dead_end_and_keeps_existing_routes():
    _seed()
    with db.use(db.DB):
        p = agent.plan_rules("no-show recovery sequence within the hour", 0, True)
        assert p["calls"][0]["tool"] == "run_playbook" and p["calls"][0]["playbook"] == "EML-9002"
        assert agent.plan_rules("hmm", 0, True)["action"] == "clarify"
        assert agent.plan_rules("Build my webinar", 0, True)["calls"][0] == {"tool": "build", "skill": "webinar", "request": "Build my webinar"}
        p, how = agent.plan("Help me with this for my business: chat segmentation prompt in the webinar opening. Build me what I need.", 0, {"username": "x", "role": "owner"})
        assert p["calls"][0]["tool"] == "build" and p["calls"][0]["skill"] == "webinar" and p["calls"][0]["playbook"] == "WEB-9001"
        assert capmap.route("review my webinar chat segmentation prompt") is None

def test_owner_build_follows_the_playbook_with_citations():
    _seed()
    with db.use(db.DB):
        out = mbang.run("chat segmentation prompt in my webinar", {"username": "owner_cap", "role": "owner"}, ["webinar"], playbook="WEB-9001", pb_score=0.9)
        d = mbang.deliverable(out["deliverables"][0]["id"])
        assert d["meta"]["playbook"]["id"] == "WEB-9001" and "## The play:" in d["markdown"] and "course/transcripts/x.txt" in d["markdown"]

def test_runner_writes_sequence_drafts_and_practice_action():
    _seed()
    with db.use(db.DB):
        from operator_ai import llm
        with llm.offline(): out = capmap.run("EML-9002", "no-show recovery sequence", {"username": "owner_cap", "role": "owner"})
        d = mbang.deliverable(out["deliverables"][0]["id"])
        assert d["skill"] == "playbook" and d["skill_title"] == "Playbook" and d["meta"]["playbook"]["needs_keys"] == "email_send"
        q = db.q("SELECT * FROM queue WHERE id IN (%s)" % ",".join("?" * len(d["meta"]["queued"])), tuple(d["meta"]["queued"]))
        assert any(r["channel"] == "practice" for r in q) and all(r["status"] in ("pending", "blocked_guardrail") for r in q)
        with llm.offline(): t = capmap.run("KPI-9003", "track application to booked call rate", {"username": "owner_cap", "role": "owner"})
        md = mbang.deliverable(t["deliverables"][0]["id"])["markdown"]
        assert "| Measure | Formula |" in md

def test_member_workspace_never_sees_course_text_or_names():
    _seed()
    tid = "capt-" + uuid.uuid4().hex[:6]
    tenancy.provision(tid, "DEMO Capmap test", kind="client", kb_scope="own", by="test")
    with tenancy.use(tid):
        from operator_ai import llm
        with llm.offline():
            out = mbang.run("chat segmentation prompt in my webinar", {"username": "m1", "role": "owner"}, ["webinar"], playbook="WEB-9001")
            o2 = capmap.run("WEB-9001", "chat segmentation", {"username": "m1", "role": "owner"})
        for o in (out, o2):
            md = mbang.deliverable(o["deliverables"][0]["id"])["markdown"]
            assert "## The play: Chat segmentation prompt" in md or md.startswith("# Chat segmentation prompt")
            assert not re.search(r"MBang(?! AI\b)", md) and "course/transcripts" not in md   # the product name "MBang AI" is allowed; the person is not and "type 1 in the chat" not in md.lower()
        assert not re.search(r"MBang(?! AI\b)", capmap.guidance(capmap.get("WEB-9001")))

def test_net_builds_the_playbook_when_a_readout_tool_saves_nothing(monkeypatch):
    _seed()
    from tests.test_agent import turn as say
    from tests.test_parity_v3 import client
    c = client("owner")
    monkeypatch.setattr(agent, "plan", lambda text, tid, user: ({"action": "tools", "calls": [{"tool": "pipeline"}]}, "rules"))
    _, m = say(c, "track the application to booked call rate weekly")
    ev = (m.get("meta") or {}).get("events") or []
    tools = [e.get("tool") for e in ev if e.get("tool")]
    assert "pipeline" in tools and "run_playbook" in tools
    assert any(e.get("t") == "deliverable" for e in ev)

def test_send_guard_lets_a_capability_build_through():
    _seed()
    from tests.test_agent import turn as say
    from tests.test_parity_v3 import client
    c = client("owner")
    _, m = say(c, "Help me send a no-show recovery sequence within the hour for my business. Build me what I need.")
    assert "I don't send or post anything" not in (m.get("text") or "")
    _, m2 = say(c, "send it now to everyone")
    assert "approval" in (m2.get("text") or "").lower()

def test_public_name_drops_the_sop_label():
    assert capmap.public_name("Apply Pro Tips — Hammer Them Ad Strategy") == "Apply Pro Tips"

def test_growth_task_follows_a_strongly_named_play(monkeypatch):
    _seed()
    from tests.test_agent import turn as say
    from tests.test_parity_v3 import client
    c = client("owner")
    monkeypatch.setattr(agent, "plan", lambda text, tid, user: ({"action": "tools", "calls": [{"tool": "growth_task", "key": "offer", "request": text}]}, "rules"))
    _, m = say(c, "no-show recovery sequence within the hour")
    ids = [e["id"] for e in (m.get("meta") or {}).get("events") or [] if e.get("t") == "deliverable"]
    with db.use(db.DB): d = mbang.deliverable(ids[0])
    assert d["meta"]["playbook"]["id"] == "EML-9002" and "EML-9002" not in d["title"]

def test_how_do_i_set_up_coaches_then_offers_and_yes_builds(monkeypatch):
    _seed()
    from tests.test_agent import turn as say
    from tests.test_parity_v3 import client
    c = client("owner")
    real = agent.plan
    monkeypatch.setattr(agent, "plan", lambda text, tid, user: ({"action": "tools", "calls": [{"tool": "coach", "question": text}]}, "rules")
                        if text.lower().startswith("how do i") else real(text, tid, user))
    tid, m = say(c, "How do I set up a no-show recovery sequence within the hour?")
    ev = (m.get("meta") or {}).get("events") or []
    assert {e.get("tool") for e in ev if e.get("tool")} == {"coach"} and not any(e.get("t") == "deliverable" for e in ev)
    assert "build it now" in (m.get("text") or "").lower() and any(e.get("t") == "offer_build" for e in ev)
    _, m2 = say(c, "do it", tid)
    ev2 = (m2.get("meta") or {}).get("events") or []
    assert "run_playbook" in [e.get("tool") for e in ev2 if e.get("tool")] and any(e.get("t") == "deliverable" for e in ev2)
    t2, m3 = say(c, "yes please")   # a bare yes in a fresh chat has nothing pending: no build
    assert not any(e.get("t") == "deliverable" for e in (m3.get("meta") or {}).get("events") or [])
    assert agent._build_offer("What is a good close rate?") is None

def test_finished_turns_leave_the_live_bus():
    from tests.test_parity_v3 import client
    client("owner")
    with db.use(db.DB):
        t = agent.Turn(0, 999999001, {"username": "x", "role": "owner"})
        t.done, t.done_at = True, 1.0
        r = agent.Turn(0, 999999002, {"username": "x", "role": "owner"})
        with agent._BL: agent._reap_bus(now=1.0 + agent.BUS_KEEP_S + 1)
        assert agent.live(999999001) is None and agent.live(999999002) is r
        with agent._BL: agent._BUS.pop(r.bk, None)

def test_a_play_named_word_for_word_builds_that_play():
    _seed()
    with db.use(db.DB):
        p, how = agent.plan("Write me the chat segmentation prompt in the webinar opening for my coaching offer", 0, {"username": "x", "role": "owner"})
        assert how == "capmap" and p["calls"][0].get("playbook") == "WEB-9001" and p["calls"][0]["skill"] == "webinar"
        assert capmap.route_named("write me a sales call script") is None
        assert capmap.route_named("review my no-show recovery sequence within the hour") is None

def test_build_offer_names_the_piece_in_the_members_words():
    _seed()
    with db.use(db.DB):
        o = agent._build_offer("How should I structure my offer stack?")
        assert o and "your offer stack" in o["text"] and o["calls"][0]["tool"] == "build"
        assert agent._build_offer("How do I set up the chat segmentation prompt in the webinar opening?")["calls"][0].get("playbook") == "WEB-9001"

def test_metric_and_intro_asks_are_not_link_requests():
    from operator_ai import growth_systems as gs
    assert gs.wants("What's my webinar registration link?") == "link" or gs.wants("send me the link to my registration page") == "link"
    assert gs.wants("Set me up to track cPM; link CTR vs CTR; opt-in rate; webinar show rate") != "link"
    assert gs.wants("Track cPL, link click-through rate, opt-in rate, show rate for my funnel") != "link"
    assert gs.wants('Client-referral follow-up: "I wanted to link you with one of our existing clients", build me the page') != "link"

def test_long_quoted_play_title_skips_the_shortcuts():
    _seed()
    with db.use(db.DB):
        t = next(x["title"] for x in ITEMS if x["id"] == "EML-9002")
        assert capmap.named_words(f"Use the '{t}' approach for my business and give me the finished piece I can use.") >= 6
        assert capmap.named_words("Write me a follow-up email") == 0
        assert capmap.named_words(f"review my {t}") == 0
        assert not capmap.NOT_FOR.search('I made a reel about that, check this out') and capmap.NOT_FOR.search("check this for me")
        assert not capmap.NOT_FOR.search("a quick marketing fix that works everywhere") and capmap.NOT_FOR.search("fix this please")

def test_title_with_a_leading_apply_still_names_the_play():
    _seed()
    with db.use(db.DB):
        r = capmap._load()[0]; r[0]["title"] = "Apply the chat segmentation prompt in the webinar opening"; capmap._PH.clear()
        p = capmap.route_named("Help me apply the chat segmentation prompt in the webinar opening for my business.")
        assert p and p["calls"][0]["playbook"] == r[0]["id"]

def test_build_offer_for_a_system_replays_the_ask():
    _seed()
    with db.use(db.DB):
        o = agent._build_offer("How do I set up a lead follow-up sequence?")
        assert o and o["calls"] == [] and o["ask"].lower().startswith("set up a lead follow-up sequence")
        from operator_ai import growth_systems as gs
        assert gs.wants(o["ask"]) == "followup"


def test_worksheet_blank_uses_a_short_clean_play_name():
    from operator_ai import capmap
    pb = {"name": "Exclusive bonuses with a deadline: add bonuses the ICP genuinely values (e.g. for an ads offer) \u2014 not filler", "kind": "step"}
    w = capmap._worksheet(pb)
    assert "[the result you want from exclusive bonuses with a deadline]" in w
    assert "\u2026" not in w and "(e.g" not in w
    long = {"name": "one two three four five six seven eight nine ten eleven twelve thirteen", "kind": "step"}
    blank = capmap._worksheet(long).split("from ", 1)[1].split("]", 1)[0]
    assert len(blank) <= 48 and not blank.endswith(" ") and blank.split()[-1] in long["name"].split()


def test_public_name_keeps_a_short_quoted_term_and_drops_a_long_quote():
    from operator_ai import capmap
    assert capmap.public_name('Get into a "state of release": speak with energy and conviction') == "Get into a state of release: speak with energy and conviction"
    assert "money is made" not in capmap.public_name('Say \u201cthe money is made in the follow up every single time\u201d on calls')


def test_how_do_i_question_is_coached_even_when_the_planner_would_build(monkeypatch):
    _seed()
    from operator_ai import llm
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: ({"action": "tools", "calls": [{"tool": "build", "skill": "webinar", "request": "x"}]}, None))
    with db.use(db.DB):
        u = {"username": "x", "role": "owner"}
        for q in ["How do I build a webinar registration page?", "How do I write a cold DM to gym owners?", "So how should I structure my offer stack?"]:
            p, how = agent.plan(q, 0, u)
            assert [c["tool"] for c in p["calls"]] in (["quick_answer"], ["coach"]), (q, p)
        p, _ = agent.plan("How do I build a webinar registration page? Build it for me.", 0, u)
        assert p["calls"][0]["tool"] == "build"


def test_no_show_follow_up_without_a_webinar_is_a_booked_call_recovery(monkeypatch):
    from operator_ai import growth_systems as gs
    # build1: earlier asks in this file now build real webinar pages (owner sees every site), so pin the "no webinar yet" precondition
    monkeypatch.setattr(gs, "_sites_of", lambda *a, **k: [])
    class T:
        def say(self, *a): self.said = a
        def step(self, *a, **k): pass
        def emit(self, *a, **k): pass
    _seed()
    with db.use(db.DB):
        u = {"username": "nows_" + uuid.uuid4().hex[:4], "role": "owner"}
        assert gs.h_noshow(T(), "Set up a no-show follow-up sequence for me.", u, None) == gs.NOSHOW_CALLS
        t = T()   # F-143 (15 Nov): offers to build the webinar and waits for a yes, instead of starting a build that used to publish itself
        assert gs.h_noshow(t, "Follow up my webinar no-shows", u, None) is True and "webinar funnel" in t.said[0]
