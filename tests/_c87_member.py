"""Shared member-workspace server for the addendum c87a9f85 browser tests (tests/test_cm_add_c87_ub_*.py).
B-03 (2 Dec 2026): these were in tests/test_cm_add_c87_ub.py, which took ~275 s locally (the 3-width overflow sweep alone 216 s),
over CI's 300 s per-file cap. Same checks, split so each file fits."""
import subprocess, sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PW = "correct-horse-battery-1"
PROV = ("import sys\nfrom operator_ai import tenancy, db, workers\nwith db.use(db.DB):\n    db.init()\n"
        "t = tenancy.provision(sys.argv[1], 'U01 ' + sys.argv[1] + ' (TEST DELETE ME)', 'client', owner_username=sys.argv[2], owner_password=sys.argv[3])\n"
        "tenancy.add_login(sys.argv[2], sys.argv[1])\n"
        "with tenancy.use(t):\n    from operator_ai import schema, buyer\n    schema.init_bound(); buyer.init_team_tables(); db.init(); workers.init()\n"
        "    workers.put_profile(sys.argv[2], {'business_name': 'Back Right Physio', 'offer': 'a 6-week back pain rehab programme', 'avatar': 'desk workers', 'price': 3000, 'currency': 'GBP'}, 'test')\n"
        "print('ok')\n")


def start_member_server():
    pytest.importorskip("playwright.sync_api")
    from operator_ai import screens
    from tests._ui_server import Server
    if not screens.CHROME: pytest.skip("no Chrome/Chromium on this machine")
    if not (ROOT / "web/dist/index.html").exists(): pytest.skip("web/dist not built (npm run build)")
    s = Server(prefix="opai_u01_")
    email = "u01member@example.invalid"
    r = subprocess.run([sys.executable, "-c", PROV, "u01ws", email, PW], cwd=ROOT, env=s.env, capture_output=True, text=True, timeout=180)
    assert "ok" in r.stdout, r.stderr[-600:]
    import httpx
    lr = httpx.post(s.base + "/api/auth/login", json={"username": email, "password": PW}, timeout=30)
    assert lr.status_code == 200, lr.text
    s.member = lr.cookies.get(screens.SESSION_COOKIE)
    assert s.member
    return s


def page(msrv, vp=(1280, 800)):
    from playwright.sync_api import sync_playwright
    from operator_ai import screens
    p = sync_playwright().start()
    b = p.chromium.launch(executable_path=screens.CHROME, headless=True, args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": vp[0], "height": vp[1]})
    ctx.add_cookies([{"name": screens.SESSION_COOKIE, "value": msrv.member, "url": msrv.base}])
    return p, b, ctx.new_page()


def overflow(msrv, monkeypatch, name, width, height):
    """U-01 at one width: no horizontal overflow and no server error on any member page."""
    from operator_ai import screens
    monkeypatch.setattr(screens, "EXTRA_VIEWPORTS", {**getattr(screens, "EXTRA_VIEWPORTS", {}), name: {"width": width, "height": height}})
    problems, _shots, _fp = screens.capture(msrv.base, None, roles=["member"], viewports=[name], sessions={"member": msrv.member})
    over = [p for p in problems if "overflows horizontally" in p]
    assert not over, "\n".join(over)
    server_err = [p for p in problems if "HTTP 5" in p or "Something went wrong on our side" in p or "pageerror" in p]
    assert not server_err, "\n".join(server_err)
    print("U01_OTHER", sorted({p.split(": ", 1)[-1] if p.count("/") > 2 else p for p in problems})[:20])   # reported in AGENT_LOG, not this item's scope
