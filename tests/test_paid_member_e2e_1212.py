"""Local paid-member Playwright pass: public pages, recovery-code guard, paywall, 2-step start, replicate chip, connections, Studio Video Ads.

Desktop 1280x800 and iPhone 390x844. Temp database and server are removed at the end.
"""
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
import pytest

pytest.importorskip("playwright.sync_api")
ROOT = Path(__file__).resolve().parent.parent
MINT = (
    "import sys\nfrom operator_ai import auth, db\nwith db.use(db.DEMO_DB if db.split() else db.DB):\n"
    "    db.init()\n"
    "    u = db.q('SELECT * FROM users WHERE role=? AND demo=1 ORDER BY id LIMIT 1', (sys.argv[1],), one=True)\n"
    "    print(auth._session(u) if u else '')\n"
)


class Server:
    def __init__(self):
        s = socket.socket(); s.bind(("127.0.0.1", 0)); self.port = s.getsockname()[1]; s.close()
        self.dir = tempfile.mkdtemp(prefix="opai_e2e_1212_")
        self.env = {**os.environ, "OPERATOR_DATA_DIR": self.dir, "OPERATOR_DISABLE_LLM": "1", "OPERATOR_PORT": str(self.port),
                    "OPERATOR_PAYWALL": "1", "WHOP_WEBHOOK_SECRET": "test-only-not-a-secret",
                    "WHOP_VIDEO_AD_PLAN_ID": "plan_iXiS3BW7MQOCR", "WHOP_VIDEO_AD_COUNT": "1"}
        self.env.pop("OPERATOR_DEMO_DB", None)
        self.base = f"http://127.0.0.1:{self.port}"
        self.log = open(os.path.join(self.dir, "server.log"), "w")
        self.p = subprocess.Popen([sys.executable, "-m", "uvicorn", "operator_ai.app:app", "--host", "127.0.0.1", "--port", str(self.port)],
                                  cwd=ROOT, env=self.env, stdout=self.log, stderr=subprocess.STDOUT)
        for _ in range(240):
            try:
                if httpx.get(self.base + "/health", timeout=2).status_code == 200:
                    return
            except Exception:
                pass
            if self.p.poll() is not None:
                break
            time.sleep(0.5)
        self.log.flush()
        tail = Path(self.dir, "server.log").read_text()[-800:]
        self.close()
        raise RuntimeError("server did not become ready\n" + tail)

    def owner_session(self):
        r = subprocess.run([sys.executable, "-c", MINT, "owner"], cwd=ROOT, env=self.env, capture_output=True, text=True, timeout=120)
        tok = (r.stdout.strip().splitlines() or [""])[-1]
        assert tok, r.stderr[-400:]
        return tok

    def close(self):
        if self.p.poll() is None:
            self.p.terminate()
            try: self.p.wait(10)
            except Exception: self.p.kill()
        try: self.log.close()
        except Exception: pass
        shutil.rmtree(self.dir, ignore_errors=True)


def _watch(page, bag):
    # This local UI test checks our checkout page. A real checkout belongs in the provider sandbox.
    from operator_ai.whop_billing import ELEMENTS_JS
    page.route(ELEMENTS_JS, lambda route: route.fulfill(content_type="application/javascript", body="/* offline Whop fixture */"))
    page.on("pageerror", lambda e: bag.append(f"pageerror {e}"))
    page.on("console", lambda m: bag.append(f"console {m.type} {m.text}") if m.type == "error" else None)
    page.on("response", lambda r: bag.append(f"HTTP {r.status} {r.url}") if r.status >= 400 else None)
    page.add_init_script("window.__csp=[];document.addEventListener('securitypolicyviolation',e=>window.__csp.push(e.violatedDirective+' '+e.blockedURI));")


def _overflow(page):
    return page.evaluate("""() => {
      const w = document.documentElement.clientWidth;
      const bad = [];
      for (const el of document.body.querySelectorAll('*')) {
        const r = el.getBoundingClientRect();
        if (r.width < 8 || r.height < 8) continue;
        if (r.right > w + 1) bad.push((el.getAttribute('data-testid') || el.tagName) + ':' + Math.round(r.right));
        if (bad.length >= 6) break;
      }
      return {extra: document.documentElement.scrollWidth - w, bad};
    }""")


