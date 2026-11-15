"""F-149 part: member workspaces never get the platform tools (Channels simulator, owner console, go-live scorecard, quality checks,
migration) in their menu, and the Inbox simulators are hidden there; the platform owner keeps them. The rule lives in App.tsx
MEMBER_HIDDEN and screens.allowed_screens follows it."""
from pathlib import Path
from operator_ai import screens

FEATS = ["channels", "scorecard", "console", "evals", "ops_owner", "inbox", "settings", "queue", "mbang", "usage"]


def test_member_workspace_menu_drops_platform_tools():
    hidden = screens.member_hidden()
    assert set(hidden) == {"channels", "scorecard", "console", "evals", "migration"}
    member = {s[0] for s in screens.allowed_screens({"features": FEATS, "tenant": {"id": "t1"}, "user": {"role": "owner"}})}
    owner = {s[0] for s in screens.allowed_screens({"features": FEATS, "user": {"role": "owner"}})}
    assert not (member & set(hidden)) and {"inbox", "settings", "queue"} <= member
    assert {"channels", "console", "evals", "scorecard"} <= owner


def test_inbox_simulators_and_old_links():
    web = Path(__file__).resolve().parent.parent / "web" / "src"
    assert '!me.tenant && <>' in (web / "views" / "Inbox.tsx").read_text(encoding="utf-8")
    app = (web / "App.tsx").read_text(encoding="utf-8")
    assert 'console: ["settings"], evals: ["settings"], migration: ["settings"]' in app   # an old link lands on Settings, never a dead end
