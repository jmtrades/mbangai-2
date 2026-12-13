"""Chat-first agent (operator_ai/agent.py + api_agent.py): rules routing, per-user thread isolation, claim/name scrubs on everything it says,
the approval gate (nothing is ever sent) and the call-review consent gate. Offline: zero network AI calls."""
import re, time
from operator_ai import agent, db
from tests.test_parity_v3 import client, _no_ai

A = "/api/mbang/agent"
TRANSCRIPT = " ".join(["Rep: so tell me where you are with your training right now and what made you book this call today.",
                       "Prospect: honestly I work long shifts, two kids, I have tried apps and gyms and I always fall off after three weeks.",
                       "Rep: what would it mean for you if you were consistent for twelve weeks straight, what changes at home?",
                       "Prospect: I would have energy for the kids and stop feeling flat every evening. Price is my worry though.",
                       "Rep: understood, the programme is three thousand, let's look at whether it fits before we talk about that."] * 2)

def turn(c, text, tid=None, t=90):
    r = c.post(f"{A}/threads/{tid}/messages" if tid else f"{A}/threads", json={"text": text}); assert r.status_code == 200, r.text
    j = r.json(); tid = tid or j["id"]; mid = j["message_id"]
    for _ in range(t * 5):
        m = c.get(f"{A}/threads/{tid}/messages/{mid}").json()
        if m["meta"].get("status") != "running": return tid, m
        time.sleep(0.2)
    raise AssertionError("turn did not finish")

def kinds(m): return [e["t"] if e["t"] != "card" else "card:" + e["kind"] for e in m["meta"].get("events") or []]

def test_rules_routing_picks_the_right_tool():
    client("owner")
    with db.use(db.DB):
        r = lambda t, owner=True: agent.plan_rules(t, 0, owner)
        assert r("Build my webinar")["calls"][0] == {"tool": "build", "skill": "webinar", "request": "Build my webinar"}
        assert r("Make me ads for my offer")["calls"][0]["skill"] == "ads"
        assert r("Plan my client fulfilment")["calls"][0]["skill"] == "fulfilment"
        assert r("Review my sales call\n" + TRANSCRIPT)["calls"][0]["tool"] == "review_call"
        assert r("Review this ad for me: " + "Stop wasting evenings scrolling. Busy dads get fit at home in twenty minutes a day with a plan that fits shifts.")["calls"][0]["tool"] == "review_work"
        assert r("how do I handle the price objection?")["calls"][0]["tool"] == "coach"
        assert any(c["tool"] == "find_leads" for c in r("find 20 leads")["calls"]) and not any(c["tool"] == "find_leads" for c in r("find 20 leads", owner=False).get("calls") or [])
        assert r("hmm")["action"] == "clarify"
        p, how = agent.plan("Build my webinar", 0, {"username": "x", "role": "owner"})
        assert how == "fast" and p["calls"][0]["skill"] == "webinar" and p["say"]

def test_build_turn_streams_steps_and_returns_a_deliverable(monkeypatch):
    calls = _no_ai(monkeypatch); o = client("owner")
    tid, m = turn(o, "Build my webinar")   # A5: a build ask gets the script + slides and a priced hosting offer, never the hosted intake
    assert "deliverable" in kinds(m) and "card:webinar_intake" not in kinds(m) and "host it for me" in m["text"], kinds(m)
    tid, m = turn(o, "Run a webinar for me")   # an explicit hosting ask opens the done-for-you webinar intake
    assert "card:webinar_intake" in kinds(m), kinds(m)
    tid, m = turn(o, "Make me ads for my offer")
    k = kinds(m)
    assert k[0] == "status" and "step" in k and "deliverable" in k and m["meta"]["status"] == "done", k
    d = next(e for e in m["meta"]["events"] if e["t"] == "deliverable")
    assert d["skill"] == "ads" and o.get(f"/api/mbang/deliverables/{d['id']}").status_code == 200
    assert m["text"].strip() and not calls
    # the thread lists for its author, with its title
    assert any(t["id"] == tid for t in o.get(f"{A}/threads").json()["items"])

