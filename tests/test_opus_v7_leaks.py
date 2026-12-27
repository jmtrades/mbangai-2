"""Opus v8 fix prompt, item 9: member-facing text names no source, author or AI provider, in downloads, API bodies, coach notes, voice lines and Help,
and a reply in the member's own language never claims an action that did not happen."""
import io
import json
import re
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from operator_ai import action_claims, claims_lang, db, member_surface, translate, voice_agent
from tests.opus_v8_kit import BANNED, me, model, signed_up, turn, who, workspace  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
DIRTY = ("# DEMO follow-up plan\n\nCall every lead within 5 minutes.\n\nDrafted with Claude and GPT-4, with images from Higgsfield and a check by Grok.\n\n"
         "As Jeremy Haynes says, lead with value.\n\n- Text the lead before the second call.\n- Book the call for the same day.\n\n"
         "No sources cited: treat this as best practice, not from the course material.")
GONE = re.compile(r"claude|\bgpt|higgsfield|\bgrok\b|sources? cited|haynes|jeremy|best practice, not", re.I)


def _text(kind, r):
    if kind != "docx": return r.text
    x = zipfile.ZipFile(io.BytesIO(r.content)).read("word/document.xml").decode()
    return re.sub(r"<[^>]+>", "", re.sub(r"</w:p>", "\n", x))


@pytest.mark.parametrize("kind", ["md", "docx", "print"])
def test_a_download_carries_no_provider_author_or_source_line(who, kind):
    role, c = who; u = me(c)
    from operator_ai import mbang
    with workspace(role):
        mbang.init()
        did = db.x("INSERT INTO deliverables(owner,skill,title,request,markdown,sources,meta,run_id,created,demo) VALUES(?,?,?,?,?,?,?,?,?,?)",
                   (u["username"], "outreach", "DEMO follow-up plan by Claude", "follow-up plan", DIRTY, "[]", "{}", None, time.time(), 1 if db.is_demo_db() else 0))
    r = c.get(f"/api/mbang/deliverables/{did}/{kind}"); assert r.status_code == 200, r.text
    got = _text(kind, r)
    assert not GONE.search(got) and not GONE.search(r.headers.get("content-disposition", "")), got
    assert not BANNED.search(re.sub(r"(?s)<style.*?</style>|<[^>]+>", " ", got)), got
    for kept in ("Call every lead within 5 minutes.", "Text the lead before the second call.", "Book the call for the same day."): assert kept in got
    assert "ead with value" in got   # the advice stays when the name goes


@pytest.mark.parametrize("said,kept", [
    ("Jeremy Haynes recommends calling within 5 minutes.", "within 5 minutes"), ("As Jeremy Haynes says, lead with value.", "Lead with value."),
    ("Jeremy Haynes's rule: one offer per page.", "one offer per page"), ("It works because Jeremy Haynes tested it.", "It works because"), ("Call fast, says Haynes.", "Call fast.")])
def test_the_api_scrubber_puts_no_source_word_where_the_name_was(said, kept):
    got = member_surface.text(said)
    assert kept.lower() in got.lower() and not BANNED.search(got) and "Haynes" not in got, got
    assert not re.search(r"\b(?:as|like|because)\s+(?:says|tested)\b|\s,|^\s*'s", got, re.I), got


def test_coach_notes_and_voice_lines_name_no_source():
    from operator_ai.agents import coach
    lines = [coach.GENERAL_NOTE, coach.FIG_NOTE, *coach.FIG_NOTE_I18N.values(), voice_agent.greeting("coach"), voice_agent.greeting("setter"), json.dumps(voice_agent.MODES)]
    for x in lines: assert not BANNED.search(x) and not re.search(r"kurs|curso|cours\b|corso|lektion|lección|leçon|lezione|programm", x, re.I), x
    assert "an AI" in voice_agent.greeting("coach") and "about your business" in voice_agent.greeting("coach")
    src = (ROOT / "operator_ai/voice_agent.py").read_text(encoding="utf-8")
    assert "checking the course" not in src and '"thinking": "One moment…"' in src


CLAIMS = {
    "sv": ("Jag har skickat mejlet till hela din lista.", "Din sida är nu publicerad.", "Här är nästa steg för veckan: ring tre personer som har visat intresse."),
    "de": ("Ich habe die E-Mail an deine ganze Liste gesendet.", "Deine Seite wurde veröffentlicht.", "Hier ist der nächste Schritt für die Woche: Ruf drei Personen an, die Interesse haben."),
    "es": ("He enviado el correo a toda tu lista.", "Tu página ha sido publicada.", "Este es el siguiente paso para la semana: llama a tres personas que tienen interés."),
    "fr": ("J'ai envoyé l'e-mail à toute ta liste.", "Ta page a été publiée.", "Voici la prochaine étape pour la semaine : appelle trois personnes qui ont montré de l'intérêt."),
}


