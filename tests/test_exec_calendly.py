"""Calendly: token-based reads (event types + links) and single-use links; nothing is sent; chat routing stays narrow."""
import json
from operator_ai import tenancy, exec_hub as hub
from tests.exec_fakes import net, tenant, OWNER, Resp  # noqa: F401

ME = {"resource": {"uri": "https://api.calendly.com/users/U1", "name": "Boss", "scheduling_url": "https://calendly.com/boss"}}
TYPES = {"collection": [{"name": "Strategy Call", "duration": 30, "active": True, "uri": "https://api.calendly.com/event_types/E1", "scheduling_url": "https://calendly.com/boss/strategy"},
                        {"name": "Discovery Call", "duration": 15, "active": True, "uri": "https://api.calendly.com/event_types/E2", "scheduling_url": "https://calendly.com/boss/discovery"}]}
def _t(): return tenant("calendly", {"token": "cal_secret"}, live=True, area="calendly")

def test_event_types_live_shape(net):
    net.on("GET", "/users/me", ME); net.on("GET", "/event_types", TYPES)
    with tenancy.use(_t()): a = hub.propose("calendly", "event_types", {}, OWNER)
    assert a["status"] == "done" and [r["name"] for r in a["result"]["rows"]] == ["Strategy Call", "Discovery Call"]
    et = [c for c in net.calls if "/event_types" in c["url"]][0]
    assert et["params"]["user"] == "https://api.calendly.com/users/U1" and et["params"]["active"] == "true" and et["headers"]["Authorization"] == "Bearer cal_secret"
    assert "cal_secret" not in json.dumps(a)

def test_link_matches_event_and_single_use(net):
    net.on("GET", "/users/me", ME); net.on("GET", "/event_types", TYPES)
    net.on("POST", "/scheduling_links", {"resource": {"booking_url": "https://calendly.com/d/abc-123"}})
    with tenancy.use(_t()):
        a = hub.propose("calendly", "link", {"event": "strategy session"}, OWNER)
        assert a["status"] == "done" and a["result"]["link"] == "https://calendly.com/boss/strategy" and not net.urls("POST")
        b = hub.propose("calendly", "link", {"event": "discovery", "single_use": True}, OWNER)
    assert b["result"]["link"] == "https://calendly.com/d/abc-123" and b["result"]["single_use"]
    sl = [c for c in net.calls if c["url"].endswith("/scheduling_links")][0]
    assert sl["json"] == {"max_event_count": 1, "owner": "https://api.calendly.com/event_types/E2", "owner_type": "EventType"}

def test_unknown_event_and_bad_token(net):
    net.on("GET", "/users/me", ME); net.on("GET", "/event_types", TYPES)
    with tenancy.use(_t()): a = hub.propose("calendly", "link", {"event": "yoga retreat"}, OWNER)
    assert a["status"] == "failed" and "Strategy Call" in a["error"]["fix"]
    net.routes.clear(); net.on("GET", "/users/me", Resp(401, {"title": "Unauthenticated", "message": "The access token is invalid"}))
    with tenancy.use(_t()): b = hub.propose("calendly", "event_types", {}, OWNER)
    assert b["status"] == "failed" and "cal_secret" not in json.dumps(b)

def test_chat_routes_and_practice(net):
    from operator_ai import agent_plus as AP, agent_exec as X
    from tests.test_agent_exec import T
    tool = lambda s: (AP.fast_plan(s, 1, OWNER) or [{"calls": [{"tool": None}]}])[0]["calls"][0]["tool"]
    assert tool("show my calendly links") == "calendly_links"
    assert tool("give me a one-time calendly link for my strategy call") == "calendly_link"
    assert tool("what's my calendly link for discovery calls") == "calendly_link"
    assert tool("review this DM: hey, grab a time here https://calendly.com/me/30min") not in ("calendly_link", "calendly_links")
    assert tool("connect calendly") not in ("calendly_link", "calendly_links")
    t = tenant()
    with tenancy.use(t):
        tn = T("give me a one-time calendly link for my strategy call"); X.TOOLS["calendly_link"](tn, 1, {}, OWNER)
        s = " ".join(tn.said); assert "practice-single-use" in s and "haven't sent it" in s and "PRACTICE" in s
        tn = T("show my calendly links"); X.TOOLS["calendly_links"](tn, 1, {}, OWNER)
        assert len(tn.cards("ex_table")[-1]["rows"]) == 3
