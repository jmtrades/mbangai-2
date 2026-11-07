"""Package 31: reports from measurements with provenance per number; missing -> 'no record' never 0; labelled denominators;
collected cash vs contracted value; member-timezone periods incl. DST; monthly reset + rolling 90 days; weighted KPIs; EOD
completeness; gated idempotent export (no duplicate after an ambiguous failure); tenant isolation. Offline, CONTROLLED."""
import datetime as dt
import pytest
from zoneinfo import ZoneInfo
from operator_ai import tenancy, db, reporting as R, exec_hub as hub
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401

NY = "America/New_York"
AS_OF = "2026-11-07T15:00:00Z"                              # Sat 7 Nov 2026 10:00 EST (clocks went back on 1 Nov)

def m(name, value, when, **d): return R.measure(name, value, "crm_events", name, when, **d)

def _ms():
    return [m("leads", 40, "2026-11-02T14:00:00Z", person="ana"), m("leads", 60, "2026-11-03T14:00:00Z", person="bo"),
            m("booked_calls", 8, "2026-11-03T15:00:00Z", person="ana"), m("booked_calls", 12, "2026-11-04T15:00:00Z", person="bo"),
            m("held_calls", 5, "2026-11-05T15:00:00Z", person="ana"), m("held_calls", 5, "2026-11-05T16:00:00Z", person="bo"),
            m("clients_closed", 2, "2026-11-06T15:00:00Z", person="bo"),
            m("collected_cash", 4000, "2026-11-06T15:30:00Z", person="bo"), m("contracted_value", 16000, "2026-11-06T15:30:00Z", person="bo"),
            m("leads", 300, "2026-09-10T14:00:00Z", person="ana"), m("booked_calls", 30, "2026-09-11T14:00:00Z", person="ana")]   # last period: in the 90 days, not this month

def test_every_number_carries_provenance_and_missing_is_no_record_not_zero():
    r = R.build_report("Acme", _ms(), AS_OF, NY)
    mtd = r["numbers"]["month_to_date"]
    assert mtd["leads"]["value"] == 100 and mtd["leads"]["status"] == "measured"
    assert all(p["table"] == "crm_events" and p["field"] == "leads" and p["as_of"].endswith("Z") for p in mtd["leads"]["provenance"])
    assert mtd["ad_spend"]["status"] == "no record" and mtd["ad_spend"]["value"] is None and mtd["ad_spend"]["value"] != 0
    assert mtd["cost_per_lead"]["status"] == "no record" and "numerator has no record" in mtd["cost_per_lead"]["reason"]
    assert "month_to_date.ad_spend" in r["unknowns"] and r["basis"].startswith("measurements with provenance")
    empty = R.build_report("Nobody", [], AS_OF, NY)
    for sec in empty["numbers"].values():
        assert all(v["status"] == "no record" and v["value"] is None for k, v in sec.items() if k != "cash")
    zero = R.build_report("Zed", [m("held_calls", 4, "2026-11-05T15:00:00Z"), m("clients_closed", 0, "2026-11-05T15:00:00Z")], AS_OF, NY)["numbers"]["month_to_date"]
    assert zero["clients_closed"]["value"] == 0 and zero["clients_closed"]["status"] == "measured"      # a measured zero is a measurement
    assert zero["close_rate"]["value"] == 0 and zero["close_rate"]["denominator"] == "per held call"
    with pytest.raises(R.ReportError): R.measure("leads", 1, "", "x", AS_OF)
    with pytest.raises(R.ReportError): R.measure("leads", 1, "t", "f", None)

def test_denominators_are_labelled_and_zero_denominator_is_no_record():
    r = R.build_report("Acme", _ms(), AS_OF, NY)["numbers"]["month_to_date"]
    assert r["book_rate"]["denominator"] == "per lead" and r["book_rate"]["value"] == 0.2
    assert r["show_rate"]["denominator"] == "per booked call" and r["show_rate"]["value"] == 0.5
    assert r["close_rate"]["denominator"] == "per held call" and r["close_rate"]["value"] == 0.2
    assert r["cash_per_client"]["denominator"] == "per client" and r["cash_per_client"]["value"] == 2000
    assert len(r["close_rate"]["provenance"]) == 2
    only = R.build_report("Z", [m("clients_closed", 1, "2026-11-05T15:00:00Z"), m("held_calls", 0, "2026-11-05T15:00:00Z")], AS_OF, NY)["numbers"]["month_to_date"]
    assert only["close_rate"]["status"] == "no record" and "denominator is zero" in only["close_rate"]["reason"]

