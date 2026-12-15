"""Phase H (15 Dec 2026): connector reliability, against recorded provider answers (exec_fakes; no network).
  - "Connected" means proven working: a failed first check never shows Connected, and says the one thing that is missing.
  - A revoked / expired login is marked "Needs reconnecting" once (no loop of notices) and the next job is stopped up front.
  - A live write is only "done" after the provider shows it (read-back) and the reply carries the link; a 2xx with no id, or a
    read-back that can't find it, is held as unknown: never reported done, never retried.
  - Rate limits and 5xx are retried and never flip a healthy connection to "reconnect".
  - Discord is not offered while the platform bot token is missing; the CRM sign-in asks for the same tab."""
import json
import pytest
from operator_ai import tenancy, connections, connector_health as ch, connector_states as cs, exec_hub as hub, oauth_connect as oc, threads, db
from operator_ai.areas import community_discord as cd  # noqa: F401
from tests.exec_fakes import net, tenant, OWNER, Resp, _mark_tested  # noqa: F401

GID, CH = "123456789012345678", "223456789012345678"
BOT = "fake-bot-token-for-tests"
PEND = "Here's the plan. Tap Approve and I'll do it. Nothing has been sent or spent yet."


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setattr(oc, "_secret_file", lambda: {})
    monkeypatch.setenv("OPERATOR_DISCORD_BOT_TOKEN", BOT)
    monkeypatch.delenv(ch.FLAG, raising=False); monkeypatch.delenv(hub.CONFIRM_FLAG, raising=False)


def _discord(): return tenant("discord", {"access_token": "dc_user", "guild_id": GID, "guild_name": "Acme"}, live=True, area="community_discord")
def _clickup(): return tenant("clickup", {"token": "cu_tok"}, live=True, area="clickup")

def _msg(a):
    threads.init(); tid = threads.create(OWNER, "t")
    db.x("UPDATE ex_actions SET thread_id=? WHERE id=?", (tid, a["id"]))
    threads.add_message(tid, "assistant", PEND, meta={"events": [{"kind": "card", "card": {"kind": "ex_action", "action": {"id": a["id"]}}}]})
    return tid
def _text(tid): return [m for m in threads.messages(tid) if m["role"] == "assistant"][-1]["text"]


# ------------------------------------------------------------------ health states
def test_saved_but_never_checked_is_not_called_connected(net):
    with tenancy.use(_discord()):
        h = ch.health("discord")
        assert h["state"] == "not_tested" and not h["ok"] and h["fix"]["action"] == "test"
        mv = cs.member_view("discord", connected=True)
        assert mv["label"] != "Connected" and mv["health"] == "not_tested"
        assert hub.area_status("community_discord")["health"]["state"] == "not_tested"


def test_passing_read_only_check_is_connected_and_working(net):
    net.on("GET", f"/api/v10/guilds/{GID}", {"id": GID, "name": "Acme"})
    with tenancy.use(_discord()):
        r = ch.check("discord", "boss")
        assert r["state"] == "working" and r["ok"] and r["fix"] is None and r["test"]["ok"]
        assert connections.badge("discord")["state"] == "connected"
        assert cs.member_view("discord", connected=True) == {"status": "connected", "label": "Connected", "text": "", "health": "working", "fix": None}
    assert [c["method"] for c in net.calls] == ["GET"]   # the check is one read; it never writes


def test_bot_removed_from_server_says_what_is_missing_not_connected(net):
    net.on("GET", f"/api/v10/guilds/{GID}", Resp(404, {"message": "Unknown Guild", "code": 10004}))
    with tenancy.use(_discord()):
        r = ch.check("discord", "boss")
        assert r["state"] in ("needs_setup", "needs_reconnect") and not r["ok"] and r["fix"]["action"] == "reconnect"
        assert cs.member_view("discord", connected=True)["label"] != "Connected"
        assert "Unknown Guild" not in json.dumps(r) and "10004" not in json.dumps(r) and BOT not in json.dumps(r)


@pytest.mark.parametrize("code,body,state", [
    (401, {"err": "Token invalid", "ECODE": "OAUTH_025"}, "needs_reconnect"),
    (403, {"err": "Team not authorized", "ECODE": "OAUTH_027"}, "missing_permission"),
    (429, {"err": "Rate limit reached"}, "provider_problem"),
    (500, {"err": "Internal"}, "provider_problem")])
def test_recorded_provider_answers_map_to_one_state_each(net, code, body, state):
    net.on("GET", "api.clickup.com", Resp(code, body))
    with tenancy.use(_clickup()):
        r = ch.check("clickup", "boss")
        assert r["state"] == state, r
        dump = json.dumps({**r, "badge": connections.badge("clickup")})
        assert "OAUTH_0" not in dump and "cu_tok" not in dump and "Traceback" not in dump


def test_odd_data_shape_never_crashes_the_check(net):
    net.on("GET", "api.clickup.com", ["not", "a", "dict"])
    with tenancy.use(_clickup()):
        r = ch.check("clickup", "boss")
        assert r["state"] in ch.STATES and isinstance(r["text"], str)


