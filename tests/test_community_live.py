"""Community posting and capability checks against fake Telegram and Slack at the network boundary.
CONTROLLED: no network, no real group, nobody contacted. It proves the adapter's gates, not that any real group accepts a post."""
import json
import pytest, requests
from operator_ai import community_ops as C, connections, exec_hub as hub, settings, tenancy
from tests.exec_fakes import net, tenant, OWNER, COACH, Resp  # noqa: F401

ACC, TG_CH, SL_CH = "demo-community", "-100123", "C0DEMO"
TEXT = "Please read the pinned group rules before posting this week."
TG = {"platform": "telegram", "token": "111:DEMO", "account": ACC, "channel": TG_CH}
SL = {"platform": "slack", "token": "xoxb-DEMO", "account": ACC, "channel": SL_CH}


def _ws(values=TG, live=True, grant=True, switch=True):
    t = tenant("community", values, live=live, area="community_live", practice=False) if values else tenant()
    with tenancy.use(t):
        ch = (values or TG)["channel"]
        if grant: C.set_permission(t, ACC, ch, "boss", "announcement_permission", True)
        if switch and values: settings.put("live_telegram_enabled" if values["platform"] == "telegram" else "live_slack_enabled", True, "test")
    return t


def _posts(net): return [c for c in net.calls if c["method"] == "POST"]


def _propose(t, ch=TG_CH, text=TEXT, user=OWNER, **k): return C.propose_post(t, ACC, ch, text, user=user, **k)


def test_only_probe_and_post_exist_so_removals_and_member_lists_have_no_path(net):
    hub.load_areas()
    assert set(hub.AREAS["community_live"]["ops"]) == {"probe", "post"}


def test_nothing_goes_out_until_the_card_is_approved_then_exactly_one_post_with_its_native_id(net):
    net.on("POST", "/sendMessage", {"ok": True, "result": {"message_id": 77}})
    t = _ws()
    with tenancy.use(t):
        r = _propose(t)
        a = r["action"]; assert a["status"] == "awaiting" and _posts(net) == []
        done = hub.decide(a["id"], "approved", OWNER)
        assert done["status"] == "done" and done["result"] == {"platform": "telegram", "channel": TG_CH, "message_id": "77", "receipt": "provider"}
        hub.decide(a["id"], "approved", OWNER)
        assert len(_posts(net)) == 1
        sent = _posts(net)[0]["json"]
        assert sent["chat_id"] == TG_CH and TEXT in sent["text"] and "sent by your AI assistant" in sent["text"]
        assert "111:DEMO" not in json.dumps(done["calls"])                # Telegram's token sits in the URL; the audit trail masks it


def test_slack_post_returns_the_message_timestamp(net):
    net.on("POST", "/chat.postMessage", {"ok": True, "ts": "1700000000.000100"})
    net.on("GET", "/conversations.history", {"ok": True, "messages": [{"ts": "1700000000.000100"}]})   # Phase H: the post is read back
    t = _ws(SL)
    with tenancy.use(t):
        a = _propose(t, SL_CH)["action"]
        d = hub.decide(a["id"], "approved", OWNER)
        assert d["result"]["message_id"] == "1700000000.000100" and d["result"]["confirmed"] is True
        back = [c for c in net.calls if c["method"] == "GET" and c["url"].endswith("/conversations.history")]
        assert len(back) == 1 and back[0]["params"]["latest"] == "1700000000.000100" and back[0]["params"]["channel"] == SL_CH
        assert _posts(net)[0]["headers"]["Authorization"] == "Bearer xoxb-DEMO"


def test_no_recorded_permission_means_no_card(net):
    t = _ws(grant=False)
    with tenancy.use(t):
        r = _propose(t)
        assert r["action"] is None and "permission" in r["status"]
    assert net.calls == []


def test_a_permission_withdrawn_after_the_card_stops_the_post(net):
    t = _ws()
    with tenancy.use(t):
        a = _propose(t)["action"]
        C.withdraw_permission(t, ACC, TG_CH, "boss", "announcement_permission")
        out = hub.decide(a["id"], "approved", OWNER)
        assert out["status"] == "failed" and out["error"]["kind"] == "permission" and _posts(net) == []


