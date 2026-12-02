"""K-8 (round on 0811935b): every integration card is reachable from chat. A message naming Notion, Pipedrive, Mailchimp, Square,
Airtable or the Outlook calendar gets THAT area's action or Connect card (never Stripe's, never the Email card, never "I can't").
Writes wait for the owner's tap; nothing leaves the box in these tests except the fake provider reads the stand-in answers."""
import datetime as dt, json, re
import pytest
from operator_ai import tenancy, connections, exec_hub as hub, llm
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401
from tests.test_agent_exec import T as _T

class T(_T):
    def question(self, text, opts=None): self.events.append({"t": "question", "text": text}); self.said.append(text)

@pytest.fixture(autouse=True)
def nollm(monkeypatch): monkeypatch.setattr(llm, "available", lambda: False)

def _route(s, user=OWNER):
    from operator_ai import agent_plus as AP
    r = AP.fast_plan(s, 1, user)
    return (r[0]["calls"][0] if r and r[0].get("calls") else {}) if r else {}

PROBES = [  # Junior's real-model probes on 0811935b, plus Airtable and the Microsoft 365 calendar
    ("Add a page called 'MBANG-TEST plan' to my Notion", "notion"),
    ("Create a deal 'MBANG-TEST deal' in my Pipedrive", "pipedrive"),
    ("Add test+9@example.invalid to my Mailchimp list", "mailchimp"),
    ("Make a £50 Square payment link", "square_pay"),
    ("Add a row called 'MBANG-TEST lead' to table Leads in my Airtable", "airtable"),
    ("What's on my Outlook calendar tomorrow?", "microsoft_calendar"),
]

@pytest.mark.parametrize("text,aid", PROBES)
def test_k8_routes_to_that_exact_area(text, aid):
    c = _route(text)
    assert c.get("tool") == "area_do" and c.get("area") == aid, (text, c)

@pytest.mark.parametrize("text,aid", PROBES)
def test_k8_not_connected_shows_that_areas_connect_card(net, text, aid):
    from operator_ai import agent_exec as X
    t = tenant(practice=False)
    with tenancy.use(t):
        hub.load_areas()
        ts = T(text); r = X.TOOLS["area_do"](ts, 1, {"area": aid}, OWNER)
    cards = ts.cards("ex_connect")
    assert r["status"] == "setup" and cards and cards[0]["area"]["id"] == aid
    assert "isn't connected" in ts.said[-1] and "Connect" in ts.said[-1] and not re.search(r"\bI can(?:'|no)t\b", ts.said[-1])
    assert net.calls == []

def _conn(cid):
    v = {f["id"]: ("https://example.invalid" if "url" in f["id"] else "MBANGTEST" + f["id"]) for f in connections.CONN[cid]["fields"] if f.get("required", True)}
    if cid == "mailchimp": v["dc"] = "us1"
    return v

def _live(cid, area=None):
    return tenant(cid, _conn(cid), live=True, area=area or cid)

def test_k8_pipedrive_deal_waits_for_approval_on_pipedrive(net):
    from operator_ai import agent_exec as X
    with tenancy.use(_live("pipedrive")):
        ts = T("Create a deal 'MBANG-TEST deal' in my Pipedrive"); r = X.TOOLS["area_do"](ts, 1, {"area": "pipedrive"}, OWNER)
    a = ts.cards("ex_action")[0]["action"]
    assert r["op"] == "create" and a["area"] == "pipedrive" and a["status"] == "awaiting" and "MBANG-TEST deal" in a["summary"]["text"]
    assert [c for c in net.calls if c["method"] != "GET"] == []          # nothing written until the owner taps Approve

def test_k8_square_link_is_square_not_stripe(net):
    from operator_ai import agent_exec as X
    with tenancy.use(_live("square_pay")):
        ts = T("Make a £50 Square payment link"); r = X.TOOLS["area_do"](ts, 1, {"area": "square_pay"}, OWNER)
    a = ts.cards("ex_action")[0]["action"]
    assert a["area"] == "square_pay" and r["op"] == "create_payment_link" and "GBP 50" in a["summary"]["text"]
    assert [c for c in net.calls if c["method"] != "GET"] == []