def test_collected_cash_vs_contracted_value_stay_apart():
    c = R.build_report("Acme", _ms(), AS_OF, NY)["numbers"]["month_to_date"]["cash"]
    assert c["collected_cash"]["value"] == 4000 and c["contracted_value"]["value"] == 16000 and c["outstanding"]["value"] == 12000
    assert c["collection_ratio"]["value"] == 0.25 and c["basis"].startswith("collected cash")
    assert c["collected_cash"]["provenance"][0]["field"] == "collected_cash" and c["contracted_value"]["provenance"][0]["field"] == "contracted_value"
    half = R.cash_position(R.number(4000, {"table": "t", "field": "c", "as_of": AS_OF}), None)
    assert half["contracted_value"]["status"] == "no record" and half["outstanding"]["status"] == "no record"

def test_periods_in_member_timezone_are_dst_safe_with_monthly_reset_and_rolling_90():
    P = R.periods(AS_OF, NY)
    assert P["month_to_date"]["start_utc"] == "2026-11-01T04:00:00Z" and P["month_to_date"]["start_local"].startswith("2026-11-01T00:00:00-04:00")   # EDT at midnight on the 1st
    assert P["month_to_date"]["end_utc"] == "2026-11-07T15:00:00Z"
    fall = R.day_window(dt.date(2026, 11, 1), NY); spring = R.day_window(dt.date(2026, 3, 8), NY); plain = R.day_window(dt.date(2026, 11, 5), NY)
    assert fall["hours"] == 25 and spring["hours"] == 23 and plain["hours"] == 24
    assert fall["start_utc"] == "2026-11-01T04:00:00Z" and fall["end_utc"] == "2026-11-02T05:00:00Z"
    r90 = P["rolling_90d"]
    assert r90["start_local"].startswith("2026-08-09T00:00:00-04:00") and (dt.date(2026, 11, 7) - dt.date(2026, 8, 9)).days == 90
    # a record at 00:30 local on 1 Nov (04:30Z) is in November; one at 03:30Z (23:30 EDT on 31 Oct) is October in New York but November in London
    rec = [m("leads", 1, "2026-11-01T04:30:00Z"), m("leads", 10, "2026-11-01T03:30:00Z")]
    assert R.build_report("x", rec, AS_OF, NY)["numbers"]["month_to_date"]["leads"]["value"] == 1
    assert R.build_report("x", rec, AS_OF, "Europe/London")["numbers"]["month_to_date"]["leads"]["value"] == 11
    r = R.build_report("Acme", _ms(), AS_OF, NY)["numbers"]
    assert r["month_to_date"]["leads"]["value"] == 100 and r["rolling_90d"]["leads"]["value"] == 400          # September leads only in the 90-day window
    assert r["today"]["leads"]["status"] == "no record"
    with pytest.raises(R.ReportError): R.periods(AS_OF, "Mars/Olympus")

def test_weighted_kpis_from_measured_volume_and_eod_completeness():
    r = R.build_report("Acme", _ms(), AS_OF, NY, targets={"collected_cash": 100000}, by="person", expected_people=["ana", "bo", "cy"])
    w = r["weighted"]; sh = w["shares"]
    assert w["window"] == "rolling_90d" and sh["ana"]["value"] == 0.76 and sh["bo"]["value"] == 0.24 and sh["ana"]["denominator"] == "share of measured volume"
    assert w["targets"]["targets"]["ana"]["value"] == 76000 and w["targets"]["targets"]["bo"]["value"] == 24000 and "not individual bonus" in w["targets"]["note"]
    sh2 = R.weights_from_volume({"ana": R.number(10, {"table": "t", "field": "f", "as_of": AS_OF}), "new": R.no_record("x")})
    assert sh2["ana"]["value"] == 1 and sh2["new"]["status"] == "no record"
    assert R.weighted_targets(None, sh2)["targets"]["ana"]["status"] == "no record"
    e = r["eod"]
    assert e["people"]["cy"]["status"] == "no record" and e["people"]["cy"]["records"] is None and e["people"]["ana"]["status"] == "no record"   # nothing today
    assert e["missing"] == ["ana", "bo", "cy"] and e["completeness"]["value"] == 0 and e["completeness"]["denominator"] == "per expected person" and not e["complete"]
    e2 = R.eod_completeness(["ana", "bo"], _ms(), "2026-11-05T20:00:00Z", NY)
    assert e2["people"]["ana"]["status"] == "recorded" and e2["people"]["ana"]["records"] == 1 and e2["complete"] and e2["completeness"]["value"] == 1

