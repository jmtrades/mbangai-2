"""Connector lifecycle with real workspaces and simulated provider replies. No live writes."""
from concurrent.futures import ThreadPoolExecutor
import time

import pytest

from operator_ai import connections as cards, connector_health as health, oauth_connect as oauth, tenancy
from tests.exec_fakes import tenant


@pytest.mark.parametrize("replace", [True, False])
def test_late_read_cannot_verify_a_replacement_or_restore_a_removed_connection(monkeypatch, replace):
    with tenancy.use(tenant("calendly", {"token": "first"})):
        original = cards.generation("calendly")

        def slow_check(_):
            cards.clear("calendly", "test")
            if replace:
                cards.save("calendly", {"token": "replacement"}, "test")
            return True, "Checked the old account"

        monkeypatch.setitem(cards.CONN["calendly"], "test", slow_check)
        result = cards.test("calendly", "test")
        assert not result["ok"] and "changed" in result["message"]
        health.note_failure("calendly", code=401, expected_gen=original)
        assert cards.last_test("calendly") is None
        assert health.health("calendly")["state"] == ("not_tested" if replace else "not_connected")


@pytest.mark.parametrize("denied", [False, True])
def test_late_refresh_cannot_replace_or_revoke_new_connection(monkeypatch, denied):
    with tenancy.use(tenant("calendly", {"token": "first"})):
        oauth._meta("calendly", provider="calendly", expires_at=time.time(), refresh_token="fixture")
        monkeypatch.setattr(oauth, "creds", lambda _: ("test", "test"))

        def change(*args, **kwargs):
            cards.clear("calendly", "test")
            cards.save("calendly", {"token": "replacement"}, "test")
            if denied:
                raise oauth.OAuthError("Old account", code="invalid_grant")
            return dict(access_token="old-response", expires_in=3600)

        monkeypatch.setattr(oauth, "_post", change)
        with pytest.raises(oauth.OAuthError, match="changed"):
            oauth.live_values("calendly", cards.generation("calendly"))
        assert cards.get("calendly", "token") == "replacement"
        assert not cards.notices("calendly") and not oauth.oauth_meta("calendly")
        assert not cards._flag("calendly")


def test_concurrent_writes_in_one_workspace_preserve_all_updates():
    tid = tenant()

    def add(index):
        with tenancy.use(tid):
            cards.add_notice("calendly", "test", str(index))

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(add, range(16)))
    with tenancy.use(tid):
        assert {n["text"] for n in cards.notices("calendly")} == {str(i) for i in range(16)}


def test_chat_does_not_carry_a_pending_question_to_another_client_or_grant():
    from operator_ai import agent_integrations as agent, member_context
    from tests.exec_fakes import OWNER
    with tenancy.use(tenant("notion", {"token": "first"})):
        agent.ask_set(41, "notion", "Create a page", "title")
        token = member_context.FOR_CLIENT.set("another-client")
        try:
            assert agent.followup("Sales", 41, OWNER) is None
        finally:
            member_context.FOR_CLIENT.reset(token)
        agent.ask_set(42, "notion", "Create a page", "title")
        cards.save("notion", {"token": "replacement"}, "test")
        assert agent.followup("Sales", 42, OWNER) is None


def test_weekly_read_drops_old_figures_after_disconnect_or_account_change(monkeypatch):
    from operator_ai import agent_integrations as agent
    with tenancy.use(tenant("whop", {"token": "first", "company_id": "demo"})):
        agent._weekly_store([dict(area="whop", line="Seven members")])
        assert agent.weekly_lines(fresh=False)
        cards.save("whop", {"token": "replacement"}, "test")
        assert not agent.weekly_lines(fresh=False)
        monkeypatch.setattr(agent, "chat_areas", lambda: ["whop"])
        monkeypatch.setattr(agent.hub, "mode", lambda area: "live" if area == "whop" else "setup")

        def read(*args):
            cards.clear("whop", "test")
            return dict(status="done", result={"memberships": [{"status": "active"}]})

        monkeypatch.setattr(agent.hub, "propose", read)
        assert not agent.weekly_lines()
        assert not agent.weekly_lines(fresh=False)


@pytest.mark.parametrize("token", [None, 42, "   ", "@platform:INVALID"])
def test_malformed_provider_reply_does_not_replace_working_values(monkeypatch, token):
    with tenancy.use(tenant("calendly", {"token": "first"})):
        oauth._meta("calendly", provider="calendly", expires_at=time.time(), refresh_token="fixture")
        monkeypatch.setattr(oauth, "creds", lambda _: ("test", "test"))
        monkeypatch.setattr(oauth, "_post", lambda *a, **kw: dict(access_token=token))
        assert oauth.fresh("calendly", cards.get("calendly"))["token"] == "first"
        assert cards.get("calendly", "token") == "first"
        assert oauth.oauth_meta("calendly")["refresh_fail_n"] == 1


def test_weekly_cache_stays_with_selected_client():
    from operator_ai import agent_integrations as agent, member_context as mc
    with tenancy.use(tenant("whop", {"token": "first", "company_id": "demo"})):
        agent._weekly_store([dict(area="whop", line="Agency total")])
        tag = mc.FOR_CLIENT.set("studio")
        try:
            assert agent.weekly_lines(fresh=False) == []
            agent._weekly_store([dict(area="whop", line="Studio total")])
            assert agent.weekly_lines(fresh=False)[0]["line"] == "Studio total"
        finally:
            mc.FOR_CLIENT.reset(tag)
        assert agent.weekly_lines(fresh=False)[0]["line"] == "Agency total"
