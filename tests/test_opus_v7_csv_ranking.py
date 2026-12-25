"""v7 item 4: the totals from a CSV were right and the "highest ROAS" campaign was wrong. Each campaign's ROAS and cost per lead is worked out in Python."""
import pytest

from operator_ai import csv_rank, llm, member_method, request_scope as R
from tests.audit596_kit import turn
from tests.opus_v7_kit import ROLES, guards, who
from tests.test_chat_media_edits import upload

HEAD = "campaign_name,spend_gbp,impressions,clicks,leads,booked_calls,closes,revenue_gbp\n"
ROWS = ("DEMO - Peak Posture Cold Traffic,900,60000,900,30,9,2,6000\nDEMO - Peak Posture Retargeting,500,20000,500,25,10,2,6000\n"
        "DEMO - Desk Reset Lookalike,800,50000,700,32,8,1,3000\nDEMO - Desk Reset Broad,700,48000,650,28,7,1,3000\n"
        "DEMO - Free Audit Leads,600,30000,480,25,6,1,3000\nDEMO - Webinar Signups,500,25000,400,20,5,1,3000\n")
CSV = HEAD + ROWS
ASK = "From this CSV, what is the total spend, total leads, overall CPL, total revenue, overall ROAS, and which campaign has the highest ROAS?"
LIVE = ("Total spend: £4,000\nTotal leads: 160\nOverall CPL: £25.00\nTotal revenue: £24,000\nOverall ROAS: 6.00x\n"
        "Highest ROAS campaign: DEMO - Peak Posture Cold Traffic (ROAS 6.67)")


def ask(monkeypatch, role, sheet, text, reply):
    c = who(role)
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(member_method, "writer_chat", lambda *a, **k: (reply, {}))
    f = upload(c, "demo_ad_metrics.csv", sheet.encode())
    return turn(c, text, attachments=[f["id"] if isinstance(f, dict) else f])


@pytest.mark.parametrize("role", ROLES)
def test_the_live_question(monkeypatch, role):
    tid, m = ask(monkeypatch, role, CSV, ASK, LIVE); text = m["text"]
    assert "Highest ROAS: DEMO - Peak Posture Retargeting 12.00x" in text, text
    for total in ("£4,000", "160", "£25.00", "£24,000", "6.00x"): assert total in text, text
    assert "Highest ROAS campaign: DEMO - Peak Posture Cold Traffic" not in text
    assert ("csv_ranking", "rewritten") in [g[:2] for g in guards(tid)], guards(tid)


def test_totals_alone_come_without_the_table(monkeypatch):
    _, m = ask(monkeypatch, "owner", CSV, "What was my total spend and revenue?", "You spent £4,000.")
    assert "£4,000.00" in m["text"] and "| Campaign" not in m["text"], m["text"]


@pytest.mark.parametrize("a, b, sign", [("spend_gbp", "revenue_gbp", "£"), ("spend_usd", "revenue_usd", "$"), ("Amount spent (GBP)", "Revenue (GBP)", "£"),
                                        ("gbp_spend", "gbp_revenue", "£"), ("cost_eur", "revenue_eur", "€")])
def test_a_currency_in_the_column_name(a, b, sign):
    out = R.csv_report(CSV.replace("spend_gbp", a).replace("revenue_gbp", b))
    assert out.startswith(f"Spend {sign}4,000.00 · Revenue {sign}24,000.00 · ROAS 6.00x · Leads 160 · CPL {sign}25.00"), out


def test_two_currencies_are_still_refused():
    assert R.csv_report(CSV.replace("revenue_gbp", "revenue_usd"), invalid="no") == "no"


def test_every_campaign_has_its_own_figures():
    out = R.csv_report(CSV)
    for name, roas in (("Cold Traffic", "6.67x"), ("Retargeting", "12.00x"), ("Lookalike", "3.75x"), ("Broad", "4.29x"), ("Audit Leads", "5.00x"), ("Signups", "6.00x")):
        assert next(line for line in out.splitlines() if name in line and line.startswith("|")).endswith(f"| {roas} |"), out
    assert "Lowest CPL: DEMO - Peak Posture Retargeting £20.00" in out


def test_a_tie_names_both():
    out = R.csv_report(HEAD + "DEMO A,100,1,1,10,1,1,500\nDEMO B,200,1,1,20,1,1,1000\nDEMO C,100,1,1,5,1,1,200\n")
    assert "Highest ROAS: DEMO A and DEMO B 5.00x (tied)" in out and "Lowest CPL: DEMO A and DEMO B £10.00 (tied)" in out


def test_a_repeated_campaign_is_added_up_and_a_row_without_spend_is_left_out():
    out = R.csv_report(HEAD + "DEMO A,100,1,1,10,1,1,900\nDEMO A,300,1,1,10,1,1,100\nDEMO B,100,1,1,5,1,1,300\nDEMO C,0,1,1,4,1,1,50\nDEMO D,50,1,1,0,1,1,0\n")
    assert "Highest ROAS: DEMO B 3.00x" in out and "no spend: DEMO C" in out and "no leads: DEMO D" in out
    assert "| DEMO A | £400.00 | 20 | £20.00 |" in out


def test_leads_without_revenue_still_rank():
    out = R.csv_report("Campaign,Spend,Leads\nDEMO A,100,5\nDEMO B,100,10\n")
    assert "Lowest CPL: DEMO B 10.00" in out and "ROAS" not in out
    assert not R.csv_report("Campaign,Spend\nDEMO A,100\n")


def groups():
    got = []; R.csv_report(CSV, ranked=got); return got[0][0]


@pytest.mark.parametrize("wrong, right", [
    ("Your best campaign is Cold Traffic.", "Highest ROAS: DEMO - Peak Posture Retargeting 12.00x"),
    ("The lowest CPL came from Webinar Signups.", "Lowest CPL: DEMO - Peak Posture Retargeting £20.00"),
    ("Retargeting has a ROAS of 9.5x.", "ROAS of 12.00x")])
def test_a_wrong_claim_is_put_right(wrong, right): assert right in csv_rank.correct(wrong, groups(), "£", ASK)


@pytest.mark.parametrize("fine", ["Retargeting has the highest ROAS at 12.0x, ahead of Cold Traffic.", "Cold Traffic brings the most leads after Lookalike.",
                                  "Cold Traffic has a ROAS of 6.67.", "The highest ROAS is not always the one to scale."])
def test_a_right_claim_is_left_alone(fine): assert csv_rank.correct(fine, groups(), "£", ASK) == fine


def test_the_daily_ranking_is_unchanged():
    sheet = "Date,Spend,Revenue,Currency\n2026-12-16,100,190,USD\n2026-12-17,105,322,USD\n"
    assert R.csv_report(sheet) == "Spend $205.00 · Revenue $512.00 · ROAS 2.50x · Highest daily ROAS 2026-12-17"
