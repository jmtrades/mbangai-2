"""v7 item 8. 8a: a Swedish request for three headlines opened with "Kursmaterialet täcker inte ...", lectured, and put the headlines last on one
line. 8b: three German hooks came back between an English opener and an English sign-off."""
import re

import pytest

from operator_ai import coverage, db, reply_lang, translate, write_ask
from operator_ai.agents import coach
from tests.audit596_kit import client, model, turn
from tests.opus_v7_kit import guards, who

HEADS = ["Stark på 20 minuter om dagen", "Träna hemma, utan gym", "Din coach, dina mål"]
ASK = "Hej! Fattar du svenska? Kan du hjälpa mig skriva 3 korta annonsrubriker för en träningscoach?"
EN_ASK = "Can you help me write 3 short ad headlines for a fitness coach?"
LINE = "The course material doesn't cover how to write headlines for a fitness coach."
# the same sentence as a translator writes it, and the same request, in every language the task names
SAID = {
    "sv": ("Kursmaterialet täcker inte hur man skriver rubriker för en fitness coach.", ASK),
    "no": ("Kursmaterialet dekker ikke hvordan man skriver overskrifter for en treningscoach.", "Hei! Kan du hjelpe meg å skrive 3 korte annonseoverskrifter for en treningscoach?"),
    "da": ("Kursusmaterialet dækker ikke, hvordan man skriver overskrifter til en fitnesscoach.", "Hej! Kan du hjælpe mig med at skrive 3 korte annonceoverskrifter til en fitnesscoach, og gøre det på dansk?"),
    "fi": ("Kurssimateriaali ei kata sitä, miten otsikoita kirjoitetaan.", "Hei! Voitko kirjoittaa minulle 3 lyhyttä mainosotsikkoa kuntovalmentajalle?"),
    "de": ("Das Kursmaterial behandelt nicht, wie man Überschriften für einen Fitnesscoach schreibt.", "Hallo! Kannst du mir 3 kurze Überschriften für einen Fitnesscoach schreiben?"),
    "nl": ("Het cursusmateriaal behandelt niet hoe je koppen schrijft voor een fitnesscoach.", "Hoi! Kun je voor mij 3 korte koppen schrijven voor een fitnesscoach?"),
    "fr": ("Le contenu du cours ne couvre pas la rédaction de titres pour un coach sportif.", "Bonjour ! Peux-tu m'écrire 3 titres courts pour une annonce de coach sportif ?"),
    "es": ("El material del curso no cubre cómo escribir titulares para un coach.", "¡Hola! ¿Puedes escribirme 3 titulares cortos para un entrenador?"),
    "it": ("Il materiale del corso non copre come scrivere titoli per un coach.", "Ciao! Puoi scrivermi 3 titoli brevi per un annuncio di un personal trainer?"),
    "pt": ("O material do curso não cobre como escrever títulos para um treinador.", "Olá! Podes escrever 3 títulos curtos para um anúncio de um treinador?"),
}


def script(monkeypatch, answer, translated=lambda s: s, query=EN_ASK, **more):
    def chat(system, user, json_mode):
        if system.startswith("Translate this"): return query
        if system.startswith("Translate the answer"): return translated(user)
        if json_mode: return {"action": "tools", "calls": [{"tool": "coach", "question": user[:200]}], "answer": answer, "covered": "no", **more}
    return model(monkeypatch, answer, chat=chat)


def numbered(text): return re.findall(r"(?m)^\s*\d+[.)]\s+(\S.*)$", text)


@pytest.mark.parametrize("role", ("owner", "student"))
@pytest.mark.parametrize("lang", SAID)
def test_no_disclaimer_in_any_language(monkeypatch, role, lang):
    line, ask = SAID[lang]
    three = "\n".join(f"{i}. {h}" for i, h in enumerate(HEADS, 1)) if lang == "sv" else "1. Fit 20\n2. Fit 30\n3. Fit 40"
    c = client(role); script(monkeypatch, LINE + "\n\n" + three, translated=lambda s: s.replace(LINE, line))
    _, m = turn(c, ask); text = m["text"]
    assert line not in text and LINE not in text and not coverage.is_disclaimer(text), text
    assert len(numbered(text)) == 3, text