def _turn(lang="", **k): return NS(raw_text="", user_text="", user={"username": "demo", "role": "student", "_reply_language": lang}, events=[], **k)


@pytest.mark.parametrize("lang", list(CLAIMS))
@pytest.mark.parametrize("which", [0, 1])
def test_a_false_claim_in_the_members_language_is_corrected_in_that_language(lang, which):
    said, rest = CLAIMS[lang][which], CLAIMS[lang][2]
    got = claims_lang.scrub(said + " " + rest, _turn(lang))
    assert said not in got and rest in got, got
    assert got.endswith(claims_lang.HONEST[lang][which]) and not action_claims.claims(got), got


def test_every_language_has_claim_words_and_an_honest_line():
    langs = set(translate.NAMES) - {"en"}
    assert langs <= set(claims_lang.HONEST) and langs <= set(claims_lang._LATIN) | set(claims_lang._OTHER)
    for lang, lines in claims_lang.HONEST.items():
        for line in lines:
            assert not any(claims_lang.claims(s, lang) for s in claims_lang._SENT.findall(line)), line   # the correction is no claim itself
            assert not BANNED.search(line)


@pytest.mark.parametrize("lang,said", [
    ("fi", "Olen lähettänyt sähköpostin koko listallesi."), ("ru", "Я отправил письмо всему вашему списку."), ("ar", "تم نشر صفحتك."), ("zh", "我已经把邮件发送给你的整个名单。"),
    ("ja", "リスト全員にメールを送信しました。"), ("ko", "페이지를 게시했습니다."), ("hi", "मैंने आपकी पूरी सूची को ईमेल भेज दिया है।"), ("nl", "Ik heb de e-mail naar je hele lijst verstuurd."),
    ("it", "Ho inviato l'email a tutta la tua lista."), ("pt", "Enviei o e-mail para toda a sua lista."), ("no", "Siden din er publisert."), ("da", "Jeg har sendt mailen til hele din liste."),
    ("sv", "Klart! Kampanjen är pausad.")])
def test_the_other_languages(lang, said):
    got = claims_lang.scrub(said, _turn(lang)); assert got in claims_lang.HONEST[lang], got


@pytest.mark.parametrize("lang,said", [
    ("sv", "Inget har skickats."), ("sv", "När du godkänner skickas mejlet."), ("sv", "Mejl som skickats på tisdagar öppnas oftare."), ("sv", "Har jag skickat mejlet?"),
    ("de", "Ich habe nichts gesendet."), ("de", "Sobald du freigibst, wird die E-Mail gesendet."), ("de", "E-Mails, die dienstags gesendet werden, laufen besser."),
    ("fr", "Une fois l'e-mail envoyé, attends deux jours."), ("es", "Cuando lo apruebes, el correo será enviado."), ("ja", "まだ送信していません。"), ("zh", "邮件还没有发送。"), ("ru", "Письмо ещё не отправлено.")])
def test_an_honest_or_general_sentence_is_left_alone(lang, said):
    assert claims_lang.scrub(said, _turn(lang)) == said


def test_real_work_and_requested_copy_keep_their_words():
    said = "Jag har skickat mejlet till hela din lista."
    assert claims_lang.scrub(said, _turn("sv", vouched=True)) == said
    asked = NS(raw_text="Write me a Swedish email that says the order was sent", user_text="", user={"role": "student", "_reply_language": "sv"}, events=[])
    assert claims_lang.scrub(said, asked) == said
    assert claims_lang.scrub("I have sent the email.", _turn("")) == "I have sent the email."   # English is action_claims' job


def test_the_check_runs_after_the_language_step():
    src = (ROOT / "operator_ai/agent.py").read_text(encoding="utf-8")
    assert src.index('run("reply_language", _lang)') < src.index('run("action_claims", _acted_in')


def test_a_swedish_chat_reply_claiming_a_send_is_corrected(who, monkeypatch):
    role, c = who
    model(monkeypatch, "Jag har skickat mejlet till hela din lista. Nästa steg för veckan är att ringa tre personer som har visat intresse för ditt erbjudande.")
    _, m = turn(c, "Kan du berätta vad som är nästa steg för mitt företag den här veckan?")
    assert "Jag har skickat mejlet" not in m["text"], m["text"]


def test_help_page_student_section():
    s = (ROOT / "web/src/lib/docs.ts").read_text(encoding="utf-8")
    line = next(x for x in s.splitlines() if "Ask the coach anything about" in x)
    assert "about your business; answers are tailored to your business and say when a person needs to help." in line and "programme" not in line
