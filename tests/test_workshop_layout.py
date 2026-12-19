"""Keep existing pages and the registration lifecycle intact as compositions change."""

from html.parser import HTMLParser
from html import escape
import re

from operator_ai import (
    design_gallery,
    design_variety,
    llm,
    sites,
    tenancy,
    webinarrun,
    workshop_layout,
)
from tests.exec_fakes import OWNER, tenant


class Inputs(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.fields = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == "input":
            self.fields.append(dict(attrs))


def test_campaign_values_round_trip_as_single_hidden_fields():
    campaign = 'launch week "blue" & coffee'
    form = webinarrun._reg_form(
        {"slug": "demo"}, {"utm": {"utm_campaign": campaign, "other": "ignored"}}
    )
    fields = [a for a in Inputs(form).fields if a.get("type") == "hidden"]
    assert [a for a in fields if a.get("name") == "utm_campaign"] == [
        {"type": "hidden", "name": "utm_campaign", "value": campaign}
    ]
    assert not any(a.get("name") == "other" for a in fields)


def test_new_webinar_preserves_single_private_form_schedule_agenda_and_cancellation(
    monkeypatch,
):
    monkeypatch.setattr(llm, "budget_zero", lambda: True)
    with tenancy.use(tenant(fund=True)):
        m = webinarrun.build(
            OWNER,
            {
                "who": "shift workers",
                "topic": "how to schedule a strength workout",
                "niche": "fitness",
                "business_name": "DEMO Motion Lab",
            },
            demo=True,
        )
        saved = sites._meta(m["slug"])
        assert not saved.get("published") and saved["demo"]
        assert saved["copy"]["workshop_layout"]["subject"] == "motion"
        h = webinarrun.render(saved, "register", {})
        assert 'class="workshop ws-' in h
        assert h.count('id="register"') == h.count("<form ") == 1
        assert f'action="/s/{m["slug"]}/submit"' in h and 'href="#register"' in h
        assert 'name="_page" value="register"' in h
        assert escape(webinarrun._tz_line(saved)) in h
        assert "Proposed time" in h
        picked = dict(saved, event=dict(saved["event"], picked=True))
        assert "Proposed time" not in webinarrun.render(picked, "register", {})
        assert saved["copy"]["web"]["learn"]
        assert all(escape(item) in h for item in saved["copy"]["web"]["learn"])
        assert "Unsubscribe any time" in h
        cancelled = webinarrun.render(dict(saved, cancelled=True), "register", {})
        assert "Registration is closed" in cancelled and "<form " not in cancelled
        saved["copy"].pop("workshop_layout")
        old = webinarrun.render(saved, "register", {})
        assert 'class="hero2"' in old and "workshop ws-" not in old
        assert old.count('id="register"') == 1


def test_simple_signup_keeps_optional_phone_and_consent_and_unknown_versions_render_legacy(
    monkeypatch,
):
    p = design_gallery.PROFILES[0]
    c = sites._rules_copy("webinar", "", p, None, p["headline"])
    c["brand"] = "Studio"
    monkeypatch.setattr(
        sites, "_call_box", lambda: '<input type="checkbox" name="consent">'
    )

    def render():
        return sites.render("webinar", "register", c, lambda path: f"/demo/{path}")

    original = render()
    assert 'class="hero"' in original and "workshop ws-" not in original
    c["workshop_layout"] = {"version": 88}
    assert render() == original
    c["workshop_layout"] = workshop_layout.plan(c, "fitness", {"hero": "editorial"})
    updated = render()
    assert updated.count('id="top"') == updated.count('action="/demo/submit"') == 1
    assert (
        updated.count('name="consent"') == 1 and 'class="workshop ws-race"' in updated
    )
    assert Inputs(original).fields == Inputs(updated).fields
    assert "required" not in next(
        a for a in Inputs(updated).fields if a.get("name") == "phone"
    )


def test_saved_subject_and_hero_are_local_escaped_and_repeatable():
    text = '<script>alert("example")</script>'
    args = dict(
        headline=text,
        sub=text,
        eyebrow=text,
        form="<form></form>",
        cta=text,
        anchor="register",
    )
    assert workshop_layout.plan({"headline": text}) is None
    for subject, layouts in workshop_layout.FAMILIES.items():
        for layout in layouts:
            cfg = {"version": 1, "subject": subject, "family": layout, "seed": 0}
            h = workshop_layout.hero(cfg, **args)
            assert h == workshop_layout.hero(cfg, **args)
            assert h.count(escape(text)) == 4 and "<script" not in h
            assert "src=" not in h and 'aria-hidden="true"' in h
            for k, v in [
                ("seed", "0"),
                ("subject", text),
                ("family", text),
                ("version", 2),
            ]:
                assert workshop_layout.hero({**cfg, k: v}, **args) == ""


def test_gallery_uses_different_compositions_and_never_promises_replays():
    pages = design_variety.demo_pages(profiles=design_gallery.PROFILES)
    families = set()
    for h in pages.values():
        assert h.count("<form ") == 1 and "Replay available" not in h
        families.add(re.search(r'class="workshop ws-(\w+)"', h)[1])
    assert len(families) >= 5


def test_dark_registration_input_and_mobile_actions_are_readable(monkeypatch):
    from playwright.sync_api import sync_playwright
    from operator_ai import chrome_bin, design_system, funnel_qa

    monkeypatch.setattr(llm, "budget_zero", lambda: True)
    with tenancy.use(tenant(fund=True)):
        m = webinarrun.build(
            OWNER,
            {
                "who": "shift workers",
                "topic": "how to plan one strength workout",
                "business_name": "DEMO Studio",
                "niche": "strength training",
            },
            demo=True,
        )
        m["design"] = design_system.generate(
            {"niche": "fitness"},
            "Studio",
            nonce=103,
            lock={"mode": "dark", "cta": "outline"},
        )
        m["copy"]["accent"] = m["design"]["accent"]
        h = webinarrun.render(m, "register", {})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=chrome_bin.path(),
            args=chrome_bin.quiet_args(offline_proxy=True),
        )
        try:
            pg = browser.new_page(viewport={"width": 390, "height": 844})
            funnel_qa.render_offline(pg, h)
            metrics = pg.evaluate(funnel_qa.JS_METRICS)
            assert not metrics["lowcontrast"] and not metrics["hscroll"], metrics
            pg.locator(".work-jump").click()
            for name, value in (("name", "Example"), ("email", "demo@example.invalid")):
                item = pg.locator(f'input[name="{name}"]')
                item.fill(value)
                rgb = item.evaluate(
                    "el => [getComputedStyle(el).color, getComputedStyle(el).backgroundColor]"
                )
                colours = [
                    "#%02x%02x%02x" % tuple(map(int, re.findall(r"\d+", v)[:3]))
                    for v in rgb
                ]
                assert design_system.contrast(*colours) >= 4.5
            assert pg.locator("#register").evaluate("form => form.checkValidity()")
        finally:
            browser.close()
