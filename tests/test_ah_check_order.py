"""A3: every check reads the English draft, translation comes last, and a claim the end removes is never shown while it streams."""
import pytest

from operator_ai import agent, llm, translate
from tests.audit596_kit import model_off

MEMBER = {"role": "student", "username": "student"}
SV = "Jag vill skicka mejlet till min lista nu, kan du göra det åt mig?"


@pytest.fixture
def new(monkeypatch):
    model_off(monkeypatch); made = []

    def run(ask):
        t = agent.Turn(702, -70200 - len(made), dict(MEMBER)); made.append(t)
        monkeypatch.setattr(t, "persist", lambda *a: None); t.user_text = ask
        return t
    yield run
    for t in made: agent._BUS.pop(t.bk, None)


def shown(t): return "".join(e["text"] for e in t.events if e["t"] == "delta")


def test_the_translated_reply_was_checked_in_english_first(new, monkeypatch):
    seen = []
    monkeypatch.setattr(translate, "detect", lambda s: "sv" if "Jag" in s or "SVENSKA" in s else "en")
    monkeypatch.setitem(translate.NAMES, "sv", "Swedish")
    monkeypatch.setattr(translate, "translate_answer", lambda lang, text: (seen.append(text) or "SVENSKA: " + text, True))
    t = new(SV); t.text = "I've sent the email to your list. Your ROAS was 22x. Keep the subject line short and write to one reader."
    t.finish()
    draft = "\n".join(seen)
    assert "Keep the subject line short" in draft and t.text.startswith("SVENSKA: ")
    assert "I've sent" not in draft and "22x" not in draft and "22x" not in t.text
    final = [e for e in t.events if e["t"] == "final_text"][-1]
    assert final["text"] == t.text and "checked" not in final


def test_nothing_english_is_added_after_the_translation(new, monkeypatch):
    monkeypatch.setitem(translate.NAMES, "sv", "Swedish")
    monkeypatch.setattr(translate, "detect", lambda s: "sv" if "Jag" in s else "en")
    out = "Jag skrev texten. Your conversion rate was 12%"   # reads like an unsupported claim to an English check
    monkeypatch.setattr(translate, "translate_answer", lambda lang, text: (out, True))
    monkeypatch.setattr("operator_ai.reply_lang._same_facts", lambda a, b: True)
    t = new(SV); t.text = "Keep the subject line short and write to one reader at a time."
    t.finish()
    assert t.text == out and [e for e in t.events if e["t"] == "final_text"][-1]["text"] == out


@pytest.mark.parametrize("claim", ["I've sent the email to your list.", "I've paused the campaign.", "Your page is now live."])
def test_a_claim_with_nothing_behind_it_is_never_streamed(new, monkeypatch, claim):
    monkeypatch.setattr(llm, "stream", lambda *a, **k: iter(["Write to one reader. ", claim[:9], claim[9:], " Keep the subject line short."]))
    t = new("send the email, pause the campaign and publish the page"); t.stream("", "", "")
    assert claim not in shown(t) and "Write to one reader" in shown(t)
    t.finish()
    assert claim not in t.text and "Keep the subject line short" in t.text and "Nothing was" in t.text


def test_a_true_claim_said_before_its_receipt_comes_back_in_place(new):
    from operator_ai import action_claims
    t = new("pause my Monday report"); t.say("One change. I've paused the Monday report. It starts again when you say so.", pace=False)
    assert "I've paused" not in shown(t)
    action_claims.back(t, "paused"); t.finish()
    assert t.text == "One change. I've paused the Monday report. It starts again when you say so."