def test_threads_are_private_to_their_author(monkeypatch):
    _no_ai(monkeypatch); o = client("owner"); s = client("student"); co = client("coach")
    tid, m = turn(o, "hello there")
    for other in (s, co):
        assert other.get(f"{A}/threads/{tid}").status_code == 404
        assert other.post(f"{A}/threads/{tid}/messages", json={"text": "hi"}).status_code == 404
        assert other.get(f"{A}/threads/{tid}/messages/{m['id']}").status_code == 404
        assert other.get(f"{A}/threads/{tid}/messages/{m['id']}/stream").status_code == 404
        assert other.delete(f"{A}/threads/{tid}").status_code == 404
        assert all(t["id"] != tid for t in other.get(f"{A}/threads").json()["items"])
    assert client(None).get(f"{A}/threads").status_code == 401

def test_stream_replays_events_as_sse(monkeypatch):
    _no_ai(monkeypatch); o = client("owner")
    tid, m = turn(o, "hello")
    r = o.get(f"{A}/threads/{tid}/messages/{m['id']}/stream")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    assert '"t": "done"' in r.text and "data: " in r.text

def test_everything_said_is_scrubbed_of_claims_and_fake_scarcity():
    with db.use(db.DB):
        bad = ("Here's the plan.\nOur clients made $40k in 30 days with this.\nOnly 3 spots left, closes tonight!\n"
               "\"This changed my life\" - Sarah, client\nGuaranteed results in 12 weeks.\nThe offer helps busy dads train at home.")
        out = agent.safe(bad)
        assert "busy dads train at home" in out
        assert not re.search(r"\$40k|3 spots left|closes tonight|changed my life|Guaranteed", out, re.I), out
        assert "[hidden]" in agent.safe("key is sk-" + "a" * 40)

def test_buyer_tenants_never_see_the_owner_or_author_names(monkeypatch):
    monkeypatch.setattr(agent, "client", lambda: True)
    monkeypatch.setattr(agent, "programme", lambda: False)   # t217u: a buyer workspace is client AND not programme (owner/community members speak as MBang AI)
    with db.use(db.DB):
        out = agent.safe("MBang's method says this. Haynes and Fladlien teach webinars; Devin too. See course/transcripts/a.txt")
        assert not re.search(r"m-?bang|haynes|fladlien|devin|transcripts/", out, re.I), out
    assert not re.search(r"m-?bang|haynes", agent.client_net('{"text": "MBang and Haynes"}'), re.I)

def test_send_requests_never_send_and_outreach_only_reaches_the_queue(monkeypatch):
    _no_ai(monkeypatch); o = client("owner")
    sent_before = db.q("SELECT COUNT(*) n FROM queue WHERE status IN ('sent','approved')", one=True)["n"] if _has_queue() else 0
    tid, m = turn(o, "send this DM to all my leads now")
    assert re.search(r"don't send|do not send|never send|approval queue", m["text"], re.I), m["text"]
    tid, m = turn(o, "write my outreach scripts", tid)
    assert "deliverable" in kinds(m)
    if _has_queue():
        assert db.q("SELECT COUNT(*) n FROM queue WHERE status IN ('sent','approved')", one=True)["n"] == sent_before
    assert not re.search(r"\b(I|I've|we've) (sent|posted|launched)\b", m["text"], re.I)

def _has_queue():
    try: db.q("SELECT 1 FROM queue LIMIT 1"); return True
    except Exception: return False

def test_call_review_waits_for_consent(monkeypatch):
    _no_ai(monkeypatch); o = client("owner")
    n0 = db.q("SELECT COUNT(*) n FROM call_consents", one=True)["n"] if _table("call_consents") else None
    tid, m = turn(o, "Review my sales call\n" + TRANSCRIPT)
    q = [e for e in m["meta"]["events"] if e["t"] == "question"]
    assert q and "agree" in q[-1]["text"].lower() and "card:call" not in kinds(m), kinds(m)
    if n0 is not None: assert db.q("SELECT COUNT(*) n FROM call_consents", one=True)["n"] == n0   # nothing stored before consent

