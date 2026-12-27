"""B2: the reply is in the language the member writes in. A shared letter decides nothing, a short message keeps the chat's language."""
import pytest

from operator_ai import agent, db, member_memory, reply_lang as R, translate as T
from tests.audit596_kit import client, me, model, turn

TABLE = {
    "sv": ["Kan du göra fem annonser för mitt företag?", "fattar du svenska", "Förstår du svenska?", "Hur får jag fler kunder?", "Skriv ett mejl till mina kunder", "Vad ska jag ta för pris?", "Jag vill ha hjälp med min annons", "Tack, det var bra!", "Gör den kortare och bättre"],
    "no": ["Kan du lage fem annonser for bedriften min?", "Forstår du norsk?", "Hvordan får jeg flere kunder?", "Skriv en e-post til kundene mine", "Hva skal jeg ta i pris?", "Jeg trenger hjelp med annonsen min", "Takk, det var bra!", "Jeg vil gjøre den kortere", "Hvorfor svarer ikke kundene mine?"],
    "da": ["Kan du lave fem annoncer til mit firma?", "Forstår du dansk?", "Hvordan får jeg flere kunder til mit firma?", "Skriv en mail til mine kunder", "Hvad skal jeg tage i pris?", "Jeg har brug for hjælp med min annonce", "Tak, det var godt!", "Hvornår skal jeg ringe til dem?", "Jeg vil gøre den kortere"],
    "fi": ["Voitko tehdä viisi mainosta yritykselleni?", "Puhutko suomea?", "Miten saan lisää asiakkaita?", "Kirjoita sähköposti minun asiakkaille", "Mikä hinta minun pitäisi pyytää?", "Tarvitsen apua mainoksen kanssa", "Kiitos, tämä on hyvä!", "Miksi asiakkaat eivät vastaa minulle?"],
    "de": ["Kannst du fünf Anzeigen für meine Firma schreiben?", "Sprichst du Deutsch?", "Wie bekomme ich mehr Kunden?", "Schreib eine E-Mail an meine Kunden", "Was soll ich verlangen?", "Ich brauche Hilfe mit meiner Werbung", "Danke, das ist gut!", "Warum antworten die Kunden nicht?", "Mach es kürzer bitte"],
    "fr": ["Peux-tu écrire cinq publicités pour mon entreprise ?", "Tu parles français ?", "Comment avoir plus de clients ?", "Écris un email à mes clients", "Quel prix dois-je demander ?", "J'ai besoin d'aide avec ma pub", "Merci, c'est très bien !", "Pourquoi mes clients ne répondent pas ?"],
    "es": ["¿Puedes escribir cinco anuncios para mi negocio?", "¿Hablas español?", "hablas español", "Cómo consigo más clientes", "Escribe un correo a mis clientes", "Qué precio debo cobrar", "Necesito ayuda con mi anuncio", "Gracias, está muy bien", "Por qué no responden mis clientes"],
    "it": ["Puoi scrivere cinque annunci per la mia azienda?", "Parli italiano?", "Come trovo più clienti?", "Scrivi una email ai miei clienti", "Che prezzo devo chiedere?", "Ho bisogno di aiuto con il mio annuncio", "Grazie, è molto bello!", "Perché i clienti non rispondono?"],
    "nl": ["Kun je vijf advertenties schrijven voor mijn bedrijf?", "Spreek je Nederlands?", "Hoe krijg ik meer klanten?", "Schrijf een mail naar mijn klanten", "Welke prijs moet ik vragen?", "Ik heb hulp nodig met mijn advertentie", "Bedankt, dat is goed!", "Waarom reageren mijn klanten niet?"],
    "pt": ["Podes escrever cinco anúncios para o meu negócio?", "Você fala português?", "Como consigo mais clientes?", "Escreva um email para os meus clientes", "Quanto devo cobrar?", "Preciso de ajuda com o meu anúncio", "Obrigado, ficou muito bom!", "Por que os clientes não respondem?"],
    "en": ["How do I raise my show rate?", "write five ads for my business", "actually no, do a sales call script instead", "make it shorter", "do you understand Swedish?", "I run a café in Malmö and want more clients", "Write an email to Björn about the offer", "no, just the copy", "what is my goal?", "rate this ad", "Zoë asked about the price", "my client Jörg wants a landing page", "die laughing hooks for my ad", "can you do 5 more", "thanks, that is great"]}


@pytest.mark.parametrize("lang,said", [(k, x) for k, xs in TABLE.items() for x in xs])
def test_every_sentence_is_read_in_its_own_language(lang, said): assert T.detect(said) == lang and R.target(said) == (R.asked(said) or lang)


def test_the_table_is_wide_enough(): assert all(len(xs) >= 8 for xs in TABLE.values()) and set(TABLE) == set(T.STOP) | {"en"}


@pytest.mark.parametrize("said", ["ok", "5 ads", "Göra", "ä ö ü", "DJ Höhner", "café", "Malmö"])
def test_a_letter_or_a_name_decides_nothing(said): assert T.guess(said) is None and T.detect(said) == "en"


def test_a_message_too_short_to_tell_keeps_the_chats_language():
    earlier = ["Hur får jag fler kunder?"]
    assert R.target("ok, 5 ads", earlier) == "sv" and R.target("ok, 5 ads") == "en"
    assert R.target("write five ads for my business", earlier) == R.target("make it shorter", earlier) == "en"      # clearly English now
    assert R.target("Hur får jag fler kunder?", earlier, "de") == "de"      # the setting wins over the message, as before


def test_a_language_asked_for_stays_until_another_is_asked_for():
    earlier = ["write five ads for my business", "do you understand Swedish?"]
    assert R.target("make them shorter please", earlier) == "sv"
    assert R.target("answer me in English from now on", earlier) == "en"
    assert R.target("make them shorter please", ["reply in English please", *earlier]) == "en"
    assert R.asked("write 3 ads in Spanish") is None and R.target("write 3 ads in Spanish") == "en"      # copy in a language is not the chat's language


def test_every_language_has_its_own_answer_to_do_you_understand():
    assert set(R.YES) == set(T.NAMES)
    for k, name in T.LANG_FULL.items(): assert R.greeting(f"Do you understand {name}?") == R.YES[k]
    for k in T.STOP: assert T.detect(R.YES[k]) == k


def test_asking_about_a_language_invents_no_business(monkeypatch):
    o = client("student"); calls = model(monkeypatch, reply="Great, let's book more gigs for your DJ brand.")
    tid, m = turn(o, "fattar du svenska")
    assert m["text"] == R.YES["sv"] and "DJ" not in m["text"] and not calls
    assert member_memory.extract("fattar du svenska", me(o)["username"]) == []


def test_a_swedish_ask_is_answered_in_swedish(monkeypatch):
    to = []
    monkeypatch.setattr(T, "translate_answer", lambda lang, a: (to.append(lang) or ("Jag har skrivit om det till svenska. " + a, True)))
    o = client("student"); model(monkeypatch, reply="Lead with one clear promise and prove it with a real story.")
    tid, _ = turn(o, "Kan du förklara hur jag får fler kunder till mitt företag?")
    assert to and set(to) == {"sv"}
    to.clear(); turn(o, "Varför?", tid); assert set(to) <= {"sv"} and to
    with db.use(db.DB): assert agent._said_before(tid, None) == ["Kan du förklara hur jag får fler kunder till mitt företag?"]
