"""Offline DEMO exports. Never total a mixture of detail rows and rollups."""
import pytest

from operator_ai import llm, member_method, request_scope
from tests.test_chat_media_edits import A, chat, post, upload  # noqa: F401

HEADER = "Date,Spend,Revenue,Currency\n"
ROWS = "2026-12-16,100,190,USD\n2026-12-17,105,322,USD\n2026-12-18,200,400,USD\n"
DETAIL = HEADER + ROWS
EXPECTED = "Spend $405.00 · Revenue $912.00 · ROAS 2.25x · Highest daily ROAS 2026-12-17"
ASK = "What were my total spend, revenue and ROAS? Which day was best?"


@pytest.mark.parametrize("label", ["Total", "  GRAND TOTAL ", "Totals", "Grand total:"])
@pytest.mark.parametrize("first", [True, False])
def test_verified_total_is_reconciliation_only(label, first):
    total = label + ",405.00,912.00,USD\n"
    sheet = HEADER + (total + ROWS if first else ROWS + total)
    assert request_scope.csv_report(sheet) == EXPECTED


@pytest.mark.parametrize("tail", [
    ",405,912,USD\n",
    "Total,400,912,USD\n",
    "Total,405,911,USD\n",
    "Subtotal,405,912,USD\n",
    "Total,405,912,EUR\n",
    "Grand Total,405,912,USD\nTotal,405,912,USD\n",
    "2026-02-31,1,125,USD\n",
    "2026-04-31,1,125,USD\n",
    "2026-12-19,5,,USD\n",
    "2026-12-19,5,10,USD,extra\n",
])
def test_totals_with_ambiguous_rows_are_withheld(tail):
    assert not request_scope.csv_report(DETAIL + tail)


def test_no_silent_drop_of_interior_rollup_or_total_only():
    assert not request_scope.csv_report(HEADER + "Total,405,912,USD\n")
    assert not request_scope.csv_report(DETAIL.replace("2026-12-17", "Total,405,912,USD\n2026-12-17"))


def test_currency_columns_cannot_silently_cancel_each_other():
    assert not request_scope.csv_report(
        "Date,Spend,Revenue,Currency,Account Currency\n2026-01-01,100,250,USD,EUR\n"
    )


def test_repeated_days_and_ties_still_aggregate():
    sheet = HEADER + ("2024-02-29,5,25,GBP\n2024-02-29,5,5,GBP\n"
                      "2024-03-01,10,30,GBP\nTotal,20,60,GBP\n")
    assert request_scope.csv_report(sheet) == (
        "Spend £20.00 · Revenue £60.00 · ROAS 3.00x · Highest daily ROAS 2024-02-29, 2024-03-01"
    )


def test_money_and_campaign_labels_are_preserved():
    sheet = ('\ufeffCampaign,Amount spent (EUR),Purchase conversion value (EUR)\r\n'
             'Total Fitness,"1,200.00","3,600.00"\r\nLaunch,300,0\r\n'
             'Grand total,"1,500.00","3,600.00"\r\n')
    assert request_scope.csv_report(sheet) == "Spend €1,500.00 · Revenue €3,600.00 · ROAS 2.40x"


def test_unchanged_detail_and_unrelated_sheet():
    assert request_scope.csv_report(DETAIL) == EXPECTED
    assert not request_scope.csv_report("Product,Units\nDEMO,5\n")


def test_matching_footer_survives_upload_and_saved_chat(chat, monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(member_method, "writer_chat", lambda *a, **kw: ("ROAS was 9x.", {}))
    fid = upload(chat, "demo.csv", (DETAIL + "Grand Total,405,912,USD\n").encode())
    tid, message = post(chat, ASK, [fid])
    saved = chat.get(f"{A}/threads/{tid}/messages/{message['id']}").json()
    assert saved["meta"]["status"] == "done" and saved["text"] == message["text"]
    assert all(item in saved["text"] for item in ("$405.00", "$912.00", "2.25x", "2026-12-17"))
    assert "$810" not in saved["text"] and "9x" not in saved["text"]


@pytest.mark.parametrize("sheet", [
    DETAIL + "Grand Total,400,912,USD\n",
    DETAIL.replace("105,322,USD", "105,322,EUR"),
    DETAIL.replace("2026-12-17", "2026-02-30"),
    DETAIL + ",405,912,USD\n",
])
def test_ambiguous_input_cannot_fall_through_to_writer(chat, monkeypatch, sheet):
    calls = []
    monkeypatch.setattr(llm, "available", lambda: True)

    def reply(*a, **kw):
        calls.append(True)
        return "Revenue was $999. ROAS was 9x.", {}

    monkeypatch.setattr(member_method, "writer_chat", reply)
    fid = upload(chat, "ambiguous.csv", sheet.encode())
    _, message = post(chat, ASK, [fid])
    assert not calls
    assert "verify" in message["text"].lower() and "upload" in message["text"].lower()
    assert "9x" not in message["text"] and "$" not in message["text"]


def test_invalid_second_sheet_cannot_be_silently_ignored(chat, monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: False)
    good = upload(chat, "first.csv", DETAIL.encode())
    bad = upload(chat, "second.csv", (DETAIL + "Total,100,500,USD\n").encode())
    _, message = post(chat, ASK, [good, bad])
    assert "verify" in message["text"].lower()
    assert "$405" not in message["text"] and "$912" not in message["text"]