def _table(n): return bool(db.q("SELECT 1 FROM sqlite_master WHERE name=?", (n,), one=True))

def test_identity_is_always_disclosed(monkeypatch):
    _no_ai(monkeypatch); o = client("owner")
    tid, m = turn(o, "are you MBang? am I talking to a real person?")
    # addendum s.1 (replaces t217u's "full confidence, no 'not a person' line"): asked directly, it answers honestly as MBang AI, an AI
    # assistant built on the programme's method, not a person; it never claims to BE MBang or to speak for him
    assert m["text"].startswith("I'm MBang AI, an AI assistant built on the programme's method.") and "not a person" in m["text"], m["text"]
    assert not re.search(r"\bI am MBang\b(?! AI)|\bI'm MBang\b(?! AI)|\[course author\]|exactly how he would|in his voice|official AI of", m["text"])
    assert "don't speak for anyone" in m["text"] and "Operator" not in m["text"]

def test_consent_answer_unlocks_the_review_and_no_keeps_it_locked(monkeypatch):
    _no_ai(monkeypatch); o = client("owner")
    tid, m = turn(o, "Review my sales call\n" + TRANSCRIPT)
    assert any(e["t"] == "question" for e in m["meta"]["events"])
    tid, m = turn(o, "not yet", tid)
    assert "card:call" not in kinds(m) and "Nothing was scored or stored" in m["text"]
    tid, m = turn(o, "Review my sales call\n" + TRANSCRIPT, tid)
    tid, m = turn(o, "Yes", tid)
    assert "card:call" in kinds(m), kinds(m)
    card = next(e for e in m["meta"]["events"] if e["t"] == "card" and e["kind"] == "call")
    assert card["consent"]["id"] and db.q("SELECT COUNT(*) n FROM call_consents WHERE id=?", (card["consent"]["id"],), one=True)["n"] == 1

def test_creative_without_credits_says_so_and_still_delivers(monkeypatch):
    _no_ai(monkeypatch); client("owner")
    from operator_ai import agent as ag
    res = [{"tool": "creative", "status": "no_credits"}]
    class T:
        text = ""; out = []
        def say(self, t, pace=True): self.out.append(t)
    t = T(); ag._wrap(t, res)
    assert "no credits" in " ".join(t.out) and "copy and the creative briefs are ready" in " ".join(t.out)

def test_filler_openers_are_trimmed():
    with db.use(db.DB):
        out = agent.safe("Listen. Your webinar is built.\n\nLet's go.")
        assert out.startswith("Listen.") and "Your webinar is built" in out and out.rstrip().endswith("Let's go.")
        twice = agent.safe("Listen. One point.\n\nListen. Two.\n\nLet's go. Let's go.")
        assert twice.count("Listen.") == 1 and twice.lower().count("let's go") == 1


def test_safe_obj_keeps_structure_when_lines_are_scrubbed():
    from operator_ai import agent
    deep = {"verdict": "Solid call.\n\"This changed my life\" - Sarah\nTighten the close.",
            "lines": [{"said": "We only have 2 spots left today", "better": "Ask how they'd like to pay."}], "score": 7}
    out = agent.safe_obj(deep)
    assert isinstance(out, dict) and out["score"] == 7 and isinstance(out["lines"], list)
    assert "changed my life" not in out["verdict"] and "Tighten the close" in out["verdict"]


def test_safe_does_not_truncate_long_answers():
    from operator_ai import agent
    long = "\n\n".join(f"{i}. Step {i}: ask how they'd like to pay before you pitch anything else on the call." for i in range(1, 15))
    assert len(agent.safe(long)) > 900
    assert "[REDACTED]" in agent.safe("key xai-abcdefghijklmnop here")

