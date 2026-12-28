import pytest
from operator_ai import csv_rank, request_scope

HEADER = "Campaign,Spend (GBP),Revenue (GBP),Leads\n"
ROWS = "DEMO One,100,250,10\nDEMO Two,200,500,20\n"


@pytest.mark.parametrize("suffix", ["†", " ‡", "**", " [1]", " -", " incl. VAT", " excluding VAT"])
def test_marked_rollup(suffix):
    footer = f"Grand Total (GBP){suffix},300,750,30\n"
    for body in (ROWS + footer, footer + ROWS):
        sheet = HEADER + body
        assert request_scope.csv_report(sheet).startswith("Spend £300.00 · Revenue £750.00 · ROAS 2.50x · Leads 30 · CPL £10.00")
        assert csv_rank.leads(sheet) == 30
        assert {r["name"] for r in csv_rank.rows(sheet)} == {"DEMO One", "DEMO Two"}
        for bad in (sheet.replace(",300,", ",400,"), sheet.replace("Grand Total", "Subtotal")):
            assert request_scope.csv_report(bad, invalid="withheld") == "withheld"


def test_detail_names_stay_in_report():
    sheet = HEADER + ROWS.replace("DEMO One", "Total DEMO†").replace("DEMO Two", "Summary - DEMO")
    assert request_scope.csv_report(sheet).startswith("Spend £300.00")
    assert csv_rank.leads(sheet) == 30
