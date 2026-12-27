"""Reconcile rollups before computing totals, leads or campaign ranks."""
import pytest

from operator_ai import csv_rank, request_scope

ROWS = "Total Fitness,100,250,10\nDEMO Retarget,200,500,20\n"
HEADER = "Campaign,Amount spent (GBP),Revenue (GBP),Leads\n"


@pytest.mark.parametrize("label", [
    "Grand Total (GBP)", "Summary (£)", "Grand Total (£)", "Total GBP",
    "Grand Total - GBP", "TOTAL (GBP)", "Grand Total [GBP]", "Grand total in GBP",
    "TOTALS (GBP)", "Overall total", "Summary", "Total: GBP", "Total (GBP):",
])
@pytest.mark.parametrize("first", [False, True])
def test_reconcile(label, first):
    total = label + ",300,750,30\n"
    sheet = HEADER + (total + ROWS if first else ROWS + total)
    out = request_scope.csv_report(sheet)
    assert out.startswith("Spend £300.00 · Revenue £750.00 · ROAS 2.50x · Leads 30 · CPL £10.00")
    assert csv_rank.leads(sheet) == 30
    assert {r["name"] for r in csv_rank.rows(sheet)} == {"Total Fitness", "DEMO Retarget"}


@pytest.mark.parametrize("footer", ["Subtotal (EUR),300,750", "Sub total (GBP),300,750",
                                    "Grand Total (GBP),400,750", "Grand Total (USD),300,750"])
def test_withhold(footer):
    assert request_scope.csv_report(HEADER + ROWS + footer + ",30\n", invalid="unsafe") == "unsafe"


@pytest.mark.parametrize("code,unit", [("USD", "$"), ("GBP", "£")])
def test_no_header_currency(code, unit):
    sheet = "Campaign,Spend,Revenue,Leads\n" + ROWS + f"Total ({code}),300,750,30\n"
    assert request_scope.csv_report(sheet).startswith(f"Spend {unit}300.00 · Revenue {unit}750.00")


def test_dates():
    sheet = "Date,Campaign,Spend,Revenue\n2026-01-01,DEMO A,300,750\n,Grand Total (GBP),300,750\n"
    assert "Spend £300.00" in request_scope.csv_report(sheet, invalid="unsafe")


@pytest.mark.parametrize("footer", ["Total:GBP", "Grand Total — GBP", "Summary ( GBP )", "Grand Total: [GBP]"])
def test_spacing(footer):
    sheet = HEADER + ROWS + footer + ",300,750,30\n"
    assert request_scope.csv_report(sheet).startswith("Spend £300.00")


def test_inconsistent_leads():
    sheet = HEADER + ROWS + "Grand Total (GBP),300,750,31\n"
    assert request_scope.csv_report(sheet, invalid="unsafe") == "unsafe"
