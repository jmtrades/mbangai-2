"""Master d3 / addendum c87a9f85: a linked member's own question on a live channel gets the coach's reply straight away (no queue row,
audited); an unlinked chat is told to link first; a group / non-member message stays a draft; the kill switch OFF delivers nothing.
Members get their own #/channels page. Fake transport only: no Telegram / Twilio / Slack call."""
import itertools
import pathlib

import pytest

from operator_ai import auth, channels, channels_ext, db

ROOT = pathlib.Path(__file__).resolve().parents[1]
_ids = itertools.count(880000)


@pytest.fixture()
def ch(monkeypatch):
    from tests.test_v2 import client
    client("owner")
    channels.init()
    sent = []
    monkeypatch.setattr(channels_ext, "_send", lambda c, to, body, tenant: sent.append((c, to, body)) or "msg-1")
    return sent


def _upd(frm, text, chat_type="private", chat_id=None):
    return {"update_id": next(_ids), "message": {"text": text, "from": {"id": frm}, "chat": {"id": chat_id or frm, "type": chat_type}}}


def _link(frm):
    name = f"d3_member_{frm}"
    if not db.q("SELECT id FROM users WHERE username=?", (name,), one=True): auth.create_user(name, "student", "D3 Member", pw="x" * 12, demo=False)
    code = channels.link_code(name, "test")
    r = channels.handle_update(_upd(frm, f"/start {code}"))
    assert r["action"] == "linked"
    return name


def _queued(mid):
    return db.q("SELECT queue_id FROM channel_messages WHERE id=?", (mid,), one=True)["queue_id"]


def test_linked_member_question_is_delivered_with_no_queue_row(ch, monkeypatch):
    frm = next(_ids); name = _link(frm)
    monkeypatch.setattr(channels_ext, "live_state", lambda c: {"live": True, "reasons": []})
    r = channels.handle_update(_upd(frm, "/help"))
    assert r["reply"]["status"] == "delivered_live" and r["reply"]["queue_id"] is None and _queued(r["reply"]["message_id"]) is None
    assert ch and ch[-1][0] == "telegram" and ch[-1][1] == str(frm)
    assert db.q("SELECT 1 FROM audit WHERE action='telegram_self_reply_delivered' AND target=?", (f"channel_message:{r['reply']['message_id']}",), one=True)


def test_unlinked_chat_is_told_to_link_first(ch, monkeypatch):
    monkeypatch.setattr(channels_ext, "live_state", lambda c: {"live": True, "reasons": []})
    r = channels.handle_update(_upd(next(_ids), "/help"))
    assert r["action"] == "unlinked" and "link code" in r["reply"]["text"] and r["reply"]["status"] == "pending_approval" and not ch


def test_group_message_stays_a_draft(ch, monkeypatch):
    frm = next(_ids); _link(frm)
    monkeypatch.setattr(channels_ext, "live_state", lambda c: {"live": True, "reasons": []})
    r = channels.handle_update(_upd(frm, "/help", chat_type="group", chat_id=-next(_ids)))
    assert r["reply"]["status"] == "pending_approval" and r["reply"]["queue_id"] and not ch


def test_kill_switch_off_delivers_nothing(ch, monkeypatch):
    frm = next(_ids); _link(frm)
    monkeypatch.setattr(channels_ext, "live_state", lambda c: {"live": False, "reasons": ["owner switch live_telegram_enabled is OFF"]})
    r = channels.handle_update(_upd(frm, "/help"))
    assert r["reply"]["status"] == "pending_approval" and r["reply"]["queue_id"] and not ch


def test_member_has_a_channels_page_and_the_owner_screen_is_not_a_simulator_label():
    app = (ROOT / "web" / "src" / "App.tsx").read_text(encoding="utf-8")
    assert '{ key: "my-channels", label: "Channels", feature: "chat"' in app and 'channels: ["channels", "my-channels", "settings"]' in app
    assert "Channels (simulator)" not in app
    v = (ROOT / "web" / "src" / "views" / "MyChannels.tsx").read_text(encoding="utf-8")
    assert "/api/channels/status" in v and "/link`" in v and "Add key" not in v
