from tests.test_chat_media_edits import chat, post  # noqa: F401
import unittest

from operator_ai import scenario_math


class TestPercentWords(unittest.TestCase):
    def check_rate(self, suffix):
        ask = (f"If I spend £2000 at £20 CPL, 25{suffix} book, 80{suffix} show, "
               f"20{suffix} close, offer price £4500, what is my ROAS?")
        answer = scenario_math.answer(ask)
        self.assertIn("£18,000", answer)
        self.assertIn("9.0x", answer)
        self.assertIn("4 clients", answer)

    def test_capitalized(self):
        self.check_rate(" Percent")

    def test_upper(self):
        self.check_rate(" PERCENT")

    def test_split(self):
        self.check_rate(" per cent")

    def test_existing_words(self):
        self.check_rate(" percent")

    def test_symbol(self):
        self.check_rate("%")

    def test_not_percentile(self):
        self.assertNotIn("book", scenario_math.numbers("25 percentile book"))


def test_percent_in_chat(request, monkeypatch):
    from operator_ai import connections, llm
    monkeypatch.setattr(connections, "connection_state", lambda *a, **k: "not_configured")
    monkeypatch.setattr(llm, "available", lambda *a, **k: False)
    monkeypatch.setattr(llm, "_proxied", lambda *a, **k: False)
    ask = ("If I spend £2000 at £20 CPL, 25 Percent book, 80 per cent show, "
           "20 PERCENT close, offer price £4500, what is my ROAS?")
    text = post(request.getfixturevalue("chat"), ask, [])[1]["text"]
    assert "£18,000" in text and "9.0x" in text and "4 clients" in text
