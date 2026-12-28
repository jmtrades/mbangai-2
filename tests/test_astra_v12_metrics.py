from datetime import date, datetime, timezone
from operator_ai import connections, csv_rank, request_scope, scaling_plan, member_momentum, office


def test_projection():
    p = scaling_plan.compute(dict(price=2500, goal=40000, revenue=15000, calls=40, show=75, close=20))
    assert (p["calls_needed_today"],p["calls_needed_target"]) == (107,86)
    assert abs(p["week12_revenue"]-23438)<=1 and abs(p["shortfall"]-16562)<=1
    assert "25%" in next(l for l in p["levers"] if l["key"]=="price")["reason"]


def test_rollups():
    csv = "Campaign,Spend,Revenue,Leads,Notes\nTotal DEMO†,300 GBP,600 GBP,3,Average\nDEMO correction,-£50,0,0,Total\n"
    for label in ["Average","Avg","Mean","All campaigns","Grand Total (GBP)†"]:
        sheet = csv + label+",250,600,3,\n"
        assert request_scope.csv_report(sheet).startswith("Spend £250.00")
        assert csv_rank.leads(sheet)==3
        assert len(csv_rank.rows(sheet))==2


def test_monday(monkeypatch):
    t = datetime(2026,12,28,10,tzinfo=timezone.utc).timestamp()
    monkeypatch.setattr(member_momentum,"made",lambda _: [{"at":t},{"at":t-86400}])
    assert member_momentum.weekly("demo",date(2026,12,28))==(1,1)
    monkeypatch.setattr(office.time,"time",lambda:t)
    assert office._work_section({"username":"demo"})["built"]==1
    assert office.given_name({"display":"MBang AI"})=="there"
    assert connections.needs("telegram").startswith("needs any Telegram")