def test_k8_mailchimp_member_resolves_the_only_audience(net):
    from operator_ai import agent_exec as X
    net.on("GET", "/lists", {"lists": [{"id": "aud1", "name": "Newsletter", "stats": {"member_count": 3}}]})
    with tenancy.use(_live("mailchimp")):
        ts = T("Add test+9@example.invalid to my Mailchimp list"); r = X.TOOLS["area_do"](ts, 1, {"area": "mailchimp"}, OWNER)
    a = ts.cards("ex_action")[0]["action"]
    assert a["area"] == "mailchimp" and r["op"] == "upsert_member" and a["status"] == "awaiting"
    assert "test+9@example.invalid" in a["summary"]["text"] and "aud1" in a["summary"]["text"]
    assert not ts.cards("ex_connect") or ts.cards("ex_connect")[0]["area"]["id"] == "mailchimp"   # never the Email sending card
    assert [c for c in net.calls if c["method"] != "GET"] == []

def test_k8_notion_asks_for_the_page_then_proposes(net):
    from operator_ai import agent_exec as X
    with tenancy.use(_live("notion")):
        ts = T("Add a page called 'MBANG-TEST plan' to my Notion"); r = X.TOOLS["area_do"](ts, 1, {"area": "notion"}, OWNER)
        assert r["status"] == "ask" and ts.cards("ex_connect")[0]["area"]["id"] == "notion" and "page" in ts.said[-1].lower()
        ts = T("Add a page called 'MBANG-TEST plan' to my Notion under https://www.notion.so/Plans-0123456789abcdef0123456789abcdef")
        r = X.TOOLS["area_do"](ts, 1, {"area": "notion"}, OWNER)
    a = ts.cards("ex_action")[0]["action"]
    assert a["area"] == "notion" and r["op"] == "create_page" and a["status"] == "awaiting" and "MBANG-TEST plan" in a["summary"]["text"]
    assert net.calls == []

def test_k8_airtable_row_on_the_only_base(net):
    from operator_ai import agent_exec as X
    net.on("GET", "/meta/bases", {"bases": [{"id": "appMBANGTEST0001", "name": "CRM", "permissionLevel": "create"}]})
    with tenancy.use(_live("airtable")):
        ts = T("Add a row called 'MBANG-TEST lead' to table Leads in my Airtable"); r = X.TOOLS["area_do"](ts, 1, {"area": "airtable"}, OWNER)
    a = ts.cards("ex_action")[0]["action"]
    assert a["area"] == "airtable" and r["op"] == "create_records" and a["status"] == "awaiting" and "Leads" in a["summary"]["text"]

def test_k8_outlook_calendar_reads_tomorrow(net, monkeypatch):
    from operator_ai import agent_exec as X, oauth_connect
    monkeypatch.setattr(oauth_connect, "fresh", lambda cid, c: c, raising=False)
    tm = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=1)).strftime("%Y-%m-%dT10:00:00")
    net.on("GET", "/me/calendarView", {"value": [{"subject": "MBANG-TEST review", "start": {"dateTime": tm + ".0000000"}, "end": {"dateTime": tm[:11] + "10:30:00.0000000"}},
                                                  {"subject": "Gone", "isCancelled": True, "start": {"dateTime": tm}, "end": {"dateTime": tm}}]})
    with tenancy.use(_live("microsoft_calendar")):
        ts = T("What's on my Outlook calendar tomorrow?"); r = X.TOOLS["area_do"](ts, 1, {"area": "microsoft_calendar"}, OWNER)
    get = [c for c in net.calls if "/me/calendarView" in c["url"]][0]
    assert r["status"] == "done" and get["method"] == "GET" and "startDateTime" in get["params"]
    assert "10:00-10:30: MBANG-TEST review" in ts.said[-1] and "Gone" not in ts.said[-1] and ts.cards("ex_table")[0]["area"] == "microsoft_calendar"
    assert [c for c in net.calls if c["method"] != "GET"] == []

