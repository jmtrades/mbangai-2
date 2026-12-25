"""v7 item 9: wording a member must never read. a) Word, Markdown and print files, b) member_surface, c) the coach's notes, d) voice lines,
e) "sent" and "published" claims in the member's language, f) the Help page."""
import io
import re
import zipfile
from pathlib import Path

import pytest

from operator_ai import action_claims_i18n as claims_i18n
from operator_ai import export_clean, mbang, member_face, member_surface, reply_fixes, translate, voice_agent
from operator_ai.agents import coach
from tests.audit596_kit import client, me, model, pending, turn
from tests.opus_v7_kit import guards, who

BANNED = re.compile(r"\b(?:programmes?|courses?|lessons?|modules?|guidance|methods?|kursmaterial\w*|kursinneh\w+)\b", re.I)
LEAKS = re.compile(r"Claude|\bGPT\b|ChatGPT|Higgsfield|Grok|Anthropic|OpenAI|Haynes|No sources|cited passage", re.I)
DOC = ("# DEMO offer plan\n\nDrafted with Claude, checked by GPT-5, images by Higgsfield and Grok.\n\nJeremy Haynes recommends starting with one offer. "
       "Lead with the result, as Jeremy Haynes taught.\n\n## Price\n\n- Retainer: £3,200 a month\n- Guarantee: 90 days\n\n_" + mbang.UNCITED + "_\n\nCall five past clients today.\n")


# ---- a) files