def test_switch_off_restores_the_old_behaviour(net, monkeypatch):
    monkeypatch.setenv(ch.FLAG, "0")
    with tenancy.use(_discord()):
        assert ch.health("discord")["state"] == "working" and ch.preflight("community_discord") is None
        assert cs.member_view("discord", connected=True)["label"] == "Connected"


# ------------------------------------------------------------------ revoked token: marked once, the next job is stopped up front
def test_revoked_login_mid_job_marks_needs_reconnecting_once_and_stops_the_next_job(net):
    net.on("POST", "api.clickup.com/api/v2/list/9/task", Resp(401, {"err": "Token invalid", "ECODE": "OAUTH_025"}))
    with tenancy.use(_clickup()):
        _mark_tested("clickup")
        assert ch.health("clickup")["state"] == "working"
        a = hub.propose("clickup", "create_task", {"list_id": "9", "name": "DEMO task"}, OWNER)
        d = hub.decide(a["id"], "approved", OWNER) if a["status"] == "awaiting" else a
        assert d["status"] == "failed"
        assert ch.health("clickup")["state"] == "needs_reconnect"
        assert connections.badge("clickup")["state"] == "reconnect"
        n1 = len(connections.notices("clickup"))
        assert n1 == 1
        net.on("GET", "api.clickup.com/api/v2/user", Resp(401, {"err": "Token invalid", "ECODE": "OAUTH_025"}))
        calls = len(net.calls)
        b = hub.propose("clickup", "create_task", {"list_id": "9", "name": "DEMO task two"}, OWNER)
        assert b["status"] == "failed" and b["error"]["kind"] == "reconnect" and "Reconnect" in b["error"]["fix"]
        assert "nothing ran" in b["error"]["message"]
        assert [c["method"] for c in net.calls[calls:]] == ["GET"]                            # one fresh read-only check, then told up front; no write
        c3 = hub.propose("clickup", "create_task", {"list_id": "9", "name": "DEMO task three"}, OWNER)
        assert c3["status"] == "failed" and len(net.calls) == calls + 1                       # asked again within a minute: no second check
        assert ch.note_failure("clickup", "auth", 401) == "needs_reconnect" and len(connections.notices("clickup")) == n1   # never a loop


def test_busy_provider_does_not_flip_a_healthy_connection(net):
    net.on("POST", "api.clickup.com/api/v2/list/9/task", Resp(429, {"err": "Rate limit"}))
    with tenancy.use(_clickup()):
        _mark_tested("clickup")
        a = hub.propose("clickup", "create_task", {"list_id": "9", "name": "DEMO task"}, OWNER)
        d = hub.decide(a["id"], "approved", OWNER) if a["status"] == "awaiting" else a
        assert d["status"] in ("failed", "unknown")
        assert len([c for c in net.calls if c["method"] == "POST"]) == 4          # retried with backoff
        assert ch.health("clickup")["state"] == "working" and ch.preflight("clickup") is None


def test_login_that_works_again_is_not_left_blocked(net):
    with tenancy.use(_clickup()):
        _mark_tested("clickup")
        assert ch.note_failure("clickup", "auth", 401) == "needs_reconnect"
        net.on("GET", "api.clickup.com/api/v2/user", {"user": {"id": 1, "username": "demo"}})
        assert ch.preflight("clickup") is None and ch.health("clickup")["state"] == "working"


# ------------------------------------------------------------------ never "done" without the provider's confirmation
def test_discord_post_is_read_back_and_the_reply_carries_the_link(net):
    net.on("GET", f"/api/v10/channels/{CH}/messages/333", {"id": "333", "channel_id": CH})
    net.on("GET", f"/api/v10/channels/{CH}", {"id": CH, "guild_id": GID})
    net.on("POST", f"/api/v10/channels/{CH}/messages", {"id": "333"})
    with tenancy.use(_discord()):
        _mark_tested("discord")
        a = hub.propose("community_discord", "post_message", {"channel_id": CH, "content": "DEMO test"}, OWNER); tid = _msg(a)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
        link = f"https://discord.com/channels/{GID}/{CH}/333"
        assert d["status"] == "done" and d["result"]["confirmed"] is True and d["result"]["link"] == link
        t = _text(tid)
        assert "Approved and done. I checked Discord and it's there" in t and link in t and "Tap Approve" not in t
    assert len([c for c in net.calls if c["method"] == "POST"]) == 1 and BOT not in json.dumps(d)


def test_provider_says_ok_but_gives_no_id_is_never_reported_done(net):
    net.on("GET", f"/api/v10/channels/{CH}", {"id": CH, "guild_id": GID})
    net.on("POST", f"/api/v10/channels/{CH}/messages", {})
    with tenancy.use(_discord()):
        _mark_tested("discord")
        a = hub.propose("community_discord", "post_message", {"channel_id": CH, "content": "DEMO test"}, OWNER); tid = _msg(a)
        d = hub.decide(a["id"], "approved", OWNER)
        assert d["status"] == "unknown"
        t = _text(tid)
        assert "Approved and done" not in t and "unknown whether" in t and "not retried" in t
    assert len([c for c in net.calls if c["method"] == "POST"]) == 1