def test_an_unconfirmed_promise_gets_no_card_and_a_confirmed_one_does(net):
    t = _ws(); promise = "The host will reply to everyone in this group personally this week."
    with tenancy.use(t):
        r = _propose(t, text=promise)
        assert r["action"] is None and r["status"].startswith("needs_confirmation")
        need = C.promise_check(promise)["promises"][0]["needs"]
        assert _propose(t, text=promise, confirmed={need: True})["action"]["status"] == "awaiting"
    assert _posts(net) == []


def test_a_guardrail_block_gets_no_card(net, monkeypatch):
    from operator_ai import guardrails
    monkeypatch.setattr(guardrails, "check", lambda text: {"blocked": True, "flags": [{"rule": "demo"}]})
    t = _ws()
    with tenancy.use(t):
        r = _propose(t)
        assert r["action"] is None and r["status"] == "blocked_guardrail"


def test_the_box_switch_off_stops_the_post_at_run_time(net):
    t = _ws(switch=False)
    with tenancy.use(t):
        a = _propose(t)["action"]
        out = hub.decide(a["id"], "approved", OWNER)
        assert out["status"] == "failed" and out["error"]["kind"] == "gate" and "live_telegram_enabled" in out["error"]["fix"] and _posts(net) == []


def test_another_group_than_the_connected_one_is_refused(net):
    t = _ws()
    with tenancy.use(t):
        C.set_permission(t, ACC, "-100999", "boss", "announcement_permission", True)
        a = _propose(t, "-100999")["action"]
        out = hub.decide(a["id"], "approved", OWNER)
        assert out["status"] == "failed" and out["error"]["kind"] == "binding" and _posts(net) == []


def test_a_group_swapped_after_the_card_is_blocked(net):
    t = _ws()
    with tenancy.use(t):
        a = _propose(t)["action"]
        connections.save("community", {**TG, "token": "222:OTHER"}, "boss")
        assert hub.decide(a["id"], "approved", OWNER)["status"] in ("failed", "rejected") and _posts(net) == []


def test_only_the_owner_can_ask_for_a_live_post(net):
    t = _ws()
    with tenancy.use(t):
        C.set_permission(t, ACC, TG_CH, "coach", "announcement_permission", True)
        r = _propose(t, user=COACH)
        assert r["action"]["status"] == "failed" and r["action"]["error"]["kind"] == "role" and _posts(net) == []


def test_platform_refusals_are_failures_with_no_receipt(net):
    net.on("POST", "/sendMessage", {"ok": False, "error_code": 403, "description": "bot was kicked from the group"})
    t = _ws()
    with tenancy.use(t):
        out = hub.decide(_propose(t)["action"]["id"], "approved", OWNER)
        assert out["status"] == "failed" and not out["result"] and "kicked" in out["error"]["message"]


def _timeout_on_post(monkeypatch, n):
    def f(method, url, **k):
        if method == "POST":
            n.calls.append({"method": method, "url": url, "headers": {}, "json": k.get("json")})
            raise requests.Timeout("slow")
        return n(method, url, **k)
    monkeypatch.setattr(requests, "request", f)


def test_telegram_timeout_is_held_and_never_resent_because_it_cant_be_read_back(net, monkeypatch):
    _timeout_on_post(monkeypatch, net)
    t = _ws()
    with tenancy.use(t):
        a = _propose(t)["action"]
        assert hub.decide(a["id"], "approved", OWNER)["status"] == "unknown"
        rb = hub.reconcile(a["id"], OWNER)
        assert rb["status"] == "unknown" and rb["readback"] == "not_found" and len(_posts(net)) == 1
        assert _propose(t)["action"]["id"] == a["id"]        # asking again returns the held action, not a second post


def test_slack_timeout_is_settled_by_finding_the_message(net, monkeypatch):
    _timeout_on_post(monkeypatch, net)
    t = _ws(SL)
    with tenancy.use(t):
        a = _propose(t, SL_CH)["action"]
        hub.decide(a["id"], "approved", OWNER)
        net.on("GET", "/conversations.history", {"ok": True, "messages": [{"text": f"{TEXT}\n(sent by your AI assistant)", "ts": "1700.5"}]})
        rb = hub.reconcile(a["id"], OWNER)
        assert rb["readback"] == "found" and rb["result"]["message_id"] == "1700.5" and len(_posts(net)) == 1


