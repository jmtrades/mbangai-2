"""Built client checks in isolated Chromium with all external traffic blocked."""
from playwright.sync_api import expect
from tests.test_astra_v10_browser import app, page  # noqa: F401


def test_memory_control_and_client_validation(page):
    page.goto("/#/memory")
    text = "I prefer DEMO drafts with " + "specific examples " * 7 + "and simple language."
    page.get_by_test_id("memory-add-text").fill(text)
    page.get_by_test_id("memory-add").click()
    button = page.get_by_test_id("memory-manager").locator("li").filter(has_text=text).get_by_label("Delete memory")
    expect(button).to_be_visible()
    button.scroll_into_view_if_needed()
    bounds = button.bounding_box()
    assert 0 <= bounds["x"] <= page.viewport_size["width"] - bounds["width"]
    button.click(timeout=4000)
    expect(button).to_have_count(0)
    page.goto("/#/my-clients")
    page.get_by_placeholder("e.g. Harbour Dental").fill("DEMO")
    site = page.get_by_placeholder("https://", exact=True)
    site.fill("not a url")
    submit = page.get_by_role("button",name="Add client",exact=True)
    expect(submit).to_be_disabled()
    expect(page.get_by_text("Enter a website such as",exact=False)).to_be_visible()
    site.fill("https://demo.example.invalid")
    expect(submit).to_be_enabled()
