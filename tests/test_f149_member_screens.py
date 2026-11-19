"""F-149 part: member workspaces never get the platform tools (Channels simulator, owner console, go-live scorecard, quality checks,
migration) in their menu, and the Inbox simulators are hidden there; the platform owner keeps them. The rule lives in App.tsx
MEMBER_HIDDEN and screens.allowed_screens follows it."""
from pathlib import Path
from operator_ai import screens

FEATS = ["channels", "scorecard", "console", "evals", "ops_owner", "inbox", "settings", "queue", "mbang", "usage"]


def test_member_workspace_menu_drops_platform_tools():
    hidden = screens.member_hidden()
    assert set(hidden) == {"channels", "scorecard", "console", "evals", "migration", "voice"}   # B11 (248be6d9 retest): unfinished voice page hidden from members
    member = {s[0] for s in screens.allowed_screens({"features": FEATS, "tenant": {"id": "t1"}, "user": {"role": "owner"}})}
    owner = {s[0] for s in screens.allowed_screens({"features": FEATS, "user": {"role": "owner"}})}
    assert not (member & set(hidden)) and {"inbox", "settings", "queue"} <= member
    assert {"channels", "console", "evals", "scorecard"} <= owner


def test_inbox_simulators_and_old_links():
    web = Path(__file__).resolve().parent.parent / "web" / "src"
    assert '!me.tenant && <>' in (web / "views" / "Inbox.tsx").read_text(encoding="utf-8")
    app = (web / "App.tsx").read_text(encoding="utf-8")
    assert 'console: ["settings"], evals: ["settings"], migration: ["settings"]' in app   # an old link lands on Settings, never a dead end


def test_member_words_not_developer_words():
    from operator_ai import whitelabel
    for gate in ("no GHL Private Integration token + location id in this tenant's vault", "no Twilio account SID + auth token in this tenant's vault",
                 "no Meta system-user token in this tenant's vault"):
        out = whitelabel.text(gate)
        assert out == "Not connected yet: connect it in Settings → Connections." and "vault" not in out
    assert whitelabel.text("no telegram keys in this tenant's vault").endswith("connect Telegram in Settings → Connections.")
    web = Path(__file__).resolve().parent.parent / "web" / "src"
    inbox = (web / "views" / "Inbox.tsx").read_text(encoding="utf-8"); crm = (web / "views" / "Crm.tsx").read_text(encoding="utf-8")
    assert '"mock"' not in inbox and "simulated delivery" not in inbox and "Mock adapter" not in crm
    assert "Phone line (Twilio)" not in (web / "views" / "VoiceAgent.tsx").read_text(encoding="utf-8")
    assert "tenant_provisioned: \"Workspace created\"" in (web / "views" / "Audit.tsx").read_text(encoding="utf-8")
