"""Headless UI test (app testing, not the desktop browser): runs its OWN server on a spare port with a temp data dir and AI
disabled, signs in as every DEMO role at desktop and mobile size, opens every screen that role can reach in the hash-routed app
(the list is read from web/src/App.tsx) and fails on console errors, page errors, 5xx responses, error states, a screen that
redirects elsewhere, or horizontal overflow. Saves a screenshot of every page to screens/.
Rewritten 15 Nov for the current app: /classic/, the in-page role buttons and the demo sign-in route are gone (launch v2 CP-01).
B-03: split in three (CI 300 s per-file cap); this file: the desktop sweep."""
import pytest

pytest.importorskip("playwright.sync_api")
from tests import _ui_headless_common as _c

@pytest.fixture(scope="module")
def server():
    s = _c.make_server()
    yield s
    s.close()

@pytest.mark.timeout(600)   # one browser sweep of every screen for 5 roles (~95 s alone); the suite's 150 s hang guard is too tight under load
def test_every_page_renders_cleanly_desktop(server):
    _c.sweep(server, "desktop")
