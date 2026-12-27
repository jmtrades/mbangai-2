from . import output_dir
from playwright.sync_api import sync_playwright, expect
from urllib.parse import urlsplit
from unittest.mock import patch
import json
from operator_ai import legal, public_pages, whop_billing, commas_billing, app

root = output_dir
with (
    patch.object(legal, "_record_version", return_value="DEMO"),
    patch.object(legal, "readiness", return_value=dict(ready=True)),
    patch.object(whop_billing, "provider", return_value="commas"),
    patch.object(
        whop_billing,
        "view",
        return_value=dict(
            provider="commas", open=True, monthly_url="/monthly", yearly_url="/yearly"
        ),
    ),
    patch.object(commas_billing, "trial_days", return_value=7),
):
    offer = commas_billing.public_offer()
    bodies = {"/": app.preview("door.html").body}
    for k in ("pricing", "about", "privacy", "terms", "contact", "subprocessors"):
        bodies["/" + k] = getattr(
            public_pages if hasattr(public_pages, k) else legal,
            k + "_page" if k == "subprocessors" else k,
        )().body
    for k in ("/", "/pricing"):
        assert offer["trial_line"] in bodies[k].decode(), k
results = {}


def test(browser, w):
    ctx = browser.new_context(
        viewport={"width": w, "height": 844 if w == 390 else 960},
        is_mobile=w == 390,
        has_touch=w == 390,
    )
    page = ctx.new_page()
    err = []
    pending = []
    res = results[w] = {}
    page.set_default_timeout(5500)
    page.on("pageerror", lambda e: err.append(str(e)[:74]))
    page.on("console", lambda m: err.append(m.text[:74]) if m.type == "error" else None)

    def handle(r):
        p = urlsplit(r.request.url).path
        if urlsplit(r.request.url).hostname != "demo.invalid":
            return r.fulfill(status=204)
        if p in bodies:
            return r.fulfill(body=bodies[p], content_type="text/html")
        if p == "/api/signup/mail":
            if not pending:
                pending.append(r)
                return
            return r.fulfill(json={"ready": True, "google": True})
        if p.startswith("/api/"):
            return r.fulfill(json=offer if p == "/api/door" else {})
        fn = app.WEB_DIST / p.removeprefix("/preview/").lstrip("/")
        if fn.is_file() and fn.resolve().is_relative_to(app.WEB_DIST.resolve()):
            return r.fulfill(path=fn)
        return r.fulfill(status=204)

    page.route("**/*", handle)
    page.add_init_script('localStorage.setItem("cookie_notice_ok","1")')
    url = "https://demo.invalid/"
    try:
        page.goto(url)
        page.wait_for_timeout(800)
        assert (
            page.locator("[data-monthly]").first.text_content() == offer["trial_line"]
        )
        if w == 390:
            page.get_by_label("Open navigation").click()
            expect(page.locator("dialog")).to_be_visible()
            page.screenshot(path=root / "menu-390.png")
            page.keyboard.press("Escape")
            expect(page.locator("dialog")).not_to_be_visible()
            res["drawer"] = True
        page.screenshot(path=root / f"home-{w}.png")
        res["overflow"] = page.evaluate(
            "document.documentElement.scrollWidth-innerWidth"
        )
        assert res["overflow"] <= 0
        page.goto(url + "#/signin")
        el = page.locator('input[type="password"]').first
        el.wait_for()
        page.wait_for_timeout(270)
        y = el.bounding_box()["y"]
        pending[0].fulfill(json={"ready": True, "google": True})
        expect(page.get_by_test_id("google-signin")).to_be_visible()
        page.wait_for_timeout(240)
        res["login_shift"] = round(el.bounding_box()["y"] - y, 2)
        page.screenshot(path=root / f"signin-{w}.png")
        page.goto(url + "#/signup")
        expect(page.locator('[data-testid="auth-shell"]')).to_contain_text(
            offer["trial_line"]
        )
        page.wait_for_timeout(220)
        page.screenshot(path=root / f"signup-{w}.png")
        for path in sorted(set(bodies) - {"/"}):
            page.goto(url + path[1:])
            assert "Draft: pending" not in page.locator("body").inner_text()
            res[path] = page.evaluate(
                """()=>({overflow:document.documentElement.scrollWidth-innerWidth,height:document.querySelector('nav').getBoundingClientRect().height})"""
            )
            if path == "/pricing":
                page.screenshot(path=root / f"pricing-{w}.png")
        assert (
            not err
            and abs(res["login_shift"]) < 1
            and all(
                d["overflow"] <= 0 and d["height"] < 90
                for d in res.values()
                if isinstance(d, dict)
            )
        )
    finally:
        print(w, res, len(err), flush=True)
        ctx.close()


with sync_playwright() as p:
    b = p.chromium.launch(args=["--disable-dev-shm-usage"])
    for w in [390, 1440]:
        test(b, w)
    b.close()
(root / "public.json").write_text(json.dumps(results))
