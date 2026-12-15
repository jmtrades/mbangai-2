"""Upgrade round, phase G: replay tests for what the random-ask hunt found (unit tests passed, the real chat path fell short).

Each of these, typed by a DEMO member with AI writing off, used to get "What do you want me to build or fix first?" or a question
that had nothing to do with the ask. Offline, real chat path."""
import contextlib, json, re
import pytest

from exec_fakes import tenant, OWNER

BLANK = re.compile(r"What do you want me to build or fix first|I won't write a generic version|I still can't tell what you need", re.I)
BANNED = re.compile(r"(?<![A-Za-z])(claude|gpt(?:-?\d\w*)?|chatgpt|grok|anthropic|openai|xai|lessons?|modules?|cited|citations?|sops?|gohighlevel|highlevel|ghl|haynes)(?![A-Za-z])", re.I)


@pytest.fixture
def chat(monkeypatch):
    from operator_ai import agent, db, schema, tenancy, threads, usage, workers
    monkeypatch.setattr(usage, "billed", lambda *a, **k: contextlib.nullcontext())
    t = tenant(practice=False); U = dict(OWNER)
    with tenancy.use(t):
        schema.init_bound(); threads.init()
        workers.put_profile(U["username"], {"business_name": "DEMO Zorblax Pilates", "offer": "a 6-week pilates reset for new mums", "niche": "postnatal pilates"}, U["username"])
        def say(tid, text):
            threads.add_message(tid, "user", text)
            mid = threads.add_message(tid, "assistant", "", meta={"agent": 1, "status": "running"})
            agent.run_turn(tid, mid, U, text)
            r = db.q("SELECT text, meta FROM messages WHERE id=?", (mid,), one=True)
            meta = json.loads(r["meta"] or "{}"); ev = [e for e in (meta.get("events") or []) if isinstance(e, dict)]
            return {"text": r["text"] or "", "cards": [e for e in ev if e.get("t") == "card"], "tools": {e.get("tool") for e in ev if e.get("t") == "step"}}
        say.new = lambda title="DEMO chat": threads.create(U, title)
        say.user = U["username"]
        yield say
    for k in [k for k, t in agent._BUS.items() if t.done]: agent._BUS.pop(k, None)


# ------------------------------------------------------------------ a writing rule is acknowledged and kept
@pytest.mark.parametrize("told, heard, check", [
    ("I hate emojis.", "no emojis", lambda r: r["emoji"] is False),
    ("never say hustle", 'never say "hustle"', lambda r: "hustle" in (r.get("avoid") or [])),
    ("From now on no exclamation marks please.", "no exclamation marks", lambda r: r["exclaim"] is False),
])
def test_replay_a_stated_writing_rule_is_acknowledged_and_kept(chat, told, heard, check):
    from operator_ai import member_style as MS
    r = chat(chat.new(), told)
    assert r["text"].startswith("Got it: ") and heard in r["text"] and "Memory page" in r["text"], r["text"]
    assert not BLANK.search(r["text"]) and not BANNED.search(r["text"])
    assert check(MS.rules(chat.user)), MS.rules(chat.user)                                # and it really is kept, for every feature

def test_a_rule_inside_a_request_or_a_bare_edit_keeps_its_old_path(chat):
    from operator_ai import agent_tellme as TM
    U = dict(OWNER)
    for t in ("keep it short", "make it shorter", "I hate emojis, write me 3 hooks", "no emojis in this one please, redo it", "do you like emojis?", "write a post about why I hate emojis",
              "I love my clients", "never mind", "always be closing: write me a post about it"):
        assert TM.fast(t, 1, U) is None, t
    for t in ("I hate emojis", "i really hate emojis.", "Never say guru", "I prefer a formal tone", "No emojis and never say hustle"):
        got = TM.fast(t, 1, U); assert got and got[0]["calls"][0]["tool"] == "style_ack", t


# ------------------------------------------------------------------ a stated goal is saved and shown
def test_replay_a_stated_goal_is_saved_and_shows_on_the_home_page(chat):
    from operator_ai import member_momentum as MM, member_context
    r = chat(chat.new(), "My 90-day goal is: sign 20 new members")
    assert r["text"].startswith("Saved. Your 90-day goal: **sign 20 new members**.") and not BLANK.search(r["text"]), r["text"]
    assert member_context.profile(chat.user)["goal_90d"] == "sign 20 new members"
    h = MM.home(chat.user)
    assert h["progress"]["goal"] == "sign 20 new members" and any(a["id"] == "goal_week" for a in h["next"])
    r = chat(chat.new(), "my goal is to book 12 weddings.")                                # said again in a new chat: the newer one wins
    assert member_context.profile(chat.user)["goal_90d"] == "book 12 weddings"

def test_replay_plan_my_week_answers_from_what_is_recorded_and_invents_nothing(chat):
    chat(chat.new(), "My 90-day goal is: sign 20 new members")
    for ask in ("plan my week towards my 90-day goal", "how am I doing on my goal"):
        r = chat(chat.new(), ask)
        t = r["text"]
        assert "Your 90-day goal: **sign 20 new members**." in t and "Here is what to do next, in order.\n\n1. **" in t and not BLANK.search(t), t
        assert "I can't tell you how close you are" in t                                   # honest about what it does not know
        assert not re.search(r"\b\d+\s*%|\bon track\b|\bahead\b|\bbehind\b", t), t          # no made-up progress
        assert not BANNED.search(t)

