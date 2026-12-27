from operator_ai import scenario_math as sm, source_net, member_face
import pytest


def test_price():
    ask = "If I spend £2k at £20 CPL, 25% book, 80% show, 20% close, what is my ROAS?"
    history = ["Use monthly figures.", "DEMO Solar offer price is £8,000."]
    assert "£32,000" in sm.answer(sm.with_history(ask, history))
    assert "£20,000" in sm.answer(sm.with_history(ask, ["Correction: offer price is £5,000.", *history]))
    assert sm.with_history(ask, ["Switch to a different client.", *history]) == ask
    assert sm.with_history(ask, ["My goal is to make £1000"]) == ask


@pytest.mark.parametrize("text", ["Prepared for the programme.", "Kajabi hosts the guidance.", "Kursmaterialet täcker inte detta."])
def test_shared(text):
    for out in (source_net.clean(text), member_face.presentation(text, reply=True)):
        assert not any(s in out.lower() for s in ("programme", "guidance", "kajabi", "kursmaterial"))


def test_product():
    line = "My course includes six modules for our coaching students."
    assert source_net.clean(line, line) == line