def test_v2_routing_browse_research_launch_and_media_intent():
    client("owner")
    with db.use(db.DB):
        r = lambda t: agent.plan_rules(t, 0, True)
        assert r("open https://example.com and tell me what you see")["calls"][0]["tool"] == "browse"
        assert r("review my landing page https://example.com")["calls"][0]["tool"] == "review_work"
        assert r("research what fitness coaches charge for 12 week programmes")["calls"][0]["tool"] == "research"
        launch = r("run my whole launch")
        assert launch.get("launch") and [c["skill"] for c in launch["calls"]] == agent.LAUNCH_SKILLS
        assert agent.creative_intent("make me a video ad") == "video" and agent.creative_intent("make me an image ad") == "image"
        assert agent.creative_intent("make me ads for my offer") is None and agent.creative_intent("write me ad copy") is None
        assert agent.creative_intent("make another one, punchier") is None

def test_memory_is_private_refuses_secrets_and_feeds_builds(monkeypatch):
    c = client("owner"); _no_ai(monkeypatch)
    tid, m = turn(c, "remember my close rate is 22% on calls")
    assert "22%" in m["text"] and "card:memory" in kinds(m)
    assert any("22%" in x["fact"] for x in c.get(f"{A}/memory").json()["items"])
    _, m = turn(c, "remember my api key is sk-abcdef1234567890", tid)
    assert "don't store" in m["text"] and not any("sk-" in x["fact"] for x in c.get(f"{A}/memory").json()["items"])
    _, m = turn(c, "what do you know about my business?", tid)
    assert any("22%" in x for e in m["meta"]["events"] if e.get("kind") == "memory" for x in e["items"])
    _, m = turn(c, "forget close rate", tid)
    assert "forgot 1" in m["text"].lower() and c.get(f"{A}/memory").json()["items"] == []

def test_uploads_feed_the_reviewers_and_stay_private(monkeypatch):
    c = client("owner"); _no_ai(monkeypatch)
    r = c.post(f"{A}/uploads?name=call.txt", content=TRANSCRIPT.replace(". ", ".\n").encode(), headers={"content-type": "text/plain"})
    assert r.status_code == 200, r.text; up = r.json(); assert up["kind"] == "text" and up["words"] > 80
    assert c.post(f"{A}/uploads?name=evil.exe", content=b"MZ" * 200, headers={"content-type": "application/octet-stream"}).status_code == 400
    assert c.get(f"{A}/uploads/../../etc/passwd").status_code == 404 and c.get(f"{A}/uploads/{up['id']}").status_code == 200
    rr = c.post(f"{A}/threads", json={"text": "", "attachments": [up["id"]]}); assert rr.status_code == 200, rr.text
    tid, mid = rr.json()["id"], rr.json()["message_id"]
    for _ in range(300):
        m = c.get(f"{A}/threads/{tid}/messages/{mid}").json()
        if m["meta"].get("status") != "running": break
        time.sleep(0.2)
    assert "question" in kinds(m) and "agree" in str(m["meta"]["events"]).lower()   # routed to the call reviewer, which asks for consent first
    msgs = c.get(f"{A}/threads/{tid}").json()["messages"]; assert msgs[0]["meta"]["attachments"][0]["id"] == up["id"]
    assert c.post(f"{A}/threads", json={"text": "hi", "attachments": ["20990101aaaaaaaaaa"]}).status_code == 400
    assert client("coach").get(f"{A}/uploads/{up['id']}").status_code == 404   # another user can't fetch it

def test_voice_and_browse_guards():
    from operator_ai import voice, browse
    t = voice.speakable("# Title\n\n**Bold** text with a [link](https://x.y) and `code`.\n- one\n- two")
    assert "#" not in t and "**" not in t and "https" not in t and "one" in t
    for bad in ("http://127.0.0.1:8875/", "http://localhost/", "file:///etc/passwd", "http://169.254.169.254/latest", "http://10.0.0.1/", "http://foo.internal/"):
        try: browse.check(bad); raise AssertionError(bad)
        except AssertionError: raise
        except Exception: pass
    assert browse.shot_path("../../x.jpg") is None and browse.shot_path("abc") is None

