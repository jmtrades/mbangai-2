"""Fix + sweep round, 15 Dec 2026, section 3 finding.

"Could my leads get an email about the new class from you?" asks whether the assistant can send. Since the 14 Dec goal change it opened
goal setup ("By when do you want this?") because of the words "get an", which also left tests/test_audit_596_brand.py red on master.
Someone else receiving a message is a question. A member asking for an outcome ("Can you get me more clients?") still starts a goal."""
import pytest
from operator_ai import goal_engine as G

QUESTIONS = [
    "Could my leads get an email about the new class from you?",
    "Will my clients get a reminder before the call?",
    "Do the leads get a follow-up after the webinar?",
    "Can all my members receive a text about the new timetable?",
    "What should I post every day to get more enquiries?",
]
GOALS = [
    "Can you get me more clients?",
    "Can you get me 10 clients by 31 March?",
    "Can you find me 20 leads?",
    "Can you help my team get 10 clients by March?",
    "Could the leads get an email and can you get me 5 bookings?",
]


@pytest.mark.parametrize("text", QUESTIONS)
def test_someone_else_receiving_a_message_is_a_question(text):
    assert G.advice_not_goal(text) is True


@pytest.mark.parametrize("text", GOALS)
def test_asking_for_an_outcome_still_starts_a_goal(text):
    assert G.advice_not_goal(text) is False