@pytest.fixture(scope="module")
def server():
    if not (ROOT / "web/dist/index.html").exists():
        pytest.skip("web/dist not built")
    s = Server()
    yield s
    s.close()


def test_desktop_and_iphone_paid_member_flow(server):
    from playwright.sync_api import sync_playwright
    from operator_ai.chrome_bin import path as chrome_path, available as chrome_ok
    problems = []
    with sync_playwright() as p:
        from operator_ai.chrome_bin import quiet_args
        launch = {"headless": True, "args": quiet_args()}
        if chrome_ok():
            launch["executable_path"] = chrome_path()
        try:
            browser = p.chromium.launch(**launch)
        except Exception as e:
            pytest.skip(f"no browser: {e}")
        desk = browser.new_context(viewport={"width": 1280, "height": 800}, permissions=["clipboard-read", "clipboard-write"])
        page = desk.new_page()
        _watch(page, problems)
        for path in ("/", "/pricing", "/#/signin", "/checkout/whop?plan=monthly",
                     "/checkout/whop?video=plan_iXiS3BW7MQOCR", "/checkout/whop/return?status=succeeded"):
            resp = page.goto(server.base + path, wait_until="domcontentloaded")
            assert resp is None or resp.status < 500, path
            page.wait_for_timeout(300)
        # invite from the owner session, then the real signup screen
        made = subprocess.run([sys.executable, "-c",
                               "from operator_ai import auth, db\n"
                               "with db.use(db.DB):\n"
                               "    db.init(); auth.init()\n"
                               "    auth.create_user('e2e-owner', 'owner', 'Owner', pw='e2e-owner-password-1', demo=False)\n"],
                              cwd=ROOT, env=server.env, capture_output=True, text=True, timeout=60)
        assert made.returncode == 0, made.stderr[-500:]
        with httpx.Client(base_url=server.base, timeout=30) as http:
            logged = http.post("/api/auth/login", json={"username": "e2e-owner", "password": "e2e-owner-password-1"})
            assert logged.status_code == 200, logged.text
            me = http.get("/api/me")
            assert me.status_code == 200, me.text
            csrf = http.cookies.get("opai_csrf") or ""
            invited = http.post("/api/buyers/invite", json={"note": "e2e"}, headers={"X-CSRF-Token": csrf, "Origin": server.base})
            assert invited.status_code == 200, invited.text
            code = invited.json()["code"]
        page.goto(server.base + f"/#/signup?invite={code}", wait_until="domcontentloaded")
        page.wait_for_selector("[data-testid=signup-invite]", timeout=20000)
        page.locator("#nu-name").fill("Jamie Cole")
        page.locator("#nu-email").fill("jamie.cole.e2e@example.com")
        page.locator("#nu-pw").fill("Launch-member-pw-9")
        page.locator("[data-testid=signup-invite] input[type=checkbox]").check()
        page.get_by_role("button", name="Create account").click()
        page.wait_for_selector("[data-testid=recovery-code]", timeout=20000)
        assert page.locator("[data-testid=recovery-continue]").is_disabled()
        page.locator("[data-testid=recovery-copy]").click()
        page.wait_for_timeout(200)
        assert "Copied" in page.locator("[data-testid=recovery]").inner_text()
        page.locator("[data-testid=recovery-saved]").check()
        page.locator("[data-testid=recovery-continue]").click()
        page.wait_for_url("**/membership**", timeout=20000)
        assert page.locator("#claim-email").is_visible()
        assert page.get_by_role("button", name="Link it").is_visible()
        # comp the workspace the same way the owner console does, in this server's database
        mark = subprocess.run([sys.executable, "-c",
                               "from operator_ai import tenancy, credits\n"
                               "ts = [x for x in tenancy.all_tenants() if x.get('kind')=='client']\n"
                               "ts.sort(key=lambda x: x.get('created') or 0)\n"
                               "assert ts, 'no member workspace'\n"
                               "with tenancy.use(ts[-1]):\n"
                               "    credits.set_plan('membership', by='e2e')\n"
                               "print(ts[-1]['id'])\n"],
                              cwd=ROOT, env=server.env, capture_output=True, text=True, timeout=60)
        assert mark.returncode == 0, mark.stderr[-500:]
        page.goto(server.base + "/#/agent", wait_until="domcontentloaded")
        page.wait_for_selector("#onb-title", timeout=20000)
        assert "Your business" in page.inner_text("#onb-title")
        wizard = page.get_by_role("dialog", name="Your business")
        wizard.get_by_role("textbox", name="Business name", exact=True).fill("Northside Coaching")
        wizard.get_by_role("textbox", name="What you sell", exact=True).fill("A weekly coaching group for founders")
        page.get_by_role("button", name="Save and continue").click()
        page.wait_for_selector("text=Who you help", timeout=15000)
        page.get_by_role("textbox", name="Who you help").fill("Founders who sell a service")
        page.get_by_role("textbox", name="90-day goal").fill("Ten new clients")
        audience = page.get_by_role("dialog", name="Who you help")
        audience.get_by_role("textbox", name="The result they get").fill("A working follow-up plan")
        audience.get_by_role("textbox", name="Your niche, in your words").fill("Coaching for service founders")
        audience.get_by_role("textbox", name="What they want to avoid").fill("Losing track of enquiries")
        audience.get_by_role("button", name="Finish", exact=True).click()
        audience.wait_for(state="hidden", timeout=15000)
        page.wait_for_selector("[data-testid=replicate-winning-ad]", timeout=20000)
        page.locator("[data-testid=replicate-winning-ad]").click()
        composer = page.locator("textarea").first
        page.wait_for_timeout(300)
        assert "Replicate a winning ad" in (composer.input_value() or page.inner_text("body"))
        page.goto(server.base + "/#/connections", wait_until="domcontentloaded")
        page.wait_for_timeout(800)
        assert "Coming soon" in page.inner_text("body")
        page.goto(server.base + "/#/credits", wait_until="domcontentloaded")
        page.wait_for_selector("text=Studio Video Ads", timeout=20000)
        body = page.inner_text("body")
        assert "Studio Video Ads" in body and "left this month" in body
        assert page.locator("a", has_text="Buy extra Studio Video Ad").is_visible()
        # iPhone
        phone = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")
        # reuse the member session cookie from the desktop context
        for c in desk.cookies():
            if c["name"] in ("opai_session", "opai_csrf"):
                phone.add_cookies([{"name": c["name"], "value": c["value"], "url": server.base}])
        ip = phone.new_page()
        ip_problems = []
        _watch(ip, ip_problems)
        ip.goto(server.base + "/#/agent", wait_until="domcontentloaded")
        ip.wait_for_timeout(600)
        over = _overflow(ip)
        assert over["extra"] <= 1 and not over["bad"], over
        ip.goto(server.base + "/#/connections", wait_until="domcontentloaded")
        ip.wait_for_timeout(500)
        over = _overflow(ip)
        assert over["extra"] <= 1, over
        ip.goto(server.base + "/#/credits", wait_until="domcontentloaded")
        ip.wait_for_timeout(500)
        over = _overflow(ip)
        assert over["extra"] <= 1, over
        browser.close()
        problems.extend(ip_problems)
    csp = [x for x in problems if "Content Security Policy" in x or "securitypolicyviolation" in x]
    http = [x for x in problems if x.startswith("HTTP ")]
    five = [x for x in http if x.startswith("HTTP 5")]
    other = [x for x in problems if x.startswith("pageerror") or (x.startswith("console error") and "401" not in x and "404" not in x)]
    probes = ("/api/me", "/api/door", "/api/auth/", "/api/config", "/favicon")
    odd = [x for x in http if not x.startswith("HTTP 5") and not any(p in x for p in probes)]
    assert not csp, csp
    assert not five, five
    assert not other, other[:20]
    assert not odd, odd[:20]