def test_read_back_that_cannot_find_it_holds_the_action(net):
    net.on("GET", "api.clickup.com/api/v2/task/abc", Resp(404, {"err": "Task not found", "ECODE": "ITEM_013"}))
    net.on("POST", "api.clickup.com/api/v2/list/9/task", {"id": "abc", "url": "https://app.clickup.com/t/abc"})
    with tenancy.use(_clickup()):
        _mark_tested("clickup")
        a = hub.propose("clickup", "create_task", {"list_id": "9", "name": "DEMO task"}, OWNER)
        d = hub.decide(a["id"], "approved", OWNER) if a["status"] == "awaiting" else a
        assert d["status"] == "unknown" and "wasn't found" in d["error"]["message"]
    assert len([c for c in net.calls if c["method"] == "POST"]) == 1


def test_clickup_task_confirmed_with_link(net):
    net.on("GET", "api.clickup.com/api/v2/task/abc", {"id": "abc", "url": "https://app.clickup.com/t/abc"})
    net.on("POST", "api.clickup.com/api/v2/list/9/task", {"id": "abc", "url": "https://app.clickup.com/t/abc"})
    with tenancy.use(_clickup()):
        _mark_tested("clickup")
        a = hub.propose("clickup", "create_task", {"list_id": "9", "name": "DEMO task"}, OWNER)
        d = hub.decide(a["id"], "approved", OWNER) if a["status"] == "awaiting" else a
        assert d["status"] == "done" and d["result"]["confirmed"] is True and d["result"]["link"] == "https://app.clickup.com/t/abc"


def test_practice_mode_wording_is_unchanged(net):
    with tenancy.use(tenant()):
        a = hub.propose("community_discord", "post_message", {"channel_id": CH, "content": "DEMO"}, OWNER); tid = _msg(a)
        hub.decide(a["id"], "approved", OWNER)
        assert _text(tid) == "Here's the plan. Approved and done."


# ------------------------------------------------------------------ scheduled check, owner view, capability map
def test_sweep_rechecks_stale_connections_and_leaves_fresh_ones(net, monkeypatch):
    net.on("GET", f"/api/v10/guilds/{GID}", {"id": GID, "name": "Acme"})
    with tenancy.use(_discord()):
        assert ch.sweep() == 0                                   # on its own it never runs from a test or a local run
        assert ch.sweep(force=True) == 1 and ch.health("discord")["state"] == "working"
        n = len(net.calls)
        assert ch.sweep(force=True) == 0 and len(net.calls) == n  # fresh: not re-tested
        import time as _t
        assert ch.sweep(_t.time() + ch.RECHECK_S + 5, force=True) == 1


def test_owner_overview_lists_states_and_never_values(net):
    with tenancy.use(_discord()):
        rows = ch.overview()
        assert rows and rows[0]["id"] == "discord" and rows[0]["state"] == "not_tested"
        assert "dc_user" not in json.dumps(rows) and BOT not in json.dumps(rows)


def test_capability_map_comes_from_the_op_table():
    cap = ch.capabilities("community_discord")["community_discord"]
    assert [o["op"] for o in cap["reads"]] == ["list_channels"]
    assert {o["op"] for o in cap["writes"]} == {"post_message", "create_text_channel"}


# ------------------------------------------------------------------ connect: nothing half-working is offered; no pop-up
def test_discord_is_not_offered_while_the_platform_bot_token_is_missing(monkeypatch):
    monkeypatch.setenv("OPERATOR_DISCORD_CLIENT_ID", "id"); monkeypatch.setenv("OPERATOR_DISCORD_CLIENT_SECRET", "sec")
    assert oc.missing("discord") == []
    monkeypatch.delenv("OPERATOR_DISCORD_BOT_TOKEN")
    assert oc.missing("discord") == ["OPERATOR_DISCORD_BOT_TOKEN"]
    with tenancy.use(tenant()):
        with pytest.raises(oc.SetupNeeded): oc.start("discord", "community_discord", OWNER)


def test_crm_sign_in_asks_the_provider_for_the_same_tab(monkeypatch):
    monkeypatch.setenv("OPERATOR_GHL_CLIENT_ID", "id"); monkeypatch.setenv("OPERATOR_GHL_CLIENT_SECRET", "sec")
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://mbangai.com")
    with tenancy.use(tenant()):
        url = oc.start("leadconnector", "ghl_full", OWNER)
    assert "loginWindowOpenMode=self" in url and url.startswith("https://marketplace.gohighlevel.com/")


def test_no_connect_path_opens_a_new_window():
    import pathlib, re
    src = pathlib.Path(__file__).resolve().parents[1] / "web" / "src"
    bad = []
    for f in list(src.rglob("*.tsx")) + list(src.rglob("*.ts")):
        t = f.read_text(encoding="utf-8", errors="ignore")
        if re.search(r"window\.open\s*\(", t) and re.search(r"oauth|/connect", t, re.I): bad.append(f.name)
    assert not bad, f"a connect flow opens a new window (blocked on iPhone Safari): {bad}"
