import pytest

from operator_ai import workers


@pytest.mark.parametrize("pitch,book,expected", [(20, 3, 3), (50, 0, 0), (100, 10, 10)])
def test_webinar(pitch, book, expected, monkeypatch):
    monkeypatch.setattr(workers, "evidence", lambda *a: [])
    w = dict(visitors=400, registrations=200, attendees=100, stayed_to_pitch=pitch, booked=book, sales=1)
    r = workers.sk_webinar_funnel({"webinar": w}, {})
    assert r["stages"][-1]["rate_pct"] == expected
    assert r["rebuild_slides"] == (expected < 5)
    if expected >= 5:
        assert "no stage" in r["headline"].lower()


def test_median():
    data = [{"name": f"DEMO {i}", "sent": 100, "replies": i} for i in [5, 8, 10, 11, 12]]
    result = workers.sk_setter_audit({"setters": data + [{"name": "DEMO Empty"}]}, {})
    rows = result["setters"]
    assert rows[0]["weakest"] and "below" in rows[1]["coaching"].lower()
    assert "at or above" in rows[2]["coaching"].lower()
    assert "not enough" in rows[-1]["coaching"].lower()


@pytest.mark.parametrize("currency,prefix", [("GBP", "£"), ("USD", "$"), ("", "")])
def test_offer(currency, prefix):
    out = workers.sk_offer_check({}, {"offer": "DEMO mugs", "price": 48, "currency": currency})
    assert prefix + "48" in out["offer_text"]
    if not currency:
        assert "$" not in out["offer_text"]
    assert "book a call" not in out["offer_text"]