@pytest.mark.parametrize("role", ("owner", "student"))
def test_a_disclaimer_the_translator_writes_is_caught_after_the_language_step(monkeypatch, role):
    line = SAID["sv"][0]
    c = client(role); script(monkeypatch, "Short headlines sell the result first and the work second, so lead with the result.", query="What makes a headline work?",
                             translated=lambda s: line + " Korta rubriker säljer resultatet först och jobbet sedan, så börja med resultatet.")
    tid, m = turn(c, "Hej! Vad gör att en rubrik fungerar för en träningscoach?")
    assert "Kursmaterialet" not in m["text"] and "resultatet" in m["text"], m["text"]
    assert ("coverage_disclaimer", "rewritten", "material_disclaimer") in guards(tid), guards(tid)


@pytest.mark.parametrize("role", ("owner", "student"))
def test_the_headlines_come_numbered_one_per_line_with_no_lecture(monkeypatch, role):
    lecture = "A headline names the reader, then the result, then the time it takes. Keep each one under eight words."
    c = client(role); script(monkeypatch, LINE + " " + lecture + "\n\nOptions to test: " + " / ".join(HEADS))
    _, m = turn(c, ASK)
    assert numbered(m["text"]) == HEADS, m["text"]
    assert " / " not in m["text"] and "Options to test" not in m["text"] and "A headline names" not in m["text"], m["text"]


def test_the_writer_is_told_to_write_the_copy(monkeypatch):
    c = client("student"); calls = script(monkeypatch, "\n".join(f"{i}. {h}" for i, h in enumerate(HEADS, 1)))
    turn(c, ASK)
    said = [x["system"] for x in calls if "annonsrubriker" in x["user"] and "ASKS YOU TO WRITE" in x["system"]]
    assert said and "exactly 3, numbered 1 to 3" in said[0]
    assert not any("say exactly 'The course material" in x["system"] or "say exactly 'The course material" in x["user"] for x in calls)


@pytest.mark.parametrize("lang", SAID)
def test_a_request_and_its_count_are_read_in_every_language(lang):
    ask = SAID[lang][1]
    assert write_ask.is_writing_request(ask) and write_ask.count(ask) == 3, ask


@pytest.mark.parametrize("ask", ["How do I write a headline?", "Wie schreibe ich eine gute Überschrift?", "Wie kann ich bessere Überschriften schreiben?", "Hoe kan ik betere koppen schrijven?",
                                 "Comment écrire un bon titre ?", "¿Cómo escribo un buen titular?", "Come scrivo un buon titolo?", "Como escrevo um bom título?", "Ich will lernen, Hooks zu schreiben"])
def test_a_question_about_writing_stays_advice(ask):
    assert not write_ask.is_writing_request(ask) and not write_ask.rule(ask)


@pytest.mark.parametrize("text", ["Hook, story, offer. Works 24/7 for calls and DMs.", "1. Ein\n2. Zwei\n3. Drei", "Open / click / book is the order to look at your numbers in."])
def test_other_text_is_not_turned_into_a_list(text):
    assert write_ask.deliver(text, "How do I write a headline?") == text
    if " / " not in text: assert write_ask.deliver(text, EN_ASK) == text