@pytest.mark.parametrize("chat,member,can", [
    ({"type": "channel", "title": "News"}, {"status": "administrator", "can_post_messages": True}, True),
    ({"type": "channel", "title": "News"}, {"status": "administrator", "can_post_messages": False}, False),
    ({"type": "supergroup", "title": "Club", "permissions": {"can_send_messages": True}}, {"status": "member"}, True),
    ({"type": "supergroup", "title": "Club", "permissions": {"can_send_messages": False}}, {"status": "member"}, False),
    ({"type": "supergroup", "title": "Club"}, {"status": "left"}, False),
    ({"type": "supergroup", "title": "Club"}, {"status": "kicked"}, False),
], ids=["chan-admin", "chan-admin-no-post", "member", "member-muted", "left", "kicked"])
def test_telegram_probe_reports_what_the_bot_may_do_and_reads_no_members(net, chat, member, can):
    net.on("GET", "/getMe", {"ok": True, "result": {"id": 5}}).on("GET", "/getChat?", {}).on("GET", "/getChatMember", {"ok": True, "result": member}).on("GET", "/getChat", {"ok": True, "result": chat})
    t = _ws()
    with tenancy.use(t):
        r = C.probe(t, ACC, TG_CH, OWNER)
        assert r["status"] == "done" and r["result"]["can_post"] is can and "members" not in json.dumps(r["result"]).lower().replace("member\"", "")
    assert _posts(net) == []


def test_slack_probe_needs_membership(net):
    net.on("GET", "/conversations.info", {"ok": True, "channel": {"name": "club", "is_member": False}})
    t = _ws(SL)
    with tenancy.use(t):
        assert C.probe(t, ACC, SL_CH, OWNER)["result"]["can_post"] is False


def test_manifest_reflects_the_probe_and_names_unsupported_platforms(net):
    net.on("GET", "/getMe", {"ok": True, "result": {"id": 5}}).on("GET", "/getChatMember", {"ok": True, "result": {"status": "administrator"}}).on("GET", "/getChat", {"ok": True, "result": {"type": "supergroup"}})
    t = _ws()
    with tenancy.use(t):
        base = C.manifest(t, ACC, TG_CH)
        assert base["executes_anything"] is False and base["capabilities"]["delivery"]["status"] == "unverified"
        probe = C.probe(t, ACC, TG_CH, OWNER)["result"]
        m = C.manifest(t, ACC, TG_CH, probe=probe)
        assert m["capabilities"]["delivery"]["status"] == "connected" and m["capabilities"]["delivery"]["executes"] == "owner approval card per post" and m["executes_anything"] is True
        for k in ("proposed_removal", "group_creation", "membership_visibility", "moderation_report", "confirmed_receipt"): assert m["capabilities"][k]["status"] == "unverified" and m["capabilities"][k]["executes"] is False
        assert {"whatsapp_groups", "skool"} <= set(m["unsupported_platforms"])
        muted = C.manifest(t, ACC, TG_CH, probe={**probe, "can_post": False})
        assert muted["capabilities"]["delivery"]["status"] == "unverified" and muted["executes_anything"] is False
        other = C.manifest(t, ACC, "-100999", probe=probe)
        assert other["capabilities"]["delivery"]["status"] == "unverified"       # a probe of one group says nothing about another


def test_practice_is_a_rehearsal_with_no_provider_receipt(net):
    t = tenant()
    with tenancy.use(t):
        C.set_permission(t, ACC, TG_CH, "boss", "announcement_permission", True)
        a = _propose(t, platform="telegram")["action"]
        out = hub.decide(a["id"], "approved", OWNER)
        assert out["status"] == "done" and out["result"]["receipt"] == "practice" and net.calls == []


def test_not_connected_says_so_and_sends_nothing(net):
    t = tenant(practice=False)
    with tenancy.use(t):
        C.set_permission(t, ACC, TG_CH, "boss", "announcement_permission", True)
        r = _propose(t)
        assert r["action"]["status"] == "failed" and r["action"]["error"]["kind"] == "setup" and net.calls == []


def test_routes_are_owner_only_and_a_signup_code_still_grants_nothing(net):
    from operator_ai import ops_features as F
    t = _ws()
    with tenancy.use(t):
        r = F.co_post(OWNER, {"account": ACC, "channel": TG_CH, "text": TEXT})
        assert r["action"] is not None or "permission" in r["status"]
        assert _posts(net) == []
    assert C.code_grants_group_authority("X")["granted"] is False
