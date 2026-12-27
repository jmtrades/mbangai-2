import pytest
from operator_ai import browser_meter, credits, usage, sites, fallback


@pytest.mark.parametrize("charged,left", [(False, 30), (True, 100), (True, 30)])
def test_web_allowance(monkeypatch, charged, left):
    monkeypatch.setattr(credits, "_charged", lambda: charged)
    monkeypatch.setattr(credits, "cost", lambda *a: 70)
    monkeypatch.setattr(usage, "turn_remaining", lambda: left)
    monkeypatch.setattr(browser_meter, "_affordable_minutes", lambda n: 5)
    monkeypatch.setattr(credits, "reserve_action", lambda *a, **kw: None)
    if charged and left < 70:
        with pytest.raises(browser_meter.Stop):
            browser_meter.BrowserRun().start()
    else:
        assert browser_meter.BrowserRun().start().held_minutes >= 1


def test_hosted():
    bullet = "Help coaching students build an outreach framework"
    out = sites._rules_copy("webinar", "- " + bullet, {}, {}, "DEMO")
    assert bullet in out["bullets"]
    assert "programme" not in str(out) and "Is it really free" not in str(out)
    assert "replay page" not in str(out)
    assert out["cta"] == "Save my free seat"
    for md, prof in [("Paid webinar", {}), ("Tickets cost £25", {}), ("", {"ticket_price": 40}), ("", {"paid_event": True})]:
        paid = sites._rules_copy("webinar", md, prof, {}, "DEMO")
        assert paid["cta"] == "Save my seat"
        page = sites.render("webinar", "register", paid, lambda k: "/" + k)
        assert "Free to attend" not in page and "Replay available" not in page


def test_proof():
    from operator_ai import claim_check
    with claim_check.mode("build"):
        out = fallback.fill_placeholders("DEMO [proof]\n\nMore [testimonial]\n\nLast [real result]")
    assert out.count("permissioned result") == 1