def test_goal_routes_are_narrow(chat):
    from operator_ai import agent_tellme as TM
    U = dict(OWNER)
    for t in ("what should my goal be?", "my goal is unclear, help", "write a post about my goal", "my goals for the webinar are in the doc", "how do I set a goal", "plan my week of content"):
        assert TM.fast(t, 1, U) is None, t
    assert TM.fast("My 90-day goal is: ", 1, U) is None                                    # the empty draft from the home page is never saved as a goal
    assert TM.fast("my 90 day goal = 40 active clients", 1, U)[0]["calls"][0]["goal"] == "40 active clients"

def test_with_ai_writing_available_plan_my_week_keeps_the_fuller_path(chat, monkeypatch):
    from operator_ai import agent_tellme as TM, llm
    monkeypatch.setattr(llm, "available", lambda: True)
    assert TM.fast("plan my week towards my 90-day goal", 1, dict(OWNER)) is None


# ------------------------------------------------------------------ brand colours by chat
def test_replay_setting_brand_colours_in_chat_saves_them_to_the_kit(chat):
    from operator_ai import brand_kit as BK
    r = chat(chat.new(), "set my brand colours to navy and gold")
    assert any(c.get("kind") == "brand_kit" for c in r["cards"]), r["text"]
    assert r["text"].startswith("Saved to your brand kit") and not BLANK.search(r["text"])
    cols = [v.lower() for v in (BK.get(chat.user).get("colours") or {}).values()]
    assert BK.colours_in("navy and gold")[0].lower() in cols and BK.colours_in("navy and gold")[1].lower() in cols

def test_a_question_about_brand_colours_is_not_taken_as_a_change(chat):
    from operator_ai import agent_brand as AB
    for t in ("what brand colours should I use for a navy logo?", "how do I change my brand colours", "why are brand colours important"):
        got = AB.fast(t, 1, dict(OWNER)); assert not got or got[0]["calls"][0].get("mode") != "answer", t


# ------------------------------------------------------------------ found by the 2,748-ask run (12 DEMO profiles)
def test_replay_hooks_for_my_offer_are_about_the_saved_offer_not_the_word_offer(chat):
    r = chat(chat.new(), "write me 3 hooks for my offer")
    t = r["text"].lower()
    assert "pilates" in t, r["text"]                                                       # the saved offer is the topic
    assert "getting offer wrong" not in t and "system for offer" not in t and "hurting your offer" not in t, r["text"]
    r2 = chat(chat.new(), "write me 3 hooks for cold plunges")                             # a named topic still wins
    assert "cold plunge" in r2["text"].lower(), r2["text"]

@pytest.mark.parametrize("ask", ["hey so um add a client called DEMO Zed Co??", "what is the airspeed of an unladen swallow?", "how do zebras sleep"])
def test_replay_the_nothing_on_file_reply_never_uses_a_banned_word(chat, ask):
    r = chat(chat.new(), ask)
    assert r["text"].strip() and not BANNED.search(r["text"]), r["text"]

def test_the_built_in_fallback_wording_has_no_banned_word():
    import inspect
    from operator_ai.agents import coach
    src = inspect.getsource(coach)
    assert "ask again for a cited answer" not in src and "To get cited answers" not in src


def test_replay_built_in_ad_sets_lead_with_the_members_own_offer_and_differ_between_members(monkeypatch):
    """With AI writing unavailable all 12 DEMO members got the same three hooks ("One clear plan, built around your week.")."""
    from operator_ai import agent_creatives as AC, creative_sets as CS, member_context
    profs = {"a": {"offer": "a 6-week pilates reset for new mums", "avatar": "new mums", "niche": "postnatal pilates"},
             "b": {"offer": "pricing audits for B2B software companies", "avatar": "SaaS founders", "niche": "B2B SaaS consulting"},
             "c": {"offer": "", "avatar": "", "niche": ""}}
    monkeypatch.setattr(member_context, "profile", lambda u: profs[u])
    a, ai, _ = AC._copy("a", "make me 3 ad creatives"); b, _, _ = AC._copy("b", "make me 3 ad creatives"); c, _, _ = AC._copy("c", "make me 3 ad creatives")
    assert ai is False
    ha, hb = CS.hooks(a), CS.hooks(b)
    assert ha["promise"] == "A 6-week pilates reset for new mums." and hb["promise"] == "Pricing audits for B2B software companies."
    assert ha["callout"] == "New mums: this one is for you." and hb["callout"] == "SaaS founders: this one is for you."
    assert not ({ha[k] for k in ("promise", "callout", "steps", "note")} & {hb[k] for k in ("promise", "callout", "steps", "note")})
    assert CS.hooks(c)["promise"] == "One clear plan, built around your week."            # nothing saved: the neutral set, nothing invented
    for copy in (a, b):                                                                    # no promise, no banned word
        text = " ".join(str(v) for v in copy.values())
        assert not BANNED.search(text) and not re.search(r"\bguarantee|\b\d+\s*%|\bresults?\b", text, re.I), text

def test_built_in_ad_words_never_carry_a_health_or_outcome_claim_from_the_profile(monkeypatch):
    from operator_ai import agent_creatives as AC, member_context
    monkeypatch.setattr(member_context, "profile", lambda u: {"offer": "lose 10kg in 6 weeks", "avatar": "busy dads", "niche": "fitness"})
    c, _, _ = AC._copy("x", "make me 3 ad creatives")
    assert c["headline"] == "One clear plan, built around your week." and c["hook_lines"][1] == "There's a simpler way."   # the neutral lines stay
    assert "lose" not in (c["pain"] + c["hook_lines"][2]).lower()
