"""B4: a question about memory is answered, and only something stated is saved."""
import pytest

from operator_ai import agent, agent_memory, db, member_memory, remember_ask as R
from tests.audit596_kit import client, me, model, turn

QUESTIONS = ["can you remember things in chat?", "Can you remember things in chat", "can you remember files?", "can you remember what I said", "can you remember what we said?", "do you remember our previous chats?",
             "will you remember this conversation?", "can you remember stuff between chats?", "could you remember the files I uploaded?", "can you remember this?", "are you able to remember things?",
             "hey, can you actually remember my files", "can you remember everything I tell you?", "do you remember me?", "can you remember long conversations?", "does it remember my details?", "can you save files?",
             "can you remember?"]
STATEMENTS = {"Can you remember my webinar is on 3 December at 7pm?": "my webinar is on 3 December at 7pm", "remember that I sell to new dads": "I sell to new dads", "remember my close rate is 22%": "my close rate is 22%",
              "Could you please remember my launch is in March.": "my launch is in March", "can you remember to use UK spelling?": "to use UK spelling", "can you remember my files are in Dropbox": "my files are in Dropbox",
              "will you remember I hate emojis": "I hate emojis", "can you remember this: we never discount": "this: we never discount", "please remember our brand colours are blue and gold": "our brand colours are blue and gold",
              "don't forget my offer costs £997": "my offer costs £997", "can you remember that my name's Sam": "my name's Sam", "note that calls run on Tuesdays": "calls run on Tuesdays"}
ONE_THING = ["can you remember my webinar date?", "can you remember the price I gave you?", "do you remember the link I sent?", "can you remember my offer?"]


@pytest.mark.parametrize("said", QUESTIONS)
def test_a_question_about_memory_is_a_question(said): assert R.asks(said) and not R.saves(said) and not R.empty(said)


@pytest.mark.parametrize("said,fact", STATEMENTS.items())
def test_something_stated_is_saved(said, fact):
    assert R.saves(said) and not R.asks(said) and not R.empty(said) and agent.REMEMBER.match(said).group(1).strip() == fact


@pytest.mark.parametrize("said", ONE_THING)
def test_asking_for_one_saved_thing_saves_nothing(said): assert not R.saves(said) and not R.asks(said)


@pytest.mark.parametrize("said", ["remember this", "remember", "please remember that", "remember things"])
def test_nothing_to_save_gets_asked_what(said): assert R.empty(said) and not R.asks(said) and not R.saves(said)


def test_in_chat_the_question_is_answered_from_what_is_saved(monkeypatch):
    o = client("student"); calls = model(monkeypatch, reply="Got it. I'll remember that."); name = me(o)["username"]
    tid, m = turn(o, "can you remember things in chat?")
    assert m["text"].startswith("Yes.") and "Nothing is saved about you yet" in m["text"] and "Office > Memory" in m["text"] and not calls
    with db.use(db.DB): assert agent_memory.items(name) == []
    turn(o, "can you remember my webinar is on 3 December at 7pm?", tid)
    with db.use(db.DB): assert [x["fact"] for x in agent_memory.items(name)] == ["my webinar is on 3 December at 7pm"]
    _, m = turn(o, "can you remember what I said", tid)
    assert "3 December at 7pm" in m["text"] and "Office > Memory" in m["text"]
    with db.use(db.DB):
        assert len(agent_memory.items(name)) == 1
        for q in QUESTIONS: assert member_memory.extract(q, name) == [], q
