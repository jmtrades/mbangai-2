from operator_ai import scenario_math as sm

def ask(detail):
    return f"DEMO: If I spend £2000 at £20 CPL, {detail}, 80% show, 20% close on a £1,000 offer, what is my ROAS?"

def test_unrelated_percentage():
    for cost in ("10% VAT", "VAT at 10%", "5% tax", "15% discount"):
        prompt = ask(cost + ", booking rate unknown")
        assert "book" not in sm.numbers(prompt)
        assert "roas" not in sm.compute(sm.numbers(prompt))
        assert "0.8x" not in sm.answer(prompt)

def test_known_percentage():
    for detail in ("25% book", "booking rate 25%", "10% VAT, 25% book", "VAT at 10%, 25% book"):
        assert sm.compute(sm.numbers(ask(detail)))["roas"] == 2