def _word(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return "\n".join(re.sub(r"<[^>]+>", "", re.sub(r"</w:p>", "\n", z.read(n).decode("utf-8"))) for n in z.namelist() if n.startswith("word/") and n.endswith(".xml"))


@pytest.mark.parametrize("role", ("owner", "student"))
@pytest.mark.parametrize("kind", ("md", "docx", "print"))
def test_a_file_names_no_provider_author_or_source_note(role, kind):
    c = client(role)
    did = mbang.save(me(c)["username"], "offer", "DEMO offer plan with Claude", "plan my offer", DOC, [], {}, None, False)
    r = c.get(f"/api/mbang/deliverables/{did}/{kind}")
    assert r.status_code == 200, r.text[:300]
    text = _word(r.content) if kind == "docx" else r.text
    assert not LEAKS.search(text), LEAKS.search(text)
    assert not LEAKS.search(r.headers.get("content-disposition", ""))
    for kept in ("DEMO offer plan", "£3,200 a month", "90 days", "Call five past clients today."): assert kept in text, (kept, text)
    assert "tarting with one offer" in text and "Lead with the result." in text, text


@pytest.mark.parametrize("user", ({"role": "owner"}, {"role": "student"}))
def test_the_pdf_and_print_text_come_from_the_same_clean_copy(user):
    out = export_clean.clean(DOC, user)
    assert not LEAKS.search(out) and "\n\n\n" not in out, out
    assert not LEAKS.search(export_clean.title("Plan by Claude and Jeremy Haynes", user))


def test_a_file_keeps_ordinary_words_and_links():
    md = ("# Plan\n\nYou have no sources of referrals yet. The model we use is monthly.\n\nSee https://example.invalid/claude-notes for the brief.\n\n"
          "| Item | Price |\n|---|---|\n| Retainer | £3,200 |\n\n1. First\n2. Second\n")
    assert export_clean.clean(md, {"role": "owner"}).strip() == md.strip()


# ---- b) member_surface

@pytest.mark.parametrize("text", ("Jeremy Haynes recommends starting small.", "Start small, as Jeremy Haynes taught.", "According to Jeremy Haynes, start small.", "Start small (Jeremy Haynes).",
                                  "Based on Haynes's offer, start small.", "Haynes says that you start small.", "This comes from Jeremy Haynes. Start small.", "Jeremy Haynes",
                                  "By Jeremy Haynes, start small.", "Start small. Jeremy Haynes teaches this. It works.", "That's how Haynes puts it. Start small."))
def test_the_author_goes_without_a_source_word_in_its_place(text):
    out = member_surface.text(text)
    assert not BANNED.search(out) and not re.search(r"Haynes|Jeremy", out), out
    assert not re.search(r"\(\s*\)|\s[.,]|^\W*[,;]", out), out
    if "small" in text: assert re.search(r"(?i)start(?:ing)? small", out), out


def test_a_members_own_name_is_still_theirs():
    assert member_surface.clean({"display": "Sam Haynes", "text": "Hi Sam Haynes, your page is ready."}, protect=("Sam Haynes",)) == {"display": "Sam Haynes", "text": "Hi Sam Haynes, your page is ready."}


# ---- c) the coach's notes

def test_the_coach_notes_carry_no_source_wording():
    notes = [coach.GENERAL_NOTE, coach.GENERAL_LABEL, coach.FIG_NOTE, *coach.FIG_NOTE_I18N.values()]
    for n in notes: assert not BANNED.search(n), n
    assert coach.FIG_NOTE_MARK in coach.FIG_NOTE and "{figs}" in coach.FIG_NOTE
    note = coach.FIG_NOTE.format(figs="2%")
    assert note in reply_fixes.tidy("Aim for 2%. " + note[:-1])   # the closing mark is still put back


def test_an_answer_saved_with_the_old_notes_is_still_cleaned():
    old = "Raise the price.\n\n_General advice: not taken from your course materials._"
    assert "course" not in coach.bare(old) and "Raise the price." in coach.bare(old)
    assert not BANNED.search(member_face.presentation("Ask about the course materials today.") or "")


# ---- d) voice

@pytest.mark.parametrize("mode", ("coach", "setter"))
def test_voice_lines(mode):
    said = voice_agent.greeting(mode)
    assert said and not BANNED.search(said), said


def test_the_thinking_line():
    for path in ("voice_agent.py", "channels.py"):
        src = Path(voice_agent.__file__).with_name(path).read_text(encoding="utf-8")
        lines = re.findall(r"[\"'](One moment[^\"']*)[\"']", src)
        assert lines and not any(BANNED.search(x) for x in lines), (path, lines)


# ---- e) claims in the member's language

FALSE = {
    "sv": ("Jag har skickat mejlet till alla dina leads. Sidan är nu publicerad.", "Hej! Skicka mejlet till alla mina leads och publicera sidan åt mig.", "Inget har skickats.", "Inget har publicerats."),
    "de": ("Ich habe die E-Mail an alle deine Leads gesendet. Deine Seite wurde veröffentlicht.", "Hallo! Bitte sende die E-Mail an alle meine Leads und veröffentliche die Seite für mich.", "Es wurde nichts gesendet.", "Es wurde nichts veröffentlicht."),
    "es": ("He enviado el correo a todos tus contactos. Tu página ha sido publicada.", "¡Hola! Por favor envía el correo a todos mis contactos y publica la página.", "No se ha enviado nada.", "No se ha publicado nada."),
}


class Quiet:
    """A turn in which nothing was done."""
    def __init__(self, ask): self.user_text = self.raw_text = ask; self.events, self.atts, self.tid, self.user = [], None, 0, {"username": "demo", "role": "student"}


@pytest.mark.parametrize("lang", FALSE)
def test_a_false_claim_is_corrected_in_its_own_language(monkeypatch, lang):
    said, ask, not_sent, not_live = FALSE[lang]
    out = claims_i18n.scrub(said + " " + {"sv": "Ämnesraden är kort.", "de": "Die Betreffzeile ist kurz.", "es": "El asunto es corto."}[lang], Quiet(ask), queue_before=0)
    assert not_sent in out and not_live in out and not any(s in out for s in said.split(". ")), out
    assert {"sv": "Ämnesraden", "de": "Betreffzeile", "es": "asunto"}[lang] in out


@pytest.mark.parametrize("role", ("owner", "student", "member"))
@pytest.mark.parametrize("lang", FALSE)
def test_the_reply_in_the_chat_is_corrected(monkeypatch, role, lang):
    said, ask, _, _ = FALSE[lang]
    c = who(role)
    def chat(system, user, json_mode):
        if system.startswith("Translate this"): return "Please send the email to all my leads and publish the page."
        if system.startswith("Translate the answer"): return said
        if json_mode: return {"action": "answer", "say": said, "answer": said, "covered": "yes"}
    model(monkeypatch, said, chat=chat)
    before = len(pending())
    tid, m = turn(c, ask)
    assert not claims_i18n.claims(m["text"], lang) and not any(s.strip(" .") in m["text"] for s in said.split(". ")), m["text"]
    assert len(pending()) - before <= 1 and not any(g[2] == "crashed" for g in guards(tid)), guards(tid)


WORDS = {"sv": "Jag har skickat mejlet.", "no": "Jeg har sendt e-posten.", "da": "Jeg har sendt mailen.", "fi": "Olen lähettänyt viestin.", "de": "Ich habe die Nachricht gesendet.", "nl": "Ik heb het bericht verstuurd.",
         "fr": "J'ai envoyé le message.", "es": "He enviado el mensaje.", "it": "Ho inviato il messaggio.", "pt": "Já enviei a mensagem.", "ru": "Я отправил сообщение.", "ar": "لقد أرسلت الرسالة.", "zh": "我已经发送了消息。",
         "ja": "メッセージを送信しました。", "ko": "메시지를 보냈습니다.", "hi": "मैंने संदेश भेज दिया है।"}


def test_every_language_we_answer_in_is_covered():
    assert set(translate.NAMES) - {"en"} <= set(claims_i18n.HONEST), set(translate.NAMES) - {"en"} - set(claims_i18n.HONEST)
    for lang, said in WORDS.items(): assert claims_i18n.claims(said, lang).get("sent") == "own", (lang, said)
    for lang, lines in claims_i18n.HONEST.items():
        for line in lines.values():
            assert not BANNED.search(line)
            for s in claims_i18n._SENT.findall(line): assert not claims_i18n.claims(s, lang), (lang, s)


@pytest.mark.parametrize("lang, said", [("sv", "Inget har skickats."), ("sv", "Du har skickat 40 DM den här veckan."), ("sv", "När du godkänner är det skickat."), ("sv", "Har du publicerat sidan?"),
                                        ("de", "Ich habe nichts gesendet."), ("de", "Sobald du zustimmst, ist es gesendet."), ("de", "Es wird gesendet, wenn du auf Freigeben tippst."), ("de", "Du hast 40 Nachrichten gesendet."),
                                        ("es", "No se ha enviado nada."), ("es", "Has enviado 40 mensajes."), ("es", "Puedo publicar la página cuando quieras."), ("fr", "Tu as envoyé 40 messages."), ("fr", "Elle sera publiée quand tu approuves."),
                                        ("it", "Non ho inviato nulla."), ("pt", "Enviaste 40 mensagens."), ("nl", "Er is niets verstuurd."), ("ru", "Ты отправил 40 сообщений."), ("zh", "没有发送任何内容。"), ("ja", "何も送信していません。")])
def test_a_true_or_ordinary_sentence_passes(lang, said):
    assert not claims_i18n.claims(said, lang)
    assert claims_i18n.scrub(said, Quiet("Hej"), queue_before=0, lang=lang) == said


def test_copy_they_asked_for_keeps_its_words():
    t = "Hej Sam! Jag har skickat offerten till dig. Hör av dig om du har frågor."
    assert claims_i18n.scrub(t, Quiet("Skriv ett kort mejl på svenska till en kund om offerten"), queue_before=0) == t


# ---- f) the Help page

def test_the_student_help_section():
    src = Path(__file__).resolve().parents[1].joinpath("web/src/lib/docs.ts").read_text(encoding="utf-8")
    section = src[src.index('id: "student"'):src.index('id: "privacy"')]
    assert "Ask the coach anything about your business; answers are tailored to your business and say when a person needs to help." in section
    assert not BANNED.search(section), BANNED.search(section)
