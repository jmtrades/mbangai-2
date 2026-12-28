"""The two lists share a single mutation. Both must change without navigating."""
from playwright.sync_api import expect
from tests.test_astra_v10_browser import app, page  # noqa: F401


def test_style_refresh(page):
    page.goto("/#/memory")
    text = "I hate pushy sales scripts"
    page.get_by_test_id("memory-add-text").fill(text)
    page.get_by_test_id("memory-add").click()
    style = page.get_by_test_id("memory-style")
    expect(style).to_contain_text("No hype", timeout=20000)
    item = page.get_by_test_id("memory-manager").locator("li").filter(has_text=text)
    expect(item).to_have_count(1)
    item.get_by_label("Delete memory").click()
    expect(item).to_have_count(0)
    expect(style.get_by_text("No hype", exact=True)).to_have_count(0)
    expect(page.get_by_text("No hype", exact=True)).to_have_count(0)
    # An identical add immediately after a deletion must be a new operation.
    page.get_by_test_id("memory-add-text").fill(text)
    page.get_by_test_id("memory-add").click()
    expect(style).to_contain_text("No hype", timeout=20000)
    expect(item).to_have_count(1)
    item.get_by_label("Delete memory").click()
    expect(item).to_have_count(0)
    expect(page.get_by_text("No hype", exact=True)).to_have_count(0)