def test_assumptions_and_demo_rows_are_labelled():
    r = R.build_report("Acme", _ms(), AS_OF, NY, assumptions=[{"field": "show_rate", "value": 0.6, "why": "no member figure"}])
    assert r["assumptions"] == [{"field": "show_rate", "value": 0.6, "why": "no member figure", "label": "assumption"}] and r["label"] == "measured"
    rows = R.rows_for_export(r)
    assert rows[-1][2] == "assumption: show_rate" and rows[-1][-1] == "assumption"
    lead = [x for x in rows if x[2] == "leads"][0]
    assert lead[3] == 100 and lead[5] == "crm_events.leads; crm_events.leads" and lead[0].startswith("month_to_date 2026-11-01..2026-11-07 (America/New_York)")
    assert [x for x in rows if x[2] == "ad_spend"][0][3] == "no record"
    d = R.from_client_row({"name": "D", "metrics": '{"show_rate": 0.5, "note": "x"}', "price": 3000, "demo": 1}, as_of=AS_OF)
    assert {x["name"] for x in d} == {"show_rate", "price"} and all(x["label"] == "DEMO" and x["source"]["table"] == "clients" for x in d)
    assert R.build_report("D", [m("leads", 3, "2026-11-05T15:00:00Z", label="DEMO")], AS_OF, NY)["label"] == "DEMO"

def test_export_is_gated_idempotent_per_period_and_refused_after_ambiguous_failure(net, monkeypatch):
    t = tenant()
    with tenancy.use(t):
        r = R.build_report("Acme", _ms(), AS_OF, NY)
        e = R.export(r, OWNER)
        a = e["action"]
        assert e["status"] == "awaiting" and a["summary"]["gate"] == "write" and a["payload"]["period_key"] == R.period_key(r) and net.calls == []
        assert a["payload"]["tabs"][R.REPORT_TAB][0] == R.REPORT_HEADER
        again = R.export(r, OWNER)
        assert again["status"] == "awaiting" and again["action"]["id"] == a["id"]                      # still waiting: the same card, not a second one
        d = hub.decide(a["id"], "approved", OWNER); assert d["status"] == "done"
        third = R.export(r, OWNER)
        assert third["refused"] and third["status"] == "already_exported" and third["action"]["id"] == a["id"]
        assert db.q("SELECT COUNT(*) n FROM ex_actions WHERE area='sheets'", one=True)["n"] == 1
        # next month's report is a new period: allowed
        r2 = R.build_report("Acme", _ms(), "2026-12-03T15:00:00Z", NY)
        e2 = R.export(r2, OWNER); assert e2["status"] == "awaiting" and e2["action"]["id"] != a["id"]
        # an ambiguous outcome: the request went out, the answer never came -> held 'unknown'; a repeat export is refused until reconciled
        run = hub.AREAS["sheets"]["ops"]["report"]["run"]
        monkeypatch.setitem(hub.AREAS["sheets"]["ops"]["report"], "run", lambda h, p, ctx: (_ for _ in ()).throw(hub.ExError("Google Sheets didn't answer in time", "Check the sheet", "unknown")))
        d2 = hub.decide(e2["action"]["id"], "approved", OWNER); assert d2["status"] == "unknown"
        monkeypatch.setitem(hub.AREAS["sheets"]["ops"]["report"], "run", run)
        e3 = R.export(r2, OWNER)
        assert e3["refused"] and e3["status"] == "needs_reconcile" and e3["action"]["id"] == e2["action"]["id"]
        assert db.q("SELECT COUNT(*) n FROM ex_actions WHERE area='sheets'", one=True)["n"] == 2                 # nothing proposed twice
        assert hub.reconcile(e2["action"]["id"], OWNER)["readback"] == "none" and R.export(r2, OWNER)["status"] == "needs_reconcile"
        db.x("UPDATE ex_actions SET status='failed' WHERE id=?", (e2["action"]["id"],))                           # the owner checked: it never landed
        e4 = R.export(r2, OWNER); assert e4["status"] == "awaiting" and e4["action"]["id"] != e2["action"]["id"]
    assert net.calls == []

def test_export_rows_are_tenant_bound(net):
    ta, tb = tenant(), tenant()
    r = R.build_report("Acme", _ms(), AS_OF, NY)
    with tenancy.use(ta):
        ea = R.export(r, OWNER); hub.decide(ea["action"]["id"], "approved", OWNER)
        assert R.export(r, OWNER)["status"] == "already_exported"
    with tenancy.use(tb):
        assert R.export_status("Acme", R.period_key(r)) is None
        eb = R.export(r, OWNER)
        assert eb["status"] == "awaiting" and eb["action"]["id"] != ea["action"]["id"]
        assert hub.public(ea["action"]["id"]) is None                                                             # the other workspace's action is not here
