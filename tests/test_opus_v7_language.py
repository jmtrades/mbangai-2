"""Item 8: a reply in the member's language has no sentence about what the material covers, no English opener or closer, and a request for
three headlines gets three headlines."""
import re

import pytest
from operator_ai import reply_lang, write_ask
from tests.opus_v8_kit import guards, model, signed_up, turn, who  # noqa: F401

SV = "Hej! Fattar du svenska? Kan du hjälpa mig skriva 3 korta annonsrubriker för en träningscoach?"
DE = "Kannst du mir 3 kurze Instagram-Hooks für einen Business-Coach schreiben?"
EN_LINE = "The course material doesn't cover how to write headlines for a fitness coach."
# language -> (the ask, three headlines, the translated coverage line)
ASKS = {
    "sv": (SV, ("Stark på 20 minuter", "Träna när du hinner", "Din coach i fickan"), "Kursmaterialet täcker inte hur man skriver rubriker för en fitness coach."),
    "no": ("Kan du hjelpe meg å skrive 3 korte annonseoverskrifter for en treningscoach?", ("Sterk på 20 minutter", "Tren når du har tid", "Din coach i lomma"), "Kursmaterialet dekker ikke hvordan man skriver overskrifter."),
    "da": ("Kan du hjælpe mig med at skrive 3 korte annonceoverskrifter til en træningscoach?", ("Stærk på 20 minutter", "Træn når du har tid", "Din coach i lommen"), "Kursusmaterialet dækker ikke, hvordan man skriver overskrifter."),
    "fi": ("Voitko auttaa minua kirjoittamaan 3 lyhyttä mainosotsikkoa kuntovalmentajalle?", ("Vahvaksi 20 minuutissa", "Treenaa kun ehdit", "Valmentajasi taskussa"), "Kurssimateriaali ei kata otsikoiden kirjoittamista."),
    "de": ("Kannst du mir 3 kurze Überschriften für einen Fitnesstrainer schreiben?", ("Stark in 20 Minuten", "Trainiere, wann du willst", "Dein Coach für die Tasche"), "Das Kursmaterial behandelt nicht, wie man Überschriften schreibt."),
    "nl": ("Kun je me helpen om 3 korte koppen voor een fitnesscoach te schrijven?", ("Sterk in 20 minuten", "Train wanneer jij kunt", "Jouw coach op zak"), "Het cursusmateriaal behandelt niet hoe je koppen schrijft."),
    "fr": ("Peux-tu m'écrire 3 titres courts pour un coach sportif ?", ("Plus fort en 20 minutes", "Entraîne-toi quand tu veux", "Ton coach dans la poche"), "Le contenu du cours ne couvre pas la rédaction de titres."),
    "es": ("¿Puedes escribirme 3 titulares cortos para un entrenador personal?", ("Más fuerte en 20 minutos", "Entrena cuando puedas", "Tu entrenador en el bolsillo"), "El material del curso no cubre cómo escribir titulares."),
    "it": ("Puoi scrivermi 3 titoli brevi per un personal trainer?", ("Più forte in 20 minuti", "Allenati quando vuoi", "Il tuo coach in tasca"), "Il materiale del corso non copre come scrivere titoli."),
    "pt": ("Podes escrever 3 títulos curtos para um personal trainer?", ("Mais forte em 20 minutos", "Treina quando puderes", "O teu treinador no bolso"), "O material do curso não cobre como escrever títulos."),
}


def _draft(three): return EN_LINE + " Start by naming the person.\n\nOptions to test: " + " / ".join(f'"{x}"' for x in three)


def _model(monkeypatch, draft, says):
    """The writer always gives `draft`; the translator knows the sentences in `says` and gives anything else back unchanged."""
    def chat(s, u, js):
        if js: return {"covered": "partial", "answer": draft, "gap_examples": []}
        if not s.startswith("Translate the answer"): return draft
        for a, b in says.items(): u = u.replace(a, b)
        return u
    return model(monkeypatch, chat=chat)


def _exactly_three(t, three):
    lines = [x for x in t.split("\n") if x.strip()]
    assert [re.sub(r"^\d\.\s*", "", x).strip('"„“”«» ') for x in lines] == list(three) and [x[:2] for x in lines] == ["1.", "2.", "3."], t


def test_the_swedish_headlines(who, monkeypatch):
    role, c = who
    ask, three, line = ASKS["sv"]
    _model(monkeypatch, _draft(three), {EN_LINE: line, "Options to test:": "Alternativ att testa:"})
    _exactly_three(turn(c, ask)[1]["text"], three)


