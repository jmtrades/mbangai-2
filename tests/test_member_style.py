"""Upgrade round, phase D: the member's own writing rules (member_style.py), from what they said once, used by every feature.

Offline, no AI. Members and businesses are made up (DEMO ...)."""
import contextlib, json, re
import pytest

from exec_fakes import tenant, OWNER
from operator_ai import member_style as MS

EMOJI_TEXT = "Big news \U0001F389 your plan is ready \U0001F680\U0001F525. Let's go!! ✨"


@pytest.fixture
def ws():
    from operator_ai import schema, tenancy, threads, member_memory
    t = tenant(practice=False)
    with tenancy.use(t):
        schema.init_bound(); threads.init(); member_memory.ensure()
        yield t


# ------------------------------------------------------------------ reading the rules
@pytest.mark.parametrize("said,key,val", [
    ("I hate emojis", "emoji", False), ("please don't use emojis in anything", "emoji", False), ("no emojis ever", "emoji", False), ("I can't stand emoji", "emoji", False),
    ("I love emojis, use them", "emoji", True),
    ("keep it short", "length", "short"), ("Keep my posts short and punchy", "length", "short"), ("I prefer concise copy", "length", "short"), ("no waffle please", "length", "short"),
    ("I like detailed answers", "length", "long"),
    ("never use exclamation marks", "exclaim", False), ("I don't like hype", "hype", False), ("no salesy language", "hype", False),
    ("use British spelling", "spelling", "UK"), ("American English please", "spelling", "US"),
    ("my tone is blunt and direct", "tone", "direct"), ("write in a warm, friendly voice", "tone", "warm"), ("I want my copy to sound playful", "tone", "playful")])
def test_what_a_member_says_becomes_a_rule(said, key, val):
    r = MS.read([(1, said)])
    assert r[key] == val and r["why"][key] == 1

@pytest.mark.parametrize("said,word", [("never say 'crush it'", "crush it"), ('Don\'t use the word "hustle"', "hustle"), ("stop saying the word journey", "journey"), ("I hate the word 'synergy'", "synergy")])
def test_a_word_they_never_want_is_remembered(said, word):
    assert MS.read([(7, said)])["avoid"] == [word]

@pytest.mark.parametrize("said", ["what emojis work best in ads?", "my audience is coaches", "I sell a 12 week programme", "we had a short call today", "the emoji campaign did well",
                                  "my client hates long calls", "I like my coffee strong", "keep going", "make it pop"])
def test_ordinary_sentences_make_no_rule(said):
    assert not MS.any_rule(MS.read([(1, said)])), said

def test_the_newest_statement_wins_and_the_profile_only_fills_gaps():
    r = MS.read([(9, "actually I love emojis now"), (3, "I hate emojis")], tones=[("profile", "Direct, no hype")])
    assert r["emoji"] is True and r["why"]["emoji"] == 9
    assert r["tone"] == "direct" and r["why"]["tone"] == "profile" and r["hype"] is False
    r = MS.read([(4, "write in a warm tone")], tones=[("profile", "blunt")])
    assert r["tone"] == "warm"                                                       # what they said in chat beats the old profile field
    assert MS.read([], tones=[("brand kit", "Playful and cheeky")])["tone"] == "playful"


# ------------------------------------------------------------------ enforcing them
def test_apply_removes_emojis_and_nothing_else():
    r = MS.read([(1, "no emojis")])
    out = MS.apply(EMOJI_TEXT, r)
    assert not MS.EMOJI.search(out) and out == "Big news your plan is ready. Let's go!!"
    plain = "A plan — with accents: café, naïve; arrows aren't here. 100% yours, £5 & “quotes”.\n\n- one\n- two\n  indented"
    assert MS.apply(plain, r) == plain                                               # no emoji in it: returned exactly as written
    assert MS.apply("\U0001F525", r) == "\U0001F525"                                # never returns an empty reply
    assert MS.apply(EMOJI_TEXT, MS.read([])) == EMOJI_TEXT and MS.apply(EMOJI_TEXT, MS.read([(1, "I love emojis")])) == EMOJI_TEXT

def test_apply_removes_avoided_words_exclamation_marks_and_hype():
    r = MS.read([(1, "never say 'crush it'. never use exclamation marks. no hype")])
    out = MS.apply("Ready to crush it this week? This game-changing plan will skyrocket your bookings! Crush It daily!", r)
    assert "crush it" not in out.lower() and "!" not in out and "game-changing" not in out.lower() and "skyrocket" not in out.lower()
    assert "grow your bookings" in out and "?" in out
    assert MS.apply("I crushed it; the crush-it mindset", r) == "I crushed it; the crush-it mindset"   # whole phrase only, never part of another word

