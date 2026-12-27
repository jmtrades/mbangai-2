from playwright.sync_api import sync_playwright, expect
from operator_ai import screens
from tests._ui_server import Server


def test_memory_delete_without_reload():
    server = Server()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=screens.CHROME, args=screens.chrome_quiet(offline_proxy=True))
            ctx = browser.new_context()
            ctx.add_cookies([{"name": screens.SESSION_COOKIE, "value": server.session("owner"), "url": server.base}])
            page = ctx.new_page()
            page.set_default_timeout(10000)
            page.goto(server.base + "/#/memory")
            fact = "DEMO prefers Thursday mornings"
            page.get_by_test_id("memory-add-text").fill(fact)
            page.get_by_test_id("memory-add").click()
            item = page.get_by_test_id("memory-manager").locator("li").filter(has_text=fact)
            expect(item).to_be_visible()
            page.route("**/agent/memory/all", lambda route: route.abort())
            item.get_by_label("Delete memory").click()
            expect(item).to_have_count(0)
            page.unroute("**/agent/memory/all")
            page.reload()
            expect(page.get_by_test_id("memory-add")).to_be_visible()
            expect(item).to_have_count(0)
            browser.close()
    finally:
        server.close()