# ---- 8b
HOOKS = {
    "de": ("Schreib mir bitte 3 kurze Instagram-Hooks für meinen Business-Coach auf Deutsch", ["Dein Kalender ist leer und du weißt nicht warum.", "Mehr Kunden, weniger Stress, und das ohne Kaltakquise.", "Du arbeitest zu viel und verdienst zu wenig."]),
    "sv": ("Skriv 3 korta hooks till Instagram för min affärscoach, och svara på svenska", ["Din kalender är tom och du vet inte varför.", "Fler kunder, mindre stress och inga kalla samtal.", "Du jobbar för mycket och tjänar för lite."]),
    "fr": ("Écris-moi 3 accroches Instagram courtes pour mon coach en affaires", ["Ton agenda est vide et tu ne sais pas pourquoi.", "Plus de clients, moins de stress, et sans appels à froid.", "Tu travailles trop et tu ne gagnes pas assez."]),
    "es": ("Escríbeme 3 ganchos cortos de Instagram para mi coach de negocios", ["Tu agenda está vacía y no sabes por qué.", "Más clientes, menos estrés y sin llamadas en frío.", "Trabajas demasiado y ganas muy poco."]),
}
OPEN, LEAD = "Listen. The hook has to hit the pain before they scroll.", "Here are 3 short Instagram hooks for your business coach:"
CLOSE = "Your move today: Test one of these in a reel and tell me what happened. Let's go."
ENGLISH = ("Listen.", "The hook has to hit", "Here are", "Your move today", "Let's go", "Test one of these")
TX = {
    "de": ("Der Hook muss den Schmerz treffen, bevor sie weiterscrollen.", "Hier sind 3 kurze Instagram-Hooks für deinen Business-Coach:", "Teste einen davon in einem Reel und sag mir, was passiert ist."),
    "sv": ("Kroken måste träffa smärtan innan de scrollar vidare.", "Här är 3 korta krokar till Instagram för din affärscoach:", "Testa en av dem i en reel och berätta vad som hände."),
    "fr": ("L'accroche doit toucher la douleur avant qu'ils ne passent à autre chose.", "Voici 3 accroches Instagram courtes pour ton coach :", "Teste une de ces accroches dans un reel et dis-moi ce qui s'est passé."),
    "es": ("El gancho tiene que tocar el dolor antes de que sigan bajando.", "Aquí tienes 3 ganchos cortos de Instagram para tu coach:", "Prueba uno de estos en un reel y cuéntame qué pasó."),
}


def draft(lang): return f"{OPEN} {LEAD}\n\n" + "\n".join(f"{i}. {h}" for i, h in enumerate(HOOKS[lang][1], 1)) + f"\n\n{CLOSE}"


def by_hand(lang):
    a, b, z = TX[lang]
    return lambda s: s.replace("The hook has to hit the pain before they scroll.", a).replace(LEAD, b).replace("Test one of these in a reel and tell me what happened.", z)


@pytest.mark.parametrize("role", ("owner", "student", "member"))
@pytest.mark.parametrize("lang", HOOKS)
def test_the_lines_round_the_hooks_are_in_the_members_language(monkeypatch, role, lang):
    ask, hooks = HOOKS[lang]
    c = who(role); script(monkeypatch, draft(lang), translated=by_hand(lang), query="Write 3 short Instagram hooks for my business coach")
    _, m = turn(c, ask); text = m["text"]
    for en in ENGLISH: assert en not in text, text
    assert [h.rstrip() for h in numbered(text)] == hooks, text


def test_the_agents_own_reply_is_checked_too_and_the_guard_says_so(monkeypatch):
    ask, hooks = HOOKS["de"]
    def chat(system, user, json_mode):
        if system.startswith("Translate this"): return "Write 3 short Instagram hooks for my business coach"
        if system.startswith("Translate the answer"): return by_hand("de")(user)
        if json_mode: return {"action": "reply", "reply": draft("de")}
        return draft("de")
    c = client("owner"); model(monkeypatch, draft("de"), chat=chat)
    tid, m = turn(c, "Hallo, " + ask)
    assert not any(en in m["text"] for en in ENGLISH) and all(h in m["text"] for h in hooks), m["text"]


@pytest.mark.parametrize("lang", HOOKS)
def test_our_stock_lines_need_no_translator(monkeypatch, lang):
    monkeypatch.setattr(translate, "translate_answer", lambda l, s: (s, False))
    out, _, changed = reply_lang.apply(draft(lang), HOOKS[lang][0])
    assert changed and not any(x in out for x in ("Listen.", "Here are", "Your move today", "Let's go")), out
    assert all(h in out for h in HOOKS[lang][1])