def test_k8_named_but_unmatched_lists_what_it_can_do_never_cant(net):
    from operator_ai import agent_exec as X
    with tenancy.use(_live("pipedrive")):
        ts = T("sync everything with my Pipedrive please"); r = X.TOOLS["area_do"](ts, 1, {"area": "pipedrive"}, OWNER)
    assert r["status"] in ("menu", "ask", "done") and not re.search(r"\bI can(?:'|no)t\b", " ".join(ts.said))
    assert ts.cards("ex_connect") or ts.cards("ex_table") or ts.events

@pytest.mark.parametrize("text", [
    "write me a LinkedIn post about desk posture",
    "I tried to open Canva but it's down, so write me three Instagram captions about desk posture",
    "every monday at 9am send me my numbers",
    "is Mailchimp or Klaviyo better for a small clinic?",
])
def test_k8_writing_and_advice_are_not_hijacked(text):
    assert _route(text).get("tool") != "area_do"

def test_k8_connect_my_notion_is_the_notion_card():
    c = _route("connect my Notion")
    assert c.get("tool") == "ex_connect" and c.get("area") == "notion"

def test_k8_weekly_report_has_a_line_per_connected_integration(net):
    from operator_ai import agent_integrations as AI
    net.on("GET", "/v2/payments", {"payments": [{"amount_money": {"amount": 5000, "currency": "GBP"}, "status": "COMPLETED"},
                                                 {"amount_money": {"amount": 999, "currency": "GBP"}, "status": "FAILED"}]})
    net.on("GET", "/lists", {"lists": [{"id": "aud1", "name": "Newsletter", "stats": {"member_count": 42}}]})
    net.on("GET", "/deals", {"data": [{"id": 1, "title": "MBANG-TEST deal", "value": 1200, "currency": "GBP"}]})
    t = _live("square_pay")
    with tenancy.use(t):
        for cid in ("mailchimp", "pipedrive", "paypal_pay"):
            v = _conn(cid)
            if cid == "pipedrive": v["api_domain"] = "https://mbangtest.pipedrive.com"
            connections.save(cid, v, "test"); hub.set_live(cid, True, OWNER)
        lines = {x["area"]: x["line"] for x in AI.weekly_lines()}
    assert lines["square_pay"] == "Square: 1 payment this week (GBP 50.00)."
    assert lines["mailchimp"] == "Mailchimp: 42 subscribers across 1 audience."
    assert lines["pipedrive"] == "Pipedrive: 1 open deal (GBP 1,200.00)."
    assert lines["paypal_pay"].endswith("connected, nothing to report.")
    assert "notion" not in lines                                   # not connected: no line
    assert [c for c in net.calls if c["method"] != "GET"] == []    # reads only

def test_k8_every_visible_area_is_reachable_from_chat():
    """(a) for every card: chat reaches that area's ops (its own chat module or the named-integration router)."""
    import importlib
    from operator_ai import agent_integrations as AI, agent_exec  # noqa: F401
    hub.load_areas()
    own = set()
    for n in hub.AREA_MODULES:
        m = importlib.import_module(f"operator_ai.areas.{n}")
        if hasattr(m, "chat"): own |= {k for k, v in hub.AREAS.items() if v["ops"] and any(getattr(o["run"], "__module__", "") == m.__name__ for o in v["ops"].values())}
    own |= {"google_ads", "community_live"}   # google_ads: agent_exec's gads tools; community_live: the community/announcement feature
    missing = [k for k, v in hub.AREAS.items() if not v.get("hidden") and k not in own and k not in AI.chat_areas()]
    assert missing == [], missing
    for aid in AI.chat_areas():   # each router entry names an op the area really has
        for _rx, op, _b in AI._INTENTS[aid]:
            assert op is None or op in hub.AREAS[aid]["ops"], (aid, op)
