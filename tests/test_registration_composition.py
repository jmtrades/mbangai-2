"""Registration changes are opt-in for newly planned workshops, never retroactive."""

from copy import deepcopy
from html.parser import HTMLParser
import re

import pytest

from operator_ai import design_gallery, design_variety, sites, webinarrun, workshop_layout as layout


class Signup(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.fields = []
        self.urls = []
        self.actions = []
        self.in_action = False
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "input":
            self.fields.append(attrs)
        if tag == "form":
            self.urls.append(attrs["action"])
        if (tag == "button" and attrs.get("type") == "submit") or (
            tag == "a" and attrs.get("href") in ("#top", "#register")
        ):
            self.in_action = True

    def handle_endtag(self, tag):
        if tag in ("a", "button"):
            self.in_action = False

    def handle_data(self, data):
        if self.in_action and data.strip():
            self.actions.append(data.strip())


def test_signup_briefs_have_different_action_text_and_layouts():
    pages = design_variety.demo_pages(profiles=design_gallery.PROFILES)
    buttons = set()
    compositions = set()
    for page in pages.values():
        doc = Signup(page)
        assert len(doc.urls) == 1
        assert len(doc.actions) >= 3 and len(set(doc.actions)) == 1
        buttons.add(doc.actions[0])
        compositions.add(re.search(r'data-registration="([a-z]+)"', page)[1])
        assert not re.search(r'\bDEMO\b', doc.actions[0])
    assert len(buttons) == 6
    assert {"poster", "invitation", "exhibition", "split"}.issubset(compositions)


@pytest.mark.parametrize("profile", design_gallery.PROFILES, ids=lambda item: item["username"])
def test_existing_pages_keep_their_copy_and_forms(profile, monkeypatch):
    monkeypatch.setattr(sites, "_call_box", lambda: '<label class="chk"><input type="checkbox" name="call_consent">Optional</label>')
    c = sites._rules_copy("webinar", "", profile, None, profile["headline"])
    c["brand"] = "Example"
    render = lambda: sites.render("webinar", "register", c, lambda p: "/example/" + p)
    old = render()
    layout.prepare(c, profile["niche"], {"hero": "editorial"})
    plan = c["workshop_layout"]
    before = deepcopy(c)
    current = render()
    assert current == render() and c == before
    assert 'data-registration="' in current
    assert Signup(current).fields == Signup(old).fields
    assert Signup(current).urls == Signup(old).urls == ["/example/submit"]
    assert current.count('id="top"') == 1
    c["cta"] = "Register at Q&A"
    assert set(Signup(render()).actions) == {"Register at Q&A"}
    del plan["composition"]
    legacy = render()
    assert 'data-registration=' not in legacy and 'class="workshop ws-' in legacy
    plan["composition"] = '"><script>alert(1)</script>'
    assert render() == legacy
    del c["workshop_layout"]
    c["cta"] = "Save my free seat"
    assert render() == old


def test_member_button_override_and_missing_design_take_precedence():
    c = {"eyebrow": "Live workshop", "brand": "Shift", "cta": "Apply to the group"}
    layout.prepare(c, "fitness", {"hero":"poster"})
    assert c["cta"] == "Apply to the group"
    c["cta"] = "Save my free seat"
    layout.prepare(c, "fitness", {"hero":"poster"}, preserve_action=True)
    assert c["cta"] == "Save my free seat"
    layout.prepare(c, "fitness", None)
    assert c["workshop_layout"] is None and c["cta"] == "Save my free seat"


def test_recording_has_one_honest_action_and_keeps_tracking():
    c = {"web": {"headline":"Practice", "sub":"Learn", "title":"Example"}, "brand":"Shift"}
    layout.prepare(c, "fitness", {"hero":"editorial"})
    m = {"slug":"demo", "copy":c, "event":{"schedule_kind":"on_demand"}}
    ctx = {"utm":{"utm_source":"example"}}
    old = webinarrun._reg_form(m, ctx)
    form = webinarrun._reg_form(m, ctx, action=layout.action(c["workshop_layout"], recorded=True))
    assert Signup(form).fields == Signup(old).fields
    assert Signup(form).actions == ["Get the recording"]
    assert "spot" not in form.lower() and "reminders" not in form.lower()
    assert "Unsubscribe any time" in form
    assert webinarrun._reg_form(m, ctx) == old
