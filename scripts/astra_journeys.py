"""DEMO only. Run python -m scripts.astra_journeys with web/dist built."""
import secrets
import subprocess
import sys
from collections import Counter

from playwright.sync_api import sync_playwright
from operator_ai import screens
from scripts.live_model_eval import CASES, Check, grade
from tests._ui_server import Server


def signup(server, ctx):
    # The invite stays in the subprocess pipe and browser, never the report.
    invite = subprocess.check_output([sys.executable, "-c",
        "from operator_ai import buyer;print(buyer.new_invite('DEMO'))"],
        env=server.env, stderr=subprocess.DEVNULL, text=True).splitlines()[-1]
    email = "qa-demo-"+secrets.token_hex(6)+"@example.invalid"
    password = secrets.token_urlsafe(18)+"aB1"
    page = ctx.new_page()
    page.set_default_timeout(90000)
    page.goto(server.base+"/#/signup?invite="+invite)
    for field, value in [("#nu-name", "DEMO Studio"), ("#nu-email", email), ("#nu-pw", password)]:
        page.locator(field).fill(value)
    page.locator("[data-testid=signup-invite] input[type=checkbox]").check()
    with page.expect_response("**/api/signup") as created:
        page.get_by_role("button", name="Create account").click()
    print("signup HTTP", created.value.status, flush=True)
    assert created.value.status == 200
    page.locator("[data-testid=recovery-code]").wait_for()
    page.locator("[data-testid=recovery-saved]").check()
    page.locator("[data-testid=recovery-continue]").click()
    page.wait_for_url("**/membership**")
    ctx.clear_cookies()
    page.goto(server.base+"/#/signin")
    page.locator("#si-user").fill(email)
    page.locator("#si-pw").fill(secrets.token_urlsafe(18))
    with page.expect_response("**/api/auth/login") as failed:
        page.locator("form button[type=submit]").click()
    assert failed.value.status in (400, 401, 403)
    assert "traceback" not in page.inner_text("body").lower()
    page.locator("#si-pw").fill(password)
    with page.expect_response("**/api/auth/login") as valid:
        page.locator("form button[type=submit]").click()
    assert valid.value.status == 200
    page.close()


def watch(page, issues):
    page.on("pageerror", lambda _: issues.update(["uncaught"]))
    page.on("response", lambda r: r.status >= 500 and issues.update(["5xx"]))
    def console(msg):
        if msg.type == "error":
            bad_password = (msg.location.get("url", "").endswith("/api/auth/login") and
                            msg.text.startswith("Failed to load resource") and "401" in msg.text)
            issues.update(["login 401" if bad_password else "console"])
    page.on("console", console)


def rendered(page):
    block = page.locator(".agent-prose").last
    # innerText omits the generated list markers. Read the actual ordered list.
    steps = block.locator("ol > li")
    if steps.count():
        return "\n".join(f"{i}. {line}" for i, line in enumerate(steps.all_inner_texts(), 1))
    return block.inner_text()


def chat(server, ctx, case):
    page = ctx.new_page()
    page.set_default_timeout(45000)
    try:
        page.goto(server.base+"/#/agent")
        field = page.locator("textarea.ask-input:visible").first
        field.wait_for()
        if case.csv:
            with page.expect_file_chooser() as fc:
                page.get_by_role("button", name="Attach a file", exact=True).first.click()
            fc.value.set_files([dict(name="DEMO.csv", mimeType="text/csv", buffer=case.csv.encode())])
            page.get_by_text("CSV ·", exact=False).first.wait_for()
        field.fill(case.prompt)
        page.get_by_role("button", name="Send", exact=True).first.click()
        page.locator(".agent-prose").last.wait_for()
        for _ in range(90):
            page.wait_for_timeout(500)
            try:
                grade(case, rendered(page))
                return
            except Check:
                continue
        grade(case, rendered(page))
    finally:
        page.close()


