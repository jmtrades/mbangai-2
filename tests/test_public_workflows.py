"""Public workflow catalogue. Hold both unconditional and limited claims to a working member route."""
from collections import Counter

import pytest

from scripts import promise_audit as audit
from tests.test_mobile_signin_cookie_notice import browser, server  # noqa: F401


def _source(blob):
    return 'const RUNS: { g: string; items: Item[] }[] = [\n  { g: "Example", items: [' + blob + '] },\n];'


def test_setup_info_cannot_exempt_an_unmapped_or_broken_route_or_open_a_disabled_feature(monkeypatch):
    calls = []

    class Client:
        def get(self, path):
            from types import SimpleNamespace
            calls.append(path)
            return SimpleNamespace(status_code=503, json=lambda: {})

    monkeypatch.delenv("OPERATOR_VOICE_MEMBERS", raising=False)
    results = audit.audit(Client(), text=_source(
        '["Unmapped", "S", "Requires setup"], ["Your own domain", "S", "Needs DNS"], '
        '"Speak your question", ["Not available", "R"]'))
    assert [r['status'] for r in results] == ['NO ROUTE MAPPED', 503, 'DISABLED FEATURE ADVERTISED', 'rolling out']
    assert [r['ok'] for r in results] == [False, False, False, True]
    assert calls == ['/api/mbang/custom-domains', '/api/practice/drills']


@pytest.mark.parametrize('item', ['["Unknown","T"]', '["Private","S"]', '["Hidden","S"," "]', '["Extra","R","text"]', '""'])
def test_invalid_requirements_cannot_silently_disappear(item):
    with pytest.raises(ValueError):
        audit.catalogue(_source(item))


def test_all_workspace_requirements_checked_as_a_new_member():
    entries = audit.catalogue()
    counts = Counter(state for _, _, state, _ in entries)
    assert counts == {'included': 97, 'conditional': 12, 'roadmap': 6}
    rows = audit.audit()
    assert all(r['ok'] for r in rows)
    by_name = {r['item']: r for r in rows}
    for _, name, state, instruction in entries:
        row = by_name[name]
        if state == 'roadmap':
            assert row['status'] == 'rolling out' and 'route' not in row
        else:
            assert 200 <= row['status'] < 300 and row['route'].startswith('/')
        if state == 'conditional':
            assert row['requirement'] == instruction and len(instruction.split()) >= 8
    for name in ('Speak your question', 'Hear every answer read aloud'):
        assert by_name[name]['availability'] == 'conditional'
        assert by_name[name]['route'] == '/api/mbang/agent/voice'
    assert by_name['Answers grounded in our SOPs']['availability'] == 'conditional'
    assert by_name['VSL funnel builds']['availability'] == 'included'
    assert by_name['Scheduled reminders and in-app reports']['availability'] == 'included'
    assert by_name['UGC-style and studio video ads']['route'] == '/api/mbang/creatives/limits'
    assert by_name['Your own domain']['route'] == '/api/mbang/custom-domains'


@pytest.mark.parametrize('width', [320, 390, 768, 1440])
def test_visitor_can_find_a_workflow_and_see_its_conditions_without_signup(browser, server, width):
    ctx = browser.new_context(viewport={'width': width, 'height': 844}, reduced_motion='reduce',
                              has_touch=width <= 390, is_mobile=width <= 390, service_workers='block')
    errors = []
    writes = []
    try:
        pg = ctx.new_page()
        pg.set_default_timeout(20000)
        pg.on('pageerror', lambda _: errors.append('script'))
        pg.on('request', lambda r: writes.append(r.method) if r.method != 'GET' else None)
        pg.add_init_script("""localStorage.setItem('cookie_notice_ok', '1');
            Object.defineProperty(navigator,'clipboard',{value:{writeText:async t=>{window.demoExample=t}}})""")
        pg.route('**/api/signup/mail', lambda r: r.fulfill(json={'ready': True, 'google': True}))
        assert pg.goto(server.base + '/').status == 200
        pg.locator('#hero-cta[href*="google"]').wait_for()
        main = pg.locator('#everything')
        search = main.get_by_role('searchbox', name='Search features')
        search.focus()
        pg.locator('.lx-sticky-cta[aria-hidden="true"]').wait_for(state='attached')
        assert main.locator('.lx-topics summary').count() == 18
        assert main.locator('[data-availability=included]').count() == 97
        assert main.locator('[data-availability=conditional] p').count() == 12
        assert main.locator('.lx-roadmap li').count() == 6
        assert main.locator('.lx-ask p').evaluate_all('(nodes)=>new Set(nodes.map(n=>n.textContent)).size') == 18
        search.fill('UGC')
        item = main.locator('[data-availability=conditional]').filter(has_text='UGC-style')
        item.wait_for()
        assert 'credits' in item.inner_text() and 'Coming soon' not in item.inner_text()
        assert "shot list" in main.locator(".lx-ask p").inner_text()
        copy = main.get_by_role('button', name='Copy example prompt')
        copy.click()
        main.get_by_text('Copied', exact=True).wait_for()
        assert pg.evaluate('() => window.demoExample') == main.locator('.lx-ask p').inner_text()
        search.fill('domain')
        main.get_by_text('Your own domain', exact=True).wait_for()
        assert 'DNS' in main.inner_text()
        search.fill('Loom')
        main.get_by_text('Loom reviews, from the link').wait_for()
        assert main.locator('.lx-roadmap').is_visible()
        assert 'transcript' in main.locator('.lx-topics').inner_text()
        assert 'timestamp' in main.locator('.lx-ask p').inner_text()
        assert main.locator('.lx-roadmap li p').inner_text()
        search.fill('no-catalogue-item-123')
        assert 'No matches' in main.inner_text()
        main.get_by_role('button', name='Clear').click()
        assert search.evaluate('el => el === document.activeElement')
        ads = main.locator('summary').filter(has_text='Ads')
        ads.focus()
        ads.press('Enter')
        main.get_by_text('Ads cut from your own footage', exact=True).wait_for()
        assert main.locator('.lx-topics').inner_text().count('Coming soon') == 0
        assert pg.evaluate('() => document.documentElement.scrollWidth <= window.innerWidth')
        assert not errors and not writes
    finally:
        ctx.close()


def test_standalone_catalogue_audit_runs_with_membership_enforced(tmp_path):
    import os
    import subprocess
    import sys

    env = dict(os.environ, OPERATOR_PAYWALL="1", OPERATOR_DATA_DIR=str(tmp_path), OPERATOR_DISABLE_LLM="1")
    result = subprocess.run([sys.executable, str(audit.ROOT / "scripts/promise_audit.py")], cwd=audit.ROOT,
                            env=env, capture_output=True, timeout=150, text=True)
    assert result.returncode == 0
    assert "PROMISE AUDIT PASS" in result.stdout
    assert not list(tmp_path.iterdir())
