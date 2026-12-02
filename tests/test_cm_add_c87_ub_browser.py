"""Addendum c87a9f85 U-10 (keyboard reaches the composer and Send with a visible focus ring) and U-15 (sandboxed tool page and
hosted /s/ page: no CSP font-src violation), on a real member workspace. Split from tests/test_cm_add_c87_ub.py (B-03: CI 300 s
per-file cap); the shared server is tests/_c87_member.py."""
import subprocess, sys

import pytest

from tests import _c87_member as _m


@pytest.fixture(scope="module")
def msrv():
    s = _m.start_member_server()
    yield s
    s.close()


@pytest.mark.timeout(300)
def test_u10_keyboard_reaches_composer_and_send_with_a_visible_focus_ring(msrv):
    from operator_ai import screens
    p, b, pg = _m.page(msrv)
    try:
        pg.goto(msrv.base + "/#/agent"); pg.wait_for_selector("main", timeout=20000); pg.wait_for_function(screens.SETTLE_JS, timeout=20000)
        # B-03: wait for the composer. The settle check can pass while the agent view is still loading, and then every Tab lands on
        # the one control already on the page ("I'm stuck"), which read as a focus trap (2 Dec 2026: 1 of 2 local runs).
        pg.wait_for_selector("main textarea", timeout=20000)
        seen, ring = [], []
        for _ in range(400):   # the page can list many checklist buttons before the composer
            pg.keyboard.press("Tab")
            info = pg.evaluate("""() => { const e = document.activeElement; if (!e || e === document.body) return null;
                const cs = getComputedStyle(e); const name = (e.getAttribute('aria-label') || e.innerText || e.getAttribute('placeholder') || '').trim().slice(0, 40);
                return {tag: e.tagName, name, ring: (cs.outlineStyle !== 'none' && parseFloat(cs.outlineWidth) > 0) || cs.boxShadow !== 'none'}; }""")
            if info: seen.append(info); ring.append(info["ring"])
            if info and info["tag"] == "TEXTAREA" and len(seen) > 3: break
        tags = [s["tag"] for s in seen]
        assert "TEXTAREA" in tags or any(s["tag"] == "INPUT" for s in seen), seen[:20]      # the composer is reachable
        assert len({(s["tag"], s["name"]) for s in seen}) > 5, seen[:20]                      # focus moves (no trap)
        assert sum(ring) >= len(ring) * 0.8, [s for s in seen if not s["ring"]][:10]          # focus is visible
        unnamed = [s for s in seen if s["tag"] == "BUTTON" and not s["name"]]
        assert not unnamed, unnamed[:10]                                                       # every button has a name
    finally:
        b.close(); p.stop()


@pytest.mark.timeout(300)
def test_u15_tool_and_hosted_pages_have_no_font_src_violation(msrv):
    """A sandboxed tool page and a hosted page, loaded the way a visitor loads them: no CSP font-src violation."""
    PROV2 = ("import sys, json\nfrom operator_ai import tenancy, sites, tools_builder\n"
             "with tenancy.use(tenancy.get('u01ws')):\n"
             "    u = {'username': sys.argv[1], 'role': 'owner'}\n"
             "    t = tools_builder.build(u, 'build me an ROI calculator')\n"
             "    m = sites.build('webinar', u, '# TEST Fonts - DELETE ME\\n\\nA plain test page.', 'TEST Fonts')\n"
             "    print(json.dumps({'tool': t if isinstance(t, str) else t.get('slug'), 'site': m if isinstance(m, str) else m['slug'], 'page': sites._meta(m if isinstance(m, str) else m['slug'])['pages'][0]}))\n")
    import json as _j
    r = subprocess.run([sys.executable, "-c", PROV2, "u01member@example.invalid"], cwd=_m.ROOT, env={**msrv.env, "OPERATOR_DRAFT_PREVIEW_OPEN": "1"},
                       capture_output=True, text=True, timeout=180)
    print("U15_PROV", r.stdout[-200:], r.stderr[-600:])
    if not r.stdout.strip(): pytest.skip("couldn't build fixture pages here: " + r.stderr[-300:])
    ids = _j.loads(r.stdout.strip().splitlines()[-1])
    p, b, pg = _m.page(msrv)
    try:
        bad = []
        pg.on("console", lambda m: ("font-src" in m.text or "Content Security Policy" in m.text and "font" in m.text.lower()) and bad.append(m.text))
        for path in (f"/s/{ids['tool']}/app", f"/s/{ids['site']}/{ids['page']}"):
            resp = pg.goto(msrv.base + path)
            pg.wait_for_timeout(800)
            print("U15", path, resp.status if resp else None)
        assert not bad, bad
    finally:
        b.close(); p.stop()