@pytest.mark.parametrize("lang", [k for k in ASKS if k != "sv"])
def test_every_other_language(signed_up, monkeypatch, lang):
    ask, three, line = ASKS[lang]
    _model(monkeypatch, _draft(three), {EN_LINE: line})
    _exactly_three(turn(signed_up, ask)[1]["text"], three)


GERMAN = {"The hook has to hit in the first second.": "Der Hook muss in der ersten Sekunde sitzen.", "Test one of these in a reel.": "Teste einen davon in einem Reel."}
HOOKS = ("Du arbeitest 60 Stunden und verdienst trotzdem zu wenig?", "Dein Kalender ist voll, aber dein Konto ist leer.", "Hör auf, deine Zeit gegen Geld zu tauschen.")
FRAME = re.compile(r"Listen\.|The hook has to hit|Here are|Your move today|Let['’]s go|Test one of these")


def _mixed(three): return ("Listen. The hook has to hit in the first second. Here are 3 short Instagram hooks for your business coach:\n\n" + "\n".join(f"{i}. {x}" for i, x in enumerate(three, 1))
                           + "\n\nYour move today: Test one of these in a reel. Let's go.")


def test_the_german_hooks_have_no_english_around_them(who, monkeypatch):
    role, c = who
    _model(monkeypatch, _mixed(HOOKS), GERMAN)
    tid, m = turn(c, DE)
    assert not FRAME.search(m["text"]), (role, m["text"])
    assert all(h in m["text"] for h in HOOKS) and len(re.findall(r"(?m)^\d\. ", m["text"])) == 3, (role, m["text"])


MIXED = {
    "de": (HOOKS, GERMAN),
    "sv": (("Du jobbar 60 timmar och tjänar ändå för lite?", "Din kalender är full men kontot är tomt.", "Sluta byta din tid mot pengar."), {"The hook has to hit in the first second.": "Kroken måste sitta i första sekunden.", "Test one of these in a reel.": "Testa en av dem i en reel."}),
    "fr": (("Tu travailles 60 heures et tu gagnes trop peu ?", "Ton agenda est plein, mais ton compte est vide.", "Arrête d'échanger ton temps contre de l'argent."), {"The hook has to hit in the first second.": "L'accroche doit frapper dès la première seconde.", "Test one of these in a reel.": "Teste l'une d'elles dans un reel."}),
    "es": (("¿Trabajas 60 horas y aun así ganas poco?", "Tu agenda está llena, pero tu cuenta está vacía.", "Deja de cambiar tu tiempo por dinero."), {"The hook has to hit in the first second.": "El gancho tiene que impactar en el primer segundo.", "Test one of these in a reel.": "Prueba uno de estos en un reel."}),
}


@pytest.mark.parametrize("lang", list(MIXED))
def test_a_mixed_draft_is_finished_in_the_target_language(monkeypatch, lang):
    """The whole draft counts as `lang`, so it used to be left alone: every English line is translated, the rest is not touched."""
    three, says = MIXED[lang]
    _model(monkeypatch, "", says)
    out = reply_lang.finish(_mixed(three), lang)
    out = out[0] if isinstance(out, tuple) else out
    assert not FRAME.search(out), out
    assert all(h in out for h in three) and all(x in out for x in says.values()), out


@pytest.mark.parametrize("lang", list(MIXED))
def test_the_stock_lines_need_no_translator(monkeypatch, lang):
    from tests.opus_v8_kit import model_off
    model_off(monkeypatch)
    out = reply_lang.finish("Listen.\n\n" + MIXED[lang][0][1] + "\n\nYour move today: " + MIXED[lang][0][2] + "\n\nLet's go.", lang)
    out = out[0] if isinstance(out, tuple) else out
    assert not FRAME.search(out) and MIXED[lang][0][1] in out, out


def test_advice_stays_advice_and_english_is_untouched():
    for q in ("How do I write a headline?", "Wie schreibe ich eine Überschrift?", "Comment écrire un titre ?"): assert not write_ask.short_ask(q), q
    text = "Listen. Fix the offer first.\n\nYour move today: write it in one line. Let's go."
    out = reply_lang.finish(text, "en")
    assert (out[0] if isinstance(out, tuple) else out) == text


def test_a_translation_that_still_holds_the_english_line_is_not_added_again(monkeypatch):
    from operator_ai import reply_lang, translate
    out = "Jag skrev texten till dig. Your conversion rate was 12% last week."
    monkeypatch.setattr(translate, "translate_answer", lambda lang, text: (out, True))
    assert reply_lang.finish(out, "sv") == out