def test_apply_all_and_trim():
    r = MS.read([(1, "no emojis, keep it short")])
    c = MS.apply_all({"headline": "Win \U0001F3C6 more", "bullets": ["a ✨", "b", "c", "d", "e"], "n": 3, "steps": [{"t": "go \U0001F680"}]}, r)
    assert c == {"headline": "Win more", "bullets": ["a", "b", "c", "d", "e"], "n": 3, "steps": [{"t": "go"}]}
    assert MS.trim(c["bullets"], r) == ["a", "b", "c"] and MS.trim(c["bullets"], MS.read([])) == c["bullets"] and MS.trim(["a"], r) == ["a"]
    assert MS.limits(r)["points"] == 3 and MS.limits(MS.read([]))["points"] == 5

def test_describe_is_plain_words_with_where_each_rule_came_from():
    d = MS.describe(MS.read([(5, "I hate emojis"), (6, "keep it short"), (8, "never say 'hustle'")], tones=[("profile", "warm")]))
    assert [(x["text"], x["from"]) for x in d] == [("No emojis", 5), ("Keep it short", 6), ("Tone: warm and encouraging", "profile"), ('Never say "hustle"', 8)]


# ------------------------------------------------------------------ from saved memory, per member, deletable, flag
def test_rules_come_from_this_members_saved_preferences_only_and_go_when_deleted(ws, monkeypatch):
    from operator_ai import member_memory as MM, member_features as MF
    mid = MM.save("first_member", "preference", "I hate emojis", source="chat")
    MM.save("first_member", "preference", "keep it short", source="chat")
    MM.save("first_member", "fact", "I sell emojis as stickers", source="chat")         # a fact is not a writing rule
    r = MS.rules("first_member")
    assert r["emoji"] is False and r["length"] == "short" and r["why"]["emoji"] == mid
    assert not MS.any_rule(MS.rules("second_member"))                                  # nobody else gets them
    assert "No emojis" in MS.line("first_member") and "Keep it short" in MS.line("first_member") and MS.line("second_member") == ""
    assert [x["text"] for x in MS.view("first_member")["rules"]] == ["No emojis", "Keep it short"]
    monkeypatch.setitem(MF.FEATURES, "memory.style", {"visible": False, "why": "test"})
    assert not MS.any_rule(MS.rules("first_member")) and MS.line("first_member") == ""  # flag off: nothing changes anywhere
    monkeypatch.setitem(MF.FEATURES, "memory.style", {"visible": True})
    assert MM.delete("first_member", mid)
    r = MS.rules("first_member")
    assert r["emoji"] is None and r["length"] == "short"                               # deleted: that rule is gone, the other stays

def test_the_rules_reach_the_shared_member_context_that_every_builder_reads(ws):
    from operator_ai import member_memory as MM, mbang
    assert "HOW THIS MEMBER WANTS THINGS WRITTEN" not in mbang._context(OWNER["username"])
    MM.save(OWNER["username"], "preference", "I hate emojis and keep it short", source="chat")
    for i in range(40): MM.save(OWNER["username"], "fact", f"DEMO fact number {i} about a made-up business that fills the memory budget", source="chat", key=f"f{i}")
    ctx = mbang._context(OWNER["username"])
    assert "HOW THIS MEMBER WANTS THINGS WRITTEN (their own rules, follow every one): No emojis; Keep it short." in ctx   # never pushed out by other memories


def test_the_route_shows_the_member_their_own_rules(ws):
    from operator_ai import api_agent as API, member_memory as MM
    MM.save("first_member", "preference", "no emojis please", source="chat")
    mine = API.memory_style(u={"username": "first_member", "role": "student"})
    assert mine["on"] and [x["text"] for x in mine["rules"]] == ["No emojis"] and isinstance(mine["rules"][0]["from"], int)
    assert API.memory_style(u={"username": "second_member", "role": "student"})["rules"] == []


def test_a_plain_rule_is_saved_from_chat_only_when_the_message_asks_for_nothing(ws):
    from operator_ai import member_memory as MM
    kinds = lambda t: [(k, s) for k, s, _ in MM.extract(t)]
    assert ("preference", "Keep it short") in kinds("Just so you know, I hate emojis. Keep it short.")
    assert kinds("No emojis please.") == [("preference", "No emojis please")]
    assert kinds("Write me a caption for my launch. Keep it short.") == []              # an instruction for that one piece, not a rule for ever
    assert kinds("Can you keep it short?") == [] and kinds("Make it short and punchy") == []

