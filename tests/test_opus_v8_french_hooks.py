"""Item 17: "Écris-moi 3 accroches ..." is three lines in French, with the price as it was typed. It used to be a two-page English
content plan with "The 000 € behind..." in it, while the composer stayed on "On it…"."""
import re

import pytest
from operator_ai import agent, hook_lab, output_guard, told_numbers, turn_facts, write_ask
from tests.opus_v8_kit import BANNED, model, signed_up, turn, who  # noqa: F401

LIVE = ("Écris-moi 3 accroches courtes pour une vidéo Instagram d'un coach immobilier qui vend un accompagnement à 4 000 €. "
        "Rien d'autre, juste les 3 accroches.")
PLAN = ("# Content plan\n\n## Content pillars\n- Trust\n- Proof\n\n## Hooks\n" + "\n".join(f"{i}. The 4 000 € behind your offer, take {i}" for i in range(1, 41))
        + "\n\n## Sources\n- S1 Lesson 4\n\n")
FRENCH = ("1. Tu vends à 4 000 € et on te répond « trop cher » ?\n2. Un mandat perdu coûte plus que 4 000 €.\n"
          "3. Agent immobilier : arrête de courir après les vendeurs.")
SPACES = (" ", "\u00a0", "\u202f")


def broken_price(text): return re.search(r"(?<!\d)(?<!\d[ \u00a0\u202f])000\s?€", text)
def items(text): return [x for x in text.split("\n") if re.match(r"\d+\. ", x)]


def test_three_french_hooks_and_nothing_else(who, monkeypatch):
    role, c = who
    model(monkeypatch, chat=lambda s, u, js: ({"covered": "yes", "answer": PLAN + FRENCH, "gap_examples": []} if js else u if s.startswith("Translate") else PLAN + FRENCH))
    _, m = turn(c, LIVE)
    t = m["text"]
    assert m["meta"]["status"] == "done", role
    assert len(items(t)) == 3 and len([x for x in t.split("\n") if x.strip()]) == 3, t
    assert "Tu vends" in t and "4 000 €" in t and not broken_price(t), t
    assert not re.search(r"Content pillars|Sources|\bbehind your offer\b", t) and not BANNED.search(t), t
    assert not [e for e in m["meta"]["events"] if e["t"] == "deliverable"]   # a chat answer, never a saved content plan
    assert m["meta"]["events"][-1]["t"] == "done"                            # what the composer waits for


@pytest.mark.parametrize("ask,n", [
    (LIVE, 3), ("Schreib mir 5 kurze Aufhänger für meine Werbung", 5), ("Escríbeme 4 ganchos para un reel", 4), ("Scrivimi 3 titoli per il mio annuncio", 3),
    ("Schrijf 3 koppen voor mijn advertentie", 3), ("Escreva 3 títulos para o meu anúncio", 3), ("Écris-moi trois titres pour ma pub", 3)])
def test_the_number_asked_is_read_in_each_language(ask, n):
    assert write_ask.asked_count(ask)[0] == n
    assert write_ask.short_ask(ask)
    assert agent.plan(ask, None, {"role": "student", "username": "demo"})[0]["calls"][0]["tool"] == "coach"


def test_english_hooks_and_content_plans_are_unchanged():
    assert agent.HOOKS_ASK.search("give me 5 hooks")[1] == "5" and agent.HOOKS_ASK.search(LIVE)[1] == "3"
    for ask in ("make me a content plan", "Give me 5 hooks for my fitness offer"): assert not write_ask.short_ask(ask), ask
    p = agent.plan("make me a content plan", None, {"role": "owner", "username": "demo"})[0]
    assert p["calls"][0].get("tool") != "coach", p


@pytest.mark.parametrize("sp", SPACES)
@pytest.mark.parametrize("line", ["The 4{}000 € behind your offer", "Un acompte de 1{}500 €, puis 4{}000€.", "Here's how a 4{}000 € offer works"])
def test_a_spaced_euro_amount_survives_every_guard(sp, line):
    t = line.format(sp, sp)
    amounts = re.findall(r"\d[\s\u00a0\u202f]\d{3}\s?€", t)
    for name, out in (("safe", agent.safe(t)), ("output_guard", output_guard.guard(t)[0]), ("told_numbers", told_numbers.fix(t, LIVE)), ("turn_facts", turn_facts.clean(t, LIVE))):
        for a in amounts: assert a in out, (name, out)


@pytest.mark.parametrize("sp", SPACES)
def test_the_hook_writer_never_cuts_a_price_in_two(sp):
    """The step that made "The 000 € behind ...": the short mechanism was the last two words of "accompagnement à 4 000 €"."""
    offer = f"accompagnement à 4{sp}000 €"
    got = hook_lab.hooks({"topic": offer, "mechanism": offer, "offer": offer, "audience": "coach immobilier"})
    assert got["hooks"] and not [h["hook"] for h in got["hooks"] if broken_price(h["hook"])]
    long = "a real estate coach who sells one to one coaching to agents at " + f"4{sp}000 € each"
    assert not broken_price(hook_lab._clean(long, 66)) and not hook_lab._clean(long, 66).endswith("4")
    assert hook_lab._no_price("12-week fat loss plan at £997/mo") == "12-week fat loss plan" and hook_lab._no_price("the 3-step plan") == "the 3-step plan"


def test_a_late_save_never_puts_a_finished_turn_back_to_running(monkeypatch):
    """The composer stays on "On it…" while the saved row says running."""
    saved = []
    monkeypatch.setattr(agent.db, "x", lambda sql, args=(): saved.append(args))
    t = agent.Turn.__new__(agent.Turn)
    t.events, t.text, t.deliverables, t.mid, t.t0 = [], "Three hooks.", [], 7, 0.0
    status = lambda: __import__("json").loads(saved[-1][1])["status"]
    t.persist(); assert status() == "running"
    t.done = True; t.persist("done"); assert status() == "done"
    t.persist(); assert status() == "done"
    t.persist("stopped"); t.persist(); assert status() == "stopped"
