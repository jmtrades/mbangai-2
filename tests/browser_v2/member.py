from . import output_dir

"""Launch the real local server in an isolated test folder. No third-party requests."""
import json
from tests._ui_server import Server
from operator_ai import screens
from tests.test_chat_media_edits import photo
from playwright.sync_api import sync_playwright, expect

DIR = output_dir
s = Server()
results = []
try:
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--disable-dev-shm-usage"])
        try:
            session = s.session("student")
        except Exception:
            raise RuntimeError("Local student session unavailable") from None
        for w, h in [(390, 844), (1440, 940)]:
            ctx = b.new_context(
                viewport={"width": w, "height": h}, is_mobile=w < 900, has_touch=w < 900
            )
            ctx.add_cookies(
                [{"name": screens.SESSION_COOKIE, "value": session, "url": s.base}]
            )
            page = ctx.new_page()
            stats = dict(width=w, errors=0, upload=[], passed=False)

            def intercept(route):
                if not route.request.url.startswith(s.base + "/"):
                    return route.abort()
                if route.request.url.endswith("/agent/voice"):
                    return route.fulfill(json={"transcription": True})
                return route.continue_()

            def error(e, stats=stats):
                stats["errors"] += 1

            def listen(r, stats=stats):
                if r.request.method == "POST" and "/agent/uploads" in r.url:
                    stats["upload"].append(r.status)

            page.on("response", listen)
            page.on("pageerror", error)
            page.route("**/*", intercept)
            page.add_init_script(
                "Object.defineProperty(navigator.mediaDevices,'getUserMedia',{value:async()=>{throw new DOMException('denied','NotAllowedError')}})"
            )

            def select(label, file, page=page):
                i = page.get_by_label(label, exact=True).first
                with page.expect_file_chooser(timeout=8000) as fc:
                    i.click(timeout=6000)
                fc.value.set_files([file])

            try:
                page.goto(s.base + "/#/agent", wait_until="domcontentloaded")
                q = page.locator("textarea.ask-input:visible").first
                q.wait_for(timeout=30000)
                mic = page.locator('button[title^="Conversation mode"]').first
                mic.click(timeout=8000)
                error_label = page.get_by_text("Mic access is blocked", exact=False)
                expect(error_label).to_have_count(1)
                expect(error_label).to_be_visible()
                expect(mic).to_have_attribute("aria-pressed", "false")
                stats["mic_denied_reset"] = True
                select(
                    "Add photos",
                    dict(
                        name="DEMO-photo.png",
                        mimeType="image/png",
                        buffer=photo((21, 79, 184)),
                    ),
                )
                select(
                    "Attach a file",
                    dict(
                        name="DEMO-daily.csv",
                        mimeType="text/csv",
                        buffer=b"date,spend,revenue,Currency\n2026-12-15,100,200,USD\n2026-12-16,200,400,USD\n2026-12-17,105,312,USD\n",
                    ),
                )
                for _ in range(100):
                    if len(stats["upload"]) == 2:
                        break
                    page.wait_for_timeout(180)
                page.wait_for_timeout(500)
                expect(
                    page.get_by_text("CSV · 3 rows, 4 columns", exact=False).first
                ).to_be_visible()
                expect(
                    page.get_by_text("Image attached · 850×860", exact=False).first
                ).to_be_visible()
                stats["attachment_labels"] = True
                stats["chips"] = page.get_by_role(
                    "button", name="Remove DEMO", exact=False
                ).count()
                stats["preview"] = page.locator(
                    'img[src*="/agent/uploads"]'
                ).evaluate_all("(els)=>els.some(e=>e.naturalWidth>0)")
                stats["overflow"] = page.evaluate(
                    "Math.max(0,document.documentElement.scrollWidth-window.innerWidth)"
                )
                q.fill("Compare the figures and describe the photo.")
                stats["can_send"] = page.get_by_role(
                    "button", name="Send", exact=True
                ).first.is_enabled()
                stats["passed"] = all(
                    [
                        stats["can_send"],
                        stats["preview"],
                        stats["chips"] == 2,
                        stats["upload"] == [200, 200],
                        stats["overflow"] == stats["errors"] == 0,
                    ]
                )
            except Exception as exc:
                import sys

                stats.update(
                    error_type=type(exc).__name__, step=sys.exc_info()[-1].tb_lineno
                )
            page.screenshot(path=DIR / f"member-{w}.png")
            print(stats, flush=True)
            results.append(stats)
            (DIR / "member.json").write_text(json.dumps(results, indent=2))
            ctx.close()
        b.close()
finally:
    s.close()
assert len(results) == 2 and all(x["passed"] for x in results)