# ------------------------------------------------------------------ other features honour it
def test_a_deck_built_later_follows_the_rule(ws):
    from operator_ai import deck_design as DD, member_memory as MM
    slides = [{"headline": "DEMO Zorblax Reset \U0001F389", "body": ["A calmer plan ✨"]}, {"headline": "Why it works \U0001F4A1", "body": ["Three steps \U0001F680", "Crush it daily", "Fits a week"]},
              {"headline": "Start today", "body": ["Book a call \U0001F4DE"]}]
    words = lambda d: " ".join(p["t"] for sc in d["scenes"] for p in sc["p"] if p["k"] == "text")
    assert MS.EMOJI.search(words(DD.build(slides, "DEMO", username="first_member")))    # no rule yet: their words as written
    MM.save("first_member", "preference", "I hate emojis. Never say 'crush it'.", source="chat")
    d = DD.build(slides, "DEMO", username="first_member")
    w = words(d)
    assert not MS.EMOJI.search(w) and "crush it" not in w.lower() and "Three steps" in w and "Fits a week" in w and not d["issues"]
    assert MS.EMOJI.search(words(DD.build(slides, "DEMO", username="second_member")))   # another member's deck is untouched


# ------------------------------------------------------------------ replay through the real chat path: told once, used elsewhere later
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


def test_replay_a_preference_told_in_one_chat_is_used_by_another_feature_in_a_new_chat_and_can_be_deleted(chat, monkeypatch):
    from operator_ai import creative_sets as CS, inhouse_ad as I, member_memory as MM
    un = OWNER["username"]
    loud = dict(I.default_copy("DEMO Zorblax Pilates Reset", "new mums"), headline="Get your core back \U0001F4AA fast", sub="A plan that fits your week ✨ and you will crush it",
                bullets=["One clear plan \U0001F680", "Built around your week", "Support when stuck", "A fourth point", "A fifth point"], cta="Watch the free training \U0001F449")
    monkeypatch.setattr(I, "write_copy", lambda *a, **k: (dict(loud), False))
    def set_words(r):
        card = next(c for c in r["cards"] if c.get("kind") == "creative_set"); rec = CS.get(un, card["id"])
        st = json.loads((CS._home(un) / rec["id"] / "set.json").read_text(encoding="utf-8"))
        return " ".join(str(it.get("hook") or "") for it in rec["items"]) + " " + json.dumps(st.get("copy") or rec, ensure_ascii=False)
    before = set_words(chat(chat.new("ads"), "make me ad creatives"))
    assert MS.EMOJI.search(before)                                                      # nothing said yet: the words as written

    r = chat(chat.new("a chat about something else"), "Just so you know, I hate emojis and never say 'crush it'. Keep it short.")
    prefs = [m for m in MM.list_(un, kinds=("preference",))]
    assert any("emoji" in m["text"].lower() for m in prefs), [m["text"] for m in prefs]  # the chat saved it as a preference
    assert [x["text"] for x in MS.view(un)["rules"]][:2] == ["No emojis", "Keep it short"]

    after = set_words(chat(chat.new("a new session, a different feature"), "make me ad creatives"))
    assert not MS.EMOJI.search(after) and "crush it" not in after.lower()               # the other feature used it without being told again

    for m in prefs: assert MM.delete(un, m["id"])                                       # the member deletes it from the Memory page
    assert MS.view(un)["rules"] == []
    again = set_words(chat(chat.new("after deleting"), "make me ad creatives"))
    assert MS.EMOJI.search(again)                                                       # and it stops being applied


def test_replay_the_reply_itself_follows_the_rule_and_new_builds_are_remembered(chat, monkeypatch):
    from operator_ai import agent, member_memory as MM
    un = OWNER["username"]
    MM.save(un, "preference", "I hate emojis", source="chat")
    real_safe = agent.safe
    monkeypatch.setattr(agent, "safe", lambda t, *a, **k: (real_safe(t, *a, **k) + " \U0001F389") if "creative set is ready" in str(t) else real_safe(t, *a, **k))   # a reply that slips an emoji in
    r = chat(chat.new(), "make me ad creatives")
    assert "creative set is ready" in r["text"] and not MS.EMOJI.search(r["text"])      # the saved reply has no emoji
    MM.delete_all(un, kinds=("preference",))
    r2 = chat(chat.new(), "make me ad creatives")
    assert MS.EMOJI.search(r2["text"])                                                  # (without the rule it would have been there)
    built = [m["text"] for m in MM.list_(un, kinds=("deliverable",))]
    assert any(t.startswith("Ad creative set:") for t in built), built                  # the new builder wrote to memory too