def previews(server):
    code = """
from operator_ai import db, minis, sites
db.init()
minis.init()
for paid in (False, True):
    page = sites.build("webinar", {"username": "DEMO"}, "DEMO workshop", "DEMO",
                       facts={"paid_event": paid})
    print(page["slug"])
print(minis.create("DEMO", "DEMO Hooks", topics=["hooks"])["slug"])
"""
    return subprocess.check_output([sys.executable, "-c", code], env=server.env,
                                   stderr=subprocess.DEVNULL, text=True).splitlines()[-3:]


def check_preview(server, ctx, slug, label):
    page = ctx.new_page()
    try:
        if label == "mini":
            assert page.goto(server.base+"/mini/"+slug).status == 200
            page.fill("#q", "How do I write a good hook?")
            with page.expect_response("**/ask") as response:
                page.click("#f button")
            data = response.value.json()
            assert response.value.status == 200 and not data.get("off_topic") and not data.get("citations")
            page.locator("#log .b:not(.u)").wait_for()
            text = page.inner_text("#log .b:not(.u)")
            assert text and "Sources" not in text and "only help" not in text
            if data.get("show_form"):
                assert page.locator("#lead").is_visible()
        else:
            assert page.goto(server.base+"/s/"+slug+"/register").status == 200
            text = page.inner_text("body")
            cta = page.locator("form button").first
            assert cta.is_visible()
            label_text = cta.text_content().strip()
            if label == "paid":
                assert label_text == "Save my seat" and "free to attend" not in text.lower()
            else:
                assert label_text == "Save my free seat"
            assert "Is it really free" not in text and "replay page" not in text.lower()
    finally:
        page.close()


def main():
    server = Server()
    failures = 0
    try:
        pages = previews(server)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=screens.CHROME, args=screens.chrome_quiet(offline_proxy=True))
            for width, height in [(1440, 940), (390, 844)]:
                errors = Counter()
                ctx = browser.new_context(viewport=dict(width=width, height=height))
                ctx.on("page", lambda p, bag=errors: watch(p, bag))
                # The site drafts must be private. Exercise the public mini signed
                # out and inspect the two draft pages only as the local owner.
                for slug in pages[:2]:
                    if ctx.request.get(server.base + "/s/" + slug + "/register").status != 404:
                        failures += 1
                        print(width, "draft privacy failed", flush=True)
                for label, slug in (("mini", pages[2]), ("free", pages[0]), ("paid", pages[1])):
                    if label == "free":
                        ctx.add_cookies([{"name": screens.SESSION_COOKIE, "value": server.session("owner"), "url": server.base}])
                    try:
                        check_preview(server, ctx, slug, label)
                        print(width, label, "passed", flush=True)
                    except Exception as exc:
                        failures += 1
                        print(width, label, type(exc).__name__, exc.__traceback__.tb_next.tb_lineno, flush=True)
                ctx.clear_cookies()
                try:
                    signup(server, ctx)
                    print(width, "signup/login passed", flush=True)
                except Exception as exc:
                    failures += 1
                    print(width, "auth failed", type(exc).__name__, exc.__traceback__.tb_next.tb_lineno, flush=True)
                ctx.close()
                ctx = browser.new_context(viewport=dict(width=width, height=height))
                ctx.on("page", lambda p, bag=errors: watch(p, bag))
                ctx.add_cookies([{"name": screens.SESSION_COOKIE, "value": server.session("owner"), "url": server.base}])
                for case in CASES:
                    if case.name not in {"opt-ins", "roas", "funnel", "dollars", "euros", "mixed", "outreach", "save", "recall", "ranking", "total", "mismatch"}:
                        continue
                    try:
                        chat(server, ctx, case)
                        print(width, case.name, "passed", flush=True)
                    except Exception as exc:
                        failures += 1
                        print(width, case.name, type(exc).__name__, exc.__traceback__.tb_next.tb_lineno, flush=True)
                print(width, dict(errors), flush=True)
                failures += sum(errors.values()) - min(errors["login 401"], 1)
                ctx.close()
            browser.close()
    finally:
        server.close()
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
