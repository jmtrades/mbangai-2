"""Item 4: the best campaign in an uploaded sheet is computed. The live reply had the totals right and named a 6.67x campaign over a 12x one."""
import re

import pytest
from operator_ai import csv_rank, llm, member_method, request_scope
from tests.opus_v8_kit import guards, signed_up, who  # noqa: F401
from tests.test_chat_media_edits import post, upload

HEAD = "campaign_name,spend_gbp,impressions,clicks,leads,booked_calls,closes,revenue_gbp\n"
SHEET = HEAD + ("DEMO - Peak Posture Cold Traffic,900,90000,900,36,9,2,6000\nDEMO - Peak Posture Retargeting,500,20000,400,32,10,3,6000\n"
                "DEMO - Peak Posture Lookalike,800,70000,700,24,6,1,3000\nDEMO - Peak Posture Interest,700,60000,650,26,6,1,3000\n"
                "DEMO - Peak Posture Video,600,50000,500,22,5,1,3000\nDEMO - Peak Posture Leads,500,40000,450,20,5,1,3000\n")
ASK = "Which campaign has the highest ROAS and the lowest CPL? Give me the total spend, revenue, ROAS and CPL too."
WRONG = "The highest ROAS is DEMO - Peak Posture Cold Traffic (ROAS 6.67).\n\nMove more of the budget to the winner and rest the weakest ad."


def test_the_live_sheet_over_http(who, monkeypatch):
    role, c = who
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(member_method, "writer_chat", lambda *a, **k: (WRONG, {}))
    tid, m = post(c, ASK, [upload(c, "demo_ads.csv", SHEET.encode())])
    t = m["text"]
    assert re.search(r"Highest ROAS:\*{0,2} DEMO - Peak Posture Retargeting, 12\.00x", t), (role, t)
    assert re.search(r"Lowest CPL:\*{0,2} DEMO - Peak Posture Retargeting, £15\.63", t), (role, t)
    assert "highest ROAS is DEMO - Peak Posture Cold Traffic" not in t
    for x in ("£4,000.00", "160", "£25.00", "£24,000.00", "6.00x"): assert x in t, (role, x, t)
    assert ("csv_ranking", "rewritten") in guards(tid)


def test_the_ranking_is_there_without_a_model(signed_up, monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: False)
    monkeypatch.setattr(llm, "_proxied", lambda: False)
    _, m = post(signed_up, ASK, [upload(signed_up, "demo_ads.csv", SHEET.encode())])
    assert "Retargeting, 12.00x" in m["text"], m["text"]


@pytest.mark.parametrize("ask", ["Rank these campaigns by ROAS", "What was my best ad?", "Compare my campaigns"])
def test_ways_of_asking_for_a_ranking(ask): assert csv_rank.RANK_ASK.search(ask)


@pytest.mark.parametrize("spend,revenue,unit", [
    ("spend_gbp", "revenue_gbp", "£"), ("spend_usd", "revenue_usd", "$"), ("cost_eur", "revenue_eur", "€"), ("gbp_spend", "gbp_revenue", "£"),
    ("Amount spent (GBP)", "Purchases conversion value (GBP)", "£"), ("Ad Spend", "Revenue (USD)", "$")])
def test_currency_in_the_column_name(spend, revenue, unit):
    assert request_scope.csv_report(f"Campaign,{spend},{revenue}\nDEMO A,100,300\n") == f"Spend {unit}100.00 · Revenue {unit}300.00 · ROAS 3.00x"


def test_two_currencies_are_still_refused():
    assert request_scope.csv_report("Campaign,spend_gbp,revenue_usd\nDEMO A,100,300\n", invalid="NO") == "NO"
    assert request_scope.csv_report("Campaign,spend_gbp,spend_usd,revenue\nDEMO A,1,2,3\n", invalid="NO") == "NO"


def test_repeated_campaigns_are_added_up_first():
    got = csv_rank.rows("campaign,spend,leads,revenue\nDEMO A,100,10,900\nDEMO B,100,5,500\nDEMO A,300,10,300\nTotal,500,25,1700\n")
    assert [(x["name"], x["roas"], x["cpl"]) for x in got] == [("DEMO B", 5, 20), ("DEMO A", 3, 20)]


def test_ties_are_named_together():
    out = csv_rank.report("campaign,spend,leads,revenue\nDEMO A,100,10,500\nDEMO B,200,20,1000\n", "£")
    assert "DEMO A and DEMO B, 5.00x each (a tie)" in out and "DEMO A and DEMO B, £10.00 each (a tie)" in out


def test_nothing_is_divided_by_zero_and_it_says_so():
    out = csv_rank.report("campaign,spend,leads,revenue\nDEMO A,0,0,500\nDEMO B,200,0,1000\nDEMO C,100,4,100\n", "£")
    assert "DEMO A had no spend, so there is no ROAS for it." in out and "DEMO B had no leads, so there is no CPL for it." in out
    assert "**Highest ROAS:** DEMO B, 5.00x" in out and "**Lowest CPL:** DEMO C, £25.00" in out


def test_a_right_sentence_is_left_alone():
    right = "Retargeting has the highest ROAS. Cold Traffic brought in the same revenue for more money."
    assert csv_rank.fix(right, [SHEET]) == (right, False)
