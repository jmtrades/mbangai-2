"""addendum c87a9f85 E-11 (not-covered chat answer capped at the chat_quick price), E-13 (Find leads on the Leads page, same
lead_search path, no credits, honest not-connected state), E-14 (workspace data counts member items, not internal rows)."""
import pathlib

from operator_ai import usage

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_e11_cap_open_only_lowers_the_open_box():
    assert usage.cap_open(5) is False   # no box open: no-op
    with usage.one_charge("coach", cap=30) as box:
        assert usage.cap_open(12) and box["cap"] == 12
        assert usage.cap_open(50) and box["cap"] == 12   # never raised
        assert usage.cap_open(0) is False and usage.cap_open("x") is False
    assert usage.chat_quick_price() > 0


def test_e11_coach_not_covered_branch_uses_chat_quick_cap():
    src = (ROOT / "operator_ai" / "agents" / "coach.py").read_text(encoding="utf-8")
    assert "usage.cap_open(usage.chat_quick_price())" in src


def test_e13_find_leads_route_uses_lead_search_and_costs_nothing(monkeypatch):
    from tests.test_v2 import client
    from operator_ai import lead_search
    seen = {}

    def fake_find(text, n=None, user=None, save=True, **k):
        seen["q"] = text; seen["user"] = (user or {}).get("username")
        return {"connected": True, "rows": [{"name": "Ana Coach", "platform": "instagram", "fit": "fitness coach", "secret_id": 9}],
                "saved": [1], "openers": [1], "message": "", "provider": "internal-provider-name"}
    monkeypatch.setattr(lead_search, "find", fake_find)
    c = client("owner")
    r = c.post("/api/leads/search", json={"query": "fitness coaches in Leeds"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert seen["q"] == "fitness coaches in Leeds" and seen["user"]
    assert j["credits"] == 0 and j["saved"] == 1 and j["openers"] == 1
    assert j["rows"] == [{"name": "Ana Coach", "platform": "instagram", "fit": "fitness coach"}]   # no internal fields
    assert "provider" not in j
    assert c.post("/api/leads/search", json={"query": "x"}).status_code == 400


def test_e13_not_connected_is_honest_and_has_no_rows(monkeypatch):
    from tests.test_v2 import client
    from operator_ai import lead_search
    monkeypatch.setattr(lead_search, "find", lambda text, **k: {"connected": False, "rows": [], "saved": [], "openers": [],
                                                                "message": "Lead search isn't available right now."})
    j = client("owner").post("/api/leads/search", json={"query": "yoga teachers"}).json()
    assert j["connected"] is False and j["rows"] == [] and "isn't available" in j["message"]


def test_e13_leads_page_has_find_leads_with_credit_rule():
    src = (ROOT / "web" / "src" / "views" / "Leads.tsx").read_text(encoding="utf-8")
    assert 'data-testid="find-leads"' in src and "/api/leads/search" in src and "No credits" in src
    assert "DEMO" not in src.split("function FindLeads")[1].split("export default")[0]


def test_e14_workspace_data_counts_member_items():
    from operator_ai import office
    src = (ROOT / "operator_ai" / "office.py").read_text(encoding="utf-8")
    assert '"rows": sum(items.values())' in src
    assert set(office.MEMBER_CONTENT.values()) <= {"chats", "builds", "leads", "deals", "memory", "uploads", "clients"}
    assert "settings" not in office.MEMBER_CONTENT and "audit" not in office.MEMBER_CONTENT
    office_tsx = (ROOT / "web" / "src" / "views" / "Office.tsx").read_text(encoding="utf-8")
    assert "no items to clear yet" in office_tsx


def test_p11_reviewer_hides_a_blank_fix_row():
    src = (ROOT / "web" / "src" / "views" / "Reviewer.tsx").read_text(encoding="utf-8")
    assert '(c.fix || "").trim() ?' in src and 'c.shown_as || "Not shown"' in src