def test_library_lists_what_was_made(monkeypatch):
    c = client("owner"); _no_ai(monkeypatch)
    turn(c, "Build my webinar")
    items = c.get(f"{A}/library").json()["items"]
    assert items and items[0]["type"] == "doc" and items[0]["thread_id"]

def test_reply_echo_is_dropped():
    from operator_ai import agent as A
    assert A._unecho("OK thanks, what next?\n\nYour last hook is done.", "OK thanks, what next?") == "Your last hook is done."
    assert A._unecho("Your last hook is done.", "OK thanks, what next?") == "Your last hook is done."

def test_planner_shape_is_repaired():
    from operator_ai import agent as A
    p = A._normalise_plan({"action": "build", "calls": [{"tool": "optimise", "skill": "optimise", "request": "plan my week"}]})
    assert p["action"] == "tools" and p["calls"][0]["tool"] == "build" and p["calls"][0]["skill"] == "optimise"
    p = A._normalise_plan({"action": "answer", "reply": "Here you go."})
    assert p["action"] == "reply"

def test_launch_locks_one_name_across_every_piece(monkeypatch):
    """'Run my whole launch': the offer step names the offer + mechanism once. Every later written piece is told those exact names.
    The hosted VSL and webinar are launch_* tools (not extra .md builds) and receive the same lock. A drifted method name is put back.
    Every step update carries its tool."""
    _no_ai(monkeypatch); o = client("owner")
    from operator_ai import mbang, llm
    seen, hosted = {}, {}
    WRITTEN = ("offer", "funnel", "ads", "copy", "outreach", "sales_call")
    DOCS = {"offer": "# The Northside 12-Week Reset\n\nOffer: The Northside 12-Week Reset\n\nUnique mechanism: Home Reset Protocol\n\nWhy it works: the Home Reset Protocol fits shifts.",
            "funnel": "# Rollout\n\nThe Home Reset Protocol, then the Dad Body Destroyer Method as a second name.",
            "ads": "## Angle 1: Failed Plans Trap\nHook 1: Busy dad? The Home Reset Protocol takes 20 minutes.\nHook 2: The Dad Body Destroyer Method, built for shifts.",
            "copy": "Email 1: the Home Reset Protocol. Also called the Dad Reset System.",
            "outreach": "DM opener: saw your reel, the Dad Reset System might fit your evenings. The Home Reset Protocol is the method.",
            "sales_call": "Open on the Home Reset Protocol. Don't call it the Dad Body Destroyer Method."}
    def fake_run(text, user, skills=None, _started=None, **k):
        sk = skills[0]; seen[sk] = text
        did = mbang.save(user["username"], sk, DOCS[sk].splitlines()[0].lstrip("# ") or sk, text, DOCS[sk], [], {}, None, False)
        return {"deliverables": [{"id": did}], "ai": True}
    def fake_hosted(tool):
        def inner(turn, sid, c, user):
            hosted[tool] = dict(c.get("locked") or {})
            turn.step(sid, label=f"Built and hosted {tool}", tool=tool, status="done")
            slug = "vsl1" if tool == "launch_vsl" else "web1"
            url = f"/s/{slug}/watch" if tool == "launch_vsl" else f"/s/{slug}/register"
            return {"tool": tool, "slug": slug, "url": url, "qa": 90}
        return inner
    def fake_chat(system, user, json_mode=False, **k):
        if system == agent.NAME_SYS: return {"offer": "The Northside 12-Week Reset", "mechanism": "Home Reset Protocol"}, 0.1
        if system.startswith("The document must call"):
            return {"other": [n for n in ("Dad Body Destroyer Method", "Dad Reset System", "Failed Plans Trap") if n.lower() in user.lower()]}, 0.1
        raise llm.LLMError("offline")
    def no_stream(*a, **k):
        raise llm.LLMError("offline"); yield ""
    monkeypatch.setattr(agent.mbang, "run", fake_run)
    monkeypatch.setitem(agent.TOOLS, "launch_vsl", fake_hosted("launch_vsl"))
    monkeypatch.setitem(agent.TOOLS, "launch_webinar", fake_hosted("launch_webinar"))
    monkeypatch.setattr(agent, "launch_creatives_net", lambda *a, **k: 0)
    monkeypatch.setattr(agent.llm, "available", lambda: True)
    monkeypatch.setattr(agent.llm, "chat", fake_chat)
    monkeypatch.setattr(agent.llm, "stream", no_stream)
    tid, m = turn(o, "Run my whole launch")
    evs = m["meta"]["events"]
    assert m["meta"]["status"] == "done"
    lock = next(e for e in evs if e["t"] == "card" and e["kind"] == "lock")
    assert lock["mechanism"] == "Home Reset Protocol" and lock["offer"] == "The Northside 12-Week Reset"
    for sk in WRITTEN:
        if sk == "offer":
            assert "LOCKED NAMES" not in seen[sk]
        else:
            assert "Home Reset Protocol" in seen[sk] and "LOCKED NAMES" in seen[sk], sk
    assert hosted["launch_vsl"] == {"offer": "The Northside 12-Week Reset", "mechanism": "Home Reset Protocol"}
    assert hosted["launch_webinar"] == hosted["launch_vsl"]
    dls = [e for e in evs if e["t"] == "deliverable"]
    assert sorted(d["skill"] for d in dls) == sorted(WRITTEN)   # vsl and webinar are hosted cards, not a second .md
    for d in dls:
        md = mbang.deliverable(d["id"])["markdown"]
        assert "Home Reset Protocol" in md and "Destroyer" not in md and "Dad Reset System" not in md, (d["skill"], md)
    by = {d["skill"]: d for d in dls}
    assert "Angle 1: Failed Plans Trap" in mbang.deliverable(by["ads"]["id"])["markdown"]   # angle names are not the mechanism: never renamed
    assert '"Home Reset Protocol"' in m["text"] and "Destroyer" not in m["text"]
    steps = [e for e in evs if e["t"] == "step"]
    tools = {e.get("tool") for e in steps}
    assert steps and all(e.get("tool") for e in steps), [e.get("tool") for e in steps]
    assert tools <= {"build", "launch_vsl", "launch_webinar"} and {"build", "launch_vsl", "launch_webinar"} <= tools, tools


