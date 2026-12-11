"""t1035u/t1040u (11 Dec): ClickUp list lookup for chat, and "one permission is missing" that never cleared after Reconnect."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from operator_ai import exec_hub as hub, connections, oauth_connect as oc
from operator_ai.areas import clickup as CU

class H:
    def __init__(self, routes): self.routes, self.calls = routes, []
    def req(self, method, url, headers=None, json_body=None, params=None):
        self.calls.append((method, url, params))
        for k, v in self.routes.items():
            if url.endswith(k): return v
        return {}

def test_clickup_lists_walks_spaces_and_folders():
    h = H({"/team": {"teams": [{"id": "9", "name": "Agency"}]}, "/team/9/space": {"spaces": [{"id": "55", "name": "Clients"}]},
           "/space/55/list": {"lists": [{"id": "901", "name": "Onboarding"}]},
           "/space/55/folder": {"folders": [{"name": "Sales", "lists": [{"id": "902", "name": "Leads"}]}]}})
    r = CU.run_lists(h, {}, {"mode": "live", "conn": {"token": "pk_x"}})
    assert r["lists"] == [{"id": "901", "name": "Onboarding", "where": "Clients"}, {"id": "902", "name": "Leads", "where": "Clients / Sales"}]
    assert all(c[0] == "GET" for c in h.calls)

def test_clickup_practice_lists_offline():
    assert CU.practice("GET", "https://api.clickup.com/api/v2/space/9100/list", None)["lists"][0]["id"] == "9200"
    assert CU.practice("POST", "https://api.clickup.com/api/v2/space/9100/list", {"name": "x"}) == {"id": "practice-list"}
    assert "list_lists" in hub.AREAS["clickup"]["ops"] and hub.AREAS["clickup"]["ops"]["list_lists"]["gate"] is None

def _setup(monkeypatch, provider, requested_now, ident):
    monkeypatch.setitem(hub.AREAS, "zz", {"conn": "zz", "ops": {}, "label": "ZZ"})
    monkeypatch.setitem(oc.AREA_PROVIDER, "zz", provider)
    monkeypatch.setattr(oc, "requested_scopes", lambda aid: list(requested_now))
    monkeypatch.setattr(connections, "identity", lambda cid: dict(ident))

def test_discord_bot_scope_not_echoed_is_not_missing(monkeypatch):
    req = ["identify", "guilds", "bot", "applications.commands"]
    _setup(monkeypatch, "discord", req, {"scopes_requested": req, "scopes_granted": ["identify", "guilds"]})
    assert hub.missing_scopes("zz") == []

def test_new_scope_added_after_connect_still_asks_for_reconnect(monkeypatch):
    _setup(monkeypatch, "discord", ["identify", "guilds", "bot", "messages.read"], {"scopes_requested": ["identify", "guilds", "bot"], "scopes_granted": ["identify"]})
    assert hub.missing_scopes("zz") == ["messages.read"]

def test_partial_grant_providers_still_judged_on_echo(monkeypatch):
    s = "https://www.googleapis.com/auth/calendar"
    _setup(monkeypatch, "google", [s], {"scopes_requested": [s], "scopes_granted": ["openid"]})
    assert hub.missing_scopes("zz") == [s]

def test_unknown_grant_blocks_nothing(monkeypatch):
    _setup(monkeypatch, "airtable", ["data.records:read"], {})
    assert hub.missing_scopes("zz") == []

def test_clickup_chat_routes_lists_and_tasks():
    from operator_ai import agent_integrations as AI
    assert AI.intent("clickup", "show me my ClickUp lists")[0] == "list_lists"
    assert AI.intent("clickup", "add a task called \"Call Sam\" in ClickUp")[0] == "create_task"
    assert AI.intent("clickup", "which ClickUp workspaces can you see")[0] == "list_workspaces"
