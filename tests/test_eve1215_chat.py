"""Evening round, 15 Dec: chat items 6, 7 and 8 from the owner's live session, replayed through the real chat path (the same
runner as tests/test_nextround_1215.py: a new chat, each message typed in turn; the model and the web are stand-ins).

  6  "Customise the deck" with no deck says there is no deck yet and offers to make one. It never goes to the general planner.
     With a deck-design ask that names no deck ("customise this") the older paths still answer.
  7  "Write 3 posts for this week" while goal setup is waiting for a deadline is a new request: the posts are written, the words
     "this week" are not taken as the goal's deadline, and the goal question can still be answered afterwards.
  8  "What do you want me to build or fix first?" is said at most once in a chat, its second wording at most once, and after that
     there is no menu at all, also when other turns come in between."""
import pytest

from tests.test_nextround_1215 import env, _chat  # noqa: F401

FALLBACK = "What do you want me to build or fix first?"


# ------------------------------------------------------------------ 6: no deck yet
@pytest.mark.parametrize("model", ["clean", "off"])
@pytest.mark.parametrize("q", ["Customise the deck", "customize my slides", "give the deck a different design", "show me design options for my slides",
                               "Customise the deck please", "restyle my presentation"])
def test_deck_design_ask_with_no_deck_offers_to_make_one(env, q, model):  # noqa: F811
    from operator_ai import agent_design as AD
    r = _chat(env, [q], model=model, stub=True)[0]
    assert r["text"].startswith("You don't have a slide deck here yet"), (q, r["how"], r["text"][:200])
    assert "Want me to make one?" in r["text"] and not r["tools"], (q, r["tools"])
    assert AD.NO_DECK_OPTIONS == ("Build my webinar deck",)


def test_no_deck_answer_is_the_same_when_asked_again(env):  # noqa: F811
    out = _chat(env, ["Customise the deck", "customise the deck", "give the deck a different design"], stub=True)
    assert all(r["text"].startswith("You don't have a slide deck here yet") for r in out), [r["text"][:80] for r in out]


def test_the_offered_chip_starts_a_build(env):  # noqa: F811
    from operator_ai import agent_design as AD
    out = _chat(env, ["Customise the deck", AD.NO_DECK_OPTIONS[0]], stub=True)
    assert "build" in out[1]["tools"], out[1]["tools"]


def test_customise_this_without_a_deck_named_keeps_its_old_route(env):  # noqa: F811
    from operator_ai import agent_design as AD
    U = {"username": "nobody-eve1215", "role": "owner"}
    assert AD.fast("customise this", 1, U) is None and AD.fast("give my landing page a different design", 1, U) is None
    p, how = AD.fast("Customise the deck", 1, U)
    assert p["action"] == "clarify" and p["exact"] and how == "fast"


# ------------------------------------------------------------------ 7: a build request is not the answer to the goal question
@pytest.mark.parametrize("model", ["clean", "off"])
@pytest.mark.parametrize("ask", ["Write 3 posts for this week", "Can you write 3 posts for this week?", "make me 5 ads by Friday",
                                 "write me an email sequence this month", "draft 2 captions for tomorrow"])
def test_build_request_is_not_swallowed_by_the_goal_question(env, ask, model):  # noqa: F811
    out = _chat(env, ["I need more sales", ask], model=model, stub=True)
    assert "goal_engine_intake" in out[0]["tools"], out[0]["tools"]
    assert "goal_engine_intake" not in out[1]["tools"], (ask, out[1]["tools"], out[1]["text"][:160])
    assert set(out[1]["tools"]) & {"build", "write_sequence"}, (ask, out[1]["tools"])   # the piece is made by its own builder


def test_goal_question_can_still_be_answered_after_the_build(env):  # noqa: F811
    out = _chat(env, ["I need more sales", "Write 3 posts for this week", "by 31 March", "20 sales a month"])
    assert out[0]["text"].startswith("By when do you want this?")
    assert "Content plan" in out[1]["text"] and "How many sales" not in out[1]["text"], out[1]["text"][:300]
    assert "How many sales count as success" in out[2]["text"], out[2]["text"][:200]
    assert "Taken on as a goal" in out[3]["text"] and "20 sales a month" in out[3]["text"] and "31 Mar" in out[3]["text"], out[3]["text"][:300]


def test_a_real_goal_answer_is_still_taken(env):  # noqa: F811
    out = _chat(env, ["I need more sales", "get me 10 booked calls a month by March"])
    assert "Taken on as a goal" in out[1]["text"] and "10 booked calls a month" in out[1]["text"], out[1]["text"][:300]
    out = _chat(env, ["I need more sales", "within 8 weeks"])
    assert "How many sales count as success" in out[1]["text"], out[1]["text"][:200]


def test_new_piece_rule():
    from operator_ai import goal_engine as GE
    for t in ("Write 3 posts for this week", "make me 5 ads by Friday", "Can you write 3 posts for this week?", "build me a webinar"):
        assert GE._new_piece(t), t
    for t in ("by 31 March", "20 sales a month", "within 8 weeks", "10 booked calls a month by March", "this week", "3"):
        assert not GE._new_piece(t), t


# ------------------------------------------------------------------ 8: the fallback question, once
NOISE = ["zq blorp", "hmm ok", "asdf qwerty", "write 3 posts", "blah blah", "zzz", "qqq www", "ok", "fnord fnord fnord"]


def test_fallback_question_is_said_once_in_a_chat(env):  # noqa: F811
    from operator_ai import agent
    out = _chat(env, NOISE, model="off", stub=True)
    texts = [r["text"] for r in out]
    assert sum(FALLBACK in t for t in texts) == 1, texts
    assert sum(agent.CLARIFY_AGAIN[:40] in t for t in texts) == 1, texts
    assert texts[0].startswith(FALLBACK) and agent.CLARIFY_AGAIN[:40] in texts[1]
    assert "build" in out[3]["tools"]                       # a real request in the middle is still built
    for t in texts[2:3] + texts[4:]:
        assert t.strip() == agent.CLARIFY_SHORT, t          # no third menu, also after another turn in between
    assert "programme doesn't cover" not in " ".join(texts)


def test_fallback_counts_only_this_chat(env):  # noqa: F811
    a = _chat(env, ["zq blorp"], model="off", stub=True)
    b = _chat(env, ["zq blorp"], model="off", stub=True)
    assert a[0]["text"].startswith(FALLBACK) and b[0]["text"].startswith(FALLBACK)