@pytest.mark.parametrize("line", ["Listen.", "Look,", "Your move today:", "Do this today:", "Your next step:", "Let's go.", "Here are 3 hooks:"])
@pytest.mark.parametrize("lang", reply_lang._FRAME_LANGS)
def test_every_stock_line_is_known_in_every_language(line, lang):
    out = reply_lang._stock(line, lang)
    assert out != line and not reply_lang.is_english(out), out


@pytest.mark.parametrize("text,ask", [
    (draft("de").split("\n\n")[0], "Write 3 hooks for my coach"),                                       # an English chat keeps its English
    ("1. Stop losing your best leads.\n2. Your calendar should be full.\n\nDas sind zwei Zeilen für dich, und sie sind kurz und klar.", "Schreib mir 2 Hooks auf Englisch"),   # English copy they asked for
    ("Tu tasa de cierre es del 22%, y eso está bien. Ahora sube el precio a £2,000 y mide otra vez.", "¿Cómo mejoro mi tasa de cierre?"),   # already Spanish (t=92)
])
def test_what_is_right_already_stays_as_it_is(monkeypatch, text, ask):
    monkeypatch.setattr(translate, "translate_answer", lambda l, s: ("ÜBERSETZT", True))
    assert reply_lang.apply(text, ask)[0] == text


def test_figures_and_links_survive_the_line_by_line_step(monkeypatch):
    monkeypatch.setattr(translate, "translate_answer", lambda l, s: ("Sieh dir die 99 an.", True))   # a translator that changes a figure is not used
    text = "Dein Preis ist £2,000 und das ist gut so, wenn du weiter so arbeitest.\nYou should keep the £2,000 price for the next 3 weeks.\nhttps://demo.example.invalid/a you can see this here"
    out = reply_lang.apply(text, "Wie ist mein Preis, und was soll ich jetzt tun?")[0]
    assert "£2,000 price" in out and "https://demo.example.invalid/a" in out and "99" not in out, out


@pytest.mark.parametrize("sentence", ["Mehr Leads. Mehr Calls.", "Der Hook muss sitzen", "Din webinar funnel", "Test den in einem Reel", "Is dit wat je zoekt?", "Was ist dein Ziel?", "Mira, es simple", "Dein Headline: Stop Losing Your Best Leads"])
def test_business_words_do_not_make_a_line_english(sentence):
    assert not reply_lang.is_english(sentence)


# ---- saved answers, and what must not be touched
def test_a_saved_answer_is_clean_when_it_is_read_again(monkeypatch):
    import json
    import time
    from operator_ai import app, channels, threads
    client("owner"); line, good = SAID["sv"][0], "Börja med resultatet och håll rubriken kort, så läser de vidare."
    out = json.dumps({"answer": line + " " + good, "covered": "no"})
    rid = db.x("INSERT INTO runs(agent,title,input,output,status,subject,started) VALUES('coach','t',?,?,'done','',?)", (json.dumps({"question": ASK}), out, time.time()))
    assert app._run(rid)["output"]["answer"] == good
    tid = db.x("INSERT INTO threads(username,title,created,updated) VALUES('owner','t',?,?)", (time.time(), time.time()))
    threads.add_message(tid, "user", ASK); threads.add_message(tid, "assistant", "", run_id=rid)
    assert threads.messages(tid)[-1]["text"] == good
    monkeypatch.setattr(coach, "run", lambda *a, **k: {"answer": line + " " + good, "covered": "no"})
    assert channels.ask_coach(ASK, private=False)[0]["answer"] == good


@pytest.mark.parametrize("text", ["Your insurance doesn't cover water damage, so ask them first.", "Die Kosten decken wir nicht, das zahlt der Kunde.", "Rubriken täcker inte allt, men den säljer klicket.",
                                  "I don't have your close rate yet.", "The price doesn't include VAT."])
def test_ordinary_sentences_are_not_disclaimers(text):
    assert coverage.shown(text) == text


def test_a_member_writing_about_their_own_course_keeps_the_sentence():
    said = "My course material doesn't cover pricing yet. Write a line for the sales page that says so."
    assert "doesn't cover pricing" in coverage.shown("Say it straight: My course doesn't cover pricing yet, and here is why.", said)