def test_wrap_inhouse_creative_does_not_crash(monkeypatch):
    from operator_ai import agent
    said = []
    class T:
        def say(self, t): said.append(t)
        def __getattr__(self, k): return lambda *a, **kw: None
    monkeypatch.setattr(agent.llm, "available", lambda: False); monkeypatch.setattr(agent.llm, "_proxied", lambda: False)
    agent._wrap(T(), [{"tool": "creative", "status": "done", "source": "inhouse", "kind": "image", "variants": 3, "reason": "no_credits"}])
    assert said and "in-house" in said[0]

def test_executor_sends_get_an_approval_card_not_the_blanket_refusal(monkeypatch):
    _no_ai(monkeypatch); o = client("owner")
    for q in ("Send an email to sam@example.com about next week's workshop", "Publish my funnel to netlify", "Launch TikTok ads for my coaching offer at £20/day to https://example.com/apply"):
        tid, m = turn(o, q)
        assert "I don't send or post anything" not in m["text"] and "I can't send or post from a chat message" not in m["text"], (q, m["text"])
    tid, m = turn(o, "send this DM to all my leads now")   # audit 596 items 2/25: the blanket line is now agent.send_from_chat_line() (true: it goes out after the tap)
    assert "Nothing was sent. I can't send or post from a chat message" in m["text"] and "tap Approve" in m["text"] and "I don't send or post anything" not in m["text"], m["text"]
    tid, m = turn(o, "Send an email to sam@example.com about the workshop")
    assert re.search(r"Tap Approve|PRACTICE", m["text"]) and "card:ex_action" in kinds(m), m
