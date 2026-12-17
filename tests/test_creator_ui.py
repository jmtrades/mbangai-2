"""A new member adds a creator during onboarding, then a second one and opens both chats."""
import subprocess
import sys
from pathlib import Path

import pytest

from operator_ai import screens
from tests._ui_server import Server

pw = pytest.importorskip("playwright.sync_api")


def test_setup_add_edit_and_reopen():
    if not screens.CHROME or not Path("web/dist/index.html").is_file(): pytest.skip("build the UI and install Chromium")
    s = Server()
    try:
        invite = subprocess.check_output([sys.executable, "-c", "from operator_ai import buyer; print(buyer.new_invite('test'))"],
                                         env=s.env, text=True).strip().splitlines()[-1]
        with pw.sync_playwright() as p:
            b = p.chromium.launch(executable_path=screens.CHROME, headless=True, args=screens.chrome_quiet(offline_proxy=True))
            ctx = b.new_context(viewport={"width": 320, "height": 740})
            pg = ctx.new_page()
            pg.set_default_timeout(12000)
            errors = []
            pg.on("pageerror", lambda e: errors.append(str(e)))
            r = pg.request.post(s.base + "/api/signup", data={"invite": invite, "business": "Demo Studio", "display": "Boss",
                        "username": "test-studio-boss", "password": "buyer-test-password-1", "accept_terms": True})
            assert r.ok, r.text()
            pg.goto(s.base + "/#/start")
            dialog = pg.get_by_role("dialog").filter(has_text="Working with a creator?")
            dialog.get_by_role("textbox").nth(0).fill("Demo Studio")
            assert dialog.bounding_box() == {"x": 0, "y": 0, "width": 320, "height": 740}
            dialog.get_by_role("textbox").nth(1).fill("Editing workshops")
            dialog.get_by_placeholder("Creator or business name").fill("Demo Ridge Ceramics")
            check = dialog.get_by_role("checkbox")
            assert check.is_checked()
            check.uncheck()  # exercise the real API without issuing public requests for a made-up creator
            dialog.get_by_text("Save and continue").click()
            dialog = pg.get_by_role("dialog").filter(has_text="is saved in My clients")
            dialog.get_by_text("Skip for now").click()
            pg.goto(s.base + "/#/my-clients")
            pg.get_by_placeholder("e.g. Harbour Dental").fill("Demo Tango School and Community Social Dance Academy")
            pg.locator("main form input[type=checkbox]").first.uncheck()
            pg.get_by_role("button", name="Add client", exact=True).click()
            cards = pg.get_by_test_id("client-card")
            tango = cards.filter(has_text="Demo Tango School and Community Social Dance Academy")
            tango.locator("textarea").first.fill("Private dance lessons")
            tango.locator("summary").click()
            tango.locator("textarea").nth(2).fill("Social dance")
            tango.get_by_role("button", name="Save", exact=True).click()
            tango.get_by_text("Saved.", exact=True).wait_for()
            pg.reload()
            pw.expect(tango.locator("textarea").first).to_have_value("Private dance lessons")
            pw.expect(tango.locator("textarea").nth(2)).to_have_value("Social dance")
            assert pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
            clients = pg.request.get(s.base + "/api/assistant/clients").json()["clients"]
            ids = {c["name"]: c["id"] for c in clients}
            assert len(ids) == 2 and all(c["research_status"] == "none" for c in clients)
            a, z = ids["Demo Ridge Ceramics"], ids["Demo Tango School and Community Social Dance Academy"]
            tango.get_by_role("link", name="Brand kit", exact=True).click()
            pw.expect(pg.get_by_test_id("brand-subject")).to_have_value(z, timeout=15000)
            pg.get_by_test_id("brand-subject").select_option(a)
            pw.expect(pg.get_by_test_id("brand-subject")).to_have_value(a, timeout=15000)
            pg.reload()
            pw.expect(pg.get_by_test_id("brand-subject")).to_have_value(a, timeout=15000)
            pg.goto(s.base + "/#/my-clients")
            tango.get_by_role("link", name="Make ads", exact=True).click()
            pw.expect(pg.get_by_role("combobox", name="Create for")).to_have_value(z, timeout=15000)
            pw.expect(pg.get_by_label("What to build").first).to_have_value("Make ads for this client.\nOffer: Private dance lessons")
            pg.goto(s.base + "/#/my-clients")
            tango.get_by_text("Start client chat").click()
            cost = pg.locator('span[aria-live="polite"]').filter(has_text="credits per reply").first
            pw.expect(cost).to_be_visible(timeout=12000)
            pw.expect(cost).to_contain_text("Clarifications, pause and stop are free.")
            assert cost.evaluate("""el => el.scrollHeight <= el.clientHeight + 1 &&
                el.scrollWidth <= el.clientWidth + 1 && el.getBoundingClientRect().right <= innerWidth""")
            picker = pg.get_by_label("Who this chat is for").first
            pw.expect(picker).to_have_value(z, timeout=10000)
            r = pg.request.post(s.base + "/api/assistant/agent/threads", data={"for_client": a}, headers=s.write_headers(ctx))
            assert r.ok, r.text()
            thread = s.base + "/#/agent?t=" + str(r.json()["id"])
            pg.goto(thread)
            pw.expect(picker).to_have_value(a)
            picker.select_option(z)
            pw.expect(pg).to_have_url(s.base + "/#/agent?client=" + z)
            pg.goto(thread)
            pg.reload()
            pw.expect(picker).to_have_value(a, timeout=10000)
            pg.route("**/api/assistant/creatives/limits", lambda route: route.fulfill(json={"image_available": False}))
            # Have an active render for one of the two clients at the point the gallery loads.
            pg.route("**/api/assistant/creatives?for_client=*", lambda route: route.fulfill(json={"done": [], "queued": [
                {"id": "demo-job", "kind": "video", "aspect": "9:16", "status": "paused", "for_client": z,
                 "message": "Tango draft pending"}]}))
            pg.goto(s.base + "/#/ads")
            target = pg.get_by_role("combobox", name="Create for").first
            target.select_option(z)
            brief = pg.get_by_label("What the ad is about")
            pw.expect(brief).to_have_value("Offer: Private dance lessons")
            pw.expect(pg.get_by_text("Tango draft pending")).to_be_visible()
            # The support shortcut has a reserved slot in the mobile toolbar, away from the form.
            help_button = pg.locator("[data-stuck-button]")
            toolbar = pg.get_by_test_id("simple-shell").locator("header").first
            pw.expect(toolbar).to_be_visible()
            hb, tb = help_button.bounding_box(), toolbar.bounding_box()
            assert hb["y"] >= tb["y"] and hb["y"] + hb["height"] <= tb["y"] + tb["height"]
            for control in toolbar.locator("button:visible, a:visible").all():
                bounds = control.bounding_box()
                assert bounds["x"] + bounds["width"] <= hb["x"] + 1
            help_button.click()
            panel = pg.get_by_role("dialog", name="Get help")
            pw.expect(panel).to_be_visible()
            pg.keyboard.press("Escape")
            pw.expect(panel).to_have_count(0)
            pw.expect(help_button).to_be_focused()
            formats = pg.get_by_label("Format", exact=True).first
            pw.expect(formats).to_have_value("image")
            pw.expect(pg.get_by_role("button", name="Make it", exact=True).first).to_be_enabled()
            formats.select_option("photo")
            pw.expect(pg.get_by_role("button", name="Make it", exact=True).first).to_be_disabled()
            pg.get_by_label("Hook", exact=True).fill("Try your first step")
            pg.get_by_label("One next step", exact=True).fill("Join the class")
            pg.get_by_text("Find public ad references", exact=False).first.click()
            pw.expect(pg.get_by_label("Public market category")).to_have_value("Social dance")
            assert pg.get_by_label("Public market category").bounding_box()["width"] >= 155
            pg.get_by_label("Study an ad you found").fill("Where does the beat go? Learn the steps with Example XYZ.")
            pg.get_by_role("button", name="Use this ad’s structure").click()
            structure = pg.get_by_text("Selected structure", exact=False)
            pw.expect(structure).to_contain_text("question hook")
            assert "Example XYZ" not in structure.inner_text()
            assert pg.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
            target.select_option(a)
            pw.expect(structure).to_have_count(0)
            pw.expect(pg.get_by_text("Tango draft pending")).to_have_count(0)
            pw.expect(formats).to_have_value("image")
            formats.select_option("photo")
            pw.expect(pg.get_by_label("Hook", exact=True)).to_have_value("")
            pw.expect(pg.get_by_label("One next step", exact=True)).to_have_value("")
            pw.expect(brief).to_have_value("")
            target.select_option(z)
            pg.get_by_label("Format", exact=True).first.select_option("preview")
            pg.get_by_role("button", name="Make it", exact=True).first.click()
            pg.get_by_role("button", name="Cancel", exact=True).first.click()
            assert not errors
            b.close()
    finally:
        s.close()
