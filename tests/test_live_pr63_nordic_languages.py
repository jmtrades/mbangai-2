"""B2: Swedish, Norwegian, Danish and Finnish can be picked for the chat and for a client's customers."""
import re
import time
from pathlib import Path

import pytest

from operator_ai import audience_locale as AL, funnel_language as FL, translate
from tests.audit596_kit import A, client, model

WEB = Path(__file__).resolve().parent.parent / "web/src"
NORDIC = {"sv": "Svenska", "no": "Norsk", "da": "Dansk", "fi": "Suomi"}


@pytest.mark.parametrize("code,label", NORDIC.items())
def test_the_picker_and_the_client_list_have_it(code, label):
    assert re.search(rf'^  {code}: "{label}\|', (WEB / "components/ChatLanguage.tsx").read_text(), re.M)
    assert f'"{code}": "{label}"' in (WEB / "views/MyClients.tsx").read_text()
    assert AL.NATIVE[code] == label


def test_the_menu_is_whole():
    rows = dict(re.findall(r'^  ([a-z]{2}): "([^"]+)"', (WEB / "components/ChatLanguage.tsx").read_text(), re.M))
    for code in NORDIC: assert len(rows[code].split("|")) == len(rows["en"].split("|")) and "%" in rows[code]


def test_the_other_languages_are_unchanged():
    assert list(AL.NATIVE)[:13] == ["en", "es", "fr", "pt", "de", "it", "nl", "ar", "ru", "zh", "ja", "ko", "hi"]


@pytest.mark.parametrize("code,label", NORDIC.items())
def test_a_client_with_nordic_customers(code, label):
    assert AL.resolve({"audience_language": code}) == (code, "") and AL.resolve({"audience_language": label}) == (code, "")
    assert translate.NAMES[code] in AL.guidance(code, "") and AL.QUERIES[code] and FL.CORE[code]["Full name"] != "Full name"


@pytest.mark.parametrize("brief", ["a landing page with no language barrier", "Write an ad, no page needed", "make a page for a da Vinci workshop"])
def test_english_briefs_stay_english(brief):
    assert AL.resolve({}, brief)[0] == "en"


@pytest.mark.parametrize("role", ["student", "owner"])
def test_picking_swedish_answers_an_english_message_in_swedish(monkeypatch, role):
    c = client(role); model(monkeypatch, "Pick one offer and test two hooks this week.")
    asked = []
    def translated(code, text, **k): asked.append(code); return "Välj ett erbjudande och testa två krokar den här veckan.", True
    monkeypatch.setattr(translate, "translate_answer", translated)
    j = c.post(f"{A}/threads", json={"text": "My client made £427k last year, and my own personal goal is £15k/mo.", "reply_language": "sv"}).json()
    for _ in range(600):
        m = c.get(f"{A}/threads/{j['id']}/messages/{j['message_id']}").json()
        if m["meta"].get("status") != "running": break
        time.sleep(0.05)
    assert "Välj ett erbjudande" in m["text"] and set(asked) == {"sv"}, m["text"]
