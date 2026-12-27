import pytest
from operator_ai import scenario_math as sm

ASK = "If I spend £2k at £20 CPL, 25% book, 80% show, 20% close, what is my ROAS?"


@pytest.mark.parametrize("stated,expected", [("£1,250,000", 1250000), ("£123,456.78", 123456.78), ("£8k", 8000)])
def test_exact(stated, expected):
    previous = [f"The offer price is {stated}."]
    assert sm.numbers(sm.with_history(ASK, previous))["price"] == expected


@pytest.mark.parametrize("switch", ["Now for my other client.", "Let's change clients.", "Switching to another business.", "Ignore that offer price."])
def test_reset(switch):
    assert sm.with_history(ASK, [switch, "The previous offer price was £80. Offer price: £80."]) == ASK
