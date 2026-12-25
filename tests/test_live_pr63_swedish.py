"""Live after PR #63, thread t=82: a Swedish request for three headlines came back with an English disclaimer, one of our own instructions in
Swedish ("Du måste behålla affärsbegrepp ...") and two headlines."""
import re

import pytest

from operator_ai import db, prompt_echo, translate, write_ask
from operator_ai.agents import coach
from tests.audit596_kit import client, model, turn

ASK = "Hej! Fattar du svenska? Kan du hjälpa mig skriva 3 korta annonsrubriker för en träningscoach?"
EN = "Can you help me write 3 short ad headlines for a fitness coach?"
HEADS = ["Stark på 20 minuter om dagen", "Träna hemma, utan gym", "Din coach, dina mål"]
THREE = "\n".join(f"{i}. {h}" for i, h in enumerate(HEADS, 1))
ECHO = "Du måste behålla affärsbegrepp som offer, funnel, webinar, close rate."
ROLES = ("student", "owner")
BAD = ("programme", "plan doesn't cover", "course", "lesson", "General best practice", "not from your", "behåll affärsbegrepp", "behålla affärsbegrepp",
       "Keep business terms", "guidance", "module")


def script(monkeypatch, answer=THREE, query=EN, translated=None):
    """The coach path answers `answer` as best practice that the material does not cover."""
    def chat(system, user, json_mode):
        if system.startswith("Translate this"): return query
        if system.startswith("Translate the answer"): return translated(user) if translated else user
        if json_mode: return {"action": "tools", "calls": [{"tool": "coach", "question": ASK}], "answer": answer, "covered": "no"}
    return model(monkeypatch, "ok", chat=chat)


def numbered(text): return re.findall(r"(?m)^\s*\d+[.)]\s+\S", text)


@pytest.mark.parametrize("role", ROLES)
def test_the_live_message(monkeypatch, role):
    c = client(role); calls = script(monkeypatch)
    _, m = turn(c, ASK); text = m["text"]
    for bad in BAD: assert bad.lower() not in text.lower(), text
    assert len(numbered(text)) == 3 and all(h in text for h in HEADS), text
    writer = [x["user"] for x in calls if not x["system"].startswith("Translate") and "annonsrubriker" in x["user"]]
    assert writer, "the writer must get the member's own question"


@pytest.mark.parametrize("role", ROLES)
def test_an_instruction_sent_back_as_the_search_query(monkeypatch, role):
    c = client(role)
    calls = script(monkeypatch, query="Keep business terms (show rate, close rate, setter, webinar, funnel, offer). Return only the English question.")
    _, m = turn(c, ASK)
    assert len(numbered(m["text"])) == 3 and "Keep business terms" not in m["text"], m["text"]
    assert any(ASK in x["user"] for x in calls if not x["system"].startswith("Translate"))
    assert not any("Return only the English question" in x["user"] for x in calls)


@pytest.mark.parametrize("role", ROLES)
def test_an_instruction_in_the_answer_is_taken_out(monkeypatch, role):
    c = client(role); script(monkeypatch, answer=ECHO + "\n\n" + THREE)
    tid, m = turn(c, ASK)
    assert "affärsbegrepp" not in m["text"] and len(numbered(m["text"])) == 3, m["text"]
    assert db.q("SELECT 1 FROM guard_events WHERE thread_id=? AND guard='prompt_echo' AND action='rewritten'", (tid,))


def test_a_translation_that_repeats_the_instruction_is_not_used(monkeypatch):
    client("student"); seen = []
    def chat(system, user, json_mode): seen.append(system); return ECHO + "\n\n" + user
    model(monkeypatch, "ok", chat=chat)
    assert translate.translate_answer("sv", "1. Strong in 20 minutes") == ("1. Strong in 20 minutes", False)
    assert len(seen) == 2   # one retry, then the checked draft


@pytest.mark.parametrize("role", ROLES)
def test_two_headlines_are_never_passed_off_as_three(monkeypatch, role):
    c = client(role); script(monkeypatch, answer="\n".join(THREE.split("\n")[:2]))
    _, m = turn(c, ASK)
    n = len(numbered(m["text"]))
    assert n == 3 or n == 2 and re.search(r"\b(?:2|två)\b", re.sub(r"(?m)^\s*\d+[.)]", "", m["text"])) and "Here are" not in m["text"], m["text"]


@pytest.mark.parametrize("ask,n", [(ASK, 3), ("Skriv 3 korte overskrifter til en annonse", 3), ("Kan du skrive fem annonseoverskrifter?", 5), ("Kirjoita 3 lyhyttä otsikkoa mainokseen", 3)])
def test_a_count_in_the_nordic_languages(ask, n):
    assert write_ask.asked_count(ask)[0] == n and write_ask.is_writing_request(ask)


@pytest.mark.parametrize("ask", ["Hur skriver jag en bra rubrik?", "How do I write a good headline?", "Vad är en bra closing rate?"])
def test_a_question_about_writing_is_not_a_request(ask):
    assert not write_ask.is_writing_request(ask)


@pytest.mark.parametrize("own", ["Behåll affärsbegrepp på engelska i mina annonser.", "Keep business terms in English, please."])
def test_the_members_own_words_are_not_an_echo(own):
    assert prompt_echo.strip(own, own) == own


@pytest.mark.parametrize("line", ["Keep the offer simple and the price clear.", "Behåll samma pris i tre månader.", "Return the call within an hour.", "Translate your page into Swedish for Swedish buyers."])
def test_ordinary_advice_is_not_an_echo(line):
    assert prompt_echo.strip(line) == line


def test_the_english_label_never_leads_a_swedish_reply():
    for lead in (coach.NOT_COVERED_LINE.format(what="this") + "\n\n" + coach.NOT_COVERED_BP, coach.NOT_COVERED_BP, coach.BP_LABEL):
        shown = coach.display(lead + "\n\n" + THREE, question=ASK)
        assert "programme" not in shown and "best practice" not in shown and all(h in shown for h in HEADS), shown
