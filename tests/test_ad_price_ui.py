"""Local member journey. A file retry and a price check must never place a render order."""
import io
import os
from pathlib import Path

import pytest
from PIL import Image

from operator_ai import screens
from tests._ui_server import Server

pw = pytest.importorskip("playwright.sync_api")
from tests.test_creative_sets_ui import _ctx, _member


def test_review_and_retry_without_a_paid_job():
    if not screens.CHROME or not Path("web/dist/index.html").is_file():
        pytest.skip("build the UI and install Chromium")
    s = Server(prefix="opai_ad_price_")
    try:
        _, tok = _member(s, 3)
        sample = io.BytesIO()
        Image.new("RGB", (90, 90), "#904f26").save(sample, format="PNG")
        with pw.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=screens.CHROME, headless=True, args=screens.chrome_quiet(offline_proxy=True))
            for size in ("iphone", "desktop"):
                ctx = _ctx(browser, s, size, tok)
                page = ctx.new_page()
                page.set_default_timeout(30000)
                orders, errors = [], []
                page.on("pageerror", lambda err, errors=errors: errors.append(str(err)))
                page.route("**/creatives/generate", lambda r, orders=orders: (orders.append(True), r.abort()))
                page.route("**/creatives/limits", lambda r: r.fulfill(json={"video_available": True, "image_available": True, "image_credits": 140}))
                page.route("**/creatives?for_client=*", lambda r: r.fulfill(json={
                    "render_credits": 15, "queued": [], "done": [{"id": "demo", "kind": "image", "aspect": "1:1",
                    "status": "done", "url": "/demo-preview.png"}]}))
                page.route("**/demo-preview.png", lambda r: r.fulfill(body=sample.getvalue(), content_type="image/png"))
                page.route("**/demo-preview.png", lambda r: r.fulfill(status=503, body=""), times=1)
                page.goto(s.base + "/#/ads")
                page.get_by_role("button", name="Retry preview").first.click()
                page.wait_for_function("() => Array.from(document.images).some(i => i.alt === 'Your image ad' && i.naturalWidth === 90)")
                fmt = page.get_by_label("Format", exact=True).first
                fmt.select_option("photo")
                page.get_by_label("What the ad is about").fill("DEMO Kiln Studio. Show a potter testing two coats of glaze.")
                hook = page.get_by_label("Hook", exact=True)
                hook.fill("One coat or two?")
                toggle = page.get_by_label("Keep the image text-free")
                toggle.check()
                pw.expect(hook).to_be_disabled()
                toggle.uncheck()
                pw.expect(hook).to_have_value("One coat or two?")
                make = page.get_by_role("button", name="Make it", exact=True).first
                make.click()
                pw.expect(page.get_by_role("button", name="Confirm (140 credits)")).to_be_visible()
                fmt.select_option("video")
                page.get_by_label("Ad length").fill("1")
                pw.expect(make).to_be_disabled()
                page.get_by_label("Ad length").fill("31")
                page.get_by_role("button", name="UGC presenter", exact=False).first.click()
                with page.expect_response("**/creatives/estimate") as req:
                    make.click()
                assert req.value.ok
                quote = req.value.json()["credits"]
                assert quote > 15
                approve = page.get_by_role("button", name=f"Confirm (est. {quote:g} credits)")
                pw.expect(approve).to_be_visible()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                if os.environ.get("AD_CHECK_SHOTS"):
                    out = Path(os.environ["AD_CHECK_SHOTS"])
                    out.mkdir(exist_ok=True, parents=True)
                    approve.scroll_into_view_if_needed()
                    page.screenshot(path=str(out / f"quote-{size}.png"))
                page.get_by_label("Ad length").fill("30")
                pw.expect(approve).to_have_count(0)
                page.route("**/creatives/estimate", lambda r: r.fulfill(status=503, body="{}"))
                make.click()
                page.get_by_text("Couldn’t check the credit cost.", exact=False).first.wait_for()
                assert not orders and not errors
                ctx.close()
            browser.close()
    finally:
        s.close()
